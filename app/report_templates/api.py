import io, json
from copy import deepcopy
from uuid import uuid4
from datetime import datetime, timezone
from typing import Literal
import pymupdf
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Header
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import select
from ..db import Session, Record, put, get_record, serialize
from ..security import identity, Identity, admin, GLOBAL_ORG
from ..domain import report, audit, digest, fact_fresh
from ..storage import storage
from ..config import settings
from .schemas import Strict, TemplateWrite, MappingWrite, Element
from .service import (
    fetch,
    visible,
    validate_template,
    validate_mapping,
    compose,
    propose,
    commit_values,
    style_map,
    META_KEYS,
)

router = APIRouter(prefix="/api/v1")


class Assignment(Strict):
    template_id: str
    expected_revision: int = Field(default=0, ge=0)
    global_default: bool = False


class ReportAssign(Strict):
    template_id: str | None = None
    expected_revision: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=1000)


class ContentEdit(Strict):
    expected_revision: int = Field(ge=1)
    changes: dict
    reason: str = Field(min_length=1, max_length=1000)


class ProposalDecision(Strict):
    expected_revision: int = Field(ge=1)
    decision_id: str = Field(min_length=1, max_length=100)
    corrections: dict = {}
    reason: str = Field(min_length=1, max_length=1000)


class MetadataEdit(Strict):
    expected_revision: int = Field(ge=1)
    values: dict[str, str]


class Render(Strict):
    expected_revision: int = Field(ge=1)
    preview: bool = False


class Component(Strict):
    key: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,99}$")
    element: Element


class Duplicate(Strict):
    key: str | None = None


@router.get("/report-templates")
def templates(u: Identity = Depends(identity)):
    with Session() as s:
        return [serialize(r) for r in visible(s, "report_template", u)]


@router.post("/report-templates", status_code=201)
def create(body: TemplateWrite, u: Identity = Depends(identity)):
    admin(u)
    with Session.begin() as s:
        org = GLOBAL_ORG if body.configuration_scope == "global" else u.org
        if s.scalar(
            select(Record).where(
                Record.kind == "report_template",
                Record.org == org,
                Record.key == body.key,
            )
        ):
            raise HTTPException(409, "Template key already exists; duplicate a version")
        t = validate_template(s, body.data.model_dump(), org)
        r = put(
            s,
            kind="report_template",
            org=org,
            key=body.key,
            status="draft",
            data={**t, "draft_revision": 1, "creator": u.sub},
        )
        audit(s, u, "create_report_template", r)
        return serialize(r)


@router.get("/report-templates/{id}")
def detail(id: str, u: Identity = Depends(identity)):
    with Session() as s:
        return serialize(fetch(s, id, u, "report_template"))


@router.put("/report-templates/{id}")
def update(id: str, body: TemplateWrite, u: Identity = Depends(identity)):
    admin(u)
    with Session.begin() as s:
        r = fetch(s, id, u, "report_template")
        r = get_record(s, r.id, lock=True)
        if r.status != "draft":
            raise HTTPException(
                409, "Published versions are immutable; create a new draft"
            )
        if r.key != body.key or r.data["draft_revision"] != body.expected_revision:
            raise HTTPException(409, "Draft changed; reload")
        t = validate_template(s, body.data.model_dump(), r.org)
        r.data = {
            **t,
            "draft_revision": body.expected_revision + 1,
            "creator": r.data["creator"],
            "updated_by": u.sub,
        }
        audit(s, u, "edit_report_template", r)
        return serialize(r)


@router.post("/report-templates/{id}/validate")
def validate_route(id: str, u: Identity = Depends(identity)):
    admin(u)
    with Session() as s:
        t = fetch(s, id, u, "report_template")
        validate_template(s, schema_only(t.data), t.org)
        return {"valid": True, "resolved_styles": style_map(t.data)}


def schema_only(data):
    return {
        k: v
        for k, v in data.items()
        if k
        not in {
            "draft_revision",
            "creator",
            "updated_by",
            "published_by",
            "published_at",
            "archived",
        }
    }


