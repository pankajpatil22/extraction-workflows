import io, json, zipfile
from copy import deepcopy
from pathlib import Path
import pymupdf
import pytest
from docx import Document
from sqlalchemy import select
from app.db import Session, Record, put, get_record
from app.report_templates.schemas import Template
from app.report_templates.sample import sample_template
from app.report_templates.service import (
    style_map,
    compose,
    propose,
    validate_template,
    transform,
)
from app.report_templates.renderers import docx_bytes, pdf_bytes
from app.activities import execute
from app.plan import reference
from tests.conftest import token
from tests.test_studio import setup, post

COUNTS = {
    "columns": ["0-1/8 mile", "1/8-1/4 mile"],
    "rows": [
        {
            "database": "UST",
            "counts": {"0-1/8 mile": 0, "1/8-1/4 mile": 2},
            "location": {"page": 1},
            "evidence": "Synthetic UST 0 2",
        }
    ],
    "missing_data": [],
    "qa_flags": [],
}


def template(c, h, publish=True):
    t = post(c, h, "/report-template-starter", status=201)
    if publish:
        t = post(c, h, "/report-templates/" + t["id"] + "/publish")
    return t


def prepared(c, h):
    starter, r, cat = setup(c, h)
    t = template(c, h)
    r = post(
        c,
        h,
        "/reports/r/template",
        {"template_id": t["id"], "expected_revision": 1, "reason": "Test explicit pin"},
    )
    w = next(w for w in cat["workflow"] if w["key"] == "radius-counts")
    rules = [
        {"source_pointer": "/counts", "destination_type": kind, "destination_id": id}
        for kind, id in [
            ("form_field", "section_6_1.database_counts"),
            ("content_slot", "report.section_6_1.database_table"),
        ]
    ]
    m = post(
        c,
        h,
        "/workflow-output-mappings",
        {
            "key": "counts-map",
            "template_id": t["id"],
            "workflow_id": w["id"],
            "action_id": "radius.extract_counts",
            "mode": "both",
            "rules": rules,
        },
        201,
    )
    return t, r, w, m


def candidate(t, r, w, m):
    with Session.begin() as s:
        e = put(
            s,
            kind="execution",
            org="a",
            project="p",
            report="r",
            key="mapped-run",
            status="completed",
            data={
                "output_mapping_id": m["id"],
                "report_template_id": t["id"],
                "report_revision": r["data"]["revision"],
                "actor": "test",
                "action_id": "radius.extract_counts",
            },
        )
        result = put(
            s,
            kind="result",
            org="a",
            project="p",
            report="r",
            key=e.id,
            status="proposed",
            data={
                "execution_id": e.id,
                "output": {"counts": COUNTS},
                "input_fact_ids": [],
                "action_id": "radius.extract_counts",
            },
        )
        p = propose(s, result, e)
        return e.id, p.id


def decide(c, h, e, p, revision=2, **extra):
    return c.post(
        f"/api/v1/executions/{e}/proposals/{p}/accept",
        headers=h,
        json={
            "expected_revision": revision,
            "decision_id": "decision-1",
            "reason": "Reviewed synthetic output",
            **extra,
        },
    )


def test_publish_immutability_versions_and_style_inheritance(client, auth):
    t = template(client, auth)
    assert style_map(t["data"])["heading_1"]["font_family"] == "Arial"
    data = {k: v for k, v in t["data"].items() if k in Template.model_fields}
    assert (
        client.put(
            "/api/v1/report-templates/" + t["id"],
            headers=auth,
            json={"key": t["key"], "expected_revision": 1, "data": data},
        ).status_code
        == 409
    )
    d = post(client, auth, "/report-templates/" + t["id"] + "/duplicate", {}, 201)
    assert d["version"] == 2 and d["status"] == "draft"
    d["data"]["sections"][2]["display_number"] = "6.3"
    assert d["data"]["sections"][2]["section_id"] == "6.1"
    data["styles"][0]["based_on"] = "heading_1"
    with Session() as s, pytest.raises(ValueError, match="cycle"):
        validate_template(s, data, "a")


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t["slots"][0].update(section_id="missing"),
        lambda t: t["sections"][0].update(parent_id="cover"),
        lambda t: t["sections"][2]["elements"][0].update(
            text="{{ credentials.secret }}"
        ),
    ],
)
def test_invalid_template_rejected(client, auth, change):
    d = sample_template()
    change(d)
    r = client.post(
        "/api/v1/report-templates", headers=auth, json={"key": "invalid", "data": d}
    )
    assert r.status_code == 422, r.text


