"""Administration APIs and a deliberately separate integration-demo report store."""

import json
from copy import deepcopy
from uuid import uuid4
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Header
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from jsonschema import validate
from .config import settings
from .db import Session, Record, put, get_record, serialize
from .security import (
    Identity,
    identity,
    admin,
    scope,
    access,
    GLOBAL_ORG,
    METADATA_KINDS,
)
from .domain import (
    fetch,
    audit,
    metadata,
    latest_metadata,
    report,
    action_records,
    effective_binding,
    readiness,
    validate_plan_assets,
    validate_compatibility,
    pin_execution,
    digest,
    fact_fresh,
    document_fresh,
)
from .contracts import Definition, compile_definition
from .storage import storage
from integrations.fliptype.contracts import HANDLERS, MANIFEST
from integrations.fliptype.adapter import apply_proposed_result

router = APIRouter(prefix="/api/v1")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ActionDefinition(Strict):
    application_key: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,63}$")
    action_id: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,99}$")
    report_type: str = Field(min_length=1, max_length=64)
    section_id: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=150)
    input_contract: str
    output_contract: str
    result_handler_key: str


class Manifest(Strict):
    application_key: str
    version: int = Field(ge=1)
    configuration_scope: Literal["organization", "global"] = "organization"
    actions: list[ActionDefinition] = Field(min_length=1, max_length=100)


class MetadataAsset(Strict):
    key: str = Field(min_length=1, max_length=100)
    version: int = Field(default=1, ge=1)
    configuration_scope: Literal["organization", "global"] = "organization"
    data: dict


class SourceRule(Strict):
    classification: str
    allowed_formats: list[Literal["pdf", "docx", "xlsx"]] = Field(min_length=1)
    required: bool = True
    purpose: Literal["evidence"] = "evidence"
    version_policy: Literal["current_only"] = "current_only"


class ExtractionSchema(Strict):
    field: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    headers: list[str] = Field(min_length=2, max_length=20)
    delimiter: Literal["|", ",", "\t"] = "|"


class TestReport(Strict):
    report_id: str = Field(min_length=1, max_length=100)
    project_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=150)
    report_type: str = Field(default="phase_i_esa",pattern=r"^[a-z][a-z0-9_.-]{0,63}$")
    template_version: str = "v1"


class ReportEdit(Strict):
    expected_revision: int = Field(ge=1)
    notes: str = Field(max_length=10000)


class Acceptance(Strict):
    expected_report_revision: int = Field(ge=1)


class Annotation(Strict):
    extraction_id: str
    document_version: int = Field(ge=1)
    label_id: str
    unit: int = Field(ge=0)
    start: int = Field(default=0, ge=0)
    end: int = Field(default=0, ge=0)
    selected_evidence: str = Field(max_length=20000)
    value: object = None
    region: list[float] | None = Field(default=None, min_length=4, max_length=4)


def configuration_org(u, scope_name):
    admin(u)
    return GLOBAL_ORG if scope_name == "global" else u.org


def import_manifest(s, body, u):
    org = configuration_org(u, body.configuration_scope)
    if len({a.action_id for a in body.actions}) != len(body.actions):
        raise ValueError("Duplicate action identifiers in manifest")
    for a in body.actions:
        handler = HANDLERS.get(a.result_handler_key)
        if (
            a.application_key != body.application_key
            or handler is None
            or (a.input_contract, a.output_contract)
            != (handler["input_contract"], handler["output_contract"])
        ):
            raise ValueError(
                "Action uses an unimplemented handler or incompatible code-registered contracts"
            )
    data = body.model_dump(exclude={"configuration_scope"})
    m = put(
        s,
        kind="action_manifest",
        org=org,
        key=body.application_key,
        version=body.version,
        data=data,
        status="published",
    )
    if m.data != data:
        raise HTTPException(409, "Manifest version is immutable")
    for a in body.actions:
        put(
            s,
            kind="action",
            org=org,
            key=a.application_key + ":" + a.action_id,
            version=body.version,
            status="published",
            data={**a.model_dump(), "manifest_id": m.id, "manifest_version": m.version},
        )
    audit(s, u, "import_action_manifest", m)
    return m


