import json
from datetime import datetime, timezone
from ..db import Record, get_record, put
from ..storage import storage

REPORT_PORTS = {
    "report.resolve_template": (
        {"composition_id": "string"},
        {"snapshot_id": "string"},
    ),
    "report.load_content": (
        {"snapshot_id": "string"},
        {"content_snapshot_id": "string"},
    ),
    "report.compose": ({"content_snapshot_id": "string"}, {"composition_id": "string"}),
    "report.validate": ({"composition_id": "string"}, {"validated_id": "string"}),
    "report.render_docx": (
        {"validated_id": "string"},
        {"docx_id": "string", "validated_id": "string"},
    ),
    "report.render_pdf": ({"validated_id": "string"}, {"pdf_id": "string"}),
    "report.save_export": (
        {"validated_id": "string", "docx_id": "string", "pdf_id": "string"},
        {"export_id": "string"},
    ),
}


def export_plan():
    nodes = [
        {
            "id": "template",
            "type": "report.resolve_template",
            "inputs": {"composition_id": "input.composition_id"},
        },
        {
            "id": "content",
            "type": "report.load_content",
            "inputs": {"snapshot_id": "steps.template.snapshot_id"},
        },
        {
            "id": "compose",
            "type": "report.compose",
            "inputs": {"content_snapshot_id": "steps.content.content_snapshot_id"},
        },
        {
            "id": "validate",
            "type": "report.validate",
            "inputs": {"composition_id": "steps.compose.composition_id"},
        },
        {
            "id": "docx",
            "type": "report.render_docx",
            "inputs": {"validated_id": "steps.validate.validated_id"},
        },
        {
            "id": "pdf",
            "type": "report.render_pdf",
            "inputs": {"validated_id": "steps.validate.validated_id"},
        },
        {
            "id": "save",
            "type": "report.save_export",
            "inputs": {
                "validated_id": "steps.validate.validated_id",
                "docx_id": "steps.docx.docx_id",
                "pdf_id": "steps.pdf.pdf_id",
            },
        },
    ]
    from ..contracts import compile_definition

    return compile_definition(
        {
            "schema_version": 2,
            "workflow_key": "report-export-v1",
            "name": "Render pinned report",
            "version": 1,
            "input_schema": {
                "type": "object",
                "properties": {"composition_id": {"type": "string"}},
                "required": ["composition_id"],
                "additionalProperties": False,
            },
            "activities": nodes,
            "connections": [
                {"from": a["id"], "to": b["id"]} for a, b in zip(nodes, nodes[1:])
            ],
            "outputs": {"export_id": "steps.save.export_id"},
        }
    )


def run(s, e, node, args):
    from .service import compose
    from .renderers import docx_bytes, pdf_bytes, VERSION
    from ..activities import scoped

    t = node["type"]
    kw = {"org": e.org, "project": e.project, "report": e.report}
    key = e.id + ":" + node["id"]
    if t == "report.resolve_template":
        x = scoped(s, args["composition_id"], e, "report_render_inputs")
        return {"snapshot_id": x.id}
    if t == "report.load_content":
        x = scoped(s, args["snapshot_id"], e, "report_render_inputs")
        return {"content_snapshot_id": x.id}
    if t == "report.compose":
        snap = scoped(s, args["content_snapshot_id"], e, "report_render_inputs")
        d = snap.data
        r = Record(
            id=d["report_record_id"],
            kind="test_report",
            org=e.org,
            project=e.project,
            report=e.report,
            data=d["report"],
        )
        template = Record(
            id=d["template_id"],
            kind="report_template",
            org=d["template_org"],
            data=d["template"],
            version=d["template_version"],
        )
        c = compose(s, r, template, preview=d["preview"])
        x = put(s, kind="report_composition", key=key, data=c, **kw)
        return {"composition_id": x.id}
    if t == "report.validate":
        c = scoped(s, args["composition_id"], e, "report_composition")
        if c.data["warnings"] and not c.data["preview"]:
            raise ValueError("Required report content is missing")
        return {"validated_id": c.id}
    if t in {"report.render_docx", "report.render_pdf"}:
        c = scoped(s, args["validated_id"], e, "report_composition")
        ext = t.rsplit("_", 1)[1]
        old = (
            s.query(Record)
            .filter_by(kind="report_render_artifact", org=e.org, key=key)
            .first()
        )
        if old:
            return {
                ext + "_id": old.id,
                **({"validated_id": c.id} if ext == "docx" else {}),
            }
        raw = docx_bytes(c.data) if ext == "docx" else pdf_bytes(c.data)
        path = storage.write(e.org + "/exports/" + e.id + "." + ext, raw)
        out = put(
            s,
            kind="report_render_artifact",
            key=key,
            data={
                "composition_id": c.id,
                "storage_key": path,
                "format": ext,
                "renderer_version": VERSION,
            },
            **kw,
        )
        return {
            ext + "_id": out.id,
            **({"validated_id": c.id} if ext == "docx" else {}),
        }
    if t == "report.save_export":
        c = scoped(s, args["validated_id"], e, "report_composition")
        artifacts = {
            ext: scoped(s, args[ext + "_id"], e, "report_render_artifact")
            for ext in ["docx", "pdf"]
        }
        if any(a.data["composition_id"] != c.id for a in artifacts.values()):
            raise ValueError("Export artifacts do not share a composition")
        out = put(
            s,
            kind="report_export",
            key=key,
            data={
                "execution_id": e.id,
                "composition_id": c.id,
                "template_id": c.data["template_id"],
                "template_version": c.data["template_version"],
                "report_revision": c.data["report_revision"],
                "branding_assets": c.data["assets"],
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "renderer_version": VERSION,
                "artifacts": {k: v.data["storage_key"] for k, v in artifacts.items()},
                "preview": c.data["preview"],
                "warnings": c.data["warnings"],
            },
            **kw,
        )
        return {"export_id": out.id}
    raise ValueError("Unknown report activity")