def test_tenant_and_role_isolation(client, auth):
    t = template(client, auth)
    assert (
        client.get(
            "/api/v1/report-templates/" + t["id"],
            headers={"Authorization": "Bearer " + token(org="b")},
        ).status_code
        == 404
    )
    pro = {"Authorization": "Bearer " + token(role="professional")}
    assert (
        client.post("/api/v1/report-template-starter", headers=pro).status_code == 403
    )
    assert (
        client.post(
            "/api/v1/report-templates/" + t["id"] + "/publish", headers=pro
        ).status_code
        == 403
    )


def test_assignment_pinning_and_migration(client, auth):
    _, r, _ = setup(client, auth)
    t = template(client, auth)
    post(client, auth, "/report-template-assignments", {"template_id": t["id"]})
    pinned = post(
        client,
        auth,
        "/reports/r/template",
        {"expected_revision": 1, "reason": "Resolve assignment"},
    )
    next = post(client, auth, "/report-templates/" + t["id"] + "/duplicate", {}, 201)
    post(client, auth, "/report-templates/" + next["id"] + "/publish")
    post(
        client,
        auth,
        "/report-template-assignments",
        {"template_id": next["id"], "expected_revision": 1},
    )
    assert (
        client.get("/api/v1/reports/r/content", headers=auth).json()["template"]["id"]
        == t["id"]
    )
    assert (
        client.post(
            "/api/v1/report-template-assignments",
            headers=auth,
            json={"template_id": t["id"], "expected_revision": 0},
        ).status_code
        == 409
    )


def test_mapping_type_and_missing_destination(client, auth):
    t, r, w, m = prepared(client, auth)
    bad = {
        k: v
        for k, v in m["data"].items()
        if k in {"key", "template_id", "workflow_id", "action_id", "mode", "rules"}
    }
    bad["key"] = "bad"
    bad["mode"] = "report"
    bad["rules"] = [
        {
            "source_pointer": "/counts",
            "destination_type": "content_slot",
            "destination_id": "report.section_6_1.discussion",
        }
    ]
    assert (
        client.post(
            "/api/v1/workflow-output-mappings", headers=auth, json=bad
        ).status_code
        == 422
    )
    bad["rules"][0]["destination_id"] = "missing"
    assert (
        client.post(
            "/api/v1/workflow-output-mappings", headers=auth, json=bad
        ).status_code
        == 422
    )
    bad["rules"][0].update(
        destination_id="report.section_6_1.database_table", requires_review=False
    )
    assert (
        client.post(
            "/api/v1/workflow-output-mappings", headers=auth, json=bad
        ).status_code
        == 422
    )


def test_proposals_sync_form_and_report_preserve_edits_and_duplicate_decision(
    client, auth
):
    t, r, w, m = prepared(client, auth)
    e, p = candidate(t, r, w, m)
    pro = {"Authorization": "Bearer " + token(role="professional")}
    result = decide(client, pro, e, p)
    assert result.status_code == 200, result.text
    assert decide(client, pro, e, p).status_code == 200
    content = client.get("/api/v1/reports/r/content", headers=auth).json()
    assert (
        content["fields"]["section_6_1.database_counts"]["revision_id"]
        == content["content"]["report.section_6_1.database_table"]["revision_id"]
    )
    value = deepcopy(COUNTS)
    value["rows"][0]["counts"]["0-1/8 mile"] = 3
    v = client.patch(
        "/api/v1/reports/r/content",
        headers=pro,
        json={
            "expected_revision": 3,
            "changes": {"report.section_6_1.database_table": value},
            "reason": "Professional correction",
        },
    )
    assert v.status_code == 200, v.text
    content = client.get("/api/v1/reports/r/content", headers=auth).json()
    assert len(content["history"]) == 2
    assert content["history"][0]["data"]["original_generated_value"] == COUNTS
    assert (
        content["history"][1]["data"]["previous_revision_id"]
        == content["history"][0]["id"]
    )
    assert (
        client.patch(
            "/api/v1/reports/r/content",
            headers=pro,
            json={"expected_revision": 3, "changes": {}, "reason": "Stale"},
        ).status_code
        == 409
    )
    assert (
        decide(client, {"Authorization": "Bearer " + token(org="b")}, e, p).status_code
        == 404
    )


