import json
from pathlib import Path
import pymupdf

ROOT = Path(__file__).resolve().parents[1] / 'examples'
SCHEMA = {"type": "object", "properties": {"narrative": {"type": "string"}, "claims": {"type": "array", "items": {"type": "object", "properties": {"text": {"type": "string"}, "fact_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1}}, "required": ["text", "fact_ids"], "additionalProperties": False}}, "draft": {"const": True}}, "required": ["narrative", "claims", "draft"], "additionalProperties": False}

def definition(prompt_id):
    specs = [
        ('load', 'document.load', {'document_id': 'input.document_id'}, {}),
        ('extract', 'document.extract_pdf', {'document_id': 'steps.load.document_id'}, {}),
        ('facts', 'facts.extract', {'extraction_id': 'steps.extract.extraction_id'}, {'method': 'rule', 'fields': [{'name': 'construction_year', 'type': 'integer', 'pattern': r'Construction Year: (\d{4})', 'required': True}, {'name': 'current_use', 'type': 'string', 'pattern': r'Current Use: ([^\n]+)', 'required': True}]}),
        ('label', 'facts.assign_labels', {'fact_ids': 'steps.facts.fact_ids'}, {'mappings': [{'source_field': 'construction_year', 'target_label': 'site.construction_year'}, {'source_field': 'current_use', 'target_label': 'site.current_use'}]}),
        ('review', 'control.wait_for_review', {'fact_ids': 'steps.label.fact_ids'}, {}),
        ('resolve', 'facts.resolve_labels', {}, {'labels': ['site.construction_year', 'site.current_use'], 'resolution_policy': 'approved_only'}),
        ('generate', 'ai.execute_prompt', {'resolution_id': 'steps.resolve.resolution_id'}, {'prompt_id': prompt_id}),
        ('validate', 'ai.validate_output', {'prompt_execution_id': 'steps.generate.prompt_execution_id'}, {}),
        ('save', 'output.save_result', {'prompt_execution_id': 'steps.validate.prompt_execution_id'}, {}),
    ]
    return {'workflow_key': 'building-permit-analysis', 'name': 'Building Permit Fact Extraction and Narrative', 'version': 1, 'activities': [{'id': id, 'type': type, 'version': '1.0.0', 'inputs': inputs, 'config': config} for id,type,inputs,config in specs], 'connections': [{'from': a[0], 'to': b[0]} for a,b in zip(specs, specs[1:])], 'outputs': {'result_id': 'steps.save.result_id'}}

PROMPT = {'key': 'historical-use', 'version': 1, 'data': {'name': 'Historical use draft', 'description': 'Source-backed synthetic demonstration', 'system_instructions': 'Assist an environmental professional. Use only supplied evidence; identify gaps; do not make professional judgments.', 'user_template': 'Draft a historical-use narrative. Current use: {{ facts.site.current_use }}. Construction year: {{ facts.site.construction_year }}.', 'required_labels': ['site.current_use', 'site.construction_year'], 'output_schema': SCHEMA, 'missing_policy': 'fail', 'review_requirement': True}}
LABELS = [{'key': 'site.construction_year', 'version': 1, 'data': {'display_name': 'Construction year', 'description': 'Source-supported construction year', 'data_type': 'integer', 'validation_schema': {'type': 'integer', 'minimum': 1000, 'maximum': 2100}, 'scope': 'report', 'allowed_source_types': ['pdf','docx','xlsx'], 'review_requirement': True}}, {'key': 'site.current_use', 'version': 1, 'data': {'display_name': 'Current site use', 'description': 'Source-supported use', 'data_type': 'string', 'validation_schema': {'type': 'string', 'minLength': 1}, 'scope': 'report', 'allowed_source_types': ['pdf','docx','xlsx'], 'review_requirement': True}}]

if __name__ == '__main__':
    ROOT.mkdir(exist_ok=True)
    for filename, body in [('sample_prompt.json', PROMPT), ('sample_labels.json', LABELS), ('sample_document_workflow.json', definition('REPLACE_WITH_PUBLISHED_PROMPT_ID'))]:
        (ROOT / filename).write_text(json.dumps(body, indent=2))
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72,72), 'SYNTHETIC BUILDING PERMIT - NOT A REAL PROPERTY\nConstruction Year: 1987\nCurrent Use: warehouse\nPermit: DEMO-001')
        doc.save(ROOT / 'synthetic_permit.pdf')