@router.post("/report-templates/{id}/publish")
def publish(id: str, u: Identity = Depends(identity)):
    admin(u)
    with Session.begin() as s:
        t = fetch(s, id, u, "report_template")
        t = get_record(s, t.id, lock=True)
        if t.status != "draft":
            raise HTTPException(409, "Only draft versions can be published")
        validate_template(s, schema_only(t.data), t.org)
        t.status = "published"
        t.data = {
            **t.data,
            "published_by": u.sub,
            "published_at": datetime.now(timezone.utc).isoformat(),
        }
        audit(s, u, "publish_report_template", t)
        return serialize(t)


@router.post("/report-templates/{id}/duplicate", status_code=201)
def duplicate(id: str, body: Duplicate, u: Identity = Depends(identity)):
    admin(u)
    with Session.begin() as s:
        t = fetch(s, id, u, "report_template")
        key = body.key or t.key
        versions = s.scalars(
            select(Record)
            .where(
                Record.kind == "report_template", Record.org == u.org, Record.key == key
            )
            .with_for_update()
        ).all()
        version = max([x.version for x in versions] + [0]) + 1
        r = put(
            s,
            kind="report_template",
            org=u.org,
            key=key,
            version=version,
            status="draft",
            data={
                **schema_only(deepcopy(t.data)),
                "draft_revision": 1,
                "creator": u.sub,
            },
        )
        audit(s, u, "duplicate_report_template", r)
        return serialize(r)


@router.post("/report-templates/{id}/archive")
def archive(id: str, u: Identity = Depends(identity)):
    admin(u)
    with Session.begin() as s:
        t = fetch(s, id, u, "report_template")
        t.status = "archived"
        audit(s, u, "archive_report_template", t)
        return serialize(t)


@router.post("/report-template-assignments")
def assign(body: Assignment, u: Identity = Depends(identity)):
    admin(u)
    with Session.begin() as s:
        t = fetch(s, body.template_id, u, "report_template")
        org = GLOBAL_ORG if body.global_default else u.org
        if t.status != "published" or t.org not in {org, GLOBAL_ORG}:
            raise ValueError(
                "Select a published template available in assignment scope"
            )
        head = put(
            s,
            kind="report_assignment",
            org=org,
            key=t.data["report_type"],
            data={"revision": 0},
        )
        head = get_record(s, head.id, lock=True)
        if head.data["revision"] != body.expected_revision:
            raise HTTPException(409, "Assignment changed; reload")
        head.data = {
            "revision": body.expected_revision + 1,
            "template_id": t.id,
            "actor": u.sub,
        }
        audit(s, u, "assign_template", head)
        return serialize(head)


@router.get("/report-template-assignments")
def assignments(u: Identity = Depends(identity)):
    with Session() as s:
        return [serialize(x) for x in visible(s, "report_assignment", u)]


def resolve_assignment(s, r, u):
    rows = [
        a for a in visible(s, "report_assignment", u) if a.key == r.data["report_type"]
    ]
    local = [a for a in rows if a.org == u.org]
    rows = local or [a for a in rows if a.org == GLOBAL_ORG]
    if len(rows) != 1:
        raise HTTPException(409, "No unambiguous template assignment")
    return rows[0].data["template_id"]


@router.post("/reports/{report_id}/template")
def choose(report_id: str, body: ReportAssign, u: Identity = Depends(identity)):
    admin(u)
    with Session.begin() as s:
        r = report(s, report_id, u, lock=True)
        id = body.template_id or resolve_assignment(s, r, u)
        t = fetch(s, id, u, "report_template")
        if r.data["revision"] != body.expected_revision or r.data.get("issued"):
            raise HTTPException(409, "Report changed or is issued")
        if t.status != "published" or t.data["report_type"] != r.data["report_type"]:
            raise ValueError("Incompatible template")
        old = r.data.get("report_template_id")
        if old and old != id:
            # Migrations preserve values only when stable targets and their contracts survive.
            before = get_record(s, old, "report_template")
            oldslots = {x["slot_id"]: x for x in before.data["slots"]}
            newslots = {x["slot_id"]: x for x in t.data["slots"]}
            for sid in r.data.get("content", {}):
                if (
                    sid not in newslots
                    or newslots[sid]["value_schema"] != oldslots[sid]["value_schema"]
                    or newslots[sid]["value_type"] != oldslots[sid]["value_type"]
                ):
                    raise HTTPException(
                        409,
                        "Template migration would lose or reinterpret accepted content: "
                        + sid,
                    )
        put(
            s,
            kind="template_migration",
            org=r.org,
            project=r.project,
            report=r.report,
            key=str(uuid4()),
            data={
                "from_template_id": old,
                "to_template_id": id,
                "actor": u.sub,
                "reason": body.reason,
                "from_revision": r.data["revision"],
            },
        )
        r.data = {
            **r.data,
            "report_template_id": id,
            "report_template_version": t.version,
            "revision": r.data["revision"] + 1,
        }
        audit(s, u, "pin_report_template", r)
        return serialize(r)