def test_proposal_reject_and_report_conflict(client, auth):
    t, r, w, m = prepared(client, auth)
    e, p = candidate(t, r, w, m)
    v = client.patch(
        "/api/v1/reports/r/metadata",
        headers=auth,
        json={"expected_revision": 2, "values": {"prepared_for": "Changed"}},
    )
    assert v.status_code == 200
    assert decide(client, auth, e, p).status_code == 409
    with Session.begin() as s:
        r = get_record(s, r["id"])
        r.data = {**r.data, "revision": 2}
    x = client.post(
        f"/api/v1/executions/{e}/proposals/{p}/reject",
        headers=auth,
        json={
            "expected_revision": 2,
            "decision_id": "reject",
            "reason": "Not accepted",
        },
    )
    assert x.status_code == 200
    assert not client.get("/api/v1/reports/r/content", headers=auth).json()["content"]
    assert decide(client, auth, e, p).status_code == 409


def test_missing_required_content_prevents_export(client, auth):
    t, r, w, m = prepared(client, auth)
    r = client.post(
        "/api/v1/reports/r/render",
        headers={**auth, "Idempotency-Key": "one"},
        json={"expected_revision": 2},
    )
    assert r.status_code == 422, r.text
    assert "incomplete" in r.json()["detail"]


def test_shared_composition_real_docx_pdf_logo_and_layout(client, auth, tmp_path):
    t, r, w, m = prepared(client, auth)
    e, p = candidate(t, r, w, m)
    assert decide(client, auth, e, p).status_code == 200
    image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 100, 40), False)
    image.clear_with(70)
    asset = client.post(
        "/api/v1/report-brand-assets",
        headers=auth,
        files={"file": ("synthetic.png", image.tobytes("png"), "image/png")},
    )
    assert asset.status_code == 201, asset.text
    logo = asset.json()["id"]
    with Session.begin() as s:
        report = get_record(s, r["id"])
        report.data = {
            **report.data,
            "report_metadata": {
                "prepared_for": "Synthetic client",
                "site_address": "123 Example Lane",
                "project_number": "SYNTHETIC",
            },
            "content": {
                **report.data["content"],
                "report.section_6_1.discussion": {
                    "value": "Reviewed factual discussion. UST source counts were zero and two.",
                    "revision_id": "manual",
                    "input_fact_ids": [],
                },
            },
        }
        template = get_record(s, t["id"])
        data = deepcopy(template.data)
        data["branding"]["primary_logo_id"] = logo
        template.data = data
        c = compose(s, report, template)
    d = docx_bytes(c)
    p = pdf_bytes(c)
    doc = Document(io.BytesIO(d))
    pdf = pymupdf.open(stream=p, filetype="pdf")
    text = "\n".join(x.get_text() for x in pdf)
    assert (
        "6.1 Regulatory Database Review" in text
        and "Reviewed factual discussion" in text
        and "UST" in text
    )
    assert len(pdf) >= 3 and any(page.get_images() for page in pdf)
    assert "Page 1 of" in text and c["branding"]["footer"] in text
    assert any("0" == cell.text for row in doc.tables[0].rows for cell in row.cells)
    assert doc.sections[0].left_margin.mm == pytest.approx(22, abs=0.1)
    assert any(
        run.font.name == "Arial" and run.font.size.pt == 16
        for para in doc.paragraphs
        for run in para.runs
    )
    with zipfile.ZipFile(io.BytesIO(d)) as z:
        assert any(n.startswith("word/media/") for n in z.namelist())
        assert b"PAGE" in z.read("word/footer1.xml")
    assert (
        text.index("Executive Summary")
        < text.index("6.1 Regulatory Database Review")
        < text.rindex("9.0 Conclusions")
    )


def test_export_activity_pipeline_and_snapshot_pinning(client, auth):
    t, r, w, m = prepared(client, auth)
    response = post(
        client,
        auth,
        "/report-templates/" + t["id"] + "/preview?report_id=r",
        {"expected_revision": 2, "preview": True},
        202,
    )
    with Session.begin() as s:
        template = get_record(s, t["id"])
        template.data = {
            **template.data,
            "name": "Mutable latest title should not leak",
        }
    plan = response["data"]["plan"]
    steps = {}
    for node in plan["activities"]:
        args = {
            k: reference(ref, response["data"]["inputs"], steps)
            for k, ref in node["inputs"].items()
        }
        steps[node["id"]] = execute(
            {"execution_id": response["id"], "node": node, "args": args}
        )
        assert (
            execute({"execution_id": response["id"], "node": node, "args": args})
            == steps[node["id"]]
        )
    xs = client.get("/api/v1/reports/r/exports", headers=auth).json()
    assert len(xs) == 1
    assert (
        xs[0]["data"]["template_id"] == t["id"]
        and xs[0]["data"]["report_revision"] == 2
    )
    assert client.get(
        "/api/v1/report-exports/" + xs[0]["id"] + "/pdf", headers=auth
    ).content.startswith(b"%PDF")
    assert (
        client.get(
            "/api/v1/report-exports/" + xs[0]["id"] + "/docx",
            headers={"Authorization": "Bearer " + token(org="b")},
        ).status_code
        == 404
    )


