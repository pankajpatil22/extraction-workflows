"""Real Section 6.1 HTTP -> Temporal -> review -> revision-aware test-report acceptance."""

import argparse, json, os, time
from pathlib import Path
from uuid import uuid4
import httpx

ROOT = Path(__file__).resolve().parents[1]


def run(
    base="http://127.0.0.1:8000",
    token="",
    professional_token="",
    org_report="report-demo",
):
    with httpx.Client(
        base_url=base + "/api/v1",
        headers={"Authorization": "Bearer " + token} if token else {},
        timeout=30,
    ) as c:

        def post(path, body=None, headers=None):
            r = c.post(path, json=body, headers=headers)
            r.raise_for_status()
            return r.json()

        starter = post("/studio/bootstrap")
        report = post(
            "/integration/test-reports",
            {
                "report_id": org_report,
                "project_id": "project-demo",
                "title": "Synthetic radius workbench",
            },
        )
        catalog = c.get("/studio/catalog").json()
        post("/prompts/" + starter["prompt_id"] + "/publish")
        for w in catalog["workflow"]:
            if w["id"] in starter["workflow_ids"]:
                post("/workflows/" + w["id"] + "/publish")
        for action_id, key in [
            ("radius.extract_counts", "radius-counts"),
            ("radius.generate_discussion", "radius-discussion"),
        ]:
            w = next(w for w in catalog["workflow"] if w["key"] == key)
            old = [
                b
                for b in catalog["binding"]
                if b["data"].get("action_id") == action_id
                and b["data"].get("action_record_id")
                and b["data"]["template_version"] == "v1"
            ]
            post(
                "/section-bindings",
                {
                    "action_id": action_id,
                    "report_type": "phase_i_esa",
                    "section_id": "6.1",
                    "button_label": action_id,
                    "workflow_id": w["id"],
                    "expected_revision": max([b["version"] for b in old] + [0]),
                    "source_rule_id": starter["source_rule_id"]
                    if key == "radius-counts"
                    else None,
                    "prerequisites": [
                        {"kind": "approved_label", "key": "radius.database_counts"},
                        {"kind": "accepted_action", "key": "radius.extract_counts"},
                    ]
                    if key == "radius-discussion"
                    else [],
                },
            )
        with (ROOT / "examples/synthetic_radius.pdf").open("rb") as f:
            response = c.post(
                "/documents/upload",
                files={"file": ("synthetic_radius.pdf", f, "application/pdf")},
                data={
                    "project_id": "project-demo",
                    "report_id": org_report,
                    "classification": "radius_report",
                    "purpose": "evidence",
                },
            )
        response.raise_for_status()
        document = response.json()

        def execute(action, revision, inputs):
            body = {
                "project_id": "project-demo",
                "report_id": org_report,
                "inputs": inputs,
                "expected_report_revision": revision,
            }
            key = str(uuid4())
            headers = {"Idempotency-Key": key}
            path = f"/reports/{org_report}/sections/6.1/actions/{action}/execute"
            e = post(path, body, headers)
            assert post(path, body, headers)["id"] == e["id"]
            for _ in range(120):
                current = c.get("/executions/" + e["id"]).json()
                if current["status"] == "waiting_review":
                    reviews = c.get("/reviews").json()
                    review = next(
                        r for r in reviews if r["data"]["execution_id"] == e["id"]
                    )
                    if review["status"] not in {"pending", "correction_requested"}:
                        time.sleep(0.2)
                        continue
                    decision = {
                        "decision": "approved",
                        "comment": "Verified synthetic source counts; explicit zero retained",
                        "decision_id": str(uuid4()),
                        "expected_revision": review["data"]["revision"],
                    }
                    post(
                        "/reviews/" + review["id"] + "/decision",
                        decision,
                        {"Authorization": "Bearer " + professional_token}
                        if professional_token
                        else None,
                    )
                if current["status"] == "completed":
                    results = c.get("/executions/" + e["id"] + "/results").json()
                    assert len(results) == 1
                    return e, results[0]
                if current["status"] in {"failed", "cancelled"}:
                    raise AssertionError(json.dumps(current))
                time.sleep(0.2)
            raise TimeoutError("Temporal workflow did not complete")

        first, counts = execute(
            "radius.extract_counts",
            report["data"]["revision"],
            {"document_id": document["id"]},
        )
        rows = counts["data"]["output"]["counts"]["rows"]
        assert rows[0]["database"] == "UST" and list(rows[0]["counts"].values()) == [
            0,
            2,
        ]
        assert rows[1]["database"] == "LUST" and list(rows[1]["counts"].values()) == [
            1,
            0,
        ]
        a = post(
            "/results/" + counts["id"] + "/accept",
            {"expected_report_revision": report["data"]["revision"]},
        )
        report = post("/acceptances/" + a["id"] + "/apply")
        before = c.get("/studio/catalog").json()["extraction"]
        second, narrative = execute(
            "radius.generate_discussion", report["data"]["revision"], {}
        )
        after = c.get("/studio/catalog").json()["extraction"]
        assert len(before) == len(after), (
            "Discussion must reuse evidence, not reparse documents"
        )
        assert set(counts["data"]["input_fact_ids"]).issubset(
            set(narrative["data"]["input_fact_ids"])
        )
        a = post(
            "/results/" + narrative["id"] + "/accept",
            {"expected_report_revision": report["data"]["revision"]},
        )
        report = post("/acceptances/" + a["id"] + "/apply")
        result = {
            "counts_execution": first["id"],
            "discussion_execution": second["id"],
            "counts": counts,
            "narrative": narrative,
            "test_report": report,
            "extraction_count_unchanged": True,
        }
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--report", default="report-demo")
    args = parser.parse_args()
    result = run(
        args.url,
        os.getenv("DEMO_TOKEN", ""),
        os.getenv("PROFESSIONAL_TOKEN", ""),
        args.report,
    )
    print(json.dumps(result, indent=2))
