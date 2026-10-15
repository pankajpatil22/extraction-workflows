import asyncio
import hashlib
import io
import json
import zipfile
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from jsonschema import Draft202012Validator, ValidationError, SchemaError, validate
from .config import settings
from .db import Session, Record, get_record, put, serialize
from .security import Identity, identity, admin, scope, access, configure_openapi_auth, GLOBAL_ORG, METADATA_KINDS
from .storage import storage
from .documents import MIMES
from .contracts import registry, compile_definition, validate_template, render, Definition, validate_json_schema
from .activities import resolve
from .dispatch import loop

@asynccontextmanager
async def lifespan(app):
    settings.validate_auth_configuration()
    task = asyncio.create_task(loop())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task

app = FastAPI(title="FlipType Workflow Engine", version="0.1.0", lifespan=lifespan)
configure_openapi_auth(app)

@app.exception_handler(ValueError)
async def value_error(request, exc):
    return JSONResponse(status_code=422, content={"detail": str(exc)})

@app.exception_handler(ValidationError)
async def schema_error(request, exc):
    return JSONResponse(status_code=422, content={"detail": "Schema validation failed: " + exc.message})

@app.exception_handler(IntegrityError)
async def duplicate(request, exc):
    return JSONResponse(status_code=409, content={"detail": "Duplicate or concurrent operation; retry with the same idempotency key"})

class RecordResponse(BaseModel):
    id: str
    kind: str
    organization_id: str
    project_id: str
    report_id: str
    key: str
    version: int
    status: str
    data: dict
    created_at: datetime

class ExecutionResponse(RecordResponse):
    activities: list[RecordResponse] = []

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

class Asset(Strict):
    key: str = Field(min_length=1, max_length=100)
    version: int = Field(default=1, ge=1)
    configuration_scope: Literal["organization", "global"] = "organization"
    data: dict
    @model_validator(mode='after')
    def bounded(self):
        if len(json.dumps(self.data).encode()) > 65536:
            raise ValueError('Asset definition exceeds 64 KiB limit')
        return self

class Execute(Strict):
    project_id: str = Field(min_length=1, max_length=100)
    report_id: str = Field(min_length=1, max_length=100)
    inputs: dict
    expected_report_revision: int | None = Field(default=None, ge=1)
    test_execution: bool = False
    @model_validator(mode='after')
    def bounded(self):
        if len(json.dumps(self.inputs).encode()) > 8192:
            raise ValueError('Execution inputs exceed 8 KiB limit; pass artifact references')
        return self

class Resolution(Strict):
    project_id: str
    report_id: str
    labels: list[str]
    resolution_policy: Literal["approved_only", "latest_approved", "include_pending", "require_review"] = "approved_only"

class Decision(Strict):
    decision: Literal["approved", "rejected", "correction_requested"]
    comment: str = ""
    decision_id: str | None = Field(default=None, max_length=100)
    expected_revision: int | None = Field(default=None, ge=1)
    corrections: dict[str, object] = {}

class Binding(Strict):
    report_type: str = Field(min_length=1, max_length=64)
    section_id: str = Field(min_length=1, max_length=64)
    action_id: str = Field(min_length=1, max_length=64)
    button_label: str
    workflow_id: str
    enabled: bool = True
    application_key: str = "fliptype"
    template_version: str = "v1"
    configuration_scope: Literal["organization", "global"] = "organization"
    expected_revision: int = Field(default=0, ge=0)
    source_rule_id: str | None = None
    input_mappings: dict[str,str] = {}
    prerequisites: list[dict] = []
    review_required: bool = True
    output_mapping_id: str | None = None

class Register(Strict):
    project_id: str
    report_id: str
    storage_key: str
    format: Literal["pdf", "docx", "xlsx"]
    checksum: str = Field(pattern="^[0-9a-f]{64}$")


def fetch(s, id, u, kind=None, lock=False):
    try:
        r = get_record(s, id, kind, lock=lock)
    except ValueError:
        raise HTTPException(404, "Not found")
    access(u, r)
    return r


