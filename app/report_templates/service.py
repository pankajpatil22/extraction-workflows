"""Scoped configuration, immutable snapshots and revision-aware semantic changes."""

import re
from copy import deepcopy
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from jsonschema import validate
from ..db import Record, get_record, put
from ..security import access, GLOBAL_ORG
from ..domain import report, fact_fresh, audit, digest
from ..storage import storage
from .schemas import Template, MappingWrite

KINDS = {
    "report_template",
    "report_assignment",
    "report_component",
    "report_brand_asset",
    "output_mapping",
}
BASE_STYLE = {
    "font_family": "Arial",
    "font_size_pt": 11,
    "font_weight": "normal",
    "font_color": "#1F2937",
    "alignment": "left",
    "space_before_pt": 0,
    "space_after_pt": 6,
    "line_spacing": 1.15,
    "indent_pt": 0,
    "keep_with_next": False,
}
META_KEYS = {
    "report_title",
    "client_name",
    "site_name",
    "site_address",
    "report_date",
    "project_number",
    "prepared_by",
    "prepared_for",
    "organization_name",
}


def fetch(s, id, u, kind):
    r = get_record(s, id, kind)
    access(u, r)
    return r


def visible(s, kind, u):
    return s.scalars(
        select(Record)
        .where(Record.kind == kind, Record.org.in_([u.org, GLOBAL_ORG]))
        .order_by(Record.created)
    ).all()


def style_map(t):
    source = {x["style_id"]: x for x in t["styles"]}
    done = {}

    def resolve(key, trail=()):
        if key in trail:
            raise ValueError("Style inheritance cycle: " + key)
        if key not in source:
            raise ValueError("Unknown style " + key)
        if key not in done:
            row = source[key]
            base = (
                resolve(row["based_on"], trail + (key,))
                if row.get("based_on")
                else BASE_STYLE
            )
            done[key] = {
                **base,
                **{
                    k: v
                    for k, v in row.items()
                    if v is not None and k not in {"style_id", "based_on"}
                },
            }
        return done[key]

    for k in source:
        resolve(k)
    return done


def ordered_sections(rows):
    ordered = []

    def visit(parent):
        for row in rows:
            if row.get("parent_id") == parent:
                ordered.append(row)
                visit(row["section_id"])

    visit(None)
    return ordered


def section_numbers(sections):
    numbers = {}
    counters = {}

    def resolve(sec, trail=()):
        key = sec["section_id"]
        if key in numbers:
            return numbers[key]
        mode = sec.get("numbering", "manual")
        if mode != "automatic":
            numbers[key] = sec["display_number"] if mode == "manual" else ""
            return numbers[key]
        parent = sec.get("parent_id")
        prefix = ""
        if parent:
            ancestor = next(x for x in sections if x["section_id"] == parent)
            prefix = resolve(ancestor, trail + (key,))
        counters[parent] = counters.get(parent, 0) + 1
        numbers[key] = (prefix + "." if prefix else "") + str(counters[parent])
        return numbers[key]

    for sec in sections:
        resolve(sec)
    return numbers


def condition_visible(rule, values):
    if rule is None:
        return True
    if set(rule) - {"slot_id", "operator", "value"} or rule.get("operator") not in {
        "exists",
        "equals",
    }:
        raise ValueError("Unsupported component condition")
    value = values.get(rule["slot_id"])
    return (
        value is not None
        if rule["operator"] == "exists"
        else value == rule.get("value")
    )


