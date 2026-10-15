"""Developer-allowlisted host contracts. Registry metadata cannot introduce code."""

COUNTS_VALUE = {
    "type": "object",
    "properties": {
        "columns": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        "rows": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "database": {"type": "string", "minLength": 1},
                    "counts": {
                        "type": "object",
                        "additionalProperties": {
                            "type": ["integer", "null"],
                            "minimum": 0,
                        },
                    },
                    "location": {"type": "object"},
                    "evidence": {"type": "string"},
                },
                "required": ["database", "counts", "location", "evidence"],
                "additionalProperties": False,
            },
        },
        "missing_data": {"type": "array", "items": {"type": "string"}},
        "qa_flags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["columns", "rows", "missing_data", "qa_flags"],
    "additionalProperties": False,
}
COUNTS_OUTPUT = {
    "type": "object",
    "properties": {
        "counts": COUNTS_VALUE,
        "evidence_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        "draft": {"const": False},
        "missing_data": {"type": "array", "items": {"type": "string"}},
        "qa_flags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["counts", "evidence_ids", "draft", "missing_data", "qa_flags"],
    "additionalProperties": False,
}
NARRATIVE = {
    "type": "object",
    "properties": {
        "narrative": {"type": "string"},
        "claims": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "fact_ids": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"type": "string"},
                    },
                },
                "required": ["text", "fact_ids"],
                "additionalProperties": False,
            },
        },
        "draft": {"const": True},
        "missing_data": {"type": "array", "items": {"type": "string"}},
        "qa_flags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["narrative", "claims", "draft", "missing_data", "qa_flags"],
    "additionalProperties": False,
}
HANDLERS = {
    "section61_database_counts": {
        "output_contract": "radius_database_counts.v1",
        "input_contract": "radius_document_selection.v1",
        "schema": COUNTS_OUTPUT,
        "field": "database_counts",
        "terminal": "output.save_facts",
    },
    "section61_factual_discussion": {
        "output_contract": "radius_factual_discussion.v1",
        "input_contract": "approved_radius_evidence.v1",
        "schema": NARRATIVE,
        "field": "factual_discussion",
        "terminal": "output.save_result",
    },
}
MANIFEST = {
    "application_key": "fliptype",
    "version": 1,
    "actions": [
        {
            "application_key": "fliptype",
            "action_id": "radius.extract_counts",
            "report_type": "phase_i_esa",
            "section_id": "6.1",
            "display_name": "Extract Database Counts",
            "input_contract": "radius_document_selection.v1",
            "output_contract": "radius_database_counts.v1",
            "result_handler_key": "section61_database_counts",
        },
        {
            "application_key": "fliptype",
            "action_id": "radius.generate_discussion",
            "report_type": "phase_i_esa",
            "section_id": "6.1",
            "display_name": "Generate Factual Discussion",
            "input_contract": "approved_radius_evidence.v1",
            "output_contract": "radius_factual_discussion.v1",
            "result_handler_key": "section61_factual_discussion",
        },
    ],
}

INPUT_CONTRACTS = {
    "radius_document_selection.v1": {
        "type": "object",
        "properties": {"document_id": {"type": "string"}},
        "additionalProperties": False,
    },
    "approved_radius_evidence.v1": {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    },
}