def test_safe_transforms_and_rich_text(client, auth):
    assert (
        transform(
            "2026-10-15", {"transform": "format_date", "options": {"format": "short"}}
        )
        == "10/15/2026"
    )
    with pytest.raises(ValueError):
        transform({}, {"transform": "format_string", "options": {}})
    r = client.post(
        "/api/v1/report-brand-assets",
        headers=auth,
        files={"file": ("logo.svg", b'<svg onload="alert(1)"></svg>', "image/svg+xml")},
    )
    assert r.status_code == 422


def test_global_default_and_tenant_override_are_deterministic(client, auth):
    _, r, _ = setup(client, auth)
    t = post(
        client,
        auth,
        "/report-templates",
        {
            "key": "global-layout",
            "configuration_scope": "global",
            "data": sample_template(),
        },
        201,
    )
    post(client, auth, "/report-templates/" + t["id"] + "/publish")
    post(
        client,
        auth,
        "/report-template-assignments",
        {"template_id": t["id"], "global_default": True},
    )
    own = template(client, auth)
    post(client, auth, "/report-template-assignments", {"template_id": own["id"]})
    r = post(
        client,
        auth,
        "/reports/r/template",
        {"expected_revision": 1, "reason": "Organization overrides global default"},
    )
    assert r["data"]["report_template_id"] == own["id"]


def test_components_are_version_pinned_and_conditional(client, auth):
    comp = post(
        client,
        auth,
        "/report-components",
        {
            "key": "disclaimer",
            "element": {
                "element_id": "disclaimer",
                "kind": "text",
                "text": "Original disclaimer",
            },
        },
        201,
    )
    next = post(
        client,
        auth,
        "/report-components",
        {
            "key": "disclaimer",
            "element": {
                "element_id": "disclaimer",
                "kind": "text",
                "text": "Changed disclaimer",
            },
        },
        201,
    )
    data = sample_template()
    data["sections"][2]["elements"].append(
        {
            "element_id": "disclaimer",
            "kind": "component",
            "component_id": comp["id"],
            "condition": {
                "slot_id": "report.section_6_1.database_table",
                "operator": "exists",
            },
        }
    )
    with Session() as s:
        validate_template(s, data, "a")
        t = Record(
            id="template",
            org="a",
            version=1,
            data=Template.model_validate(data).model_dump(),
        )
        r = Record(
            org="a",
            project="p",
            report="r",
            data={
                "title": "test",
                "revision": 1,
                "content": {"report.section_6_1.database_table": {"value": COUNTS}},
            },
        )
        c = compose(s, r, t, preview=True)
        assert any(b.get("text") == "Original disclaimer" for b in c["blocks"])
        assert not any(b.get("text") == "Changed disclaimer" for b in c["blocks"])
    assert next["version"] == 2


def test_incompatible_template_upgrade_preserves_existing_report(client, auth):
    t, r, w, m = prepared(client, auth)
    e, p = candidate(t, r, w, m)
    assert decide(client, auth, e, p).status_code == 200
    copy = post(client, auth, "/report-templates/" + t["id"] + "/duplicate", {}, 201)
    with Session.begin() as s:
        draft = get_record(s, copy["id"])
        data = deepcopy(draft.data)
        data["slots"][0]["value_schema"] = {"type": "string"}
        data["slots"][0]["value_type"] = "text"
        draft.data = data
    post(client, auth, "/report-templates/" + copy["id"] + "/publish")
    r = client.post(
        "/api/v1/reports/r/template",
        headers=auth,
        json={
            "template_id": copy["id"],
            "expected_revision": 3,
            "reason": "Attempt unsafe upgrade",
        },
    )
    assert r.status_code == 409
    assert (
        client.get("/api/v1/reports/r/content", headers=auth).json()["template"]["id"]
        == t["id"]
    )


def test_numbering_and_rich_text_are_not_executable(client, auth):
    from app.report_templates.service import section_numbers, validate_value

    data = Template.model_validate(sample_template()).model_dump()
    data["sections"][2]["numbering"] = "automatic"
    assert (
        section_numbers(data["sections"])["6.1"] == "1"
        and data["sections"][2]["section_id"] == "6.1"
    )
    with Session() as s, pytest.raises(ValueError, match="normalized"):
        t = Record(org="a")
        validate_value(
            s,
            t,
            {"value_type": "rich_text", "value_schema": {"type": "array"}},
            [{"html": "<script>bad()</script>"}],
        )