@router.get("/report-styles")
@router.get("/report-content-slots")
@router.get("/form-field-definitions")
def registry(template_id: str, u: Identity = Depends(identity)):
    with Session() as s:
        t = fetch(s, template_id, u, "report_template")
        return {
            "template_id": t.id,
            "report_type": t.data["report_type"],
            "styles": t.data["styles"],
            "resolved_styles": style_map(t.data),
            "slots": t.data["slots"],
            "fields": t.data["fields"],
        }


@router.get("/report-components")
def components(u: Identity = Depends(identity)):
    with Session() as s:
        return [serialize(x) for x in visible(s, "report_component", u)]


@router.post("/report-components", status_code=201)
def create_component(body: Component, u: Identity = Depends(identity)):
    admin(u)
    if body.element.kind == "component":
        raise ValueError("Recursive components are unsupported")
    with Session.begin() as s:
        versions = [
            x.version
            for x in visible(s, "report_component", u)
            if x.key == body.key and x.org == u.org
        ]
        r = put(
            s,
            kind="report_component",
            org=u.org,
            key=body.key,
            version=max(versions + [0]) + 1,
            status="published",
            data={"element": body.element.model_dump(), "creator": u.sub},
        )
        audit(s, u, "create_component_version", r)
        return serialize(r)


def image_dimensions(raw):
    import struct

    if raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) >= 24:
        return struct.unpack(">II", raw[16:24])
    pos = 2
    while pos + 4 < len(raw):
        if raw[pos] != 255:
            raise ValueError("Invalid JPEG marker")
        while pos < len(raw) and raw[pos] == 255:
            pos += 1
        marker = raw[pos]
        pos += 1
        if marker in {0xD9, 0xDA}:
            break
        length = int.from_bytes(raw[pos : pos + 2], "big")
        if length < 2 or pos + length > len(raw):
            raise ValueError("Invalid JPEG segment")
        if (
            marker
            in {
                0xC0,
                0xC1,
                0xC2,
                0xC3,
                0xC5,
                0xC6,
                0xC7,
                0xC9,
                0xCA,
                0xCB,
                0xCD,
                0xCE,
                0xCF,
            }
            and length >= 7
        ):
            return int.from_bytes(raw[pos + 5 : pos + 7], "big"), int.from_bytes(
                raw[pos + 3 : pos + 5], "big"
            )
        pos += length
    raise ValueError("Invalid raster image dimensions")


@router.get("/report-brand-assets")
def assets(u: Identity = Depends(identity)):
    with Session() as s:
        return [serialize(x) for x in visible(s, "report_brand_asset", u)]


@router.post("/report-brand-assets", status_code=201)
async def upload(file: UploadFile = File(...), u: Identity = Depends(identity)):
    admin(u)
    raw = await file.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("Logo exceeds 2 MiB")
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        ext = "png"
    elif raw.startswith(b"\xff\xd8\xff"):
        ext = "jpg"
    else:
        raise ValueError("Only decoded PNG/JPEG raster assets are supported")
    width, height = image_dimensions(raw)
    if width * height > 16000000 or min(width, height) < 1:
        raise ValueError("Image dimensions exceed limits")
    try:
        pix = pymupdf.Pixmap(raw)
    except Exception:
        raise ValueError("Invalid raster image") from None
    # Re-encode to strip metadata, embedded payloads and unsupported encodings.
    if pix.colorspace and pix.colorspace.n > 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    raw = pix.tobytes("png")
    if len(raw) > settings.max_upload_bytes:
        raise ValueError("Normalized image exceeds artifact size limit")
    id = str(uuid4())
    with Session.begin() as s:
        key = storage.write(u.org + "/branding/" + id + ".png", raw)
        r = put(
            s,
            kind="report_brand_asset",
            org=u.org,
            key=id,
            status="published",
            data={
                "storage_key": key,
                "format": "png",
                "width": pix.width,
                "height": pix.height,
                "filename": (file.filename or "logo")[:150],
                "creator": u.sub,
            },
        )
        return serialize(r)


