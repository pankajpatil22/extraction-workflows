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
    position: dict[str, float] = {}

class Connection(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    source: str = Field(alias="from")
    to: str
    when: bool | None = None

class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1, 2] = 1
    input_contract: str | None = None
    output_contract: str | None = None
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
    "facts.assign_labels": {"type": "object", "properties": {"mappings": {"type": "array", "items": {"type": "object", "properties": {"source_field": {"type": "string"}, "target_label": {"type": "string"}, "target_version": {"type": "integer", "minimum": 1}, "target_label_id": {"type":"string"}}, "required": ["source_field", "target_label"], "additionalProperties": False}}}, "required": ["mappings"], "additionalProperties": False},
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
    validate_json_schema(d.input_schema)
    if d.input_schema.get("type") != "object":
        raise ValueError("Workflow inputs must be an object")
    ids = [n.id for n in d.activities]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate node IDs")
    expected = list(zip(ids, ids[1:]))
    if d.schema_version == 1 and [(c.source, c.to) for c in d.connections] != expected:
        raise ValueError("v1 supports only an ordered sequential chain; branches/cycles are unsupported")
    dominators = validate_graph(d) if d.schema_version == 2 else None
    prior = {}
    for n in d.activities:
        if n.type not in TYPES:
            raise ValueError("Activity type is not allowlisted")
        try:
            Draft202012Validator(CONFIGS.get(n.type, {"type": "object", "additionalProperties": False})).validate(n.config)
        except Exception as exc:
            raise ValueError(f"Node {n.id}: incomplete or invalid configuration ({getattr(exc, 'message', 'schema mismatch')})") from None
        if set(n.inputs) != set(PORTS[n.type][0]):
            raise ValueError(f"Required typed inputs for {n.id}: {list(PORTS[n.type][0])}")
        for port, ref in n.inputs.items():
            if dominators is not None and ref.startswith("steps.") and ref.split('.')[1] not in dominators[n.id]:
                raise ValueError(f"Node {n.id}: mapping {port} depends on a branch that may not execute")
            if PORTS[n.type][0][port] != 'any' and reference_type(ref, prior, d.input_schema) != PORTS[n.type][0][port]:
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
    if dominators is not None:
        terminal = next(n.id for n in d.activities if not any(c.source == n.id for c in d.connections))
        for ref in d.outputs.values():
            if ref.startswith('steps.') and ref.split('.')[1] not in dominators[terminal] | {terminal}:
                raise ValueError('Workflow output is not available on every branch')
    result = d.model_dump(by_alias=True)
    if d.schema_version == 1:
        for key in ['schema_version', 'input_contract', 'output_contract']: result.pop(key, None)
        for n in result['activities']: n.pop('position', None)
        for c in result['connections']: c.pop('when', None)
    return result

PLACEHOLDER = re.compile(r"{{\s*facts\.([a-zA-Z0-9_.-]+)\s*}}")

def validate_template(template, labels):
    refs = set(PLACEHOLDER.findall(template))
    if refs - set(labels) or "{{" in PLACEHOLDER.sub("", template) or "}}" in PLACEHOLDER.sub("", template):
        raise ValueError("Only declared facts.label placeholders are supported")
    return refs

def render(template, labels, facts, missing_policy="fail", optional_labels=None):
    validate_template(template, labels)
    def replace(m):
        f = facts.get(m[1])
        if f is None:
            if missing_policy == "unknown" or m[1] in (optional_labels or []):
                return "[UNKNOWN: source evidence unavailable]"
            raise ValueError(f"Missing required label: {m[1]}")
        import json
        return json.dumps({"value": f["value"], "status": f["status"], "fact_ids": f["fact_ids"]}, ensure_ascii=False)
    return PLACEHOLDER.sub(replace, template)


