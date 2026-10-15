"""Scoped administration and report-context policy, shared by APIs and Activities."""

import hashlib
import json
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from jsonschema import validate
from .db import Record, put, get_record, serialize
from .security import access, scope, GLOBAL_ORG
from .contracts import compile_definition
from .config import settings
from integrations.fliptype.contracts import HANDLERS, INPUT_CONTRACTS


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def fetch(s, id, u, kind=None, lock=False):
    try:
        r = get_record(s, id, kind, lock=lock)
    except ValueError:
        raise HTTPException(404, "Record not found")
    access(u, r)
    return r


def audit(s, u, action, r):
    put(
        s,
        kind="audit",
        org=u.org,
        project=r.project,
        report=r.report,
        key=str(uuid4()),
        data={"actor": u.sub, "action": action, "record_id": r.id},
    )


def metadata(s, kind, org):
    return s.scalars(
        select(Record)
        .where(Record.kind == kind, Record.org.in_([org, GLOBAL_ORG]))
        .order_by(Record.version.desc())
    ).all()


def latest_metadata(s, kind, org, key):
    records = [r for r in metadata(s, kind, org) if r.key == key]
    own = [r for r in records if r.org == org]
    return (own or records or [None])[0]


def report(s, report_id, u, lock=False):
    r = s.scalar(
        select(Record)
        .where(
            Record.kind == "test_report",
            Record.org == u.org,
            Record.report == report_id,
        )
        .with_for_update()
        if lock
        else select(Record).where(
            Record.kind == "test_report",
            Record.org == u.org,
            Record.report == report_id,
        )
    )
    if r is None:
        raise HTTPException(
            404,
            "Integration test report not found; no live FlipType report adapter is configured",
        )
    access(u, r)
    return r


def action_records(s, org, report_type, section):
    selected = {}
    for r in metadata(s, "action", org):
        if r.data["report_type"] == report_type and r.data["section_id"] == section:
            key = r.key
            if key not in selected or (r.org == org and selected[key].org != org):
                selected[key] = r
    return list(selected.values())


def effective_binding(s, org, report_record, action):
    data = report_record.data
    candidates = [
        b
        for b in metadata(s, "binding", org)
        if b.data.get("action_record_id")
        and b.data["application_key"] == action.data["application_key"]
        and b.data["action_id"] == action.data["action_id"]
        and b.data["report_type"] == data["report_type"]
        and b.data["section_id"] == action.data["section_id"]
        and b.data["template_version"] in ["*", data.get("template_version", "v1")]
    ]
    latest = {}
    for b in candidates:
        identity = (b.org, b.key)
        if identity not in latest:
            latest[identity] = b
    candidates = list(latest.values())
    if not candidates:
        return None
    rank = lambda b: (
        b.org == org,
        b.data["template_version"] == data.get("template_version", "v1"),
    )
    best = max(map(rank, candidates))
    winners = [b for b in candidates if rank(b) == best]
    if len(winners) != 1:
        raise HTTPException(
            409, "Ambiguous effective binding; fix duplicate scope configuration"
        )
    return winners[0]


def document_fresh(s, d):
    return d.status != "superseded" and not d.data.get("superseded_by")


def fact_fresh(s, f):
    d = s.get(Record, f.data.get("document_id"))
    return (
        d is not None
        and d.data.get("purpose", "evidence") == "evidence"
        and document_fresh(s, d)
        and not f.data.get("stale")
        and not f.data.get("superseded_by")
    )


def eligible_sources(s, r, rule):
    q = select(Record).where(
        Record.kind == "document",
        Record.org == r.org,
        Record.project == r.project,
        Record.report == r.report,
    )
    return [
        d
        for d in s.scalars(q)
        if document_fresh(s, d)
        and d.data.get("purpose", "evidence") == "evidence"
        and d.data.get("classification", "unclassified") == rule["classification"]
        and d.data["format"] in rule["allowed_formats"]
    ]