@router.get("/report-brand-assets/{id}/content")
def asset_content(id: str, u: Identity = Depends(identity)):
    with Session() as s:
        a = fetch(s, id, u, "report_brand_asset")
        return Response(
            storage.read(a.data["storage_key"]),
            media_type="image/png",
            headers={"Cache-Control": "private, no-store"},
        )


@router.get("/workflow-output-mappings")
def mappings(u: Identity = Depends(identity)):
    with Session() as s:
        return [serialize(x) for x in visible(s, "output_mapping", u)]


@router.post("/workflow-output-mappings", status_code=201)
def mapping_create(body: MappingWrite, u: Identity = Depends(identity)):
    admin(u)
    with Session.begin() as s:
        data = validate_mapping(s, body, u)
        versions = [
            r.version
            for r in visible(s, "output_mapping", u)
            if r.org == u.org and r.key == body.key
        ]
        r = put(
            s,
            kind="output_mapping",
            org=u.org,
            key=body.key,
            version=max(versions + [0]) + 1,
            status="published",
            data={**data, "creator": u.sub},
        )
        audit(s, u, "publish_output_mapping", r)
        return serialize(r)


@router.put("/workflow-output-mappings/{id}")
def mapping_update(id: str, body: MappingWrite, u: Identity = Depends(identity)):
    with Session() as s:
        old = fetch(s, id, u, "output_mapping")
        if old.key != body.key:
            raise ValueError("Mapping key must be preserved")
    return mapping_create(body, u)


@router.get("/reports/{report_id}/content")
def content(report_id: str, u: Identity = Depends(identity)):
    with Session() as s:
        r = report(s, report_id, u)
        t = (
            fetch(s, r.data["report_template_id"], u, "report_template")
            if r.data.get("report_template_id")
            else None
        )
        history = s.scalars(
            select(Record)
            .where(
                Record.kind == "report_content_revision",
                Record.org == r.org,
                Record.project == r.project,
                Record.report == r.report,
            )
            .order_by(Record.created)
        ).all()
        return {
            "report": serialize(r),
            "template": serialize(t) if t else None,
            "content": r.data.get("content", {}),
            "fields": {
                f["field_id"]: r.data.get("content", {}).get(f["content_slot"])
                for f in t.data["fields"]
            }
            if t
            else {},
            "history": [serialize(x) for x in history],
        }


@router.patch("/reports/{report_id}/content")
def edit_content(report_id: str, body: ContentEdit, u: Identity = Depends(identity)):
    with Session.begin() as s:
        r = report(s, report_id, u, lock=True)
        if r.data["revision"] != body.expected_revision:
            raise HTTPException(409, "Report changed; reload before editing")
        if not r.data.get("integration_demo"):
            raise HTTPException(409, "Use the authorized host content-save adapter")
        t = fetch(s, r.data["report_template_id"], u, "report_template")
        commit_values(s, r, t, body.changes, u, body.reason)
        audit(s, u, "edit_report_content", r)
        return serialize(r)


@router.patch("/reports/{report_id}/metadata")
def edit_metadata(report_id: str, body: MetadataEdit, u: Identity = Depends(identity)):
    with Session.begin() as s:
        r = report(s, report_id, u, lock=True)
        if r.data["revision"] != body.expected_revision or r.data.get("issued"):
            raise HTTPException(409, "Report changed or issued")
        if set(body.values) - META_KEYS or any(
            len(v) > 1000 for v in body.values.values()
        ):
            raise ValueError("Unknown or oversized metadata")
        r.data = {
            **r.data,
            "report_metadata": {**r.data.get("report_metadata", {}), **body.values},
            "revision": r.data["revision"] + 1,
        }
        audit(s, u, "edit_report_metadata", r)
        return serialize(r)


@router.get("/executions/{id}/proposals")
def proposals(id: str, u: Identity = Depends(identity)):
    with Session() as s:
        e = fetch(s, id, u, "execution")
        return [
            serialize(p)
            for p in s.scalars(
                select(Record).where(
                    Record.kind == "report_proposal",
                    Record.org == e.org,
                    Record.project == e.project,
                    Record.report == e.report,
                )
            ).all()
            if p.data["execution_id"] == id
        ]


