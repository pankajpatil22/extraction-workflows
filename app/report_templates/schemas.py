from typing import Literal, Any
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ..contracts import validate_json_schema


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Identifier = str
FONTS = ["Arial", "Times New Roman", "Courier New"]


class Style(Strict):
    style_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    based_on: str | None = None
    font_family: Literal["Arial", "Times New Roman", "Courier New"] | None = None
    font_size_pt: float | None = Field(default=None, ge=6, le=72)
    font_weight: Literal["normal", "bold"] | None = None
    font_color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    alignment: Literal["left", "center", "right", "justify"] | None = None
    space_before_pt: float | None = Field(default=None, ge=0, le=100)
    space_after_pt: float | None = Field(default=None, ge=0, le=100)
    line_spacing: float | None = Field(default=None, ge=1, le=3)
    indent_pt: float | None = Field(default=None, ge=0, le=200)
    keep_with_next: bool | None = None


class Slot(Strict):
    slot_id: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,119}$")
    section_id: str
    label: str = Field(min_length=1, max_length=160)
    value_type: Literal[
        "text",
        "rich_text",
        "number",
        "date",
        "boolean",
        "table",
        "image",
        "object",
        "collection",
    ]
    value_schema: dict
    required: bool = False
    editable: bool = True
    review_required: Literal[True] = True

    @model_validator(mode="after")
    def checked(self):
        validate_json_schema(self.value_schema)
        expected = {
            "text": "string",
            "rich_text": "array",
            "number": "number",
            "date": "string",
            "boolean": "boolean",
            "table": "object",
            "image": "object",
            "object": "object",
            "collection": "array",
        }[self.value_type]
        if self.value_schema.get("type") != expected:
            raise ValueError("Slot semantic type and schema type disagree")
        return self


class FormField(Strict):
    field_id: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,119}$")
    section_id: str
    label: str
    description: str = ""
    content_slot: str
    editable: bool = True
    review_required: Literal[True] = True
    display_order: int = 0
    default_value: Any = None


class Element(Strict):
    element_id: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,119}$")
    kind: Literal[
        "text",
        "heading",
        "slot",
        "image",
        "logo",
        "page_break",
        "toc",
        "signature",
        "appendix",
        "component",
    ]
    text: str = Field(default="", max_length=12000)
    slot_id: str | None = None
    asset_id: str | None = None
    component_id: str | None = None
    style_id: str = "body"
    overrides: Style | None = None
    heading_level: int = Field(default=1, ge=1, le=6)
    width_mm: float = Field(default=45, ge=5, le=180)
    height_mm: float = Field(default=25, ge=5, le=200)
    alt_text: str = Field(default="", max_length=200)
    page_break_before: bool = False
    condition: dict | None = None


class Section(Strict):
    section_id: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}$")
    parent_id: str | None = None
    heading: str = Field(min_length=1, max_length=200)
    display_number: str = Field(default="", max_length=30)
    numbering: Literal["manual", "automatic", "none"] = "manual"
    enabled: bool = True
    optional: bool = False
    editable: bool = True
    include_in_toc: bool = True
    heading_level: int = Field(default=1, ge=1, le=6)
    style_id: str = "heading_1"
    page_break_before: bool = False
    elements: list[Element] = Field(default_factory=list, max_length=100)


class Page(Strict):
    size: Literal["A4", "Letter"] = "Letter"
    margin_top_mm: float = Field(default=22, ge=15, le=60)
    margin_bottom_mm: float = Field(default=22, ge=15, le=60)
    margin_left_mm: float = Field(default=22, ge=10, le=60)
    margin_right_mm: float = Field(default=22, ge=10, le=60)


class Branding(Strict):
    display_name: str = Field(default="", max_length=200)
    primary_logo_id: str | None = None
    secondary_logo_id: str | None = None
    header: str = Field(default="", max_length=300)
    footer: str = Field(default="", max_length=300)
    confidentiality: str = Field(default="", max_length=300)
    page_numbers: bool = True
    brand_color: str = Field(default="#1F2937", pattern=r"^#[0-9A-Fa-f]{6}$")
    default_font: Literal["Arial", "Times New Roman", "Courier New"] = "Arial"


class Template(Strict):
    schema_version: Literal[1] = 1
    report_type: str = Field(default="phase_i_esa", min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=150)
    description: str = Field(default="", max_length=1000)
    page: Page = Field(default_factory=Page)
    styles: list[Style] = Field(min_length=1, max_length=50)
    branding: Branding = Field(default_factory=Branding)
    sections: list[Section] = Field(min_length=1, max_length=100)
    slots: list[Slot] = Field(default_factory=list, max_length=150)
    fields: list[FormField] = Field(default_factory=list, max_length=150)


class TemplateWrite(Strict):
    key: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,99}$")
    expected_revision: int = Field(default=0, ge=0)
    configuration_scope: Literal["organization", "global"] = "organization"
    data: Template


class MappingRule(Strict):
    source_pointer: str = Field(default="", max_length=300)
    destination_type: Literal["form_field", "content_slot"]
    destination_id: str
    transform: Literal[
        "identity", "format_string", "format_date", "select_fields", "table_columns"
    ] = "identity"
    options: dict = {}
    requires_review: Literal[True] = True
    overwrite_policy: Literal["propose_revision"] = "propose_revision"
    missing_behavior: Literal["block", "skip"] = "block"


class MappingWrite(Strict):
    application_key: str = "fliptype"
    key: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,99}$")
    template_id: str
    workflow_id: str
    action_id: str
    mode: Literal["form", "report", "both"]
    rules: list[MappingRule] = Field(min_length=1, max_length=30)
