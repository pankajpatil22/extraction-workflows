"""New registered document/evidence operations using existing scoped artifacts."""

import json
from sqlalchemy import select
from jsonschema import validate
from temporalio import activity
from .db import Record, put, get_record
from .storage import storage
from .errors import EvidenceValidationError
from .domain import digest, fact_fresh
from integrations.fliptype.contracts import HANDLERS


def table_values(body, schema):
    headers = schema["headers"]
    delimiter = schema.get("delimiter", "|")
    rows = []
    located = False
    missing = []
    excel_headers = {}
    normalized = lambda values: [" ".join(str(v or "").split()) for v in values]

    def add(cells, location, evidence):
        if len(cells) != len(headers):
            raise EvidenceValidationError(
                "Count table has an incomplete row; correct extraction configuration or source"
            )
        counts = {}
        for heading, value in zip(headers[1:], cells[1:]):
            raw = "" if value is None else str(value).strip()
            if raw.isdecimal():
                counts[heading] = int(raw)
            elif raw.lower() in {"", "?", "unknown", "unreadable", "n/a", "—", "-"}:
                counts[heading] = None
                missing.append(f"{cells[0]} / {heading}: {raw or 'missing'}")
            else:
                raise EvidenceValidationError(
                    "A count is not a non-negative integer or explicitly missing value"
                )
        if not str(cells[0] or "").strip():
            raise EvidenceValidationError("Database name is missing")
        rows.append(
            {
                "database": str(cells[0]).strip(),
                "counts": counts,
                "location": location,
                "evidence": evidence,
            }
        )

    for unit_index, unit in enumerate(body["pages"]):
        base = {
            **{
                k: v
                for k, v in unit.items()
                if k in {"page", "sheet", "row", "paragraph", "table"}
            },
            "unit": unit_index,
        }
        native = False
        for table_index, table in enumerate(
            unit.get("tables", []) if isinstance(unit.get("tables", []), list) else []
        ):
            if not isinstance(table, dict):
                continue
            active = False
            for row_index, cells in enumerate(table.get("rows", [])):
                if normalized(cells) == normalized(headers):
                    active = True
                    located = True
                    native = True
                    continue
                if active:
                    add(
                        cells,
                        {
                            **base,
                            "table": table_index,
                            "table_row": row_index,
                            "bbox": table.get("bbox"),
                        },
                        delimiter.join(str(v or "") for v in cells),
                    )
        if native:
            continue
        if unit.get("sheet") and unit.get("cells"):
            cells = [cell["value"] for cell in unit["cells"]]
            if normalized(cells) == normalized(headers):
                excel_headers[unit["sheet"]] = True
                located = True
            elif excel_headers.get(unit["sheet"]):
                add(
                    cells,
                    {**base, "cells": [c["cell"] for c in unit["cells"]]},
                    unit["text"],
                )
            continue
        active = False
        for line_number, line in enumerate(unit["text"].splitlines()):
            cells = [v.strip() for v in line.split(delimiter)]
            if normalized(cells) == normalized(headers):
                active = True
                located = True
                continue
            if active and delimiter in line:
                add(cells, {**base, "line": line_number}, line)
    if not located or not rows:
        raise EvidenceValidationError(
            "Configured table headings/rows were not found; no facts were fabricated"
        )
    return {
        "columns": headers[1:],
        "rows": rows,
        "missing_data": missing,
        "qa_flags": ["Incomplete count coverage; professional verification required"]
        if missing
        else [],
    }


def check_sources(s, e):
    for source in e.data.get("source_snapshot", []):
        d = get_record(s, source["document_id"], "document")
        if (
            (
                source.get("purpose") is not None
                and d.data.get("purpose", "evidence") != source["purpose"]
            )
            or d.status == "superseded"
            or d.data.get("superseded_by")
            or d.version != source["version"]
            or d.data["checksum"] != source["checksum"]
        ):
            raise EvidenceValidationError(
                "Pinned source is stale; start a new reviewed execution"
            )