@router.get("/reports/{report_id}/proposals")
def report_proposals(report_id: str, u: Identity = Depends(identity)):
    with Session() as s:
        r = report(s, report_id, u)
        return [
            serialize(p)
            for p in s.scalars(
                select(Record).where(
                    Record.kind == "report_proposal",
                    Record.org == r.org,
                    Record.project == r.project,
                    Record.report == r.report,
                )
            ).all()
        ]


@router.post("/executions/{execution_id}/proposals/{id}/{decision}")
def decision(
    execution_id: str,
    id: str,
    decision: str,
    body: ProposalDecision,
    u: Identity = Depends(identity),
):
    if decision not in {"accept", "reject"}:
        raise ValueError("Unknown proposal decision")
    with Session.begin() as s:
        p = fetch(s, id, u, "report_proposal")
        p = get_record(s, p.id, lock=True)
        e = fetch(s, execution_id, u, "execution")
        if p.data["execution_id"] != e.id:
            raise HTTPException(404, "Not found")
        request = digest([decision, body.model_dump()])
        if p.status != "proposed":
            if (
                p.data.get("decision_id") == body.decision_id
                and p.data.get("decision_digest") == request
            ):
                return serialize(p)
            raise HTTPException(409, "Proposal already decided")
        if e.status != "completed" or e.data.get("test_execution"):
            raise HTTPException(
                409, "Only completed non-test proposals can be accepted"
            )
        r = report(s, p.report, u, lock=True)
        if (
            r.data["revision"] != body.expected_revision
            or p.data["expected_revision"] != body.expected_revision
            or r.data.get("report_template_id") != p.data["template_id"]
        ):
            raise HTTPException(
                409,
                "Report/template changed; generate a new proposal or explicitly reconcile",
            )
        if decision == "reject" and body.corrections:
            raise ValueError("Rejection cannot apply corrections")
        if set(body.corrections) - set(p.data["changes"]):
            raise ValueError("Corrections must refer to proposed slots")
        if any(
            not fact_fresh(s, get_record(s, fid, "fact"))
            for fid in p.data["input_fact_ids"]
        ):
            raise HTTPException(409, "Proposal evidence is stale")
        if decision == "accept":
            if not r.data.get("integration_demo"):
                raise HTTPException(409, "Use authorized FlipType save adapter")
            t = fetch(s, p.data["template_id"], u, "report_template")
            commit_values(
                s, r, t, {**p.data["changes"], **body.corrections}, u, body.reason, p
            )
        p.status = "accepted" if decision == "accept" else "rejected"
        p.data = {
            **p.data,
            "decision_id": body.decision_id,
            "decision_digest": request,
            "actor": u.sub,
            "reason": body.reason,
            "corrections": body.corrections,
            "applied_revision": r.data["revision"],
            "decided_at": datetime.now(timezone.utc).isoformat(),
        }
        audit(s, u, "decide_mapped_proposal", p)
        return serialize(p)


@router.post("/report-templates/{id}/preview", status_code=202)
def preview(
    id: str,
    body: Render,
    u: Identity = Depends(identity),
    report_id: str = "report-demo",
):
    admin(u)
    return queue_render(
        report_id, body, u, template_id=id, force_preview=True, key=str(uuid4())
    )


@router.post("/reports/{report_id}/render", status_code=202)
def render(
    report_id: str,
    body: Render,
    u: Identity = Depends(identity),
    idempotency_key: str = Header(min_length=1, max_length=100),
):
    return queue_render(report_id, body, u, key=idempotency_key)


