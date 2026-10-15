"""Explicit one-button synthetic connectivity demo; reuses all production request paths."""

import hashlib
from copy import deepcopy
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from .db import Session, Record, put, get_record, serialize
from .security import identity, Identity, admin, access
from .domain import validate_plan_assets, audit
from .storage import storage

router = APIRouter(prefix="/api/v1/connection-demo")
PROJECT = "project-demo"
REPORT = "connection-demo"
APP = "fliptype"
ACTION = "demo.extract_counts"


def saved(s, u):
    row = s.scalar(
        select(Record).where(
            Record.kind == "connection_demo",
            Record.org == u.org,
            Record.project == PROJECT,
            Record.report == REPORT,
        )
    )
    if row:
        access(u, row)
    return row


@router.post("/setup", status_code=201)
def setup(u: Identity = Depends(identity)):
    """The explicit setup action publishes/activates only dedicated demo assets."""
    admin(u)
    from .studio import Manifest, SourceRule, activate
    from .main import Binding
    from .templates import counts, TABLE_SCHEMA, LABELS
    from .report_templates.sample import sample_template
    from .report_templates.schemas import MappingWrite
    from .report_templates.service import validate_template, validate_mapping
    from integrations.fliptype.contracts import MANIFEST

    with Session.begin() as s:
        if saved(s, u):
            return state(u)
        existing = s.scalar(
            select(Record).where(
                Record.kind == "test_report",
                Record.org == u.org,
                Record.report == REPORT,
            )
        )
        if existing:
            raise HTTPException(
                409,
                "A report with the demo ID already exists; no records were overwritten",
            )
        definition = deepcopy(MANIFEST["actions"][0])
        definition.update(
            application_key=APP,
            action_id=ACTION,
            display_name="Extract counts & prefill demo form",
        )
        manifest = Manifest(application_key=APP, version=1, actions=[definition])
        declaration = put(
            s,
            kind="action_manifest",
            org=u.org,
            key="connection-demo-action",
            status="published",
            data=manifest.model_dump(exclude={"configuration_scope"}),
        )
        put(
            s,
            kind="action",
            org=u.org,
            key=APP + ":" + ACTION,
            status="published",
            data={
                **manifest.actions[0].model_dump(),
                "manifest_id": declaration.id,
                "manifest_version": 1,
            },
        )
        put(
            s,
            kind="document_classification",
            org=u.org,
            key="connection_demo_radius",
            status="active",
            data={
                "display_name": "Synthetic connectivity demo source",
                "category": "document_classification",
            },
        )
        rule = put(
            s,
            kind="source_rule",
            org=u.org,
            key="connection-demo-source",
            status="active",
            data=SourceRule(
                classification="connection_demo_radius", allowed_formats=["pdf"]
            ).model_dump(),
        )
        schema = put(
            s,
            kind="extraction_schema",
            org=u.org,
            key="connection-demo-count-table",
            status="active",
            data=TABLE_SCHEMA,
        )
        label = put(
            s,
            kind="label",
            org=u.org,
            key="connection_demo.database_counts",
            status="active",
            data=deepcopy(LABELS[0][1]),
        )
        plan = counts(schema.id)
        plan.update(
            workflow_key="connection-demo-counts",
            name="Connection Demo: PDF counts → reviewed form",
        )
        next(n for n in plan["activities"] if n["type"] == "facts.assign_labels")[
            "config"
        ]["mappings"][0]["target_label"] = label.key
        plan = validate_plan_assets(s, plan, u.org)
        workflow = put(
            s,
            kind="workflow",
            org=u.org,
            key=plan["workflow_key"],
            status="published",
            data=plan,
        )
        template = sample_template()
        template.update(
            name="Connection Demo Form",
            description="Synthetic one-button integration demonstration",
        )
        template["sections"] = [
            {
                "section_id": "6.1",
                "heading": "Connection Demo Form",
                "style_id": "heading_1",
                "elements": [
                    {
                        "element_id": "demo_counts",
                        "kind": "slot",
                        "slot_id": "report.section_6_1.database_table",
                    }
                ],
            }
        ]
        template["slots"] = template["slots"][:1]
        template["branding"]["header"] = "Synthetic connection demonstration"
        template = validate_template(s, template, u.org)
        template = put(
            s,
            kind="report_template",
            org=u.org,
            key="connection-demo-form",
            status="published",
            data={**template, "creator": u.sub, "draft_revision": 1},
        )
        mapping = MappingWrite(
            key="connection-demo-counts",
            application_key=APP,
            template_id=template.id,
            workflow_id=workflow.id,
            action_id=ACTION,
            mode="both",
            rules=[
                {
                    "source_pointer": "/counts",
                    "destination_type": "form_field",
                    "destination_id": "section_6_1.database_counts",
                },
                {
                    "source_pointer": "/counts",
                    "destination_type": "content_slot",
                    "destination_id": "report.section_6_1.database_table",
                },
            ],
        )
        mapping = put(
            s,
            kind="output_mapping",
            org=u.org,
            key=mapping.key,
            status="published",
            data=validate_mapping(s, mapping, u),
        )
        binding = activate(
            s,
            Binding(
                application_key=APP,
                report_type="phase_i_esa",
                section_id="6.1",
                action_id=ACTION,
                button_label=definition["display_name"],
                workflow_id=workflow.id,
                template_version="connection-demo-v1",
                source_rule_id=rule.id,
                output_mapping_id=mapping.id,
            ),
            u,
        )
        report = put(
            s,
            kind="test_report",
            org=u.org,
            project=PROJECT,
            report=REPORT,
            key=REPORT,
            status="active",
            data={
                "report_id": REPORT,
                "project_id": PROJECT,
                "title": "Synthetic Connection Demo",
                "report_type": "phase_i_esa",
                "template_version": "connection-demo-v1",
                "revision": 1,
                "sections": {},
                "accepted_results": {},
                "integration_demo": True,
                "notes": "Synthetic PDF fixture only; not a live FlipType report.",
                "report_template_id": template.id,
                "report_template_version": template.version,
            },
        )
        raw = (
            Path(__file__).resolve().parents[1] / "examples/synthetic_radius.pdf"
        ).read_bytes()
        key = storage.write(u.org + "/connection-demo/synthetic_radius.pdf", raw)
        doc = put(
            s,
            kind="document",
            org=u.org,
            project=PROJECT,
            report=REPORT,
            key=key,
            data={
                "filename": "SYNTHETIC_radius_connection_demo.pdf",
                "classification": "connection_demo_radius",
                "purpose": "evidence",
                "storage_key": key,
                "format": "pdf",
                "mime_type": "application/pdf",
                "checksum": hashlib.sha256(raw).hexdigest(),
                "size": len(raw),
                "synthetic": True,
            },
        )
        row = put(
            s,
            kind="connection_demo",
            org=u.org,
            project=PROJECT,
            report=REPORT,
            key="one-button-v1",
            data={
                "workflow_id": workflow.id,
                "binding_id": binding.id,
                "mapping_id": mapping.id,
                "template_id": template.id,
                "document_id": doc.id,
                "report_record_id": report.id,
                "action_id": ACTION,
                "application_key": APP,
                "creator": u.sub,
                "synthetic": True,
            },
        )
        audit(s, u, "create_and_activate_one_button_demo", row)
    return state(u)