@router.post("/action-manifests", status_code=201)
def manifest_import(body: Manifest, u: Identity = Depends(identity)):
    with Session.begin() as s:
        return serialize(import_manifest(s, body, u))


@router.get("/actions")
def registry(u: Identity = Depends(identity)):
    with Session() as s:
        return [serialize(r) for r in metadata(s, "action", u.org)]


@router.get("/session")
def session(u: Identity = Depends(identity)):
    return {
        **u.model_dump(),
        "local_auth_disabled": settings.local_auth_disabled,
        "ai_provider": settings.ai_provider,
        "integration_demo": True,
    }


@router.get("/studio/catalog")
def catalog(u: Identity = Depends(identity)):
    kinds = [
        "workflow",
        "prompt",
        "label",
        "binding",
        "source_rule",
        "extraction_schema",
        "document_classification",
        "action",
        "document",
        "extraction",
        "annotation",
        "page_images",
        "fact",
        "execution",
        "review",
        "test_report",
        "schedule",
        "result",
        "acceptance",
        "report_template",
        "output_mapping",
        "report_proposal",
        "report_export",
    ]
    with Session() as s:
        output = {}
        for kind in kinds:
            q = select(Record).where(
                Record.kind == kind,
                Record.org.in_([u.org, GLOBAL_ORG])
                if kind in METADATA_KINDS
                else Record.org == u.org,
            )
            if u.role != "platform_admin" and kind not in METADATA_KINDS:
                q = q.where(
                    Record.project.in_(u.projects), Record.report.in_(u.reports)
                )
            output[kind] = [
                serialize(r)
                for r in s.scalars(q.order_by(Record.created.desc()).limit(500))
            ]
        return output


def save_metadata(kind, body, u):
    org = configuration_org(u, body.configuration_scope)
    if kind == "source_rule":
        data = SourceRule.model_validate(body.data).model_dump()
    elif kind == "extraction_schema":
        data = ExtractionSchema.model_validate(body.data).model_dump()
        if len(set(data["headers"])) != len(data["headers"]):
            raise ValueError("Table headings must be unique")
    else:
        data = body.data
    with Session.begin() as s:
        if (
            kind == "source_rule"
            and latest_metadata(
                s, "document_classification", org, data["classification"]
            )
            is None
        ):
            raise ValueError(
                "Register the document classification before using it in a source rule"
            )
        r = put(
            s,
            kind=kind,
            org=org,
            key=body.key,
            version=body.version,
            data=data,
            status="active",
        )
        if r.data != data:
            raise HTTPException(
                409, "Configuration versions are immutable; create the next version"
            )
        audit(s, u, "create_" + kind, r)
        return serialize(r)


@router.post("/source-rules", status_code=201)
def source_rule(body: MetadataAsset, u: Identity = Depends(identity)):
    return save_metadata("source_rule", body, u)


@router.post("/extraction-schemas", status_code=201)
def extraction_schema(body: MetadataAsset, u: Identity = Depends(identity)):
    return save_metadata("extraction_schema", body, u)


@router.post("/document-classifications", status_code=201)
def classification(body: MetadataAsset, u: Identity = Depends(identity)):
    return save_metadata("document_classification", body, u)


