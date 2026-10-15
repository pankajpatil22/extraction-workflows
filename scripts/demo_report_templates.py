"""Real HTTP/Temporal counts -> mapped acceptance -> discussion -> DOCX/PDF demo.

Uses synthetic evidence and the configured provider (mock by default). Credentials
are passed through environment/arguments in-process, never written to captures.
"""

import io, json, os, time
from pathlib import Path
from uuid import uuid4
import httpx, pymupdf
from docx import Document

ROOT = Path(__file__).resolve().parents[1]


def run(
    admin_token="", professional_token="", base="http://127.0.0.1:8000", output_dir=None
):
    out = Path(output_dir or ROOT / "examples/report_template_demo")
    out.mkdir(parents=True, exist_ok=True)
    with httpx.Client(
        base_url=base + "/api/v1",
        headers={"Authorization": "Bearer " + admin_token} if admin_token else {},
        timeout=40,
    ) as c:
        pro = (
            {"Authorization": "Bearer " + professional_token}
            if professional_token
            else {}
        )

        def call(path, body=None, method="POST", headers=None):
            r = c.request(method, path, json=body, headers=headers)
            r.raise_for_status()
            return r.json()

        starter = call("/studio/bootstrap")
        report = call(
            "/integration/test-reports",
            {
                "report_id": "report-demo",
                "project_id": "project-demo",
                "title": "SYNTHETIC Phase I ESA · Section 6.1",
            },
        )
        cat = call("/studio/catalog", method="GET")
        call("/prompts/" + starter["prompt_id"] + "/publish")
        for id in starter["workflow_ids"]:
            call("/workflows/" + id + "/publish")
        logo = pymupdf.open()
        page = logo.new_page(width=320, height=80)
        page.draw_rect(page.rect, color=(0.08, 0.3, 0.25), fill=(0.08, 0.3, 0.25))
        page.insert_text((18, 35), "SYNTHETIC CONSULTING", fontsize=19, color=(1, 1, 1))
        page.insert_text(
            (18, 58), "Integration demonstration only", fontsize=11, color=(1, 1, 1)
        )
        png = page.get_pixmap().tobytes("png")
        logo.close()
        response = c.post(
            "/report-brand-assets",
            files={"file": ("synthetic-logo.png", png, "image/png")},
        )
        response.raise_for_status()
        asset = response.json()
        t = call("/report-template-starter")
        data = {
            k: v for k, v in t["data"].items() if k not in ["draft_revision", "creator"]
        }
        data["branding"]["primary_logo_id"] = asset["id"]
        t = call(
            "/report-templates/" + t["id"],
            {"key": t["key"], "expected_revision": 1, "data": data},
            "PUT",
        )
        t = call("/report-templates/" + t["id"] + "/publish")
        report = call(
            "/reports/report-demo/template",
            {
                "template_id": t["id"],
                "expected_revision": report["data"]["revision"],
                "reason": "Explicit synthetic template selection",
            },
        )
        report = call(
            "/reports/report-demo/metadata",
            {
                "expected_revision": report["data"]["revision"],
                "values": {
                    "prepared_for": "Synthetic Example Client",
                    "site_address": "123 Synthetic Lane",
                    "project_number": "DEMO-61",
                    "prepared_by": "Synthetic Reviewer",
                    "report_date": "2026-10-15",
                },
            },
            "PATCH",
            pro,
        )
        mappings = []
        bindings = []
        for action, key, rules in [
            (
                "radius.extract_counts",
                "radius-counts",
                [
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
            ),
            (
                "radius.generate_discussion",
                "radius-discussion",
                [
                    {
                        "source_pointer": "/narrative",
                        "destination_type": "content_slot",
                        "destination_id": "report.section_6_1.discussion",
                    }
                ],
            ),
        ]:
            workflow = next(x for x in cat["workflow"] if x["key"] == key)
            mapping = call(
                "/workflow-output-mappings",
                {
                    "key": key + "-mapping",
                    "template_id": t["id"],
                    "workflow_id": workflow["id"],
                    "action_id": action,
                    "mode": "both" if len(rules) == 2 else "report",
                    "rules": rules,
                },
            )
            mappings.append(mapping)
            binding = call(
                "/section-bindings",
                {
                    "action_id": action,
                    "report_type": "phase_i_esa",
                    "section_id": "6.1",
                    "button_label": action,
                    "workflow_id": workflow["id"],
                    "output_mapping_id": mapping["id"],
                    "source_rule_id": starter["source_rule_id"]
                    if key == "radius-counts"
                    else None,
                    "prerequisites": []
                    if key == "radius-counts"
                    else [
                        {"kind": "approved_label", "key": "radius.database_counts"},
                        {"kind": "accepted_action", "key": "radius.extract_counts"},
                    ],
                },
            )
            bindings.append(binding)
        response = c.post(
            "/documents/upload",
            files={
                "file": (
                    "synthetic_radius.pdf",
                    (ROOT / "examples/synthetic_radius.pdf").read_bytes(),
                    "application/pdf",
                )
            },
            data={
                "project_id": "project-demo",
                "report_id": "report-demo",
                "classification": "radius_report",
                "purpose": "evidence",
            },
        )
        response.raise_for_status()
        doc = response.json()

        def wait(e, review=False):
            for _ in range(300):
                current = call("/executions/" + e["id"], method="GET", headers=pro)
                if current["status"] == "waiting_review" and review:
                    rs = call("/reviews", method="GET", headers=pro)
                    r = next(x for x in rs if x["data"]["execution_id"] == e["id"])
                    if r["status"] == "pending":
                        call(
                            "/reviews/" + r["id"] + "/decision",
                            {
                                "decision": "approved",
                                "comment": "Verified synthetic table and explicit zero values",
                                "decision_id": str(uuid4()),
                                "expected_revision": r["data"]["revision"],
                            },
                            headers=pro,
                        )
                if current["status"] == "completed":
                    return current
                if current["status"] in {"failed", "cancelled"}:
                    raise AssertionError(
                        "Execution "
                        + e["id"]
                        + " "
                        + current["status"]
                        + ": "
                        + str(current["data"].get("last_error"))
                    )
                time.sleep(0.2)
            raise TimeoutError("Temporal execution timed out")

        accepted = []
        executions = []
        for action in ["radius.extract_counts", "radius.generate_discussion"]:
            before = call("/studio/catalog", method="GET")["extraction"]
            e = call(
                "/reports/report-demo/sections/6.1/actions/" + action + "/execute",
                {
                    "project_id": "project-demo",
                    "report_id": "report-demo",
                    "expected_report_revision": report["data"]["revision"],
                    "inputs": {"document_id": doc["id"]}
                    if action == "radius.extract_counts"
                    else {},
                },
                headers={**pro, "Idempotency-Key": str(uuid4())},
            )
            wait(e, True)
            executions.append(e)
            p = call(
                "/executions/" + e["id"] + "/proposals", method="GET", headers=pro
            )[0]
            accepted.append(
                call(
                    "/executions/" + e["id"] + "/proposals/" + p["id"] + "/accept",
                    {
                        "expected_revision": report["data"]["revision"],
                        "decision_id": str(uuid4()),
                        "reason": "Reviewed mapped synthetic workflow output",
                    },
                    headers=pro,
                )
            )
            content = call("/reports/report-demo/content", method="GET", headers=pro)
            report = content["report"]
            if action == "radius.generate_discussion":
                assert len(before) == len(
                    call("/studio/catalog", method="GET")["extraction"]
                )
        # Manual professional edits are separate revisions and are what gets rendered.
        counts_value = content["content"]["report.section_6_1.database_table"]["value"]
        sentences = []
        for row in counts_value["rows"]:
            sentences.append(
                row["database"]
                + " reports "
                + ", ".join(
                    str(row["counts"].get(band)) + " records in " + band
                    for band in counts_value["columns"]
                )
                + "."
            )
        discussion = (
            "Professional reviewed the supplied source evidence. Synthetic demonstration: "
            + " ".join(sentences)
            + " Counts are source-reported records and do not establish unique-property totals or environmental classifications. This is a professional edit of an explicitly mocked proposal."
        )
        report = call(
            "/reports/report-demo/content",
            {
                "expected_revision": report["data"]["revision"],
                "changes": {"report.section_6_1.discussion": discussion},
                "reason": "Professional editorial revision",
            },
            "PATCH",
            pro,
        )
        job = call(
            "/reports/report-demo/render",
            {"expected_revision": report["data"]["revision"]},
            headers={**pro, "Idempotency-Key": str(uuid4())},
        )
        wait(job)
        export = next(
            x
            for x in call("/reports/report-demo/exports", method="GET", headers=pro)
            if x["data"]["execution_id"] == job["id"]
        )
        raw = {}
        for ext in ["docx", "pdf"]:
            r = c.get("/report-exports/" + export["id"] + "/" + ext, headers=pro)
            r.raise_for_status()
            raw[ext] = r.content
            (out / ("section61." + ext)).write_bytes(r.content)
        pdf = pymupdf.open(stream=raw["pdf"], filetype="pdf")
        text = "\n".join(p.get_text() for p in pdf)
        word = Document(io.BytesIO(raw["docx"]))
        assert (
            "Regulatory Database Review" in text
            and "UST" in text
            and "Professional reviewed" in text
        )
        assert (
            any(p.get_images() for p in pdf) and "Page 1 of" in text and len(pdf) >= 3
        )
        assert word.tables and any(
            cell.text == "0" for row in word.tables[0].rows for cell in row.cells
        )
        for n, page in enumerate(pdf):
            page.get_pixmap(matrix=pymupdf.Matrix(1, 1)).save(
                str(out / f"page-{n + 1}.png")
            )
        content = call("/reports/report-demo/content", method="GET", headers=pro)
        assert (
            content["fields"]["section_6_1.database_counts"]["revision_id"]
            == content["content"]["report.section_6_1.database_table"]["revision_id"]
        )
        capture = {
            "template": t,
            "form_fields": t["data"]["fields"],
            "mappings": mappings,
            "bindings": bindings,
            "proposals": accepted,
            "content": content,
            "export": export,
            "verification": {
                "synthetic": True,
                "provider": call("/session", method="GET").get(
                    "ai_provider", "see worker configuration"
                ),
                "real_temporal": True,
                "real_docx_pdf": True,
                "discussion_reused_extraction": True,
                "live_fliptype_integration": False,
            },
        }
        (out / "configuration-and-results.json").write_text(
            json.dumps(capture, indent=2) + "\n"
        )
        print(
            "Verified mapped counts + discussion, canonical form/content, professional edits, and real DOCX/PDF export"
        )
        return capture


if __name__ == "__main__":
    run(os.getenv("DEMO_TOKEN", ""), os.getenv("PROFESSIONAL_TOKEN", ""))