def audit(s, u, action, r):
    put(s, kind="audit", org=u.org, project=r.project, report=r.report, key=str(uuid4()), data={"actor": u.sub, "action": action, "record_id": r.id})


def rows(s, kind, u, project=None, report=None):
    q = select(Record).where(Record.kind == kind, Record.org.in_([u.org,GLOBAL_ORG]) if kind in METADATA_KINDS else Record.org==u.org)
    if project is not None:
        scope(u, project, report or "")
        q = q.where(Record.project == project)
    if report is not None:
        q = q.where(Record.report == report)
    if u.role != "platform_admin" and kind not in METADATA_KINDS:
        q = q.where(Record.project.in_(u.projects), Record.report.in_(u.reports))
    return [serialize(r) for r in s.scalars(q.order_by(Record.created).limit(500))]

@app.get("/health/live")
def live():
    return {"status": "ok"}

@app.get("/health/ready")
async def ready():
    from temporalio.client import Client
    if not settings.local_auth_disabled and len(settings.jwt_secret) < 32:
        raise HTTPException(503, "JWT signing configuration missing")
    try:
        with Session() as s:
            s.execute(text("SELECT 1"))
            s.execute(select(Record.id).limit(1))
        from .runtime import worker_status
        status = await worker_status()
        if not status["ready"]:
            raise HTTPException(503, {"message":status["message"],"namespace":status["namespace"],"task_queue":status["task_queue"]})
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Database/migrations or Temporal unavailable")
    return {"status": "ready", "provider": settings.ai_provider}

@app.get("/api/v1/activities")
def activities(u: Identity = Depends(identity)):
    return registry()

@app.get("/api/v1/activities/{activity_type}")
def activity_detail(activity_type: str, u: Identity = Depends(identity)):
    r = next((r for r in registry() if r["type"] == activity_type), None)
    if r is None:
        raise HTTPException(404, "Activity not found")
    return r


def validate_asset(kind, data):
    if kind == "workflow":
        return Definition.model_validate(data).model_dump(by_alias=True) if data.get("schema_version")==2 else compile_definition(data)
    if kind == "label":
        validate_json_schema(data["validation_schema"])
        if data["validation_schema"].get("type") not in {"string", "integer", "number", "array", "boolean", "object"}:
            raise ValueError("Label requires a typed validation schema")
    if kind == "prompt":
        for k in ["user_template", "system_instructions", "required_labels", "output_schema"]:
            if k not in data:
                raise ValueError(f"Prompt field required: {k}")
        validate_template(data["user_template"], data["required_labels"]+data.get("optional_labels",[]))
        validate_json_schema(data["output_schema"])
        if data.get("missing_policy", "fail") not in {"fail", "unknown"}:
            raise ValueError("Invalid missing-data policy")
        # Human review is an explicit durable workflow step.
    return data


def create_asset(kind, body, u):
    admin(u)
    try:
        data = validate_asset(kind, body.data)
    except (KeyError, SchemaError) as exc:
        raise ValueError("Invalid asset schema") from exc
    with Session.begin() as s:
        r = put(s, kind=kind, org=GLOBAL_ORG if body.configuration_scope=="global" else u.org, key=body.key, version=body.version, data=data, status="active" if kind == "label" else "draft")
        if r.data != data:
            raise HTTPException(409, "Version already exists with different content")
        audit(s, u, "create_" + kind, r)
        return serialize(r)

@app.post("/api/v1/workflows", status_code=201)
def create_workflow(body: Asset, u: Identity = Depends(identity)) -> RecordResponse:
    if body.key != body.data.get("workflow_key") or body.version != body.data.get("version"):
        raise ValueError("Asset key/version must match workflow definition")
    return create_asset("workflow", body, u)

@app.post("/api/v1/prompts", status_code=201)
def create_prompt(body: Asset, u: Identity = Depends(identity)) -> RecordResponse:
    return create_asset("prompt", body, u)