def activate(s, body, u):
    org = configuration_org(u, body.configuration_scope)
    action = latest_metadata(
        s, "action", org, body.application_key + ":" + body.action_id
    )
    if action is None:
        raise ValueError("Select a registered action")
    if (body.report_type, body.section_id) != (
        action.data["report_type"],
        action.data["section_id"],
    ):
        raise ValueError("Action report type/section mismatch")
    w = fetch(s, body.workflow_id, u, "workflow")
    if w.status != "published" or (org == GLOBAL_ORG and w.org != GLOBAL_ORG):
        raise ValueError("Select a published workflow in the binding scope")
    plan = validate_compatibility(s, w, action, org, body.source_rule_id)
    if (
        action.data["result_handler_key"] == "section61_database_counts"
        and not body.review_required
    ):
        raise ValueError("Structured count evidence requires professional review")
    if body.input_mappings and body.input_mappings != {
        "document_id": "selected_document_id"
    }:
        raise ValueError(
            "Supported binding input mapping is document_id = selected_document_id"
        )
    for rule in body.prerequisites:
        if (
            set(rule) - {"kind", "key"}
            or rule.get("kind")
            not in {"approved_label", "accepted_action", "document_available"}
            or not rule.get("key")
        ):
            raise ValueError(
                "Prerequisites must use a registered restricted condition kind and key"
            )
    if action.data["result_handler_key"] == "section61_factual_discussion" and not any(
        x == {"kind": "approved_label", "key": "radius.database_counts"}
        for x in body.prerequisites
    ):
        raise ValueError("Discussion requires approved radius.database_counts evidence")
    if body.output_mapping_id:
        from .report_templates.service import fetch as template_fetch
        mapping = template_fetch(s, body.output_mapping_id, u, "output_mapping")
        if mapping.status!="published" or mapping.data["workflow_id"]!=w.id or mapping.data["action_id"]!=body.action_id or mapping.data.get("application_key","fliptype")!=body.application_key or (org==GLOBAL_ORG and mapping.org!=GLOBAL_ORG):
            raise ValueError("Output mapping does not match action/workflow")
    identity_key = digest(
        [
            body.application_key,
            body.report_type,
            body.template_version,
            body.section_id,
            body.action_id,
        ]
    )
    head = put(s, kind="binding_head", org=org, key=identity_key, data={"revision": 0})
    head = get_record(s, head.id, lock=True)
    if head.data["revision"] != body.expected_revision:
        raise HTTPException(409, "Binding revision changed; reload before activation")
    revision = head.data["revision"] + 1
    data = body.model_dump(exclude={"expected_revision", "configuration_scope"})
    data.update(
        action_record_id=action.id,
        output_contract=action.data["output_contract"],
        result_handler_key=action.data["result_handler_key"],
        workflow_version=w.version,
        creator=u.sub,
        activated_at=datetime.now(timezone.utc).isoformat(),
    )
    b = put(
        s,
        kind="binding",
        org=org,
        key=identity_key,
        version=revision,
        status="active" if body.enabled else "disabled",
        data=data,
    )
    head.data = {"revision": revision, "binding_id": b.id}
    audit(s, u, "activate_binding_revision", b)
    return b


@router.get("/section-bindings")
def bindings(u: Identity = Depends(identity)):
    with Session() as s:
        return [serialize(b) for b in metadata(s, "binding", u.org)]


@router.post("/workflows/{id}/duplicate", status_code=201)
def duplicate(id: str, u: Identity = Depends(identity)):
    admin(u)
    with Session.begin() as s:
        w = fetch(s, id, u, "workflow")
        versions = [
            r.version
            for r in metadata(s, "workflow", u.org)
            if r.key == w.key and r.org == u.org
        ]
        version = max(versions + [0]) + 1
        data = {**deepcopy(w.data), "version": version}
        copy = put(
            s,
            kind="workflow",
            org=u.org,
            key=w.key,
            version=version,
            status="draft",
            data=data,
        )
        audit(s, u, "duplicate_workflow", copy)
        return serialize(copy)


@router.get("/integration/test-reports")
def test_reports(u: Identity = Depends(identity)):
    with Session() as s:
        q = select(Record).where(Record.kind == "test_report", Record.org == u.org)
        if u.role != "platform_admin":
            q = q.where(Record.project.in_(u.projects), Record.report.in_(u.reports))
        return [serialize(r) for r in s.scalars(q)]


