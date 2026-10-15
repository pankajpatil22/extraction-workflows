# CODEX ENHANCEMENT PROMPT
# FlipType Report Template Designer and Workflow Output Mapping

## 1. Objective

Enhance the existing standalone `fliptype-workflow-engine` project to support a configurable, multi-tenant Report Template Designer and Workflow Output Mapping system.

The goal is to let internal FlipType administrators configure:

1. The visual structure and formatting of report templates.
2. The sections, subsections and headings included in each report.
3. Font family, font size, colors, spacing, margins and paragraph styles.
4. Organization branding, including logos and headers/footers.
5. Reusable form-field definitions associated with report sections.
6. How workflow activity outputs populate form fields or report content.
7. When workflow-generated information is proposed, accepted or applied.
8. How the completed report is assembled and exported to Word/PDF.

The system must support different report types and different environmental consulting organizations.

For example:

- Organization A may use a Citadel-style Phase I ESA template.
- Organization B may have different headings, fonts, branding and section arrangements.
- Organization C may require custom introductory language and tables.

These are examples of template configurations, not instructions to use a finished benchmark report as a production drafting source.

Do not hardcode organization-specific presentation inside Python report-generation functions.

The existing FlipType application will integrate with the new service through APIs.

Only internal FlipType platform administrators should be able to create, modify and publish templates.

Environmental professionals should use the assigned templates, edit permitted report content, approve proposed workflow results, and generate reports without editing the underlying template design.

---

# 2. Repository and Architecture

Continue enhancing the existing standalone repository:

`fliptype-workflow-engine`

Inspect the current implementation before making changes.

Reuse existing FastAPI services, Temporal workflows, activity registry, fact-label registry, prompt assets, action bindings, document services, database models and administration UI wherever possible.

Do not initialize a new repository.

Do not replace the Temporal execution architecture.

Do not directly modify the original FlipType UI or backend repositories.

Create the report-template functionality as a distinct application module within the existing standalone project.

Suggested new packages:

```text
app/
├── templates/
│   ├── models/
│   ├── schemas/
│   ├── services/
│   ├── repositories/
│   ├── renderers/
│   │   ├── docx_renderer.py
│   │   └── pdf_renderer.py
│   ├── validators/
│   └── api/
│
├── output_mapping/
│   ├── models/
│   ├── schemas/
│   ├── services/
│   ├── validators/
│   └── api/
│
├── activities/
│   ├── report/
│   │   ├── resolve_template.py
│   │   ├── resolve_report_content.py
│   │   ├── validate_report.py
│   │   └── render_report.py
│   └── output/
│       └── propose_workflow_output.py
```

Adjust this structure if the existing repository already has equivalent functionality.

The Template Designer and Workflow Designer should remain separate modules but share common identifiers and contracts.

---

# 3. Add Report Templates to Admin Navigation

Add a new section to the existing workflow administration application:

**Report Templates**

Within this module, provide:

- Templates
- Template Designer
- Section & Heading Manager
- Styles & Branding
- Form Fields
- Workflow Output Mappings
- Template Preview
- Template Versions

The Template Designer should be a visual configuration experience, not merely a JSON editor.

Provide a professional three-panel interface:

### Left Panel — Report Structure

Display the report hierarchy.

Example:

```text
Phase I ESA Report
│
├── Cover Page
├── Executive Summary
│
├── 1.0 Introduction
│   ├── 1.1 Purpose
│   ├── 1.2 Scope
│   └── 1.3 Limitations
│
├── 2.0 Site Description
│
├── 6.0 Environmental Records Review
│   ├── 6.1 Database Review
│   └── 6.2 High-Risk Review
│
├── 9.0 Conclusions
│
└── References and Appendices
```

This hierarchy is illustrative. The actual report structure must come from the configured report type and template rather than being hardcoded globally.

The administrator should be able to:

- Add sections.
- Add subsections.
- Rename headings.
- Reorder sections through drag-and-drop.
- Enable or disable optional sections.
- Configure section numbering.
- Associate a section with a stable section ID.
- Configure page breaks.
- Define whether a section appears in the table of contents.
- Define heading styles.
- Configure whether a section is editable by professionals.

Separate stable section IDs from displayed numbering.

For example, changing a heading from Section 6.1 to Section 6.3 should not break its associated workflow binding.

### Center Panel — Template Canvas

Display a visual report preview.

The administrator should be able to select and configure report elements, including:

- Text blocks
- Headings
- Paragraphs
- Images
- Organization logos
- Tables
- Dynamic content placeholders
- Page breaks
- Headers and footers
- Page numbering
- Table of contents
- Signature blocks
- Appendix references

Provide a page-oriented preview approximating the selected paper size and margins.

The preview must be generated from the same underlying template schema used for server-side rendering.

Do not create a completely separate frontend-only template structure.

### Right Panel — Properties

When an administrator selects an element, display its editable properties.

For a heading:

- Heading text
- Heading level
- Font family
- Font size
- Font weight
- Font color
- Alignment
- Space before
- Space after
- Line spacing
- Page-break behavior
- Keep with next paragraph
- Automatic numbering
- Table-of-contents inclusion

For a paragraph:

- Font family
- Font size
- Line height
- Alignment
- Indentation
- Spacing
- Text style
- Editable or locked content
- Optional content binding

For an image:

- Image asset
- Width
- Height
- Alignment
- Position within document flow
- Alternative text
- Aspect ratio policy

Prefer document-flow positioning for the initial implementation rather than unrestricted absolute positioning.

---

# 4. Create Reusable Document Styles

Implement a Style Registry rather than saving all formatting directly on individual paragraphs.

Administrators should be able to define styles such as:

```text
Report Title
Heading 1
Heading 2
Heading 3
Body Text
Table Header
Table Body
Caption
Footnote
Header
Footer
```

Each style should support:

```json
{
  "style_id": "heading_1",
  "font_family": "Arial",
  "font_size_pt": 14,
  "font_weight": "bold",
  "font_color": "#1F2937",
  "alignment": "left",
  "space_before_pt": 12,
  "space_after_pt": 6,
  "line_spacing": 1.15
}
```

Values above are illustrative defaults.

The administrator should be able to change a shared style and have it applied consistently throughout the template.

Individual elements may support explicitly defined overrides.

Implement style inheritance where appropriate.

For example:

`Base Style → Body Text → Section Paragraph`

Use explicit measurement units for all page-layout and typography values.

Do not store an ambiguous font size without a unit.

---

# 5. Organization Branding

Add branding configuration per organization.

Support:

- Primary logo
- Optional secondary logo
- Organization display name
- Brand colors
- Default fonts
- Cover-page configuration
- Header configuration
- Footer configuration
- Page numbering
- Document metadata
- Optional confidentiality text

For the cover page, allow placeholders for:

```text
Organization Logo
Report Title
Client Name
Site Name
Site Address
Report Date
Project Number
Prepared By
Prepared For
```

Each placeholder should resolve from an authorized organization, project, report or form-data source.

Organization branding must remain isolated between tenants.

An administrator may set global template defaults and override permitted branding settings for particular organizations.

Uploaded logo assets must be validated and stored through the existing storage abstraction.

Preserve image proportions and avoid stretching logos.

Do not permit executable content or external resource loading from arbitrary image URLs.

---

# 6. Template Versions and Organization Assignments

Implement persistent template definitions and immutable published versions.

A template should include:

```text
Template ID
Template Key
Report Type
Display Name
Description
Organization Assignment
Template Schema Version
Published Version
Status
Document Styles
Section Structure
Layout Elements
Branding References
Created By
Created At
Updated At
```

Support:

- Draft
- Published
- Archived

Editing a published template must create a new draft version.