def validate_template(s, t, org):
    t = Template.model_validate(t).model_dump()
    styles = style_map(t)

    def unique(rows, k):
        ids = [x[k] for x in rows]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate stable " + k)
        return set(ids)

    sections = unique(t["sections"], "section_id")
    slots = unique(t["slots"], "slot_id")
    unique(t["fields"], "field_id")
    if "body" not in styles:
        raise ValueError("A body style is required")
    parents = {x["section_id"]: x["parent_id"] for x in t["sections"]}
    for sec in t["sections"]:
        cur = sec["section_id"]
        seen = set()
        while cur:
            if cur in seen:
                raise ValueError("Section hierarchy cycle")
            if cur not in sections:
                raise ValueError("Missing parent section")
            seen.add(cur)
            cur = parents[cur]
        if sec["style_id"] not in styles:
            raise ValueError("Unknown heading style")
    for slot in t["slots"]:
        if slot["section_id"] not in sections:
            raise ValueError("Slot section does not exist")
        # JSON schemas are restricted; do not render arbitrary object/HTML content.
        if slot["value_type"] == "table" and not {"columns", "rows"}.issubset(
            slot["value_schema"].get("properties", {})
        ):
            raise ValueError("Table schema must declare columns and rows")
    for field in t["fields"]:
        target = next(
            (x for x in t["slots"] if x["slot_id"] == field["content_slot"]), None
        )
        if target is None or target["section_id"] != field["section_id"]:
            raise ValueError("Field references a missing or differently scoped slot")
        if field["default_value"] is not None:
            validate(field["default_value"], target["value_schema"])
    all_elements = []

    def asset(id):
        if not id:
            return
        a = get_record(s, id, "report_brand_asset")
        if a.org not in {org, GLOBAL_ORG}:
            raise ValueError("Brand asset outside template tenant")

    asset(t["branding"]["primary_logo_id"])
    asset(t["branding"]["secondary_logo_id"])
    for sec in t["sections"]:
        for el in sec["elements"]:
            all_elements.append(el)
            if el["style_id"] not in styles:
                raise ValueError("Element references unknown style")
            if el["kind"] == "slot" and (
                el["slot_id"] not in slots
                or next(x for x in t["slots"] if x["slot_id"] == el["slot_id"])[
                    "section_id"
                ]
                != sec["section_id"]
            ):
                raise ValueError("Missing slot or section mismatch")
            if el["kind"] == "image" and not el["asset_id"]:
                raise ValueError("Image needs an uploaded asset")
            asset(el.get("asset_id"))
            if el["kind"] == "component":
                comp = get_record(s, el["component_id"], "report_component")
                if comp.org not in {org, GLOBAL_ORG} or comp.status != "published":
                    raise ValueError("Select a published component within scope")
                if comp.data["element"]["kind"] == "component":
                    raise ValueError("Recursive components are unsupported")
                inner = deepcopy(comp.data["element"])
                inner["element_id"] = el["element_id"]
                temp = deepcopy(t)
                temp["sections"] = [{**sec, "elements": [inner]}]
                temp["sections"][0]["parent_id"] = None
                temp["slots"] = [
                    x for x in t["slots"] if x["section_id"] == sec["section_id"]
                ]
                temp["fields"] = []
                validate_template(s, temp, org)
            for placeholder in re.findall(r"{{\s*([^{}]+?)\s*}}", el["text"]):
                if placeholder not in META_KEYS:
                    raise ValueError("Unknown metadata placeholder: " + placeholder)
            remainder = re.sub(r"{{\s*([^{}]+?)\s*}}", "", el["text"])
            if "{{" in remainder or "}}" in remainder:
                raise ValueError("Malformed metadata placeholder")
            if el.get("condition"):
                condition_visible(el["condition"], {})
                if el["condition"].get("slot_id") not in slots:
                    raise ValueError("Condition refers to missing slot")
    unique(all_elements, "element_id")
    return t


def pointer(value, path):
    if path == "":
        return value
    if not path.startswith("/") or "~" in re.sub(r"~[01]", "", path):
        raise ValueError("Use an RFC6901 JSON Pointer")
    cur = value
    for token in path[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, list) and token.isdigit():
            cur = cur[int(token)]
        else:
            cur = cur[token]
    return cur