@router.post("/integration/test-reports", status_code=201)
def create_report(body: TestReport, u: Identity = Depends(identity)):
    scope(u, body.project_id, body.report_id)
    with Session.begin() as s:
        r = put(
            s,
            kind="test_report",
            org=u.org,
            project=body.project_id,
            report=body.report_id,
            key=body.report_id,
            data={
                **body.model_dump(),
                "revision": 1,
                "sections": {},
                "accepted_results": {},
                "integration_demo": True,
                "notes": "",
            },
            status="active",
        )
        audit(s, u, "create_integration_test_report", r)
        return serialize(r)


@router.patch("/integration/test-reports/{id}")
def edit_report(id: str, body: ReportEdit, u: Identity = Depends(identity)):
    with Session.begin() as s:
        r = report(s, id, u, lock=True)
        if r.data["revision"] != body.expected_revision:
            raise HTTPException(409, "Report revision conflict")
        r.data = {**r.data, "notes": body.notes, "revision": r.data["revision"] + 1}
        audit(s, u, "edit_test_report", r)
        return serialize(r)


@router.get("/reports/{report_id}/sections/{section_id}/actions")
def contextual_actions(
    report_id: str,
    section_id: str,
    selected_document_id: str | None = None,
    u: Identity = Depends(identity),
):
    with Session() as s:
        r = report(s, report_id, u)
        output = []
        for a in action_records(s, u.org, r.data["report_type"], section_id):
            b = effective_binding(s, u.org, r, a)
            state = readiness(s, r, a, b, selected_document_id)
            output.append(
                {
                    "action": serialize(a),
                    "binding": serialize(b) if b else None,
                    "expected_report_revision": r.data["revision"],
                    **state,
                }
            )
        return output


def execute_action(s, report_id, section_id, action_id, body, u, key):
    if not key or len(key) > 128:
        raise HTTPException(422, "Idempotency-Key must contain 1–128 characters")
    r = report(s, report_id, u, lock=True)
    if r.project != body.project_id or r.report != body.report_id:
        raise HTTPException(403, "Execution report scope mismatch")
    if body.expected_report_revision is None:
        raise HTTPException(
            422, "expected_report_revision is required for a registered action"
        )
    previous = s.scalar(
        select(Record).where(
            Record.kind == "execution",
            Record.org == r.org,
            Record.project == r.project,
            Record.report == r.report,
            Record.key == digest({"idempotency_key": key}),
        )
    )
    if previous:
        req = previous.data.get("request", {})
        if (
            previous.data.get("action_id") != action_id
            or req.get("inputs") != body.inputs
            or req.get("expected_report_revision") != body.expected_report_revision
            or req.get("test") != body.test_execution
        ):
            raise HTTPException(
                409, "Idempotency key reused for a materially different request"
            )
        return previous
    if r.data["revision"] != body.expected_report_revision:
        raise HTTPException(409, "Report changed; refresh before starting")
    actions = action_records(s, u.org, r.data["report_type"], section_id)
    a = next((a for a in actions if a.data["action_id"] == action_id), None)
    if a is None:
        raise HTTPException(404, "Action is not registered for this report section")
    b = effective_binding(s, u.org, r, a)
    if b is None:
        raise HTTPException(409, "No effective binding")
    w = get_record(s, b.data["workflow_id"], "workflow")
    if w.status != "published":
        raise HTTPException(409, "Binding does not reference a published version")
    if set(body.inputs) - {"document_id"}:
        raise HTTPException(
            422,
            "Only explicit selected document input is accepted; definitions cannot be submitted",
        )
    if not body.inputs.get("document_id") and b.data.get("source_rule_id"):
        choices = readiness(s, r, a, b)["sources"]
        if len(choices) == 1:
            # Source snapshot resolves this source without changing the caller's idempotent request.
            pass
    return pin_execution(s, r, a, b, w, body.inputs, u, key, body.test_execution)


