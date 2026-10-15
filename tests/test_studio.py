import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
import pytest
from sqlalchemy import select, func
from app.db import Session, Record, OutboxEvent
from app.activities import execute
from app.contracts import compile_definition
from app.intelligence import table_values
from app.templates import TABLE_SCHEMA
from tests.conftest import token

FIXTURES = Path(__file__).resolve().parents[1] / "examples"


def post(c, h, path, body=None, status=200):
    r = c.post("/api/v1" + path, headers=h, json=body)
    assert r.status_code == status, r.text
    return r.json()


def setup(c, h):
    starter = post(c, h, "/studio/bootstrap", status=201)
    r = post(
        c,
        h,
        "/integration/test-reports",
        {"report_id": "r", "project_id": "p", "title": "Synthetic test"},
        201,
    )
    catalog = c.get("/api/v1/studio/catalog", headers=h).json()
    post(c, h, "/prompts/" + starter["prompt_id"] + "/publish")
    for id in starter["workflow_ids"]:
        post(c, h, "/workflows/" + id + "/publish")
    return starter, r, catalog


def upload(c, h, filename="synthetic_radius.pdf", purpose="evidence"):
    r = c.post(
        "/api/v1/documents/upload",
        headers=h,
        data={
            "project_id": "p",
            "report_id": "r",
            "classification": "radius_report",
            "purpose": purpose,
        },
        files={
            "file": (filename, (FIXTURES / filename).read_bytes(), "application/pdf")
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def bind(c, h, starter, catalog, action="radius.extract_counts", revision=0):
    key = "radius-counts" if action == "radius.extract_counts" else "radius-discussion"
    w = next(w for w in catalog["workflow"] if w["key"] == key)
    return post(
        c,
        h,
        "/section-bindings",
        {
            "action_id": action,
            "report_type": "phase_i_esa",
            "section_id": "6.1",
            "button_label": action,
            "workflow_id": w["id"],
            "expected_revision": revision,
            "source_rule_id": starter["source_rule_id"]
            if key == "radius-counts"
            else None,
            "prerequisites": []
            if key == "radius-counts"
            else [{"kind": "approved_label", "key": "radius.database_counts"}],
        },
        201,
    )


def start(c, h, doc=None, key=None, action="radius.extract_counts", revision=1):
    body = {
        "report_id": "r",
        "project_id": "p",
        "expected_report_revision": revision,
        "inputs": {"document_id": doc["id"]} if doc else {},
    }
    return post(
        c,
        {**h, "Idempotency-Key": key or str(uuid4())},
        f"/reports/r/sections/6.1/actions/{action}/execute",
        body,
        202,
    )


def finish(c, h, e, monkeypatch, correct=False):
    import app.activities as activities

    monkeypatch.setattr(activities.activity, "heartbeat", lambda *_: None)
    steps = {}
    for node in e["data"]["plan"]["activities"]:

        def value(ref):
            p = ref.split(".")
            return e["data"]["inputs"][p[1]] if p[0] == "input" else steps[p[1]][p[2]]

        output = execute(
            {
                "execution_id": e["id"],
                "node": node,
                "args": {k: value(v) for k, v in node["inputs"].items()},
            }
        )
        if node["type"] == "control.wait_for_review":
            review = c.get("/api/v1/reviews/" + output["review_id"], headers=h).json()
            corrections = {}
            if correct:
                value = deepcopy(review["facts"][0]["data"]["value"])
                value["rows"][0]["counts"]["0-1/8 mile"] = 3
                corrections = {review["facts"][0]["id"]: value}
            body = {
                "decision": "approved",
                "comment": "Source verified / correction explained",
                "decision_id": str(uuid4()),
                "expected_revision": review["data"]["revision"],
                "corrections": corrections,
            }
            decided = post(c, h, "/reviews/" + review["id"] + "/decision", body)
            assert (
                post(c, h, "/reviews/" + review["id"] + "/decision", body)["id"]
                == decided["id"]
            )
            output["fact_ids"] = decided["data"]["approved_fact_ids"]
        steps[node["id"]] = output
    with Session() as s:
        result = s.get(Record, steps["save"]["result_id"])
        from app.db import serialize

        return serialize(result)


def test_manifest_allows_only_implemented_contracts(client, auth):
    from integrations.fliptype.contracts import MANIFEST

    bad = deepcopy(MANIFEST)
    bad["actions"][0]["result_handler_key"] = "execute_arbitrary_sql"
    assert (
        client.post("/api/v1/action-manifests", headers=auth, json=bad).status_code
        == 422
    )
    pro = {"Authorization": "Bearer " + token(role="professional")}
    assert client.post("/api/v1/studio/bootstrap", headers=pro).status_code == 403


def test_drafts_bindings_and_readiness_persist(client, auth):
    starter, r, catalog = setup(client, auth)
    actions = client.get("/api/v1/reports/r/sections/6.1/actions", headers=auth).json()
    assert all(not a["ready"] for a in actions)
    binding = bind(client, auth, starter, catalog)
    assert binding["version"] == 1
    actions = client.get("/api/v1/reports/r/sections/6.1/actions", headers=auth).json()
    a = next(
        a
        for a in actions
        if a["action"]["data"]["action_id"] == "radius.extract_counts"
    )
    assert "Upload" in a["disabled_reasons"][0]
    one = upload(client, auth)
    upload(client, auth, purpose="reference")
    a = next(
        a
        for a in client.get(
            "/api/v1/reports/r/sections/6.1/actions", headers=auth
        ).json()
        if a["action"]["data"]["action_id"] == "radius.extract_counts"
    )
    assert a["ready"] and len(a["sources"]) == 1
    upload(client, auth)
    a = next(
        a
        for a in client.get(
            "/api/v1/reports/r/sections/6.1/actions", headers=auth
        ).json()
        if a["action"]["data"]["action_id"] == "radius.extract_counts"
    )
    assert not a["ready"] and any("Select one" in r for r in a["disabled_reasons"])
    e = start(client, auth, one, key="stable")
    changed = bind(client, auth, starter, catalog, revision=1)
    assert changed["version"] == 2
    assert start(client, auth, one, key="stable")["id"] == e["id"]
    assert e["data"]["binding_id"] == binding["id"]
    # Editing a report doesn't make an identical retry start a different workflow.
    assert (
        client.patch(
            "/api/v1/integration/test-reports/r",
            headers=auth,
            json={"expected_revision": 1, "notes": "Changed"},
        ).status_code
        == 200
    )
    assert start(client, auth, one, key="stable")["id"] == e["id"]
    body = {
        "report_id": "r",
        "project_id": "p",
        "expected_report_revision": 2,
        "inputs": {"document_id": one["id"]},
    }
    assert (
        client.post(
            "/api/v1/reports/r/sections/6.1/actions/radius.extract_counts/execute",
            headers={**auth, "Idempotency-Key": "stable"},
            json=body,
        ).status_code
        == 409
    )


def test_publish_rejects_incomplete_mapping_and_activation_wrong_contract(client, auth):
    starter, r, catalog = setup(client, auth)
    w = next(w for w in catalog["workflow"] if w["key"] == "radius-counts")
    draft = post(client, auth, "/workflows/" + w["id"] + "/duplicate", status=201)
    data = draft["data"]
    data["activities"][2]["inputs"] = {}
    updated = client.put(
        "/api/v1/workflows/" + draft["id"],
        headers=auth,
        json={"key": draft["key"], "version": draft["version"], "data": data},
    )
    assert updated.status_code == 200
    bad = client.post("/api/v1/workflows/" + draft["id"] + "/publish", headers=auth)
    assert bad.status_code == 422 and "table" in bad.text
    discussion = next(w for w in catalog["workflow"] if w["key"] == "radius-discussion")
    assert (
        client.post(
            "/api/v1/section-bindings",
            headers=auth,
            json={
                "action_id": "radius.extract_counts",
                "report_type": "phase_i_esa",
                "section_id": "6.1",
                "button_label": "Counts",
                "workflow_id": discussion["id"],
                "source_rule_id": starter["source_rule_id"],
            },
        ).status_code
        == 422
    )


def test_counts_review_correction_snapshot_and_revision_application(
    client, auth, monkeypatch
):
    starter, r, catalog = setup(client, auth)
    bind(client, auth, starter, catalog)
    d = upload(client, auth)
    e = start(client, auth, d)
    result = finish(client, auth, e, monkeypatch, correct=True)
    rows = result["data"]["output"]["counts"]["rows"]
    assert rows[0]["counts"] == {"0-1/8 mile": 3, "1/8-1/4 mile": 2}
    assert rows[1]["counts"] == {"0-1/8 mile": 1, "1/8-1/4 mile": 0}
    with Session() as s:
        decisions = s.scalars(
            select(Record).where(Record.kind == "review_decision")
        ).all()
        assert len(decisions) == 1
        original = s.get(Record, decisions[0].data["original_fact_ids"][0])
        assert original.data["value"]["rows"][0]["counts"]["0-1/8 mile"] == 0
        assert original.data["superseded_by"] == result["data"]["input_fact_ids"][0]
        assert s.scalar(select(func.count()).select_from(OutboxEvent)) == 1
    acceptance = post(
        client,
        auth,
        "/results/" + result["id"] + "/accept",
        {"expected_report_revision": 1},
        201,
    )
    updated = post(client, auth, "/acceptances/" + acceptance["id"] + "/apply")
    assert updated["data"]["revision"] == 2
    assert (
        updated["data"]["sections"]["6.1"]["database_counts"]["rows"][0]["counts"][
            "0-1/8 mile"
        ]
        == 3
    )
    assert (
        post(client, auth, "/acceptances/" + acceptance["id"] + "/apply")["data"][
            "revision"
        ]
        == 2
    )
    # Discussion reuses approved evidence, with no extractor activity in its plan.
    bind(client, auth, starter, catalog, action="radius.generate_discussion")
    discussion = start(client, auth, action="radius.generate_discussion", revision=2)
    assert all(
        not n["type"].startswith("document.")
        for n in discussion["data"]["plan"]["activities"]
    )
    proposal = finish(client, auth, discussion, monkeypatch)
    assert proposal["data"]["output"]["draft"] is True
    assert proposal["data"]["input_fact_ids"] == result["data"]["input_fact_ids"]
    client.patch(
        "/api/v1/integration/test-reports/r",
        headers=auth,
        json={"expected_revision": 2, "notes": "Concurrent user edit"},
    )
    assert (
        client.post(
            "/api/v1/results/" + proposal["id"] + "/accept",
            headers=auth,
            json={"expected_report_revision": 2},
        ).status_code
        == 409
    )


def test_unchanged_extraction_reused_and_explicit_reprocess_revision(
    client, auth, monkeypatch
):
    import app.activities as activities

    monkeypatch.setattr(activities.activity, "heartbeat", lambda *_: None)
    starter, r, catalog = setup(client, auth)
    bind(client, auth, starter, catalog)
    d = upload(client, auth)
    ids = []
    for _ in range(2):
        e = start(client, auth, d)
        node = e["data"]["plan"]["activities"][1]
        ids.append(
            execute(
                {
                    "execution_id": e["id"],
                    "node": node,
                    "args": {"document_id": d["id"]},
                }
            )["extraction_id"]
        )
    assert ids[0] == ids[1]
    maintenance = post(client, auth, "/documents/" + d["id"] + "/reprocess", status=202)
    output = execute(
        {
            "execution_id": maintenance["id"],
            "node": maintenance["data"]["plan"]["activities"][0],
            "args": {"document_id": d["id"]},
        }
    )
    assert output["extraction_id"] != ids[0]
    with Session() as s:
        assert s.get(Record, output["extraction_id"]).version == 2


def test_annotation_exact_span_scope_and_source_revision_staleness(
    client, auth, monkeypatch
):
    import app.activities as activities

    monkeypatch.setattr(activities.activity, "heartbeat", lambda *_: None)
    starter, r, catalog = setup(client, auth)
    bind(client, auth, starter, catalog)
    d = upload(client, auth)
    e = start(client, auth, d)
    out = execute(
        {
            "execution_id": e["id"],
            "node": e["data"]["plan"]["activities"][1],
            "args": {"document_id": d["id"]},
        }
    )
    content = client.get(
        "/api/v1/extractions/" + out["extraction_id"] + "/content", headers=auth
    ).json()["content"]["pages"][0]["text"]
    excerpt = next(l for l in catalog["label"] if l["key"] == "document.excerpt")
    start_at = content.index("UST")
    body = {
        "extraction_id": out["extraction_id"],
        "document_version": 1,
        "label_id": excerpt["id"],
        "unit": 0,
        "start": start_at,
        "end": start_at + 3,
        "selected_evidence": "UST",
        "value": "UST",
    }
    annotation = post(client, auth, "/documents/" + d["id"] + "/annotations", body, 201)
    assert annotation["data"]["filename"] == "synthetic_radius.pdf"
    bad = {**body, "start": 0}
    assert (
        client.post(
            "/api/v1/documents/" + d["id"] + "/annotations", headers=auth, json=bad
        ).status_code
        == 422
    )
    foreign = {"Authorization": "Bearer " + token(org="other")}
    assert (
        client.get(
            "/api/v1/documents/" + d["id"] + "/content", headers=foreign
        ).status_code
        == 404
    )
    pro = {"Authorization": "Bearer " + token(role="professional")}
    assert (
        client.post(
            "/api/v1/documents/" + d["id"] + "/annotations", headers=pro, json=body
        ).status_code
        == 201
    )
    new = client.post(
        "/api/v1/documents/" + d["id"] + "/versions",
        headers=auth,
        files={
            "file": (
                "new.pdf",
                (FIXTURES / "synthetic_radius.pdf").read_bytes(),
                "application/pdf",
            )
        },
    )
    assert new.status_code == 201, new.text
    assert new.json()["version"] == 2
    facts = client.get("/api/v1/facts", headers=auth).json()
    assert all(f["data"]["stale"] for f in facts)


def test_table_accuracy_zero_missing_and_negative_fixtures():
    from app.documents import extract

    valid = table_values(
        extract((FIXTURES / "synthetic_radius.pdf").read_bytes(), "pdf"), TABLE_SCHEMA
    )
    assert [(r["database"], list(r["counts"].values())) for r in valid["rows"]] == [
        ("UST", [0, 2]),
        ("LUST", [1, 0]),
    ]
    incomplete = table_values(
        extract((FIXTURES / "synthetic_radius_incomplete.pdf").read_bytes(), "pdf"),
        TABLE_SCHEMA,
    )
    assert incomplete["rows"][0]["counts"]["0-1/8 mile"] is None
    assert incomplete["missing_data"]
    with pytest.raises(ValueError, match="not found"):
        table_values(
            extract((FIXTURES / "synthetic_radius_missing.pdf").read_bytes(), "pdf"),
            TABLE_SCHEMA,
        )
    assert (
        extract((FIXTURES / "synthetic_radius_scanned.pdf").read_bytes(), "pdf")[
            "status"
        ]
        == "requires_ocr"
    )


def test_branch_completeness_dominators_and_unsupported_parallel():
    base = {
        "schema_version": 2,
        "workflow_key": "branches",
        "name": "branches",
        "version": 1,
        "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}},
        "activities": [
            {
                "id": "condition",
                "type": "control.condition",
                "inputs": {"value": "input.id"},
                "config": {"operator": "exists"},
            },
            {
                "id": "yes",
                "type": "document.load",
                "inputs": {"document_id": "input.id"},
            },
            {
                "id": "no",
                "type": "document.load",
                "inputs": {"document_id": "input.id"},
            },
            {
                "id": "end",
                "type": "document.load",
                "inputs": {"document_id": "input.id"},
            },
        ],
        "connections": [
            {"from": "condition", "to": "yes", "when": True},
            {"from": "condition", "to": "no", "when": False},
            {"from": "yes", "to": "end"},
            {"from": "no", "to": "end"},
        ],
        "outputs": {"id": "steps.end.document_id"},
    }
    assert compile_definition(base)["schema_version"] == 2
    bad = deepcopy(base)
    bad["connections"][1]["when"] = True
    with pytest.raises(ValueError, match="true and one false"):
        compile_definition(bad)
    bad = deepcopy(base)
    bad["activities"][-1]["inputs"]["document_id"] = "steps.yes.document_id"
    with pytest.raises(ValueError, match="may not execute"):
        compile_definition(bad)
    bad = deepcopy(base)
    bad["connections"].append({"from": "yes", "to": "no"})
    with pytest.raises(ValueError, match="parallel"):
        compile_definition(bad)


def test_review_rejects_stale_unauthorized_and_reused_decisions(
    client, auth, monkeypatch
):
    import app.activities as activities

    monkeypatch.setattr(activities.activity, "heartbeat", lambda *_: None)
    starter, r, catalog = setup(client, auth)
    bind(client, auth, starter, catalog)
    doc = upload(client, auth)
    e = start(client, auth, doc)
    steps = {}
    for node in e["data"]["plan"]["activities"][:5]:
        args = {}
        for key, ref in node["inputs"].items():
            p = ref.split(".")
            args[key] = steps[p[1]][p[2]]
        output = execute({"execution_id": e["id"], "node": node, "args": args})
        steps[node["id"]] = output
    review = client.get(
        "/api/v1/reviews/" + steps["review"]["review_id"], headers=auth
    ).json()
    body = {
        "decision": "correction_requested",
        "comment": "Verify reported count",
        "decision_id": "first",
        "expected_revision": 1,
    }
    other = {"Authorization": "Bearer " + token(org="other", role="professional")}
    assert (
        client.post(
            "/api/v1/reviews/" + review["id"] + "/decision", headers=other, json=body
        ).status_code
        == 404
    )
    post(client, auth, "/reviews/" + review["id"] + "/decision", body)
    assert (
        client.post(
            "/api/v1/reviews/" + review["id"] + "/decision",
            headers=auth,
            json={**body, "decision": "approved", "decision_id": "next"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/reviews/" + review["id"] + "/decision",
            headers=auth,
            json={**body, "comment": "Different request under same decision ID"},
        ).status_code
        == 409
    )
    body = {
        "decision": "approved",
        "comment": "Evidence verified",
        "decision_id": "next",
        "expected_revision": 2,
    }
    pro = {"Authorization": "Bearer " + token(role="professional")}
    assert (
        client.post(
            "/api/v1/reviews/" + review["id"] + "/decision", headers=pro, json=body
        ).status_code
        == 200
    )


def test_source_update_blocks_stale_review_and_generation(client, auth, monkeypatch):
    import app.activities as activities

    monkeypatch.setattr(activities.activity, "heartbeat", lambda *_: None)
    starter, r, catalog = setup(client, auth)
    bind(client, auth, starter, catalog)
    doc = upload(client, auth)
    e = start(client, auth, doc)
    result = finish(client, auth, e, monkeypatch)
    new = client.post(
        "/api/v1/documents/" + doc["id"] + "/versions",
        headers=auth,
        files={
            "file": (
                "version2.pdf",
                (FIXTURES / "synthetic_radius_conflict.pdf").read_bytes(),
                "application/pdf",
            )
        },
    )
    assert new.status_code == 201
    assert (
        client.post(
            "/api/v1/results/" + result["id"] + "/accept",
            headers=auth,
            json={"expected_report_revision": 1},
        ).status_code
        == 409
    )


def test_malformed_or_invented_gpt_evidence_is_rejected(client, auth, monkeypatch):
    from app.ai import provider
    from temporalio.exceptions import ApplicationError

    starter, r, catalog = setup(client, auth)
    bind(client, auth, starter, catalog)
    doc = upload(client, auth)
    e = start(client, auth, doc)
    result = finish(client, auth, e, monkeypatch)
    a = post(
        client,
        auth,
        "/results/" + result["id"] + "/accept",
        {"expected_report_revision": 1},
        201,
    )
    post(client, auth, "/acceptances/" + a["id"] + "/apply")
    bind(client, auth, starter, catalog, action="radius.generate_discussion")
    discussion = start(client, auth, action="radius.generate_discussion", revision=2)
    nodes = discussion["data"]["plan"]["activities"]
    out = execute({"execution_id": discussion["id"], "node": nodes[0], "args": {}})
    monkeypatch.setattr(
        provider,
        "generate",
        lambda *args: (
            {
                "narrative": "Invented",
                "claims": [{"text": "Unsupported", "fact_ids": ["invented-evidence"]}],
                "draft": True,
                "missing_data": [],
                "qa_flags": [],
            },
            {},
        ),
    )
    with pytest.raises(ApplicationError):
        execute(
            {
                "execution_id": discussion["id"],
                "node": nodes[1],
                "args": {"resolution_id": out["resolution_id"]},
            }
        )
    monkeypatch.setattr(
        provider, "generate", lambda *args: ({"unexpected": "malformed"}, {})
    )
    with pytest.raises(ApplicationError):
        execute(
            {
                "execution_id": discussion["id"],
                "node": nodes[1],
                "args": {"resolution_id": out["resolution_id"]},
            }
        )


def test_global_default_and_organization_override(client, auth):
    from integrations.fliptype.contracts import MANIFEST, COUNTS_VALUE

    global_asset = {"configuration_scope": "global", "version": 1}
    post(
        client,
        auth,
        "/action-manifests",
        {**MANIFEST, "configuration_scope": "global"},
        201,
    )
    post(
        client,
        auth,
        "/document-classifications",
        {
            **global_asset,
            "key": "radius_report",
            "data": {"display_name": "Radius Report"},
        },
        201,
    )
    rule = post(
        client,
        auth,
        "/source-rules",
        {
            **global_asset,
            "key": "global-radius",
            "data": {"classification": "radius_report", "allowed_formats": ["pdf"]},
        },
        201,
    )
    schema = post(
        client,
        auth,
        "/extraction-schemas",
        {**global_asset, "key": "global-table", "data": TABLE_SCHEMA},
        201,
    )
    post(
        client,
        auth,
        "/labels",
        {
            **global_asset,
            "key": "radius.database_counts",
            "data": {"validation_schema": COUNTS_VALUE},
        },
        201,
    )
    from app.templates import counts

    definition = counts(schema["id"])
    w = post(
        client,
        auth,
        "/workflows",
        {**global_asset, "key": definition["workflow_key"], "data": definition},
        201,
    )
    post(client, auth, "/workflows/" + w["id"] + "/publish")
    body = {
        "configuration_scope": "global",
        "action_id": "radius.extract_counts",
        "report_type": "phase_i_esa",
        "section_id": "6.1",
        "button_label": "Counts",
        "workflow_id": w["id"],
        "source_rule_id": rule["id"],
    }
    default = post(client, auth, "/section-bindings", body, 201)
    other = {"Authorization": "Bearer " + token(org="b")}
    post(
        client,
        other,
        "/integration/test-reports",
        {"report_id": "r", "project_id": "p", "title": "Other tenant"},
        201,
    )
    first = client.get("/api/v1/reports/r/sections/6.1/actions", headers=other).json()
    assert (
        next(
            a
            for a in first
            if a["action"]["data"]["action_id"] == "radius.extract_counts"
        )["binding"]["id"]
        == default["id"]
    )
    local = post(client, other, "/workflows/" + w["id"] + "/duplicate", status=201)
    post(client, other, "/workflows/" + local["id"] + "/publish")
    override = post(
        client,
        other,
        "/section-bindings",
        {
            **body,
            "configuration_scope": "organization",
            "workflow_id": local["id"],
            "enabled": False,
        },
        201,
    )
    second = client.get("/api/v1/reports/r/sections/6.1/actions", headers=other).json()
    state = next(
        a for a in second if a["action"]["data"]["action_id"] == "radius.extract_counts"
    )
    assert (
        state["binding"]["id"] == override["id"]
        and "Binding disabled" in state["disabled_reasons"]
    )


def test_native_pdf_table_and_excel_provenance():
    import io
    import pymupdf
    from openpyxl import Workbook
    from app.documents import extract

    with pymupdf.open() as doc:
        page = doc.new_page()
        xs = [40, 170, 300, 440]
        ys = [80, 110, 140, 170]
        for x in xs:
            page.draw_line((x, ys[0]), (x, ys[-1]))
        for y in ys:
            page.draw_line((xs[0], y), (xs[-1], y))
        for row, cells in enumerate(
            [TABLE_SCHEMA["headers"], ["UST", "0", "2"], ["LUST", "1", "0"]]
        ):
            for column, text in enumerate(cells):
                page.insert_text((xs[column] + 5, ys[row] + 20), text, fontsize=10)
        body = extract(doc.tobytes(), "pdf")
    native = table_values(body, TABLE_SCHEMA)
    assert native["rows"][0]["counts"] == {"0-1/8 mile": 0, "1/8-1/4 mile": 2}
    assert native["rows"][0]["location"]["table"] == 0
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Database counts"
    sheet.append(TABLE_SCHEMA["headers"])
    sheet.append(["UST", 0, 2])
    sheet.append(["LUST", 1, "=1-1"])
    out = io.BytesIO()
    workbook.save(out)
    excel = table_values(extract(out.getvalue(), "xlsx"), TABLE_SCHEMA)
    assert excel["rows"][0]["counts"]["0-1/8 mile"] == 0
    assert excel["rows"][1]["counts"]["1/8-1/4 mile"] is None
    assert excel["rows"][1]["location"]["sheet"] == "Database counts"
    assert excel["rows"][1]["location"]["cells"] == ["A3", "B3", "C3"]


def test_optional_prompt_inputs_are_marked_unknown_without_arbitrary_expressions():
    from app.contracts import render

    result = render(
        "Optional: {{ facts.optional }}", ["optional"], {}, "fail", ["optional"]
    )
    assert "[UNKNOWN" in result
    with pytest.raises(ValueError):
        render("{{ facts.required }}", ["required"], {}, "fail", ["optional"])


def test_identical_hashes_do_not_share_extractions_across_tenants(
    client, auth, monkeypatch
):
    import app.activities as activities

    monkeypatch.setattr(activities.activity, "heartbeat", lambda *_: None)
    ids = []
    hashes = []
    for headers in [auth, {"Authorization": "Bearer " + token(org="b")}]:
        starter, r, catalog = setup(client, headers)
        bind(client, headers, starter, catalog)
        doc = upload(client, headers)
        e = start(client, headers, doc)
        out = execute(
            {
                "execution_id": e["id"],
                "node": e["data"]["plan"]["activities"][1],
                "args": {"document_id": doc["id"]},
            }
        )
        ids.append(out["extraction_id"])
        hashes.append(doc["data"]["checksum"])
    assert hashes[0] == hashes[1] and ids[0] != ids[1]
    assert (
        client.get(
            "/api/v1/extractions/" + ids[1] + "/content", headers=auth
        ).status_code
        == 404
    )


def test_published_label_identity_is_pinned_in_execution(client, auth):
    starter, r, catalog = setup(client, auth)
    binding = bind(client, auth, starter, catalog)
    d = upload(client, auth)
    e = start(client, auth, d)
    mapping = next(
        n for n in e["data"]["plan"]["activities"] if n["type"] == "facts.assign_labels"
    )["config"]["mappings"][0]
    assert mapping["target_label_id"] == next(
        l["id"] for l in catalog["label"] if l["key"] == "radius.database_counts"
    )
    assert mapping["target_version"] == 1


def test_configuration_rejects_remote_schema_fetches(client, auth):
    bad = {
        "key": "unsafe",
        "version": 1,
        "data": {
            "validation_schema": {
                "type": "string",
                "$ref": "http://internal-service/secret",
            }
        },
    }
    assert client.post("/api/v1/labels", headers=auth, json=bad).status_code == 422


def test_prepare_region_reference_never_becomes_textual_visual_analysis(
    client, auth, monkeypatch
):
    import app.activities as activities

    monkeypatch.setattr(activities.activity, "heartbeat", lambda *_: None)
    starter, r, catalog = setup(client, auth)
    bind(client, auth, starter, catalog)
    doc = upload(client, auth)
    e = start(client, auth, doc)
    x = execute(
        {
            "execution_id": e["id"],
            "node": e["data"]["plan"]["activities"][1],
            "args": {"document_id": doc["id"]},
        }
    )
    label = next(l for l in catalog["label"] if l["key"] == "aerial.baseline_features")
    annotated = post(
        client,
        auth,
        "/documents/" + doc["id"] + "/annotations",
        {
            "extraction_id": x["extraction_id"],
            "document_version": 1,
            "label_id": label["id"],
            "unit": 0,
            "selected_evidence": "Image region reference only",
            "region": [0.1, 0.2, 0.4, 0.5],
        },
        201,
    )
    assert annotated["fact"]["data"]["value"]["type"] == "image_region"
    assert annotated["fact"]["data"]["value"]["page"] == 1
    assert (
        annotated["data"]["location"]["coordinate_convention"]
        == "normalized top-left, x-right y-down"
    )


def test_reviewed_new_source_version_replaces_current_resolution_without_erasing_history(
    client, auth, monkeypatch
):
    starter, r, catalog = setup(client, auth)
    bind(client, auth, starter, catalog)
    doc = upload(client, auth)
    first = start(client, auth, doc)
    original = finish(client, auth, first, monkeypatch)
    response = client.post(
        "/api/v1/documents/" + doc["id"] + "/versions",
        headers=auth,
        files={
            "file": (
                "version2.pdf",
                (FIXTURES / "synthetic_radius_conflict.pdf").read_bytes(),
                "application/pdf",
            )
        },
    )
    assert response.status_code == 201
    new = response.json()
    second = start(client, auth, new)
    updated = finish(client, auth, second, monkeypatch)
    resolved = post(
        client,
        auth,
        "/facts/resolve",
        {
            "project_id": "p",
            "report_id": "r",
            "labels": ["radius.database_counts"],
            "resolution_policy": "approved_only",
        },
    )
    assert not resolved["conflicts"]
    assert (
        resolved["facts"]["radius.database_counts"]["value"]["rows"][0]["counts"][
            "0-1/8 mile"
        ]
        == 9
    )
    with Session() as s:
        old = s.get(Record, original["data"]["input_fact_ids"][0])
        assert (
            old.data["value"]["rows"][0]["counts"]["0-1/8 mile"] == 0
            and old.data["stale"]
        )


def test_publication_rejects_a_misdeclared_registered_input_schema(client, auth):
    starter, r, catalog = setup(client, auth)
    counts = next(w for w in catalog["workflow"] if w["key"] == "radius-counts")
    copy = post(client, auth, "/workflows/" + counts["id"] + "/duplicate", status=201)
    copy["data"]["input_schema"]["properties"]["unexpected_flag"] = {"type": "boolean"}
    response = client.put(
        "/api/v1/workflows/" + copy["id"],
        headers=auth,
        json={"key": copy["key"], "version": copy["version"], "data": copy["data"]},
    )
    assert response.status_code == 200
    assert (
        client.post(
            "/api/v1/workflows/" + copy["id"] + "/publish", headers=auth
        ).status_code
        == 422
    )


def test_missing_count_notices_survive_factual_generation(client,auth,monkeypatch):
    starter,r,catalog=setup(client,auth);bind(client,auth,starter,catalog)
    doc=upload(client,auth,'synthetic_radius_incomplete.pdf');e=start(client,auth,doc)
    counts=finish(client,auth,e,monkeypatch)
    accepted=post(client,auth,'/results/'+counts['id']+'/accept',{'expected_report_revision':1},201)
    post(client,auth,'/acceptances/'+accepted['id']+'/apply')
    bind(client,auth,starter,catalog,action='radius.generate_discussion')
    generated=finish(client,auth,start(client,auth,action='radius.generate_discussion',revision=2),monkeypatch)
    assert generated['data']['output']['missing_data']==counts['data']['output']['missing_data']
    assert generated['data']['output']['missing_data']
    assert 'Incomplete count coverage; professional verification required' in generated['data']['output']['qa_flags']