def readiness(s, r, a, b, selected_id=None):
    from .activities import resolve

    reasons = []
    sources = []
    resolution = None
    if not b:
        return {
            "ready": False,
            "disabled_reasons": ["No active binding"],
            "sources": [],
            "resolution": None,
        }
    if not b.data.get("enabled", True):
        reasons.append("Binding disabled")
    if b.data["action_record_id"] != a.id:
        reasons.append("Action manifest changed; activate a compatible binding")
    if b.data.get("source_rule_id"):
        rule = get_record(s, b.data["source_rule_id"], "source_rule")
        sources = eligible_sources(s, r, rule.data)
        if not sources and rule.data.get("required", True):
            reasons.append(
                "Upload an eligible " + rule.data["classification"] + " document"
            )
        if selected_id and selected_id not in {d.id for d in sources}:
            reasons.append("Selected document is not an eligible evidence source")
        if len(sources) > 1 and not selected_id:
            reasons.append("Select one of the eligible source documents explicitly")
    for prerequisite in b.data.get("prerequisites", []):
        if prerequisite["kind"] == "approved_label":
            resolution = resolve(s, r, [prerequisite["key"]], "approved_only")
            if resolution["missing_labels"]:
                reasons.append("Approved evidence required: " + prerequisite["key"])
            if resolution["conflicts"]:
                reasons.append("Conflicting approved evidence: " + prerequisite["key"])
            for f in resolution["facts"].values():
                if any(
                    not fact_fresh(s, get_record(s, id, "fact")) for id in f["fact_ids"]
                ):
                    reasons.append("Evidence source is stale; re-extract and review")
        elif prerequisite["kind"] == "accepted_action":
            rid = r.data.get("accepted_results", {}).get(prerequisite["key"])
            result = s.get(Record, rid) if rid else None
            if not result:
                reasons.append(
                    "Accept the preceding action first: " + prerequisite["key"]
                )
            elif any(
                not fact_fresh(s, get_record(s, id, "fact"))
                for id in result.data.get("input_fact_ids", [])
            ):
                reasons.append("Accepted prerequisite has stale evidence")
        elif prerequisite["kind"] == "document_available":
            if not sources:
                reasons.append("Required source document is missing")
    return {
        "ready": not reasons,
        "disabled_reasons": sorted(set(reasons)),
        "sources": [serialize(d) for d in sources],
        "resolution": resolution,
    }


def validate_plan_assets(s, plan, org):
    plan = compile_definition(plan)
    if plan.get("schema_version") == 2 and plan.get("input_contract"):
        expected = INPUT_CONTRACTS.get(plan["input_contract"])
        if expected is None or plan["input_schema"] != expected:
            raise ValueError(
                "Declared workflow input schema is incompatible with its registered input contract"
            )
    for node in plan["activities"]:
        cfg = node["config"]
        if node["type"] == "ai.execute_prompt":
            p = get_record(s, cfg["prompt_id"], "prompt")
            if p.org not in [org, GLOBAL_ORG] or p.status != "published":
                raise ValueError(
                    f"Node {node['id']}: a permitted published prompt version is required"
                )
        if node["type"] == "facts.extract_table":
            schema = get_record(s, cfg["schema_id"], "extraction_schema")
            if schema.org not in [org, GLOBAL_ORG]:
                raise ValueError(
                    f"Node {node['id']}: extraction schema is outside configuration scope"
                )
        if node["type"] == "facts.assign_labels" and plan.get("schema_version") == 2:
            for m in cfg["mappings"]:
                label = (
                    get_record(s, m["target_label_id"], "label")
                    if m.get("target_label_id")
                    else latest_metadata(s, "label", org, m["target_label"])
                )
                if (
                    label is None
                    or label.org not in {org, GLOBAL_ORG}
                    or label.key != m["target_label"]
                    or label.version != m.get("target_version", 1)
                    or label.status != "active"
                ):
                    raise ValueError(
                        f"Node {node['id']}: active label/version missing: {m['target_label']}"
                    )
                m["target_label_id"] = label.id
    return plan


def validate_compatibility(s, w, a, org, source_rule_id=None):
    plan = validate_plan_assets(s, w.data, org)
    handler = HANDLERS[a.data["result_handler_key"]]
    if (
        plan.get("schema_version") != 2
        or plan.get("input_contract") != a.data["input_contract"]
        or plan.get("output_contract") != a.data["output_contract"]
    ):
        raise ValueError(
            "Workflow input/output contracts are incompatible with the registered action"
        )
    terminals = [
        n
        for n in plan["activities"]
        if not any(c["from"] == n["id"] for c in plan["connections"])
    ]
    if len(terminals) != 1 or terminals[0]["type"] != handler["terminal"]:
        raise ValueError(
            "Workflow terminal does not produce the registered result contract"
        )
    if handler["terminal"] == "output.save_facts":
        from .contracts import Definition, validate_graph

        definition = Definition.model_validate(plan)
        dom = validate_graph(definition)
        reviews = {
            n["id"]
            for n in plan["activities"]
            if n["type"] == "control.wait_for_review"
        }
        if not (reviews & dom[terminals[0]["id"]]):
            raise ValueError(
                "Every structured-count result must pass professional review"
            )
        if not source_rule_id:
            raise ValueError(
                "Count extraction requires an explicit source-selection rule"
            )
    if source_rule_id:
        rule = get_record(s, source_rule_id, "source_rule")
        if rule.org not in [org, GLOBAL_ORG]:
            raise ValueError("Source rule is outside binding scope")
    if plan["outputs"].get("result_id") != "steps." + terminals[0]["id"] + ".result_id":
        raise ValueError(
            "Workflow result_id must reference the terminal validated result"
        )
    return plan