@router.get("/executions")
def executions(u: Identity = Depends(identity)):
    with Session() as s:
        q = select(Record).where(Record.kind == "execution", Record.org == u.org)
        if u.role != "platform_admin":
            q = q.where(Record.project.in_(u.projects), Record.report.in_(u.reports))
        return [
            serialize(r)
            for r in s.scalars(q.order_by(Record.created.desc()).limit(200))
        ]


@router.get("/reviews/{id}")
def review_detail(id: str, u: Identity = Depends(identity)):
    with Session() as s:
        r = fetch(s, id, u, "review")
        return {
            **serialize(r),
            "facts": [
                serialize(fetch(s, fid, u, "fact")) for fid in r.data["fact_ids"]
            ],
        }


@router.get("/executions/{id}/evidence")
def execution_evidence(id: str, u: Identity = Depends(identity)):
    with Session() as s:
        e = fetch(s, id, u, "execution")
        snapshots = s.scalars(
            select(Record).where(
                Record.org == u.org,
                Record.project == e.project,
                Record.report == e.report,
                Record.kind.in_(["evidence_snapshot", "prompt_snapshot"]),
                Record.key.like(e.id + ":%"),
            )
        ).all()
        return [serialize(r) for r in snapshots]


@router.post("/results/{id}/accept", status_code=201)
def accept(id: str, body: Acceptance, u: Identity = Depends(identity)):
    with Session.begin() as s:
        proposed = fetch(s, id, u, "result", lock=True)
        execution = fetch(s,proposed.data["execution_id"],u,"execution")
        if execution.data.get("output_mapping_id"):
            raise HTTPException(409, "Use the mapped proposal review; legacy acceptance cannot bypass destination policies")
        r = report(s, proposed.report, u, lock=True)
        old = s.scalar(
            select(Record).where(
                Record.kind == "acceptance",
                Record.org == u.org,
                Record.key == proposed.id,
            )
        )
        if old:
            if old.data["expected_revision"] != body.expected_report_revision:
                raise HTTPException(409, "Acceptance refers to another report revision")
            return serialize(old)
        if (
            proposed.data.get("expected_report_revision")
            != body.expected_report_revision
            or r.data["revision"] != body.expected_report_revision
        ):
            raise HTTPException(
                409, "Report changed during generation; reconcile or generate again"
            )
        if any(
            not fact_fresh(s, get_record(s, fid, "fact"))
            for fid in proposed.data["input_fact_ids"]
        ):
            raise HTTPException(409, "Proposal evidence is stale")
        handler = HANDLERS.get(proposed.data.get("result_handler_key"))
        if handler is None:
            raise HTTPException(409, "No allowlisted result handler")
        validate(proposed.data["output"], handler["schema"])
        a = put(
            s,
            kind="acceptance",
            org=u.org,
            project=r.project,
            report=r.report,
            key=proposed.id,
            status="accepted",
            data={
                "result_id": proposed.id,
                "expected_revision": body.expected_report_revision,
                "actor": u.sub,
                "accepted_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        proposed.status = "accepted"
        proposed.data = {**proposed.data, "acceptance_state": "accepted"}
        audit(s, u, "accept_proposed_result", a)
        return serialize(a)


@router.post("/acceptances/{id}/apply")
def apply(id: str, u: Identity = Depends(identity)):
    with Session.begin() as s:
        a = fetch(s, id, u, "acceptance", lock=True)
        result = fetch(s, a.data["result_id"], u, "result", lock=True)
        r = report(s, result.report, u, lock=True)
        if a.status == "applied":
            return serialize(r)
        if not r.data.get("integration_demo"):
            raise HTTPException(
                409,
                "Only the labeled integration-demo store is implemented; use the authorized FlipType save adapter",
            )
        if any(
            not fact_fresh(s, get_record(s, fid, "fact"))
            for fid in result.data["input_fact_ids"]
        ):
            raise HTTPException(409, "Evidence changed after acceptance")

        class DemoSaver:
            def save_section(self, *, report_id, section_id, expected_revision, fields):
                if r.data["revision"] != expected_revision:
                    raise HTTPException(
                        409,
                        "Report changed after acceptance; no content was overwritten",
                    )
                sections = deepcopy(r.data["sections"])
                sections[section_id] = {**sections.get(section_id, {}), **fields}
                r.data = {
                    **r.data,
                    "sections": sections,
                    "revision": r.data["revision"] + 1,
                    "accepted_results": {
                        **r.data["accepted_results"],
                        result.data["action_id"]: result.id,
                    },
                }
                return r.data

        apply_proposed_result(DemoSaver(), result.data, a.data["expected_revision"])
        a.status = "applied"
        a.data = {
            **a.data,
            "applied_at": datetime.now(timezone.utc).isoformat(),
            "applied_revision": r.data["revision"],
        }
        result.status = "applied"
        result.data = {
            **result.data,
            "application_state": "applied_to_integration_demo",
        }
        audit(s, u, "apply_to_test_report", a)
        return serialize(r)


@router.get("/documents")
def documents(u: Identity = Depends(identity)):
    with Session() as s:
        q = select(Record).where(Record.kind == "document", Record.org == u.org)
        if u.role != "platform_admin":
            q = q.where(Record.project.in_(u.projects), Record.report.in_(u.reports))
        return [
            serialize(r)
            for r in s.scalars(q.order_by(Record.created.desc()).limit(500))
        ]


@router.get("/documents/{id}/content")
def document_content(id: str, u: Identity = Depends(identity)):
    with Session() as s:
        d = fetch(s, id, u, "document")
        return Response(
            storage.read(d.data["storage_key"]),
            media_type=d.data["mime_type"],
            headers={"Cache-Control": "private, no-store"},
        )


@router.get("/extractions/{id}/content")
def extraction_content(id: str, u: Identity = Depends(identity)):
    with Session() as s:
        x = fetch(s, id, u, "extraction")
        return {**serialize(x), "content": json.loads(storage.read(x.data["artifact"]))}


@router.get("/page-images/{id}/{page}")
def page_image(id: str, page: int, u: Identity = Depends(identity)):
    with Session() as s:
        r = fetch(s, id, u, "page_images")
        key = r.data["images"].get(str(page))
        if not key:
            raise HTTPException(404, "Prepared page not found")
        return Response(
            storage.read(key),
            media_type="image/png",
            headers={"Cache-Control": "private, no-store"},
        )


@router.post("/documents/{id}/annotations", status_code=201)
def annotate(id: str, body: Annotation, u: Identity = Depends(identity)):
    with Session.begin() as s:
        d = fetch(s, id, u, "document")
        x = fetch(s, body.extraction_id, u, "extraction")
        label = fetch(s, body.label_id, u, "label")
        if label.status != "active":
            raise HTTPException(409, "Select an active label version")
        if body.document_version != d.version or x.data["document_id"] != d.id:
            raise HTTPException(409, "Annotation document/extraction version mismatch")
        if not document_fresh(s, d):
            raise HTTPException(
                409, "Cannot assign current evidence to a superseded source"
            )
        units = json.loads(storage.read(x.data["artifact"]))["pages"]
        if body.unit >= len(units):
            raise HTTPException(422, "Evidence unit is outside the extraction")
        unit = units[body.unit]
        location = {
            k: v
            for k, v in unit.items()
            if k in {"page", "paragraph", "table", "sheet", "row"}
        }
        location.update(unit=body.unit, start=body.start, end=body.end)
        value = body.value if body.value is not None else body.selected_evidence
        if body.region:
            x0, y0, x1, y1 = body.region
            if d.data["format"] != "pdf" or not (
                0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
            ):
                raise HTTPException(
                    422,
                    "PDF region must be normalized top-left coordinates within [0,1]",
                )
            location.update(
                region=body.region,
                coordinate_convention="normalized top-left, x-right y-down",
            )
            value = {
                "type": "image_region",
                "document_id": d.id,
                "document_version": d.version,
                "page": unit["page"],
                "region": body.region,
                "coordinate_convention": location["coordinate_convention"],
            }
        elif (
            not body.selected_evidence
            or not (0 <= body.start < body.end <= len(unit["text"]))
            or unit["text"][body.start : body.end] != body.selected_evidence
        ):
            raise HTTPException(
                422, "Selected text/span does not exactly match the extraction"
            )
        validate(value, label.data["validation_schema"])
        f = put(
            s,
            kind="fact",
            org=d.org,
            project=d.project,
            report=d.report,
            key=str(uuid4()),
            status="pending",
            data={
                "field": label.key,
                "value": value,
                "labels": [label.key],
                "label_id": label.id,
                "label_version": label.version,
                "document_id": d.id,
                "document_version": d.version,
                "filename": d.data.get("filename", ""),
                "extraction_id": x.id,
                "extraction_version": x.version,
                "location": location,
                "evidence": body.selected_evidence,
                "method": "manual_annotation",
                "uncertainty": "requires_professional_review",
                "creator": u.sub,
            },
        )
        a = put(
            s,
            kind="annotation",
            org=d.org,
            project=d.project,
            report=d.report,
            key=str(uuid4()),
            status="pending",
            data={**f.data, "fact_id": f.id},
        )
        audit(s, u, "annotate_document", a)
        return {**serialize(a), "fact": serialize(f)}


@router.post("/documents/{id}/reprocess", status_code=202)
def reprocess(
    id: str, prepare_pages: bool = False, page: int = 1, u: Identity = Depends(identity)
):
    with Session.begin() as s:
        d = fetch(s, id, u, "document")
        if not document_fresh(s, d):
            raise HTTPException(409, "Select the current source version")
        node = {
            "id": "prepare",
            "type": "document.prepare_pages"
            if prepare_pages
            else "document.ensure_extraction",
            "version": "1.0.0",
            "inputs": {"document_id": "input.document_id"},
            "config": {"pages": [page]} if prepare_pages else {"force_reprocess": True},
        }
        plan = compile_definition(
            {
                "schema_version": 2,
                "workflow_key": "document-maintenance",
                "name": "Prepare page preview"
                if prepare_pages
                else "Auditable reprocessing",
                "version": 1,
                "activities": [node],
                "connections": [],
                "outputs": {
                    "artifact_id": "steps.prepare.pages_reference"
                    if prepare_pages
                    else "steps.prepare.extraction_id"
                },
            }
        )
        e = put(
            s,
            kind="execution",
            org=d.org,
            project=d.project,
            report=d.report,
            key=str(uuid4()),
            status="queued",
            data={
                "plan": plan,
                "inputs": {"document_id": d.id},
                "actor": u.sub,
                "protocol": 2,
                "source_snapshot": [
                    {
                        "document_id": d.id,
                        "version": d.version,
                        "checksum": d.data["checksum"],
                    }
                ],
            },
        )
        audit(s, u, "prepare_page_images" if prepare_pages else "reprocess_document", e)
        return serialize(e)


class DraftTest(Strict):
    report_id: str
    project_id: str
    action_id: str
    expected_report_revision: int
    source_rule_id: str | None = None
    inputs: dict = {}


@router.post("/workflows/{id}/test", status_code=202)
def test_workflow(
    id: str,
    body: DraftTest,
    idempotency_key: str = Header(),
    u: Identity = Depends(identity),
):
    admin(u)
    with Session.begin() as s:
        r = report(s, body.report_id, u, lock=True)
        if (
            r.project != body.project_id
            or r.data["revision"] != body.expected_report_revision
        ):
            raise HTTPException(409, "Refresh test report context")
        w = fetch(s, id, u, "workflow")
        a = latest_metadata(s, "action", u.org, "fliptype:" + body.action_id)
        if not a:
            raise HTTPException(404, "Select a registered test action")
        prerequisite = (
            [{"kind": "approved_label", "key": "radius.database_counts"}]
            if a.data["result_handler_key"] == "section61_factual_discussion"
            else []
        )
        b = put(
            s,
            kind="test_binding",
            org=u.org,
            key=digest([w.id, a.id, body.source_rule_id]),
            data={
                "action_record_id": a.id,
                "application_key": "fliptype",
                "action_id": body.action_id,
                "report_type": r.data["report_type"],
                "template_version": r.data["template_version"],
                "section_id": a.data["section_id"],
                "workflow_id": w.id,
                "source_rule_id": body.source_rule_id,
                "enabled": True,
                "prerequisites": prerequisite,
            },
            status="test_only",
        )
        e = pin_execution(s, r, a, b, w, body.inputs, u, idempotency_key, True)
        return serialize(e)


@router.post("/studio/bootstrap", status_code=201)
def bootstrap(
    configuration_scope: Literal["organization", "global"] = "organization",
    u: Identity = Depends(identity),
):
    org = configuration_org(u, configuration_scope)
    from .templates import TABLE_SCHEMA, PROMPT, LABELS, counts, discussion

    with Session.begin() as s:
        import_manifest(
            s,
            Manifest.model_validate(
                {**MANIFEST, "configuration_scope": configuration_scope}
            ),
            u,
        )
        classification = put(
            s,
            kind="document_classification",
            org=org,
            key="radius_report",
            data={
                "display_name": "Radius Report",
                "category": "document_classification",
            },
            status="active",
        )
        rule = put(
            s,
            kind="source_rule",
            org=org,
            key="current-radius-report",
            data=SourceRule(
                classification=classification.key, allowed_formats=["pdf"]
            ).model_dump(),
            status="active",
        )
        schema = put(
            s,
            kind="extraction_schema",
            org=org,
            key="radius-pipe-table",
            data=TABLE_SCHEMA,
            status="active",
        )
        for key, data in LABELS:
            put(s, kind="label", org=org, key=key, data=data, status="active")
        p = put(
            s,
            kind="prompt",
            org=org,
            key="radius-factual-discussion",
            data=PROMPT,
            status="draft",
        )
        workflows = []
        for definition in [counts(schema.id), discussion(p.id)]:
            workflows.append(
                put(
                    s,
                    kind="workflow",
                    org=org,
                    key=definition["workflow_key"],
                    data=definition,
                    status="draft",
                )
            )
        return {
            "message": "Synthetic Section 6.1 starter configuration created. Publish prompt/workflows and activate each binding explicitly.",
            "workflow_ids": [w.id for w in workflows],
            "source_rule_id": rule.id,
            "prompt_id": p.id,
        }


@router.get("/integration/fixtures/radius.pdf")
def radius_fixture(u: Identity = Depends(identity)):
    from pathlib import Path

    return Response(
        (
            Path(__file__).resolve().parents[1] / "examples/synthetic_radius.pdf"
        ).read_bytes(),
        media_type="application/pdf",
    )


class ClassificationAssignment(Strict):
    classification: str
    purpose: Literal["evidence", "reference"]


@router.put("/documents/{id}/classification")
def classify(id: str, body: ClassificationAssignment, u: Identity = Depends(identity)):
    with Session.begin() as s:
        d = fetch(s, id, u, "document", lock=True)
        if (
            latest_metadata(s, "document_classification", u.org, body.classification)
            is None
        ):
            raise HTTPException(422, "Select a registered document classification")
        if d.data.get("purpose") == "reference" and body.purpose == "evidence":
            admin(u)
        d.data = {
            **d.data,
            "classification": body.classification,
            "purpose": body.purpose,
        }
        audit(s, u, "classify_document", d)
        return serialize(d)
