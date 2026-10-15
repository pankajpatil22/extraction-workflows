from sqlalchemy import select, func
from app.db import Session, Record, get_record
from app.activities import execute
from app.plan import reference
from temporalio.testing import ActivityEnvironment
from tests.conftest import token


def test_one_button_demo_real_request_path_and_persisted_form(client, auth):
    r = client.post("/api/v1/connection-demo/setup", headers=auth)
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["configured"] and not data["execution"] and not data["accepted_form"]
    again = client.post("/api/v1/connection-demo/setup", headers=auth)
    assert (
        again.status_code == 201
        and again.json()["workflow"]["id"] == data["workflow"]["id"]
    )
    with Session() as s:
        assert (
            s.scalar(
                select(func.count())
                .select_from(Record)
                .where(Record.kind == "workflow")
            )
            == 1
        )
    assert client.get(
        "/api/v1/connection-demo", headers={"Authorization": "Bearer " + token(org="b")}
    ).json() == {"configured": False}
    pro = {
        "Authorization": "Bearer "
        + token(
            role="professional", projects=["project-demo"], reports=["connection-demo"]
        )
    }
    assert client.post("/api/v1/connection-demo/setup", headers=pro).status_code == 403
    denied = {"Authorization": "Bearer " + token(role="professional")}
    assert client.get("/api/v1/connection-demo", headers=denied).status_code == 403
    body = {
        "project_id": "project-demo",
        "report_id": "connection-demo",
        "expected_report_revision": 1,
        "inputs": {"document_id": data["document"]["id"]},
    }
    h = {**pro, "Idempotency-Key": "demo-start"}
    path = "/api/v1/reports/connection-demo/sections/6.1/actions/demo.extract_counts/execute"
    response = client.post(path, headers=h, json=body)
    assert response.status_code == 202, response.text
    eid = response.json()["id"]
    assert client.post(path, headers=h, json=body).json()["id"] == eid
    plan = response.json()["data"]["plan"]
    steps = {}
    for node in plan["activities"]:
        args = {
            k: reference(ref, body["inputs"], steps)
            for k, ref in node["inputs"].items()
        }
        steps[node["id"]] = ActivityEnvironment().run(
            execute, {"execution_id": eid, "node": node, "args": args}
        )
        if node["type"] == "control.wait_for_review":
            # Unit exercise of the same API/activity contract; real Temporal is verified separately.
            state = client.get("/api/v1/connection-demo", headers=pro).json()
            review = state["reviews"][0]
            rr = client.post(
                "/api/v1/reviews/" + review["id"] + "/decision",
                headers=pro,
                json={
                    "decision": "approved",
                    "comment": "Verified synthetic fixture",
                    "decision_id": "review-once",
                    "expected_revision": review["data"]["revision"],
                },
            )
            assert rr.status_code == 200, rr.text
            with Session.begin() as s:
                e = get_record(s, eid)
                review = get_record(s, review["id"])
                e.data = {
                    **e.data,
                    "reviewed_fact_ids": review.data["approved_fact_ids"],
                }
            steps[node["id"]]["fact_ids"] = review.data["approved_fact_ids"]
    with Session.begin() as s:
        get_record(s, eid).status = "completed"
    state = client.get("/api/v1/connection-demo", headers=pro).json()
    proposal = state["proposals"][0]
    assert proposal["data"]["changes"]["report.section_6_1.database_table"]["rows"][0][
        "counts"
    ] == {"0-1/8 mile": 0, "1/8-1/4 mile": 2}
    accepted = client.post(
        "/api/v1/executions/" + eid + "/proposals/" + proposal["id"] + "/accept",
        headers=pro,
        json={
            "expected_revision": 1,
            "decision_id": "accept-once",
            "reason": "Reviewed and accepted form",
        },
    )
    assert accepted.status_code == 200, accepted.text
    state = client.get("/api/v1/connection-demo", headers=pro).json()
    assert (
        state["accepted_form"]["revision_id"]
        and state["report"]["data"]["revision"] == 2
    )
    assert len(state["activities"]) == 6