@app.post("/api/v1/labels", status_code=201)
def create_label(body: Asset, u: Identity = Depends(identity)) -> RecordResponse:
    return create_asset("label", body, u)

@app.get("/api/v1/workflows")
def list_workflows(u: Identity = Depends(identity)) -> list[RecordResponse]:
    with Session() as s:
        return rows(s, "workflow", u)

@app.get("/api/v1/prompts")
def list_prompts(u: Identity = Depends(identity)) -> list[RecordResponse]:
    with Session() as s:
        return rows(s, "prompt", u)

@app.get("/api/v1/labels")
def list_labels(u: Identity = Depends(identity)) -> list[RecordResponse]:
    with Session() as s:
        return rows(s, "label", u)

@app.get("/api/v1/workflows/{id}")
def workflow_detail(id: str, u: Identity = Depends(identity)) -> RecordResponse:
    with Session() as s:
        return serialize(fetch(s, id, u, "workflow"))

@app.put("/api/v1/workflows/{id}")
def update_workflow(id: str, body: Asset, u: Identity = Depends(identity)) -> RecordResponse:
    admin(u)
    with Session.begin() as s:
        r = fetch(s, id, u, "workflow", lock=True)
        if r.status != "draft":
            raise HTTPException(409, "Published versions are immutable; create a new version")
        if (r.key, r.version) != (body.key, body.version):
            raise ValueError("Cannot change asset identity")
        if body.data.get("workflow_key") != body.key or body.data.get("version") != body.version:
            raise ValueError("Definition identity must match asset identity")
        r.data = validate_asset("workflow",body.data)
        audit(s, u, "update_workflow", r)
        return serialize(r)

@app.post("/api/v1/workflows/{id}/validate")
def validate_workflow(id: str, u: Identity = Depends(identity)):
    admin(u)
    with Session() as s:
        from .domain import validate_plan_assets
        validate_plan_assets(s,fetch(s, id, u, "workflow").data,u.org)
        return {"valid": True, "supported_graph": "sequential_v1"}


def publish(kind, id, u):
    admin(u)
    with Session.begin() as s:
        r = fetch(s, id, u, kind, lock=True)
        validate_asset(kind, r.data)
        if kind == "workflow":
            from .domain import validate_plan_assets
            r.data=validate_plan_assets(s,r.data,r.org)
            for n in r.data["activities"]:
                if n["type"] == "ai.execute_prompt":
                    p = fetch(s, n["config"]["prompt_id"], u, "prompt")
                    if p.status != "published":
                        raise ValueError("Referenced prompt must be published")
        r.status = "published"
        audit(s, u, "publish_" + kind, r)
        return serialize(r)

@app.post("/api/v1/workflows/{id}/publish")
def publish_workflow(id: str, u: Identity = Depends(identity)) -> RecordResponse:
    return publish("workflow", id, u)

@app.post("/api/v1/prompts/{id}/publish")
def publish_prompt(id: str, u: Identity = Depends(identity)) -> RecordResponse:
    return publish("prompt", id, u)

@app.post("/api/v1/prompts/{id}/preview")
def preview(id: str, body: Resolution, u: Identity = Depends(identity)):
    scope(u, body.project_id, body.report_id)
    with Session() as s:
        p = fetch(s, id, u, "prompt")
        e = Record(org=u.org, project=body.project_id, report=body.report_id)
        declared=p.data["required_labels"]+p.data.get("optional_labels",[])
        facts = resolve(s, e, declared, "approved_only")
        if facts["conflicts"]:
            raise ValueError("Conflicting facts require review")
        return {"rendered": render(p.data["user_template"], declared, facts["facts"], p.data.get("missing_policy", "fail"),p.data.get("optional_labels",[])), "evidence": facts}


def check_file(content, ext):
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(413, "Document too large")
    if ext == "pdf":
        if not content.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF signature")
    else:
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as z:
                names = z.namelist()
                if sum(x.file_size for x in z.infolist()) > settings.max_upload_bytes * 10:
                    raise ValueError("Office archive expansion limit exceeded")
                if "[Content_Types].xml" not in names or not any(x.startswith("word/" if ext == "docx" else "xl/") for x in names):
                    raise ValueError("Invalid Office format")
        except zipfile.BadZipFile as exc:
            raise ValueError("Invalid Office archive") from exc