def decorate_result(s, e, r):
    handler = HANDLERS[e.data["result_handler_key"]]
    output = r.data["output"]
    validate(output, handler["schema"])
    if handler["field"] == "factual_discussion":
        import re

        if re.search(
            r"\b(?:REC|CREC|HREC)\b|recognized environmental condition|property[- ]risk conclusion",
            output["narrative"],
            re.I,
        ):
            raise EvidenceValidationError(
                "Counts-only drafting cannot produce environmental classifications"
            )
    check_sources(s, e)
    for id in r.data["input_fact_ids"]:
        f = get_record(s, id, "fact")
        if not fact_fresh(s, f):
            raise EvidenceValidationError("Result depends on stale evidence")
    r.status = "proposed"
    r.data = {
        **r.data,
        "action_id": e.data["action_id"],
        "binding_id": e.data["binding_id"],
        "binding_revision": e.data["binding_revision"],
        "output_contract": e.data["output_contract"],
        "result_handler_key": e.data["result_handler_key"],
        "section_id": e.data["section_id"],
        "source_snapshot": e.data.get("source_snapshot", []),
        "expected_report_revision": e.data["report_revision"],
        "report_id": e.report,
        "generation_state": "completed",
        "acceptance_state": "not_accepted",
        "application_state": "not_applied",
        "test_execution": e.data.get("test_execution", False),
        "evidence_snapshot_id": e.data.get("evidence_snapshot_id"),
    }

    from .report_templates.service import propose
    propose(s,r,e)