def pin_execution(s, r, a, b, w, inputs, u, key, test=False):
    # Serialize starts within a report. The records uniqueness constraint is the final safeguard.
    request = {
        "action_record_id": a.id,
        "binding_id": b.id,
        "inputs": inputs,
        "expected_report_revision": r.data["revision"],
        "test": test,
    }
    operation = digest({"idempotency_key": key})
    previous = s.scalar(
        select(Record).where(
            Record.kind == "execution",
            Record.org == r.org,
            Record.project == r.project,
            Record.report == r.report,
            Record.key == operation,
        )
    )
    if previous:
        # Binding may have changed; the caller's original request still identifies the original execution.
        original = previous.data["request"]
        if (
            original["inputs"] != inputs
            or original["expected_report_revision"] != r.data["revision"]
            or original["test"] != test
            or previous.data["action_id"] != a.data["action_id"]
        ):
            raise HTTPException(
                409, "Idempotency key reused for a materially different request"
            )
        return previous
    state = readiness(s, r, a, b, inputs.get("document_id"))
    if not state["ready"]:
        raise HTTPException(409, {"disabled_reasons": state["disabled_reasons"]})
    plan = validate_compatibility(s, w, a, r.org, b.data.get("source_rule_id"))
    validate(inputs, plan["input_schema"])
    source_ids = (
        [inputs["document_id"]]
        if inputs.get("document_id")
        else [d["id"] for d in state["sources"]]
    )
    if state["resolution"]:
        source_ids += sorted(
            {
                get_record(s, id, "fact").data["document_id"]
                for f in state["resolution"]["facts"].values()
                for id in f["fact_ids"]
            }
        )
    source_ids = list(dict.fromkeys(source_ids))
    sources = []
    for id in source_ids:
        d = get_record(s, id, "document")
        if (d.org, d.project, d.report) != (r.org, r.project, r.report):
            raise HTTPException(403, "Source is outside report scope")
        sources.append(
            {
                "document_id": d.id,
                "version": d.version,
                "checksum": d.data["checksum"],
                "filename": d.data.get("filename", ""),
                "purpose": d.data.get("purpose", "evidence"),
            }
        )
    data = {
        "workflow_id": w.id,
        "plan": plan,
        "inputs": inputs,
        "actor": u.sub,
        "protocol": 2,
        "action_id": a.data["action_id"],
        "action_record_id": a.id,
        "binding_id": b.id,
        "binding_revision": b.version,
        "output_contract": a.data["output_contract"],
        "result_handler_key": a.data["result_handler_key"],
        "section_id": a.data["section_id"],
        "report_revision": r.data["revision"],
        "source_snapshot": sources,
        "request": request,
        "test_execution": test,
        "report_record_id": r.id,
        "model_configuration": {
            "provider": settings.ai_provider,
            "model": settings.ai_model,
            "revision": digest(
                [
                    settings.ai_provider,
                    settings.ai_model,
                    settings.ai_base_url,
                    settings.azure_api_version,
                ]
            ),
        },
    }
    from .report_templates.service import pin_mapping
    data.update(pin_mapping(s, r, b, w, u))
    e = put(
        s,
        kind="execution",
        org=r.org,
        project=r.project,
        report=r.report,
        key=operation,
        status="queued",
        data=data,
    )
    if state["resolution"]:
        snap = put(
            s,
            kind="evidence_snapshot",
            org=r.org,
            project=r.project,
            report=r.report,
            key=e.id + ":inputs",
            data={
                **state["resolution"],
                "fact_ids": sorted(
                    {
                        id
                        for f in state["resolution"]["facts"].values()
                        for id in f["fact_ids"]
                    }
                ),
                "execution_id": e.id,
            },
        )
        e.data = {**e.data, "evidence_snapshot_id": snap.id}
    audit(s, u, "start_test_action" if test else "start_action", e)
    return e