@app.post("/api/v1/documents/upload", status_code=201)
async def upload(file: UploadFile = File(), project_id: str = Form(), report_id: str = Form(), classification: str = Form("unclassified"), purpose: Literal["evidence","reference"] = Form("evidence"), u: Identity = Depends(identity)) -> RecordResponse:
    scope(u, project_id, report_id)
    ext = (file.filename or "").rsplit(".", 1)[-1].lower()
    if ext not in MIMES:
        raise ValueError("Only PDF, DOCX, XLSX are supported")
    content = await file.read(settings.max_upload_bytes + 1)
    check_file(content, ext)
    key = u.org + "/" + str(uuid4()) + "." + ext
    storage.write(key, content)
    with Session.begin() as s:
        if classification!='unclassified':
            from .domain import latest_metadata
            if latest_metadata(s,'document_classification',u.org,classification) is None:raise ValueError('Choose a registered document classification')
        r = put(s, kind="document", org=u.org, project=project_id, report=report_id, key=key, data={"filename":(file.filename or "document").replace('\\','/').split('/')[-1][:255],"classification":classification,"purpose":purpose,"storage_key": key, "format": ext, "mime_type": MIMES[ext], "checksum": hashlib.sha256(content).hexdigest(), "size": len(content)})
        audit(s, u, "upload_document", r)
        return serialize(r)

@app.post("/api/v1/documents/register", status_code=201)
def register(body: Register, u: Identity = Depends(identity)) -> RecordResponse:
    admin(u) # trusted integration credentials use tenant-bound platform_admin role
    scope(u, body.project_id, body.report_id)
    if not body.storage_key.startswith(u.org + "/"):
        raise ValueError("Storage key must belong to authenticated organization")
    content = storage.read(body.storage_key)
    check_file(content, body.format)
    if hashlib.sha256(content).hexdigest() != body.checksum:
        raise ValueError("Checksum mismatch")
    with Session.begin() as s:
        r = put(s, kind="document", org=u.org, project=body.project_id, report=body.report_id, key=body.storage_key, data={"storage_key": body.storage_key, "format": body.format, "mime_type": MIMES[body.format], "checksum": body.checksum, "size": len(content)})
        audit(s, u, "register_document", r)
        return serialize(r)

@app.get("/api/v1/documents/{id}")
def document(id: str, u: Identity = Depends(identity)) -> RecordResponse:
    with Session() as s:
        return serialize(fetch(s, id, u, "document"))

@app.get("/api/v1/documents/{id}/extractions")
def extractions(id: str, u: Identity = Depends(identity)) -> list[RecordResponse]:
    with Session() as s:
        d = fetch(s, id, u, "document")
        return [r for r in rows(s, "extraction", u, d.project, d.report) if r["data"]["document_id"] == id]

@app.get("/api/v1/facts")
def facts(project_id: str | None = None, report_id: str | None = None, u: Identity = Depends(identity)) -> list[RecordResponse]:
    with Session() as s:
        return rows(s, "fact", u, project_id, report_id)

@app.post("/api/v1/facts/resolve")
def resolution(body: Resolution, u: Identity = Depends(identity)):
    scope(u, body.project_id, body.report_id)
    with Session() as s:
        e = Record(org=u.org, project=body.project_id, report=body.report_id)
        return resolve(s, e, body.labels, body.resolution_policy)


def review_fact(s, fact, body, u):
    if u.role not in {"professional", "platform_admin"}:
        raise HTTPException(403, "Professional role required")
    if fact.status not in {"pending", "correction_requested"}:
        if fact.status == body.decision:
            return
        raise HTTPException(409, "Reviewed facts are immutable; extract corrected evidence as a new fact")
    fact.status = body.decision
    put(s, kind="fact_review", org=u.org, project=fact.project, report=fact.report, key=str(uuid4()), data={"fact_id": fact.id, "actor": u.sub, "decision": body.decision, "comment": body.comment})
    audit(s, u, "review_fact", fact)

