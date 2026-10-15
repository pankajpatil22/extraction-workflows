"""Explicit local check: submit while worker is stopped, then resume the SAME run.

Requires --allow-worker-restart and an authorized DEMO_TOKEN (and optionally a
separate PROFESSIONAL_TOKEN) or strictly local disabled-auth mode. Never deletes
volumes, histories, or executions. Use a fresh authorized demo tenant.
"""

import argparse
import asyncio
import os
import subprocess
import time
from pathlib import Path
from uuid import uuid4
import httpx
from temporalio.client import Client
from app.config import settings

ROOT = Path(__file__).resolve().parents[1]


def run(base="http://127.0.0.1:8000"):
    token = os.getenv("DEMO_TOKEN", "")
    pro_token = os.getenv("PROFESSIONAL_TOKEN", token)
    headers = {"Authorization": "Bearer " + token} if token else {}
    pro = {"Authorization": "Bearer " + pro_token} if pro_token else {}
    with httpx.Client(base_url=base + "/api/v1", headers=headers, timeout=30) as c:

        def call(path, body=None, method="POST", extra=None):
            r = c.request(method, path, json=body, headers=extra)
            r.raise_for_status()
            return r.json()

        demo = call("/connection-demo/setup")
        if demo["execution"]:
            raise RuntimeError(
                "Use a fresh authorized demo tenant for the recovery smoke test"
            )
        stopped = False
        try:
            subprocess.run(
                ["docker", "compose", "stop", "worker"],
                cwd=ROOT,
                check=True,
                stdout=subprocess.DEVNULL,
            )
            stopped = True
            e = call(
                "/reports/connection-demo/sections/6.1/actions/demo.extract_counts/execute",
                {
                    "project_id": "project-demo",
                    "report_id": "connection-demo",
                    "expected_report_revision": demo["report"]["data"]["revision"],
                    "inputs": {"document_id": demo["document"]["id"]},
                },
                extra={**pro, "Idempotency-Key": str(uuid4())},
            )
            for _ in range(100):
                current = call("/executions/" + e["id"], method="GET", extra=pro)
                if current["status"] == "submitted":
                    break
                time.sleep(0.1)
            else:
                raise AssertionError(
                    "API did not submit the persisted start to Temporal"
                )

            async def history():
                client = await Client.connect(
                    settings.temporal_address, namespace=settings.temporal_namespace
                )
                return await client.get_workflow_handle(e["id"]).fetch_history()

            before = asyncio.run(history())
            assert len(before.events) == 2, (
                "Expected started + scheduled history with no worker"
            )
            subprocess.run(
                ["docker", "compose", "start", "worker"],
                cwd=ROOT,
                check=True,
                stdout=subprocess.DEVNULL,
            )
            stopped = False
            for _ in range(300):
                data = call("/connection-demo", method="GET", extra=pro)
                assert data["execution"]["id"] == e["id"], (
                    "Recovery must not create another execution"
                )
                for review in data["reviews"]:
                    if review["status"] == "pending":
                        call(
                            "/reviews/" + review["id"] + "/decision",
                            {
                                "decision": "approved",
                                "comment": "Verified synthetic recovery test counts",
                                "decision_id": str(uuid4()),
                                "expected_revision": review["data"]["revision"],
                            },
                            extra=pro,
                        )
                status = data["execution"]["status"]
                if status == "completed":
                    break
                if status in {"failed", "cancelled"}:
                    raise AssertionError("Recovered workflow did not complete")
                time.sleep(0.2)
            else:
                raise AssertionError("Worker did not resume queued execution")
            p = data["proposals"][0]
            call(
                "/executions/" + e["id"] + "/proposals/" + p["id"] + "/accept",
                {
                    "expected_revision": data["report"]["data"]["revision"],
                    "decision_id": str(uuid4()),
                    "reason": "Verified worker recovery and persisted form",
                },
                extra=pro,
            )
            final = call("/connection-demo", method="GET", extra=pro)
            assert (
                len(final["activities"]) == 6 and final["accepted_form"]["revision_id"]
            )
            print(
                {
                    "execution_id": e["id"],
                    "history_before_worker": len(before.events),
                    "activity_receipts": len(final["activities"]),
                    "saved_content_revision": final["accepted_form"]["revision_id"],
                    "same_execution_recovered": True,
                }
            )
        finally:
            if stopped:
                subprocess.run(
                    ["docker", "compose", "start", "worker"],
                    cwd=ROOT,
                    check=True,
                    stdout=subprocess.DEVNULL,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-worker-restart", action="store_true")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    if not args.allow_worker_restart:
        parser.error(
            "This local smoke test stops/starts the worker; pass --allow-worker-restart explicitly"
        )
    run(args.url)