# Schema v2 extends the existing interpreter; it does not introduce a second engine.
NEW_PORTS = {
    'document.resolve_source': ({}, {'document_id': 'string', 'document_ids': 'array'}),
    'document.ensure_extraction': ({'document_id':'string'}, {'extraction_id':'string','page_count':'integer'}),
    'document.prepare_pages': ({'document_id':'string'}, {'pages_reference':'string'}),
    'facts.extract_table': ({'extraction_id':'string'}, {'fact_ids':'array'}),
    'output.save_facts': ({'fact_ids':'array'}, {'result_id':'string'}),
    'control.condition': ({'value':'any'}, {'matched':'boolean'}),
}
PORTS.update(NEW_PORTS)
TYPES.extend(NEW_PORTS)
PORTS['control.wait_for_review'][1]['fact_ids'] = 'array'
CONFIGS.update({
    'document.resolve_source': {'type':'object','properties':{},'additionalProperties':False},
    'document.ensure_extraction': {'type':'object','properties':{'force_reprocess':{'type':'boolean'}},'additionalProperties':False},
    'document.prepare_pages': {'type':'object','properties':{'pages':{'type':'array','items':{'type':'integer','minimum':1},'minItems':1,'maxItems':10}},'required':['pages'],'additionalProperties':False},
    'facts.extract_table': {'type':'object','properties':{'schema_id':{'type':'string'}},'required':['schema_id'],'additionalProperties':False},
    'control.condition': {'type':'object','properties':{'operator':{'enum':['exists','equals','is_true']},'expected':{}},'required':['operator'],'additionalProperties':False},
    'control.wait_for_review': {'type':'object','properties':{'deadline_seconds':{'type':'integer','minimum':1,'maximum':2592000}},'additionalProperties':False},
})


def validate_graph(d):
    nodes = {n.id:n for n in d.activities}
    predecessors = {id:[] for id in nodes}
    outgoing = {id:[] for id in nodes}
    for c in d.connections:
        if c.source not in nodes or c.to not in nodes:
            raise ValueError('Execution edge references a missing node')
        outgoing[c.source].append(c)
        predecessors[c.to].append(c.source)
    roots = [id for id in nodes if not predecessors[id]]
    ends = [id for id in nodes if not outgoing[id]]
    if len(roots)!=1 or len(ends)!=1:
        raise ValueError('The graph needs one entry and one terminal output node; parallel roots/ends are unsupported')
    seen, active, order = set(), set(), []
    def visit(id):
        if id in active: raise ValueError(f'Node {id}: cycles are unsupported')
        if id in seen: return
        active.add(id)
        edges=outgoing[id]
        if nodes[id].type=='control.condition':
            if len(edges)!=2 or {c.when for c in edges}!={True,False}:
                raise ValueError(f'Node {id}: a condition needs exactly one true and one false execution edge')
        elif len(edges)>1 or any(c.when is not None for c in edges):
            raise ValueError(f'Node {id}: parallel execution or conditional edges on a non-condition node are unsupported')
        for c in edges: visit(c.to)
        active.remove(id); seen.add(id); order.append(id)
    visit(roots[0])
    if seen != set(nodes): raise ValueError('The graph contains unreachable nodes')
    order.reverse()
    # Stable topological order, independent of editor node ordering.
    d.activities = [nodes[id] for id in order]
    dominators = {}
    for id in order:
        parents=predecessors[id]
        dominators[id] = set.intersection(*(dominators[p] | {p} for p in parents)) if parents else set()
    return dominators


def validate_json_schema(schema):
    """Configuration schemas may reference local definitions, never network resources."""
    def inspect(value):
        if isinstance(value,dict):
            for key,item in value.items():
                if key in {'$ref','$dynamicRef'} and (not isinstance(item,str) or not item.startswith('#')):
                    raise ValueError('JSON schemas must use local references; remote schema retrieval is not supported')
                inspect(item)
        elif isinstance(value,list):
            for item in value:inspect(item)
    inspect(schema)
    Draft202012Validator.check_schema(schema)

# Report rendering uses the existing registered runner and reference-only ports.
from .report_templates.activities import REPORT_PORTS
PORTS.update(REPORT_PORTS)
TYPES.extend(REPORT_PORTS)