def test_host_integration_patch_and_registered_destination_validation(client, auth):
    from integrations.fliptype.report_writer import ReportPatch, apply_patch

    t, r, w, m = prepared(client, auth)
    e, p = candidate(t, r, w, m)
    patch = client.get(
        f"/api/v1/executions/{e}/proposals/{p}/integration-patch", headers=auth
    )
    assert patch.status_code == 200 and patch.json()["proposal_state"] == "proposed"
    assert patch.json()["field_views"] == {
        "section_6_1.database_counts": "report.section_6_1.database_table"
    }

    class Saver:
        def save_report_revision(self, patch, *, authenticated_subject):
            return {
                "subject": authenticated_subject,
                "revision": patch.expected_revision + 1,
            }

    p = ReportPatch(
        "r",
        2,
        t["id"],
        m["id"],
        "proposal",
        {"registered": "value"},
        {"field": "registered"},
        (),
    )
    assert (
        apply_patch(
            Saver(),
            p,
            authenticated_subject="professional",
            allowed_slot_schemas={"registered": {"type": "string"}},
            allowed_field_slots={"field": "registered"},
        )["revision"]
        == 3
    )
    with pytest.raises(ValueError, match="form-field"):
        apply_patch(
            Saver(),
            p,
            authenticated_subject="professional",
            allowed_slot_schemas={"registered": {"type": "string"}},
            allowed_field_slots={},
        )


def test_published_mapping_id_pins_execution_and_cannot_use_legacy_acceptance(
    client, auth
):
    from tests.test_studio import upload

    starter, r, cat = setup(client, auth)
    t = template(client, auth)
    r = post(
        client,
        auth,
        "/reports/r/template",
        {"template_id": t["id"], "expected_revision": 1, "reason": "Pin map template"},
    )
    w = next(x for x in cat["workflow"] if x["key"] == "radius-counts")
    m = post(
        client,
        auth,
        "/workflow-output-mappings",
        {
            "key": "pin-map",
            "template_id": t["id"],
            "workflow_id": w["id"],
            "action_id": "radius.extract_counts",
            "mode": "report",
            "rules": [
                {
                    "source_pointer": "/counts",
                    "destination_type": "content_slot",
                    "destination_id": "report.section_6_1.database_table",
                }
            ],
        },
        201,
    )
    binding = post(
        client,
        auth,
        "/section-bindings",
        {
            "action_id": "radius.extract_counts",
            "section_id": "6.1",
            "report_type": "phase_i_esa",
            "button_label": "Counts",
            "workflow_id": w["id"],
            "source_rule_id": starter["source_rule_id"],
            "output_mapping_id": m["id"],
        },
        201,
    )
    doc = upload(client, auth)
    e = client.post(
        "/api/v1/reports/r/sections/6.1/actions/radius.extract_counts/execute",
        headers={**auth, "Idempotency-Key": "pinned"},
        json={
            "project_id": "p",
            "report_id": "r",
            "inputs": {"document_id": doc["id"]},
            "expected_report_revision": 2,
        },
    )
    assert e.status_code == 202, e.text
    assert (
        e.json()["data"]["output_mapping_id"] == m["id"]
        and e.json()["data"]["report_template_id"] == t["id"]
    )
    with Session.begin() as s:
        result = put(
            s,
            kind="result",
            org="a",
            project="p",
            report="r",
            key="legacy-test",
            data={"execution_id": e.json()["id"], "output": {}, "input_fact_ids": []},
        )
        id = result.id
    assert (
        client.post(
            "/api/v1/results/" + id + "/accept",
            headers=auth,
            json={"expected_report_revision": 2},
        ).status_code
        == 409
    )


def test_section_hierarchy_composes_parent_before_child(client, auth):
    from app.report_templates.service import ordered_sections

    rows = [
        {"section_id": "child", "parent_id": "parent"},
        {"section_id": "other", "parent_id": None},
        {"section_id": "parent", "parent_id": None},
    ]
    assert [x["section_id"] for x in ordered_sections(rows)] == [
        "other",
        "parent",
        "child",
    ]


def test_unregistered_action_cannot_silently_ignore_output_mapping(client,auth):
    t,r,w,m=prepared(client,auth)
    response=client.post('/api/v1/section-bindings',headers=auth,json={'action_id':'unregistered','section_id':'6.1','report_type':'phase_i_esa','button_label':'Unregistered','workflow_id':w['id'],'output_mapping_id':m['id']})
    assert response.status_code==422