def queue_render(report_id, body, u, template_id=None, force_preview=False, key=""):
    from .activities import export_plan

    with Session.begin() as s:
        r = report(s, report_id, u, lock=True)
        preview = force_preview or body.preview
        t = fetch(
            s, template_id or r.data.get("report_template_id", ""), u, "report_template"
        )
        if r.data["revision"] != body.expected_revision:
            raise HTTPException(409, "Report changed before export")
        if not preview and t.status not in {"published", "archived"}:
            raise ValueError("Export requires a pinned published version")
        if t.data["report_type"] != r.data["report_type"]:
            raise ValueError("Template report type mismatch")
        plan = export_plan()
        op = "render:" + digest(key)
        request = {
            "template_id": t.id,
            "revision": body.expected_revision,
            "preview": preview,
        }
        old = s.scalar(
            select(Record).where(
                Record.kind == "execution",
                Record.org == r.org,
                Record.project == r.project,
                Record.report == r.report,
                Record.key == op,
            )
        )
        if old:
            if old.data["render_request"] != request:
                raise HTTPException(409, "Idempotency key changed request")
            return serialize(old)
        # Pin a complete immutable composition now; renderers only run in Activities.
        composition = compose(s, r, t, preview=preview)
        snap = put(
            s,
            kind="report_render_inputs",
            org=r.org,
            project=r.project,
            report=r.report,
            key=str(uuid4()),
            data={
                "report_record_id": r.id,
                "report": deepcopy(r.data),
                "template_id": t.id,
                "template_org": t.org,
                "template": deepcopy(t.data),
                "template_version": t.version,
                "preview": preview,
            },
        )
        e = put(
            s,
            kind="execution",
            org=r.org,
            project=r.project,
            report=r.report,
            key=op,
            status="queued",
            data={
                "protocol": 2,
                "actor": u.sub,
                "plan": plan,
                "inputs": {"composition_id": snap.id},
                "render_request": request,
                "report_template_id": t.id,
                "report_revision": r.data["revision"],
                "report_record_id": r.id,
                "export_job": True,
            },
        )
        audit(s, u, "queue_report_render", e)
        return serialize(e)


@router.get("/reports/{report_id}/exports")
def exports(report_id: str, u: Identity = Depends(identity)):
    with Session() as s:
        r = report(s, report_id, u)
        return [
            serialize(x)
            for x in s.scalars(
                select(Record).where(
                    Record.kind == "report_export",
                    Record.org == r.org,
                    Record.project == r.project,
                    Record.report == r.report,
                )
            ).all()
        ]


@router.get("/report-exports/{id}/{format}")
def download(id: str, format: str, u: Identity = Depends(identity)):
    if format not in {"pdf", "docx"}:
        raise ValueError("Unsupported export format")
    with Session() as s:
        r = fetch(s, id, u, "report_export")
        name = "report-" + str(r.data["report_revision"]) + "." + format
        return Response(
            storage.read(r.data["artifacts"][format]),
            media_type="application/pdf"
            if format == "pdf"
            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={
                "Content-Disposition": 'attachment; filename="' + name + '"',
                "Cache-Control": "private, no-store",
            },
        )


@router.post("/report-template-starter", status_code=201)
def starter(
    configuration_scope: Literal["organization", "global"] = "organization",
    u: Identity = Depends(identity),
):
    from .sample import sample_template

    return create(
        TemplateWrite(
            key="phase-i-section61-" + uuid4().hex[:8],
            configuration_scope=configuration_scope,
            data=sample_template(),
        ),
        u,
    )


@router.get("/report-mapping-contracts")
def mapping_contracts(u: Identity = Depends(identity)):
    from ..domain import metadata
    from integrations.fliptype.contracts import HANDLERS

    with Session() as s:
        return [
            {
                "action_id": a.data["action_id"],
                "output_contract": a.data["output_contract"],
                "schema": HANDLERS[a.data["result_handler_key"]]["schema"],
            }
            for a in metadata(s, "action", u.org)
        ]


@router.get("/executions/{execution_id}/proposals/{id}/integration-patch")
def integration_patch(execution_id: str, id: str, u: Identity = Depends(identity)):
    with Session() as s:
        e = fetch(s, execution_id, u, "execution")
        p = fetch(s, id, u, "report_proposal")
        if p.data["execution_id"] != e.id:
            raise HTTPException(404, "Not found")
        t = fetch(s, p.data["template_id"], u, "report_template")
        return {
            "report_id": p.report,
            "expected_revision": p.data["expected_revision"],
            "template_id": t.id,
            "mapping_id": p.data["mapping_id"],
            "proposal_id": p.id,
            "proposal_state": p.status,
            "semantic_values": {**p.data["changes"], **p.data.get("corrections", {})}
            if p.status == "accepted"
            else p.data["changes"],
            "original_proposed_values": p.data["changes"],
            "field_views": {
                f["field_id"]: f["content_slot"]
                for f in t.data["fields"]
                if f["content_slot"] in p.data["changes"]
            },
            "evidence_ids": p.data["input_fact_ids"],
            "integration_demo": True,
            "requires_host_authorization": True,
        }