Administrators should be able to duplicate an existing template and customize the new version for another organization.

Define a deterministic template-assignment policy:

1. Explicit organization-specific assignment.
2. Applicable report-type default.

Reject ambiguous active assignments.

Existing reports must remain associated with their previously selected template version unless an authorized migration is explicitly performed.

Do not silently change the layout of already approved or issued reports.

---

# 7. Introduce Stable Report Content Identifiers

Every dynamic report element must have a stable identifier.

Example:

```text
report.executive_summary.overview
report.section_6_1.database_table
report.section_6_1.discussion
report.section_9.conclusion_text
report.site.address
```

The identifiers are examples. Prefer actual existing section identities and migrate them consistently.

The display position, heading number or label may change, but the content identifier should remain stable.

A content slot must declare its type:

- Text
- Rich text
- Number
- Date
- Boolean
- Table
- Image reference
- Structured data
- Repeating collection

Use typed data contracts.

Do not write arbitrary JSON into a template element without validation.

Keep content separate from presentation.

A report-content record should contain the semantic value and source lineage; the template should determine how that value is displayed.

---

# 8. Create Form Field Definitions

We need to support workflow outputs being inserted into professional-facing form fields.

Create a Form Field Registry.

Fields should have:

```text
Field ID
Report Type
Section ID
Label
Description
Data Type
Validation Rules
Default Value
Editable Status
Review Requirement
Display Order
Associated Report Content Slot
```

Example:

```json
{
  "field_id": "section_6_1.database_counts",
  "section_id": "6.1",
  "field_type": "table",
  "label": "Regulatory Database Counts",
  "editable": true,
  "review_required": true,
  "content_slot": "report.section_6_1.database_table"
}
```

An environmental professional should be able to view and correct proposed values.

Preserve the originally generated value and source references when a field is corrected.

Existing FlipType form fields should remain compatible.

Do not recreate duplicate form data stores if the existing report backend already owns those fields.

Use the Form Field Registry as an integration contract with the host application.

---

# 9. Workflow Output Destination Configuration

This is the most important enhancement.

For every button-bound workflow, administrators must be able to configure how its output is consumed.

Support three output destination modes:

### Mode A — Auto-Populate Form Fields

The workflow returns structured data that is mapped into the corresponding form fields.

Example:

```text
Button:
Extract Database Counts

Workflow output:
database_counts

Destination:
Section 6.1 → Regulatory Database Counts

Behavior:
Show proposed field values for professional review.
```

The professional may accept, edit or reject the proposal.

Once accepted, the host application saves the accepted values into its existing form-data model.

### Mode B — Populate Report Content

The workflow generates report-ready content and maps it to a specific report content slot.

Example:

```text
Button:
Generate Conclusions

Workflow output:
conclusion_narrative

Destination:
Section 9.0 → Conclusions Content

Behavior:
Show a draft in the report preview.
Require approval before finalizing.
```

The workflow must not directly overwrite previously approved report content.

### Mode C — Populate Both

The same workflow result can populate structured form fields and report content.

Example:

```text
Workflow output:
database_counts
discussion_narrative

Destinations:
database_counts → Section 6.1 form table
discussion_narrative → Section 6.1 report content

Behavior:
Save both as proposed changes.
```

Use one canonical stored result and explicit mappings rather than generating unrelated copies.

The destination configuration should be defined on the action binding, with a reusable, versioned output-mapping definition where appropriate.

---

# 10. Visual Output Mapping Editor

Add an **Output Mapping** tab to the workflow designer or button-binding configuration screen.

The layout should have:

### Left — Workflow Outputs

List the outputs declared by the workflow.

For example:

```text
Workflow Outputs
├── database_counts [table]
├── listed_properties [array]
├── discussion_narrative [rich text]
└── source_references [array]
```

### Right — Destination Targets

List available destinations from the selected report type and template.

For example:

```text
Report Destinations
├── Form Fields
│   ├── Database Counts
│   └── Listed Properties
│
└── Report Content
    ├── Section 6.1 Database Table
    └── Section 6.1 Discussion
```

Allow administrators to connect a workflow output to a compatible destination.

Provide a configuration screen showing:

- Source activity/output
- Source data type
- Destination type
- Destination field or content slot
- Transformation rule
- Validation rule
- Review requirement
- Overwrite policy
- Missing output behavior

Example mapping:

```json
{
  "action_id": "radius.extract_counts",
  "workflow_version": 3,
  "output_mappings": [
    {
      "source_output": "database_counts",
      "destination_type": "form_field",
      "destination_id": "section_6_1.database_counts",
      "mode": "propose",
      "requires_review": true
    }
  ]
}
```

Use JSON Pointer or another clearly defined path convention for nested structured outputs.

Do not evaluate arbitrary expressions or code for transformations.

Provide registered safe transformations such as string formatting, date formatting, field selection, and validated table-column mapping.

Validate the output schema against the destination schema.

A table output must not silently be placed inside an incompatible plain-text field.

---

# 11. Section Content Composition

A report section may contain a combination of:

- Fixed boilerplate
- User-entered fields
- Approved extracted facts
- Workflow-generated narrative
- Dynamic tables
- Images
- Manually inserted paragraphs

Support composing these sources into a single section.

For example:

```text
Section 6.1 — Regulatory Database Review

[Standard Introduction]

[Workflow Generated Database Counts Table]

[Professional Edited Discussion]

[Additional Standard Text]
```

Use explicit content blocks or slots to determine where each element appears.

Avoid assembling report sections through uncontrolled string concatenation.

Preserve professional edits independently from the source workflow execution.

If a workflow runs again, create a new proposed revision rather than silently replacing edited content.

---

# 12. Create Reusable Report Components

Administrators should be able to define reusable elements such as:

- Organization Header
- Organization Footer
- Cover Page
- Standard Disclaimer
- Regulatory Database Table
- Source References
- Signature Block
- Appendix Heading
- Photo/Map Caption

A reusable component may contain fixed text, formatting, placeholders and approved dynamic bindings.

Components must support versioning.

Updating a component should not automatically modify previously issued reports.

Allow conditional inclusion of components based on validated report data or configuration.

---

# 13. Document Preview and Export

Implement a server-side document-rendering pipeline.

Use the published template version and the report's current accepted content snapshot.

Support:

- DOCX export
- PDF export
- Page numbering
- Headers and footers
- Page breaks
- Heading hierarchy
- Tables
- Images and logos
- Consistent font styles
- Table of contents where supported
- Appendices

For DOCX generation, use an appropriate Python document-generation library.

For PDF generation, use a renderer that supports the template's defined styling and pagination requirements.

Prefer generating PDF from the same canonical document composition used for DOCX rather than maintaining unrelated report assembly rules.

Do not claim exact visual parity unless verified with representative report fixtures.

Document any renderer limitations, especially around page wrapping, table splitting, repeating headers, fields and image positioning.

Provide an accurate preview where possible. Clearly distinguish between a fast approximate preview and the actual rendered export preview.

The export workflow must record:

- Template version
- Report content revision
- Branding asset versions
- Generation timestamp
- Renderer version
- Output file references

---

# 14. Add Report Generation Activities

Register reusable activities for:

### Resolve Template

Activity ID:

`report.resolve_template`

Returns the published template version assigned to the report.

### Load Report Content

Activity ID:

`report.load_content`

Retrieves accepted report content and the required versioned evidence references.

### Compose Report

Activity ID:

`report.compose`

Combines the template structure, content slots, styles, branding and report data.

### Validate Report

Activity ID:

`report.validate`

Checks missing required content, unresolved placeholders, unsupported element types, required approvals and structural consistency.

### Render DOCX

Activity ID:

`report.render_docx`

Produces an output artifact through the configured renderer.

### Render PDF

Activity ID:

`report.render_pdf`

Produces the PDF representation of the validated report composition.

### Save Export

Activity ID:

`report.save_export`

Persists the generated artifact and associated metadata.

All external I/O and rendering operations should run as Temporal activities.

Temporal should coordinate the report assembly/export process without embedding document-generation code inside deterministic workflow logic.

---

# 15. Form-to-Report Synchronization

Create clear rules for how accepted form values update report content.

For example:

```text
Professional accepts database count values
              ↓
Host form-data revision is updated
              ↓
Bound report content is recomposed
              ↓
Report preview displays the accepted values
```

If a form field and a report content slot represent the same underlying semantic value, prefer one canonical data record with multiple views.

Avoid maintaining conflicting independent copies.

Distinguish:

- Workflow proposed value
- Professional accepted value
- Professional edited value
- Report rendered value

Provide source and edit-history inspection where appropriate.

For repeated workflow execution, preserve the existing accepted revision and provide a comparison with the newly proposed value.

---

# 16. Tenant-Specific Template Customization

The architecture must support multiple organizations with different document layouts.

Administrators should be able to:

1. Duplicate an existing Phase I template.
2. Assign it to a new organization.
3. Upload the organization's logo.
4. Change heading and body styles.
5. Reorder or rename sections.
6. Configure standard boilerplate.
7. Add or map content slots.
8. Associate compatible workflow outputs.
9. Preview and publish the template.
10. Activate the organization-specific template assignment.

Do not require code changes for these supported configuration operations.

Keep document-template configuration independent from extraction and analysis logic.

A single published workflow may be reused across organizations while its output is rendered differently by their assigned templates.

---

# 17. APIs

Use versioned FastAPI routes consistent with the existing application.

Suggested resources:

```text
GET    /api/v1/report-templates
POST   /api/v1/report-templates
GET    /api/v1/report-templates/{id}
PUT    /api/v1/report-templates/{id}

POST   /api/v1/report-templates/{id}/validate
POST   /api/v1/report-templates/{id}/publish
POST   /api/v1/report-templates/{id}/duplicate

GET    /api/v1/report-styles
GET    /api/v1/report-components
GET    /api/v1/report-content-slots

GET    /api/v1/form-field-definitions

GET    /api/v1/workflow-output-mappings
POST   /api/v1/workflow-output-mappings
PUT    /api/v1/workflow-output-mappings/{id}

POST   /api/v1/report-templates/{id}/preview

POST   /api/v1/reports/{report_id}/render
GET    /api/v1/reports/{report_id}/exports

GET    /api/v1/executions/{execution_id}/proposals
POST   /api/v1/executions/{execution_id}/proposals/{proposal_id}/accept
POST   /api/v1/executions/{execution_id}/proposals/{proposal_id}/reject
```

Treat these as proposed APIs; reuse existing resources where possible.

The original FlipType backend remains authoritative for its report records and form data.

Provide integration adapters instead of writing directly into the host application's database.

Report revisions and result-application permissions must be validated server-side.

---

# 18. Database and Versioning

Extend the database with normalized models for:

```text
report_templates
report_template_versions
report_template_assignments
report_style_definitions
report_sections
report_content_slots
report_components
report_brand_assets

form_field_definitions
workflow_output_mappings

report_content_proposals
report_content_revisions
report_exports
```

Reuse equivalent existing models if present.

A published template version should be immutable.

Workflow output mappings should reference stable IDs and compatible schema versions.

An execution must preserve the exact workflow, binding, output mapping and template versions relevant to its result.

Changes to a template must not retroactively alter an approved or issued report.

Define migration rules for template upgrades affecting existing reports.

---

# 19. Security and Validation

Only internal FlipType platform administrators can create, modify and publish templates and output mappings.

Professionals may edit permitted report content and accept authorized workflow proposals.