def run(s, e, node, args):
    from .activities import scoped, run_operation

    t, cfg = node["type"], node["config"]
    kw = dict(org=e.org, project=e.project, report=e.report)
    operation = e.id + ":" + node["id"]
    if t == "document.resolve_source":
        check_sources(s, e)
        ids = [v["document_id"] for v in e.data.get("source_snapshot", [])]
        return {"document_id": ids[0] if len(ids) == 1 else "", "document_ids": ids}
    if t == "document.ensure_extraction":
        d = scoped(s, args["document_id"], e, "document")
        check_sources(s, e)
        cache = "cache:" + digest(
            {
                "document_id": d.id,
                "version": d.version,
                "checksum": d.data["checksum"],
                "extractor": d.data["format"] + "@1.0.0",
                "configuration": {},
            }
        )
        old = s.scalars(
            select(Record)
            .where(
                Record.kind == "extraction",
                Record.org == e.org,
                Record.project == e.project,
                Record.report == e.report,
                Record.key == cache,
            )
            .order_by(Record.version.desc())
        ).first()
        if old and not cfg.get("force_reprocess"):
            return {"extraction_id": old.id, "page_count": old.data["page_count"]}
        kind = {
            "pdf": "document.extract_pdf",
            "docx": "document.extract_docx",
            "xlsx": "document.extract_excel",
        }[d.data["format"]]
        output = run_operation(s, e, {**node, "type": kind, "config": {}}, args)
        x = get_record(s, output["extraction_id"], "extraction")
        x.key = cache
        x.version = old.version + 1 if old else 1
        x.data = {
            **x.data,
            "document_version": d.version,
            "extractor_version": "1.0.0",
            "configuration": {},
            "reprocessed": bool(old),
            "previous_extraction_id": old.id if old else None,
        }
        return output
    if t == "facts.extract_table":
        x = scoped(s, args["extraction_id"], e, "extraction")
        if x.status != "completed":
            raise EvidenceValidationError(
                "Extraction incomplete; OCR or source correction is required"
            )
        schema = get_record(s, cfg["schema_id"], "extraction_schema")
        if schema.org not in {e.org, "__global__"}:
            raise EvidenceValidationError("Extraction schema scope mismatch")
        cache = digest(
            {
                "extraction_id": x.id,
                "schema_id": schema.id,
                "schema_version": schema.version,
                "schema": schema.data,
                "method": "structured-table-v1",
            }
        )
        old = s.scalar(
            select(Record).where(
                Record.kind == "fact_cache",
                Record.org == e.org,
                Record.project == e.project,
                Record.report == e.report,
                Record.key == cache,
            )
        )
        if old and all(
            fact_fresh(s, get_record(s, id, "fact")) for id in old.data["fact_ids"]
        ):
            return {"fact_ids": old.data["fact_ids"]}
        value = table_values(json.loads(storage.read(x.data["artifact"])), schema.data)
        from integrations.fliptype.contracts import COUNTS_VALUE

        validate(value, COUNTS_VALUE)
        d = get_record(s, x.data["document_id"], "document")
        f = put(
            s,
            kind="fact",
            key=operation,
            status="pending",
            data={
                "field": schema.data["field"],
                "value": value,
                "document_id": d.id,
                "document_version": d.version,
                "filename": d.data.get("filename", ""),
                "extraction_id": x.id,
                "extraction_version": x.version,
                "schema_id": schema.id,
                "schema_version": schema.version,
                "location": {"rows": [r["location"] for r in value["rows"]]},
                "evidence": "\n".join(r["evidence"] for r in value["rows"]),
                "method": "configured_table",
                "uncertainty": "requires_professional_review",
                "labels": [],
            },
            **kw,
        )
        pointer = put(
            s,
            kind="fact_cache",
            key=cache,
            data={"fact_ids": [f.id], "extraction_id": x.id, "schema_id": schema.id},
            **kw,
        )
        pointer.data = {
            "fact_ids": [f.id],
            "extraction_id": x.id,
            "schema_id": schema.id,
        }
        return {"fact_ids": [f.id]}
    if t == "output.save_facts":
        check_sources(s, e)
        if e.data.get("protocol") == 2 and not set(args["fact_ids"]).issubset(
            set(e.data.get("reviewed_fact_ids", []))
        ):
            raise EvidenceValidationError(
                "Save only fact revisions approved by this execution review"
            )
        facts = [scoped(s, id, e, "fact") for id in args["fact_ids"]]
        if (
            len(facts) != 1
            or facts[0].status != "approved"
            or not fact_fresh(s, facts[0])
        ):
            raise EvidenceValidationError(
                "One current, professionally approved structured count fact is required"
            )
        value = facts[0].data["value"]
        output = {
            "counts": value,
            "evidence_ids": [f.id for f in facts],
            "draft": False,
            "missing_data": value["missing_data"],
            "qa_flags": value["qa_flags"],
        }
        r = put(
            s,
            kind="result",
            key=operation,
            status="proposed",
            data={
                "execution_id": e.id,
                "output": output,
                "input_fact_ids": [f.id for f in facts],
                "validation": "schema_and_citations_valid",
                "review_state": "approved",
            },
            **kw,
        )
        decorate_result(s, e, r)
        return {"result_id": r.id}
    if t == "document.prepare_pages":
        import pymupdf

        d = scoped(s, args["document_id"], e, "document")
        if d.data["format"] != "pdf":
            raise EvidenceValidationError(
                "Page images require a PDF; DOCX pages are not invented"
            )
        images = {}
        with pymupdf.open(
            stream=storage.read(d.data["storage_key"]), filetype="pdf"
        ) as doc:
            for page_number in cfg["pages"]:
                if not 1 <= page_number <= len(doc):
                    raise EvidenceValidationError("Page index outside document")
                p = doc[page_number - 1]
                scale = min(1.5, 4096 / max(p.rect.width, p.rect.height))
                key = f"{e.org}/{d.id}-v{d.version}-page{page_number}.png"
                storage.write(
                    key,
                    p.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png"),
                )
                images[str(page_number)] = key
                activity.heartbeat("prepared page")
        r = put(
            s,
            kind="page_images",
            key=operation,
            data={
                "document_id": d.id,
                "document_version": d.version,
                "images": images,
                "coordinate_convention": "normalized top-left, x-right y-down",
            },
            **kw,
        )
        return {"pages_reference": r.id}
    raise EvidenceValidationError("Unsupported registered extension")