def schema_pointer(schema, path):
    if path and (not path.startswith("/") or "~" in re.sub(r"~[01]", "", path)):
        raise ValueError("Use an RFC6901 JSON Pointer")
    if path == "":
        return schema
    for token in path[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if schema.get("type") == "array":
            schema = schema.get("items", {})
        else:
            if token not in schema.get("properties", {}):
                raise ValueError("Source pointer not declared by output contract")
            schema = schema["properties"][token]
    return schema


def compatible(source, target):
    a = source.get("type")
    b = target.get("type")
    if a != b and not (a == "integer" and b == "number"):
        return False
    if b == "object":
        for k in target.get("required", []):
            if k not in source.get("required", []) or k not in source.get(
                "properties", {}
            ):
                return False
        if target.get("additionalProperties") is False and set(
            source.get("properties", {})
        ) - set(target.get("properties", {})):
            return False
        return all(
            compatible(source["properties"][k], v)
            for k, v in target.get("properties", {}).items()
            if k in source.get("properties", {})
        )
    if b == "array":
        return compatible(source.get("items", {}), target.get("items", {}))
    return True


def transform(value, rule):
    mode = rule["transform"]
    cfg = rule["options"]
    if mode == "identity":
        if cfg:
            raise ValueError("Identity has no options")
        return deepcopy(value)
    if mode == "format_string":
        if set(cfg) - {"prefix", "suffix"} or any(
            not isinstance(x, str) or len(x) > 200 for x in cfg.values()
        ):
            raise ValueError("Invalid string formatting options")
        if isinstance(value, (dict, list)):
            raise ValueError("Cannot format a table/object as text")
        return cfg.get("prefix", "") + str(value) + cfg.get("suffix", "")
    if mode == "format_date":
        if cfg.get("format", "iso") not in {"iso", "long", "short"} or set(cfg) - {
            "format"
        }:
            raise ValueError("Unsupported date format")
        day = datetime.strptime(value, "%Y-%m-%d")
        return day.strftime(
            {"iso": "%Y-%m-%d", "long": "%B %d, %Y", "short": "%m/%d/%Y"}[
                cfg.get("format", "iso")
            ]
        )
    if mode == "select_fields":
        if (
            set(cfg) != {"fields"}
            or not isinstance(cfg["fields"], list)
            or not all(isinstance(x, str) for x in cfg["fields"])
        ):
            raise ValueError("Select an explicit list of fields")
        return {k: value[k] for k in cfg["fields"]}
    if mode == "table_columns":
        if (
            set(cfg) != {"columns"}
            or not isinstance(cfg["columns"], dict)
            or not all(
                isinstance(k, str) and isinstance(v, str) and v
                for k, v in cfg["columns"].items()
            )
        ):
            raise ValueError("Supply an explicit column rename map")
        if set(cfg["columns"]) - set(value["columns"]) or len(
            set(cfg["columns"].values())
        ) != len(cfg["columns"]):
            raise ValueError("Unknown or ambiguous columns")
        return {
            **value,
            "columns": [cfg["columns"].get(c, c) for c in value["columns"]],
            "rows": [
                {
                    **r,
                    "counts": {
                        cfg["columns"].get(c, c): v for c, v in r["counts"].items()
                    },
                }
                for r in value["rows"]
            ],
        }
    raise ValueError("Unsupported registered transformation")


def validate_mapping(s, body, u):
    from integrations.fliptype.contracts import HANDLERS
    from ..domain import metadata

    body = MappingWrite.model_validate(body).model_dump()
    t = fetch(s, body["template_id"], u, "report_template")
    w = fetch(s, body["workflow_id"], u, "workflow")
    if t.status != "published" or w.status != "published":
        raise ValueError("Mapping requires published template and workflow versions")
    action = next(
        (
            a
            for a in metadata(s, "action", u.org)
            if a.data["action_id"] == body["action_id"]
            and a.data["application_key"] == body["application_key"]
        ),
        None,
    )
    if (
        action is None
        or w.data.get("output_contract") != action.data["output_contract"]
        or t.data["report_type"] != action.data["report_type"]
    ):
        raise ValueError("Action, workflow and template contracts disagree")
    schema = HANDLERS[action.data["result_handler_key"]]["schema"]
    used = set()
    kinds = set()
    for rule in body["rules"]:
        dest = destination(t.data, rule)
        source = schema_pointer(schema, rule["source_pointer"])
        if not rule["source_pointer"].startswith("/") and rule["source_pointer"] != "":
            raise ValueError("Use JSON Pointer")
        mode = rule["transform"]
        opt = rule["options"]
        if mode == "identity" and opt:
            raise ValueError("Identity has no options")
        if mode == "format_date" and source.get("type") != "string":
            raise ValueError("Date formatting requires an ISO date string")
        if mode in {"format_string", "format_date"}:
            if source.get("type") in {"object", "array"}:
                raise ValueError("Cannot coerce structured data to text")
            source = {"type": "string"}
            transform("2026-01-02" if mode == "format_date" else "example", rule)
        if mode == "select_fields":
            if source.get("type") != "object":
                raise ValueError("Select fields needs an object")
            if not isinstance(opt.get("fields"), list) or any(
                k not in source.get("properties", {}) for k in opt["fields"]
            ):
                raise ValueError("Selected fields are not declared by output contract")
            transform({k: None for k in source.get("properties", {})}, rule)
            source = {
                **source,
                "properties": {k: source["properties"][k] for k in opt["fields"]},
                "required": [
                    k for k in source.get("required", []) if k in opt["fields"]
                ],
            }
        if mode == "table_columns":
            if dest["value_type"] != "table":
                raise ValueError("Table transformation needs a table destination")
            transform({"columns": list(opt.get("columns", {})), "rows": []}, rule)
        if not compatible(source, dest["value_schema"]):
            raise ValueError(
                "Output schema is incompatible with destination "
                + rule["destination_id"]
            )
        sig = (rule["destination_type"], rule["destination_id"])
        if sig in used:
            raise ValueError("Duplicate destination mapping")
        used.add(sig)
        kinds.add(rule["destination_type"])
    expected = {
        "form": {"form_field"},
        "report": {"content_slot"},
        "both": {"form_field", "content_slot"},
    }[body["mode"]]
    if kinds != expected:
        raise ValueError("Destination mode disagrees with mapping targets")
    return {
        **body,
        "output_contract": action.data["output_contract"],
        "template_version": t.version,
        "workflow_version": w.version,
    }


def destination(t, rule):
    sid = rule["destination_id"]
    if rule["destination_type"] == "form_field":
        f = next((x for x in t["fields"] if x["field_id"] == sid), None)
        if f is None:
            raise ValueError("Destination field not found")
        sid = f["content_slot"]
    slot = next((x for x in t["slots"] if x["slot_id"] == sid), None)
    if slot is None:
        raise ValueError("Destination slot not found")
    return slot


def pin_mapping(s, r, b, w, u):
    id = b.data.get("output_mapping_id")
    if not id:
        return {}
    m = fetch(s, id, u, "output_mapping")
    if (
        m.status != "published"
        or m.data["workflow_id"] != w.id
        or m.data["action_id"] != b.data["action_id"]
    ):
        raise ValueError("Binding output mapping is incompatible")
    if r.data.get("report_template_id") != m.data["template_id"]:
        raise HTTPException(
            409,
            "Report template differs from binding output mapping; explicitly assign a compatible template",
        )
    t = fetch(s, m.data["template_id"], u, "report_template")
    return {
        "output_mapping_id": m.id,
        "output_mapping_version": m.version,
        "report_template_id": t.id,
        "report_template_version": t.version,
    }


def propose(s, result, e):
    if not e.data.get("output_mapping_id"):
        return None
    mapping = get_record(s, e.data["output_mapping_id"], "output_mapping")
    t = get_record(s, e.data["report_template_id"], "report_template")
    changes = {}
    targets = []
    for rule in mapping.data["rules"]:
        slot = destination(t.data, rule)
        try:
            v = transform(pointer(result.data["output"], rule["source_pointer"]), rule)
        except (KeyError, IndexError):
            if rule["missing_behavior"] == "skip":
                continue
            raise ValueError(
                "Required workflow output is absent: " + rule["source_pointer"]
            ) from None
        validate_value(s, t, slot, v, org=e.org)
        sid = slot["slot_id"]
        if sid in changes and changes[sid] != v:
            raise ValueError(
                "Form and content mappings conflict for the same canonical slot"
            )
        changes[sid] = v
        targets.append(
            {
                "slot_id": sid,
                "destination_type": rule["destination_type"],
                "destination_id": rule["destination_id"],
            }
        )
    if not changes:
        raise ValueError("Mapping produced no changes")
    return put(
        s,
        kind="report_proposal",
        org=e.org,
        project=e.project,
        report=e.report,
        key=result.id,
        status="proposed",
        data={
            "execution_id": e.id,
            "result_id": result.id,
            "template_id": t.id,
            "mapping_id": mapping.id,
            "expected_revision": e.data["report_revision"],
            "changes": changes,
            "targets": targets,
            "input_fact_ids": result.data["input_fact_ids"],
            "creator": e.data["actor"],
        },
    )


def validate_value(s, t, slot, value, org=None):
    validate(value, slot["value_schema"])
    if slot["value_type"] == "rich_text":
        if not isinstance(value, list) or any(
            not isinstance(p, dict)
            or set(p) != {"text"}
            or not isinstance(p["text"], str)
            for p in value
        ):
            raise ValueError("Rich text supports normalized text paragraphs only")
    if slot["value_type"] == "date":
        datetime.strptime(value, "%Y-%m-%d")
    if slot["value_type"] == "image":
        if not isinstance(value, dict) or set(value) != {"asset_id"}:
            raise ValueError("Image values require a registered asset reference")
        a = get_record(s, value["asset_id"], "report_brand_asset")
        if a.org not in {org or t.org, GLOBAL_ORG}:
            raise ValueError("Image outside report tenant")
    if len(str(value)) > 100000:
        raise ValueError("Value exceeds content size limit")


def accepted_values(r):
    return {k: v["value"] for k, v in r.data.get("content", {}).items()}


def commit_values(s, r, t, changes, u, reason, proposal=None):
    if r.data.get("issued"):
        raise HTTPException(
            409, "Issued reports are immutable; create a new authorized report revision"
        )
    content = deepcopy(r.data.get("content", {}))
    revision = r.data["revision"] + 1
    for sid, value in changes.items():
        slot = next((x for x in t.data["slots"] if x["slot_id"] == sid), None)
        if slot is None:
            raise ValueError("Unknown stable content slot")
        validate_value(s, t, slot, value, org=r.org)
        section = next(
            x for x in t.data["sections"] if x["section_id"] == slot["section_id"]
        )
        if (proposal is None or value != proposal.data["changes"].get(sid)) and (
            not slot["editable"] or not section["editable"]
        ):
            raise HTTPException(403, "Content is locked by template policy")
        rec = put(
            s,
            kind="report_content_revision",
            org=r.org,
            project=r.project,
            report=r.report,
            key=sid,
            version=revision,
            status="accepted",
            data={
                "slot_id": sid,
                "value": value,
                "original_generated_value": proposal.data["changes"].get(sid)
                if proposal
                else None,
                "previous_revision_id": content.get(sid, {}).get("revision_id"),
                "proposal_id": proposal.id if proposal else None,
                "result_id": proposal.data["result_id"] if proposal else None,
                "input_fact_ids": proposal.data["input_fact_ids"]
                if proposal
                else content.get(sid, {}).get("input_fact_ids", []),
                "actor": u.sub,
                "reason": reason,
                "template_id": t.id,
                "origin": "professional_edited"
                if not proposal or value != proposal.data["changes"].get(sid)
                else "workflow_accepted",
            },
        )
        content[sid] = {
            "value": value,
            "revision_id": rec.id,
            "input_fact_ids": rec.data["input_fact_ids"],
            "origin": rec.data["origin"],
        }
    r.data = {**r.data, "revision": revision, "content": content}
    if proposal:
        result = get_record(s, proposal.data["result_id"], "result")
        result.status = "applied"
        result.data = {
            **result.data,
            "acceptance_state": "accepted",
            "application_state": "applied_to_integration_demo",
        }
        r.data = {
            **r.data,
            "accepted_results": {
                **r.data.get("accepted_results", {}),
                result.data["action_id"]: result.id,
            },
        }
    return r


def compose(s, r, t, preview=False, metadata=None):
    values = accepted_values(r)
    styles = style_map(t.data)
    meta = {
        **r.data.get("report_metadata", {}),
        **(metadata or {}),
        "organization_name": t.data["branding"]["display_name"],
        "report_title": r.data.get("title", t.data["name"]),
    }
    blocks = []
    missing = []
    assets = {}

    def add_asset(id):
        if id:
            a = get_record(s, id, "report_brand_asset")
            if a.org not in {r.org, GLOBAL_ORG}:
                raise ValueError("Asset outside report organization")
            assets[id] = {
                "storage_key": a.data["storage_key"],
                "version": a.version,
                "format": a.data["format"],
            }

    for id in [
        t.data["branding"]["primary_logo_id"],
        t.data["branding"]["secondary_logo_id"],
    ]:
        add_asset(id)

    def text(raw):
        def replace(m):
            key = m.group(1).strip()
            v = meta.get(key)
            if v is None or v == "":
                missing.append("metadata." + key)
                return "[Missing " + key + "]"
            return str(v)

        out = re.sub(r"{{\s*([^{}]+?)\s*}}", replace, raw)
        if "{{" in out or "}}" in out:
            raise ValueError("Unresolved malformed placeholder")
        return out

    sections = {x["section_id"]: x for x in t.data["sections"]}
    numbers = section_numbers(t.data["sections"])

    def enabled(sec):
        return sec["enabled"] and (
            not sec["parent_id"] or enabled(sections[sec["parent_id"]])
        )

    for sec in ordered_sections(t.data["sections"]):
        if not enabled(sec):
            continue
        blocks.append(
            {
                "kind": "heading",
                "text": (
                    " ".join([numbers[sec["section_id"]], sec["heading"]])
                ).strip(),
                "style": styles[sec["style_id"]],
                "level": sec["heading_level"],
                "toc": sec["include_in_toc"],
                "page_break_before": sec["page_break_before"],
                "section_id": sec["section_id"],
            }
        )
        for element in sec["elements"]:
            el = deepcopy(element)
            if not condition_visible(el.get("condition"), values):
                continue
            if el["kind"] == "component":
                el = {
                    **get_record(s, el["component_id"], "report_component").data[
                        "element"
                    ],
                    "element_id": el["element_id"],
                }
            style = {
                **styles[el["style_id"]],
                **{
                    k: v
                    for k, v in (el.get("overrides") or {}).items()
                    if v is not None and k not in {"style_id", "based_on"}
                },
            }
            block = {**el, "style": style, "section_id": sec["section_id"]}
            if el["kind"] == "slot":
                slot = next(x for x in t.data["slots"] if x["slot_id"] == el["slot_id"])
                value = values.get(slot["slot_id"])
                block.update(
                    value=value, value_type=slot["value_type"], label=slot["label"]
                )
                if value is None and slot["required"]:
                    missing.append(slot["slot_id"])
                if value is not None:
                    validate_value(s, t, slot, value, org=r.org)
                    if slot["value_type"] == "image":
                        add_asset(value["asset_id"])
                    for fid in (
                        r.data.get("content", {})
                        .get(slot["slot_id"], {})
                        .get("input_fact_ids", [])
                    ):
                        if not fact_fresh(s, get_record(s, fid, "fact")):
                            missing.append("stale evidence for " + slot["slot_id"])
            else:
                block["text"] = text(el["text"])
            if el["kind"] == "logo":
                block["asset_id"] = (
                    el["asset_id"] or t.data["branding"]["primary_logo_id"]
                )
            add_asset(block.get("asset_id"))
            blocks.append(block)
    if missing and not preview:
        raise ValueError("Report is incomplete: " + ", ".join(dict.fromkeys(missing)))
    return {
        "template_id": t.id,
        "template_version": t.version,
        "report_revision": r.data["revision"],
        "report_id": r.report,
        "organization_id": r.org,
        "page": t.data["page"],
        "branding": t.data["branding"],
        "styles": styles,
        "blocks": blocks,
        "assets": assets,
        "warnings": list(dict.fromkeys(missing)),
        "preview": preview,
        "title": meta["report_title"],
    }