Enforce organization/report isolation at the API and data-access layers.

Validate uploaded logo and image files.

Use allowlisted font choices or securely deployed fonts supported by the rendering service.

Do not allow arbitrary CSS, JavaScript, HTML execution, filesystem access or server-side template-code execution through administrator configuration.

Rich text must be normalized and sanitized.

Output mappings must be validated against the actual target field and content schemas.

Do not allow workflow configuration to bypass mandatory professional review policies.

---

# 20. Initial End-to-End Example

Implement one complete integration demonstration for Phase I ESA Section 6.1.

### Configure a template

Create a sample report template containing:

```text
Cover Page
Executive Summary

6.1 Regulatory Database Review

[Database Counts Table]

[Regulatory Database Discussion]

9.0 Conclusions
```

Configure the title, body font, heading style, logo placeholder, page margins and footer.

### Configure a workflow

Use the existing or enhanced Radius Counts Extraction workflow.

Its output should include structured database counts and source references.

### Map to a form

Map the structured counts to a Section 6.1 form-table definition.

### Map to the report

Map the same accepted counts to the corresponding Section 6.1 report table.

### Generate a narrative

Run a separately bound GPT workflow that uses approved labeled facts and proposes a discussion narrative.

Map that narrative to the Section 6.1 discussion content slot.

### Professional review

Allow the professional to inspect, accept and edit the proposed form data and narrative.

### Export

Generate the report using the accepted values and the configured template.

Verify that the DOCX and PDF include:

- Correct headings
- Configured fonts and sizes
- Logo
- Accepted database table
- Accepted narrative
- Page numbering
- Footer
- Correct report content order

Do not describe the workflow as successful if the expected output is merely stored as JSON but is not actually rendered into the report.

---

# 21. Tests and Acceptance Criteria

Add automated tests for:

- Template creation and publishing
- Style inheritance
- Organization-specific template assignment
- Stable section and content-slot IDs
- Workflow output mapping
- Mapping type compatibility
- Missing destination fields
- Workflow result proposals
- Professional acceptance/rejection
- Preservation of manual edits
- Prevention of silent overwrite
- Form-to-report synchronization
- Missing required content
- DOCX export
- PDF export
- Tenant isolation
- Template version pinning
- Existing-report compatibility

Add a representative sample report and verify its structural content programmatically.

Where practical, render output to inspect layout and detect missing content, clipped text, table overflow, and incorrect logo placement.

Preserve existing workflow execution functionality and tests.

---

# 22. Implementation Order

Implement in this sequence:

**Phase 1 — Template Data Model**

- Template schema
- Section hierarchy
- Styles
- Branding
- Content slots
- Versioning

**Phase 2 — Visual Designer**

- Template listing
- Section manager
- Style editor
- Page-oriented preview
- Template publishing

**Phase 3 — Workflow Output Mapping**

- Form Field Registry
- Content Slot Registry
- Mapping editor
- Output type validation
- Result proposals

**Phase 4 — Professional Integration**

- Proposed field population
- Draft report content
- Review and acceptance
- Content synchronization

**Phase 5 — Rendering**

- DOCX generation
- PDF generation
- Report QA
- Export history

Prioritize one fully working template-to-workflow-output-to-export path before expanding every possible formatting control.

---

# 23. Final Deliverables

After implementation, provide:

1. Files created and modified.
2. Template Designer architecture.
3. Available formatting controls.
4. Report template JSON example.
5. Form Field Registry example.
6. Workflow output mapping example.
7. API contracts.
8. Database migrations.
9. Example end-to-end generated DOCX/PDF.
10. Build and test results.
11. Remaining limitations.
12. Integration instructions for the existing FlipType Report Writer.

**Critical design principle: Workflows produce structured facts or proposed content; output mappings define where that content belongs; report templates define how the accepted content appears in the final document. Keep these responsibilities separate.**