@router.get("")
def state(u: Identity = Depends(identity)):
    from .domain import fetch, report

    with Session() as s:
        row = saved(s, u)
        if row is None:
            return {"configured": False}
        r = report(s, REPORT, u)
        executions = s.scalars(
            select(Record)
            .where(
                Record.kind == "execution",
                Record.org == u.org,
                Record.project == PROJECT,
                Record.report == REPORT,
            )
            .order_by(Record.created.desc())
        ).all()
        execution = next(
            (e for e in executions if e.data.get("action_id") == ACTION), None
        )
        reviews = []
        proposals = []
        activities = []
        if execution:
            for kind, dest in [
                ("review", reviews),
                ("report_proposal", proposals),
                ("activity_execution", activities),
            ]:
                dest.extend(
                    serialize(x)
                    for x in s.scalars(
                        select(Record).where(
                            Record.kind == kind,
                            Record.org == u.org,
                            Record.project == PROJECT,
                            Record.report == REPORT,
                        )
                    ).all()
                    if x.data.get("execution_id") == execution.id
                )
        facts = []
        for review in reviews:
            facts.extend(
                serialize(fetch(s, id, u, "fact"))
                for id in review["data"].get("fact_ids", [])
            )
        return {
            "configured": True,
            "setup": serialize(row),
            "report": serialize(r),
            "workflow": serialize(fetch(s, row.data["workflow_id"], u, "workflow")),
            "document": serialize(fetch(s, row.data["document_id"], u, "document")),
            "execution": serialize(execution) if execution else None,
            "reviews": reviews,
            "facts": facts,
            "proposals": proposals,
            "activities": activities,
            "accepted_form": r.data.get("content", {}).get(
                "report.section_6_1.database_table"
            ),
        }