@app.post("/api/v1/facts/{id}/review")
def fact_review(id: str, body: Decision, u: Identity = Depends(identity)) -> RecordResponse:
    with Session.begin() as s:
        f = fetch(s, id, u, "fact", lock=True)
        review_fact(s, f, body, u)
        return serialize(f)

@app.get("/api/v1/reviews")
def reviews(u: Identity = Depends(identity)) -> list[RecordResponse]:
    with Session() as s:
        return rows(s, "review", u)

@app.post("/api/v1/reviews/{id}/decision")
async def review_decision(id: str, body: Decision, u: Identity = Depends(identity)) -> RecordResponse:
    if u.role not in {"professional", "platform_admin"}:
        raise HTTPException(403, "Professional role required")
    with Session.begin() as s:
        r = fetch(s, id, u, "review", lock=True)
        if r.data.get('protocol')==2:
            from .reviews import decide
            return serialize(decide(s,r,body,u))
        if r.status in {"approved", "rejected"}:
            if r.status != body.decision:
                raise HTTPException(409, "Review already finalized")
        else:
            for fid in r.data["fact_ids"]:
                review_fact(s, fetch(s, fid, u, "fact", lock=True), body, u)
            r.status = body.decision
            r.data = {**r.data, "actor": u.sub, "comment": body.comment, "decided_at": datetime.now(timezone.utc).isoformat(), "signal_delivered": False}
            audit(s, u, "decide_review", r)
        execution_id = r.data["execution_id"]
        result = serialize(r)
    # The persisted decision is authoritative; workflow polls as fallback if signal delivery fails.
    try:
        from temporalio.client import Client
        c = await Client.connect(settings.temporal_address, namespace=settings.temporal_namespace)
        await c.get_workflow_handle(execution_id).signal("review_changed")
    except Exception:
        pass
    return result


def enqueue(s, w, body, u, idempotency_key):
    if not 1 <= len(idempotency_key) <= 128:
        raise ValueError("Idempotency-Key must contain 1–128 characters")
    scope(u, body.project_id, body.report_id)
    if w.status != "published":
        raise HTTPException(409, "Published workflow required")
    validate(body.inputs, w.data["input_schema"])
    for name, value in body.inputs.items():
        if name == "document_id":
            d = fetch(s, value, u, "document")
            if (d.project, d.report) != (body.project_id, body.report_id):
                raise HTTPException(403, "Document outside execution scope")
    key = hashlib.sha256(idempotency_key.encode()).hexdigest()
    data = {"workflow_id": w.id, "plan": w.data, "inputs": body.inputs, "actor": u.sub}
    e = put(s, kind="execution", org=u.org, project=body.project_id, report=body.report_id, key=key, data=data, status="queued")
    if e.data["workflow_id"] != w.id or e.data["inputs"] != body.inputs:
        raise HTTPException(409, "Idempotency key reused for a different request")
    audit(s, u, "enqueue_execution", e)
    return serialize(e)

@app.post("/api/v1/workflows/{id}/execute", status_code=202)
def execute_workflow(id: str, body: Execute, idempotency_key: str = Header(), u: Identity = Depends(identity)) -> RecordResponse:
    if u.role not in {"platform_admin", "professional"}:
        raise HTTPException(403, "Execution role required")
    with Session.begin() as s:
        w=fetch(s,id,u,'workflow')
        if w.data.get('schema_version')==2:raise HTTPException(409,'Execute configured workflows through their registered report action or explicit admin test endpoint')
        return enqueue(s,w,body,u,idempotency_key)

@app.get("/api/v1/executions/{id}")
def execution(id: str, u: Identity = Depends(identity)) -> ExecutionResponse:
    with Session() as s:
        r = fetch(s, id, u, "execution")
        result = serialize(r)
        result["activities"] = [a for a in rows(s, "activity_execution", u, r.project, r.report) if a["data"]["execution_id"] == id]
        return result

