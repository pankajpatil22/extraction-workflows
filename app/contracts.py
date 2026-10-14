from typing import Any, Literal
import re
from pydantic import BaseModel, Field, ConfigDict
from jsonschema import Draft202012Validator

TYPES = ["document.load", "document.extract_pdf", "document.extract_docx", "document.extract_excel", "facts.extract", "facts.assign_labels", "control.wait_for_review", "facts.resolve_labels", "ai.execute_prompt", "ai.validate_output", "output.save_result"]

class Node(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    type: str
    version: Literal["1.0.0"] = "1.0.0"
    config: dict[str, Any] = {}
    inputs: dict[str, str] = {} # target port -> input.document_id or steps.node.port

class Connection(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    source: str = Field(alias="from")
    to: str

class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow_key: str = Field(min_length=1, max_length=100)
    name: str
    version: int = Field(ge=1)
    trigger: Literal["manual", "schedule"] = "manual"
    input_schema: dict = {"type": "object", "properties": {"document_id": {"type": "string"}}, "required": ["document_id"], "additionalProperties": False}
    activities: list[Node] = Field(min_length=1, max_length=50)
    connections: list[Connection]
    outputs: dict[str, str] = {}

PORTS = {
    "document.load": ({"document_id": "string"}, {"document_id": "string"}),
    "document.extract_pdf": ({"document_id": "string"}, {"extraction_id": "string", "page_count": "integer"}),
    "document.extract_docx": ({"document_id": "string"}, {"extraction_id": "string", "page_count": "integer"}),
    "document.extract_excel": ({"document_id": "string"}, {"extraction_id": "string", "page_count": "integer"}),
    "facts.extract": ({"extraction_id": "string"}, {"fact_ids": "array"}),
    "facts.assign_labels": ({"fact_ids": "array"}, {"fact_ids": "array"}),
    "control.wait_for_review": ({"fact_ids": "array"}, {"review_id": "string"}),
    "facts.resolve_labels": ({}, {"resolution_id": "string"}),
    "ai.execute_prompt": ({"resolution_id": "string"}, {"prompt_execution_id": "string"}),
    "ai.validate_output": ({"prompt_execution_id": "string"}, {"prompt_execution_id": "string"}),
    "output.save_result": ({"prompt_execution_id": "string"}, {"result_id": "string"}),
}
CONFIGS = {
    "facts.extract": {"type": "object", "properties": {"method": {"enum": ["rule", "ai"]}, "fields": {"type": "array", "minItems": 1, "items": {"type": "object", "properties": {"name": {"type": "string"}, "type": {"enum": ["string", "integer", "number", "array", "boolean"]}, "pattern": {"type": "string", "maxLength": 500}, "required": {"type": "boolean"}}, "required": ["name", "type"], "additionalProperties": False}}}, "required": ["fields"], "additionalProperties": False},
    "facts.assign_labels": {"type": "object", "properties": {"mappings": {"type": "array", "items": {"type": "object", "properties": {"source_field": {"type": "string"}, "target_label": {"type": "string"}, "target_version": {"type": "integer", "minimum": 1}}, "required": ["source_field", "target_label"], "additionalProperties": False}}}, "required": ["mappings"], "additionalProperties": False},
    "facts.resolve_labels": {"type": "object", "properties": {"labels": {"type": "array", "items": {"type": "string"}}, "resolution_policy": {"enum": ["approved_only", "latest_approved", "include_pending", "require_review"]}}, "required": ["labels"], "additionalProperties": False},
    "ai.execute_prompt": {"type": "object", "properties": {"prompt_id": {"type": "string"}}, "required": ["prompt_id"], "additionalProperties": False},
}

def registry():
    return [{"type": t, "version": "1.0.0", "display_name": t.replace(".", " / "), "category": t.split(".")[0], "description": f"Registered {t} operation", "inputs": {k: {"type": v, "required": True} for k,v in PORTS[t][0].items()}, "outputs": {k: {"type": v} for k,v in PORTS[t][1].items()}, "configuration_schema": CONFIGS.get(t, {"type": "object", "additionalProperties": False}), "supports_retry": True} for t in TYPES]

def reference_type(ref, prior, input_schema):
    p = ref.split(".")
    if len(p) == 2 and p[0] == "input" and p[1] in input_schema.get("properties", {}):
        return input_schema["properties"][p[1]].get("type")
    if len(p) == 3 and p[0] == "steps" and p[1] in prior:
        return PORTS[prior[p[1]].type][1].get(p[2])
    raise ValueError(f"Invalid or forward reference: {ref}")

def compile_definition(data):
    d = Definition.model_validate(data)
    Draft202012Validator.check_schema(d.input_schema)
    if d.input_schema.get("type") != "object":
        raise ValueError("Workflow inputs must be an object")
    ids = [n.id for n in d.activities]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate node IDs")
    expected = list(zip(ids, ids[1:]))
    if [(c.source, c.to) for c in d.connections] != expected:
        raise ValueError("v1 supports only an ordered sequential chain; branches/cycles are unsupported")
    prior = {}
    for n in d.activities:
        if n.type not in TYPES:
            raise ValueError("Activity type is not allowlisted")
        Draft202012Validator(CONFIGS.get(n.type, {"type": "object", "additionalProperties": False})).validate(n.config)
        if set(n.inputs) != set(PORTS[n.type][0]):
            raise ValueError(f"Required typed inputs for {n.id}: {list(PORTS[n.type][0])}")
        for port, ref in n.inputs.items():
            if reference_type(ref, prior, d.input_schema) != PORTS[n.type][0][port]:
                raise ValueError(f"Input type mismatch: {n.id}.{port}")
        if n.type == "facts.extract":
            for f in n.config["fields"]:
                if n.config.get("method", "rule") == "rule":
                    if not f.get("pattern"):
                        raise ValueError("Rule extraction requires patterns with one capture group")
                    import regex
                    if regex.compile(f["pattern"]).groups != 1:
                        raise ValueError("Rule pattern must contain exactly one capture group")
        prior[n.id] = n
    for ref in d.outputs.values():
        reference_type(ref, prior, d.input_schema)
    return d.model_dump(by_alias=True)

PLACEHOLDER = re.compile(r"{{\s*facts\.([a-zA-Z0-9_.-]+)\s*}}")

def validate_template(template, labels):
    refs = set(PLACEHOLDER.findall(template))
    if refs - set(labels) or "{{" in PLACEHOLDER.sub("", template) or "}}" in PLACEHOLDER.sub("", template):
        raise ValueError("Only declared facts.label placeholders are supported")
    return refs

def render(template, labels, facts, missing_policy="fail"):
    validate_template(template, labels)
    def replace(m):
        f = facts.get(m[1])
        if f is None:
            if missing_policy == "unknown":
                return "[UNKNOWN: source evidence unavailable]"
            raise ValueError(f"Missing required label: {m[1]}")
        import json
        return json.dumps({"value": f["value"], "status": f["status"], "fact_ids": f["fact_ids"]}, ensure_ascii=False)
    return PLACEHOLDER.sub(replace, template)
