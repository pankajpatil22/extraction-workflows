from integrations.fliptype.contracts import COUNTS_VALUE


def sample_template():
    return {
        "name": "Phase I ESA · Section 6.1 demonstration",
        "report_type": "phase_i_esa",
        "description": "Synthetic configuration; conclusions require separate professional analysis.",
        "page": {
            "size": "Letter",
            "margin_top_mm": 22,
            "margin_bottom_mm": 22,
            "margin_left_mm": 22,
            "margin_right_mm": 22,
        },
        "styles": [
            {
                "style_id": "body",
                "font_family": "Arial",
                "font_size_pt": 11,
                "space_after_pt": 8,
            },
            {
                "style_id": "heading_1",
                "based_on": "body",
                "font_size_pt": 16,
                "font_weight": "bold",
                "font_color": "#174D45",
                "space_before_pt": 14,
                "keep_with_next": True,
            },
            {
                "style_id": "title",
                "based_on": "heading_1",
                "font_size_pt": 24,
                "alignment": "center",
            },
            {"style_id": "footer", "based_on": "body", "font_size_pt": 9},
        ],
        "branding": {
            "display_name": "Demonstration Environmental Consulting",
            "header": "Phase I ESA · Integration demonstration",
            "footer": "Synthetic demonstration — professional review required",
            "page_numbers": True,
        },
        "sections": [
            {
                "section_id": "cover",
                "heading": "Phase I Environmental Site Assessment",
                "style_id": "title",
                "include_in_toc": False,
                "elements": [
                    {
                        "element_id": "cover_logo",
                        "kind": "logo",
                        "style_id": "body",
                        "width_mm": 55,
                        "height_mm": 28,
                    },
                    {
                        "element_id": "cover_title",
                        "kind": "text",
                        "text": "{{ report_title }}",
                        "style_id": "title",
                    },
                    {
                        "element_id": "cover_client",
                        "kind": "text",
                        "text": "Prepared for: {{ prepared_for }}\nSite: {{ site_address }}\nProject: {{ project_number }}",
                        "style_id": "body",
                    },
                ],
            },
            {
                "section_id": "executive_summary",
                "heading": "Executive Summary",
                "page_break_before": True,
                "elements": [
                    {
                        "element_id": "summary",
                        "kind": "text",
                        "text": "This demonstration report contains reviewed database counts and a factual discussion. It does not establish environmental classifications.",
                    },
                    {"element_id": "contents", "kind": "toc"},
                ],
            },
            {
                "section_id": "6.1",
                "heading": "Regulatory Database Review",
                "display_number": "6.1",
                "page_break_before": True,
                "elements": [
                    {
                        "element_id": "database_intro",
                        "kind": "text",
                        "text": "The following counts retain the source database names and distance bands. Counts do not represent unique properties.",
                    },
                    {
                        "element_id": "database_table",
                        "kind": "slot",
                        "slot_id": "report.section_6_1.database_table",
                    },
                    {
                        "element_id": "discussion",
                        "kind": "slot",
                        "slot_id": "report.section_6_1.discussion",
                    },
                ],
            },
            {
                "section_id": "9",
                "heading": "Conclusions",
                "display_number": "9.0",
                "elements": [
                    {
                        "element_id": "conclusions_notice",
                        "kind": "text",
                        "text": "Conclusions and environmental classifications require independent professional assessment and are outside this counts-only demonstration.",
                    }
                ],
            },
        ],
        "slots": [
            {
                "slot_id": "report.section_6_1.database_table",
                "section_id": "6.1",
                "label": "Regulatory Database Counts",
                "value_type": "table",
                "value_schema": COUNTS_VALUE,
                "required": True,
            },
            {
                "slot_id": "report.section_6_1.discussion",
                "section_id": "6.1",
                "label": "Factual Discussion",
                "value_type": "text",
                "value_schema": {"type": "string", "minLength": 1},
                "required": True,
            },
        ],
        "fields": [
            {
                "field_id": "section_6_1.database_counts",
                "section_id": "6.1",
                "label": "Regulatory Database Counts",
                "content_slot": "report.section_6_1.database_table",
                "display_order": 1,
            }
        ],
    }