@app.post("/api/v1/executions/{id}/cancel", status_code=202)
def cancel(id: str, u: Identity = Depends(identity)) -> RecordResponse:
    with Session.begin() as s:
        r = fetch(s, id, u, "execution")
        if r.status == "queued":
            r.status = "cancelled"
        elif r.status not in {"completed", "failed", "cancelled"}:
            r.status = "cancel_requested"
        audit(s, u, "cancel_execution", r)
        return serialize(r)

@app.get("/api/v1/executions/{id}/results")
def results(id: str, u: Identity = Depends(identity)) -> list[RecordResponse]:
    with Session() as s:
        e = fetch(s, id, u, "execution")
        return [r for r in rows(s, "result", u, e.project, e.report) if r["data"]["execution_id"] == id]

@app.post("/api/v1/section-bindings", status_code=201)
def binding(body: Binding, u: Identity = Depends(identity)) -> RecordResponse:
    admin(u)
    with Session.begin() as s:
        from .domain import latest_metadata
        if latest_metadata(s,'action',u.org,body.application_key+':'+body.action_id):
            from .studio import activate
            return serialize(activate(s,body,u))
        if body.configuration_scope!='organization' or body.source_rule_id or body.output_mapping_id:raise ValueError('Register the action before configuring scoped bindings')
        w = fetch(s, body.workflow_id, u, "workflow")
        if w.status != "published":
            raise ValueError("Binding requires a published version")
        r = put(s, kind="binding", org=u.org, key=f"{body.report_type}:{body.section_id}:{body.action_id}", data=body.model_dump(), status="active")
        if r.data != body.model_dump():
            r.data = body.model_dump()
        audit(s, u, "bind_action", r)
        return serialize(r)

@app.get("/api/v1/report-types/{report_type}/sections/{section_id}/actions")
def actions(report_type: str, section_id: str, u: Identity = Depends(identity)) -> list[RecordResponse]:
    with Session() as s:
        return [r for r in rows(s, "binding", u) if r["data"]["report_type"] == report_type and r["data"]["section_id"] == section_id and r["data"]["enabled"]]

@app.post("/api/v1/reports/{report_id}/sections/{section_id}/actions/{action_id}/execute", status_code=202)
def action_execute(report_id: str, section_id: str, action_id: str, body: Execute, report_type: str | None = None, idempotency_key: str = Header(), u: Identity = Depends(identity)) -> RecordResponse:
    if u.role not in {"platform_admin", "professional"}:
        raise HTTPException(403, "Execution role required")
    if report_id != body.report_id:
        raise ValueError("Report path/body mismatch")
    with Session.begin() as s:
        from .domain import latest_metadata
        if latest_metadata(s,'action',u.org,'fliptype:'+action_id):
            from .studio import execute_action
            return serialize(execute_action(s,report_id,section_id,action_id,body,u,idempotency_key))
        b = s.scalar(select(Record).where(Record.kind == "binding", Record.org == u.org, Record.key == f"{report_type}:{section_id}:{action_id}"))
        if b is None or not b.data["enabled"]:
            raise HTTPException(404, "Action not found")
        return enqueue(s, fetch(s, b.data["workflow_id"], u, "workflow"), body, u, idempotency_key)

from .schedules import router as schedules_router
app.include_router(schedules_router)

class LabelStatus(Strict):
    status: Literal['active','inactive']

@app.put('/api/v1/labels/{id}/status')
def label_status(id: str, body: LabelStatus, u: Identity=Depends(identity)) -> RecordResponse:
    admin(u)
    with Session.begin() as s:
        r=fetch(s,id,u,'label'); r.status=body.status
        audit(s,u,'set_label_status',r)
        return serialize(r)

@app.get('/api/v1/prompts/{id}')
def prompt_detail(id: str, u: Identity=Depends(identity)) -> RecordResponse:
    with Session() as s: return serialize(fetch(s,id,u,'prompt'))

class FactResolutionDecision(Strict):
    selected_fact_id: str
    superseded_fact_ids: list[str] = Field(min_length=1)
    comment: str = Field(min_length=1)

@app.post('/api/v1/facts/resolve-conflict', status_code=201)
def resolve_conflict(body: FactResolutionDecision,u: Identity=Depends(identity)) -> RecordResponse:
    if u.role not in {'professional','platform_admin'}:
        raise HTTPException(403,'Professional role required')
    with Session.begin() as s:
        selected=fetch(s,body.selected_fact_id,u,'fact')
        for id in body.superseded_fact_ids:
            other=fetch(s,id,u,'fact')
            if (other.project,other.report)!=(selected.project,selected.report) or set(other.data['labels'])!=set(selected.data['labels']):
                raise ValueError('Conflict resolution must use facts with identical scope and labels')
        supersedes=sorted(set(body.superseded_fact_ids+[selected.id]))
        r=put(s,kind='fact',org=u.org,project=selected.project,report=selected.report,key=str(uuid4()),status='approved',data={**selected.data,'supersedes':supersedes,'override_actor':u.sub,'override_comment':body.comment,'selected_fact_id':selected.id})
        audit(s,u,'resolve_fact_conflict',r)
        return serialize(r)

from .studio import router as studio_router
app.include_router(studio_router)

@app.post('/api/v1/documents/{id}/versions',status_code=201)
async def document_version(id:str,file:UploadFile=File(),u:Identity=Depends(identity)):
    content=await file.read(settings.max_upload_bytes+1)
    with Session.begin() as s:
        old=fetch(s,id,u,'document',lock=True)
        if old.status=='superseded':raise HTTPException(409,'Upload a new version from the current document')
        ext=(file.filename or '').rsplit('.',1)[-1].lower()
        if ext!=old.data['format']:raise ValueError('A new source version must retain its document format')
        check_file(content,ext)
        key=u.org+'/'+str(uuid4())+'.'+ext
        storage.write(key,content)
        data={**old.data,'storage_key':key,'checksum':hashlib.sha256(content).hexdigest(),'size':len(content),'filename':(file.filename or 'document').replace('\\','/').split('/')[-1][:255],'previous_document_id':old.id,'logical_document_id':old.data.get('logical_document_id',old.id)}
        data.pop('superseded_by',None)
        new=put(s,kind='document',org=old.org,project=old.project,report=old.report,key=key,version=old.version+1,data=data)
        old.status='superseded';old.data={**old.data,'superseded_by':new.id}
        affected=[]
        for f in s.scalars(select(Record).where(Record.kind=='fact',Record.org==old.org,Record.project==old.project,Record.report==old.report)):
            if f.data.get('document_id')==old.id:f.data={**f.data,'stale':True};affected.append(f.id)
        for r in s.scalars(select(Record).where(Record.kind=='result',Record.org==old.org,Record.project==old.project,Record.report==old.report)):
            if set(affected)&set(r.data.get('input_fact_ids',[])):r.data={**r.data,'stale':True}
        audit(s,u,'create_source_version',new)
        return serialize(new)

@app.put('/api/v1/prompts/{id}')
def update_prompt(id:str,body:Asset,u:Identity=Depends(identity)):
    admin(u)
    with Session.begin() as s:
        p=fetch(s,id,u,'prompt',lock=True)
        if p.status!='draft' or p.key!=body.key or p.version!=body.version:raise HTTPException(409,'Only the same draft prompt version can be edited')
        p.data=validate_asset('prompt',body.data)
        audit(s,u,'update_prompt_draft',p)
        return serialize(p)

from .report_templates.api import router as report_template_router
app.include_router(report_template_router)

from .connection_demo import router as connection_demo_router
app.include_router(connection_demo_router)

@app.get("/api/v1/runtime/worker")
async def runtime_worker(u: Identity=Depends(identity)):
    from .runtime import worker_status
    return await worker_status()
