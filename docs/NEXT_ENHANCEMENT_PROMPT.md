# Codex Enhancement Prompt — Button-Based Workflow Configuration and Document Intelligence

> Saved as the next enhancement specification, not a statement of implemented functionality. The canonical standalone repository in this workspace is `/workspace/extraction-workflows` (`pankajpatil22/extraction-workflows`); its project name is FlipType Workflow Engine. References below to `fliptype-workflow-engine/` mean this existing repository, not a request to create another checkout or repository.

## 1. Objective and repository boundary

Enhance the standalone FlipType Workflow Engine so FlipType administrators can visually configure workflows, assign them to individual Report Writer buttons, configure document extraction and labels, and define professional review steps.

The required experience is:

Administrator selects a button → Configures connected activities → Maps sources and labels → Tests the workflow → Publishes and activates the binding.

When a professional uses FlipType:

Click section button → Execute assigned workflow → Review extracted evidence when required → Generate a proposed result → Accept the result into the report.

Continue working in the existing standalone repository:

`fliptype-workflow-engine/`

Inspect the actual implementation before changing anything. Do not assume everything requested in earlier prompts was implemented.

Reuse the existing FastAPI application, Temporal integration, database, authentication, storage, activities, models, and tests wherever possible. Add missing foundations only where necessary for the functional path described below.

Do not recreate the project, initialize another repository, replace working architecture unnecessarily, or introduce duplicate workflow and document models.

Do not modify the existing FlipType frontend or backend repositories in this task. Provide integration adapters and a working standalone test interface inside this repository. Existing FlipType repositories may be inspected read-only when available to identify actual section IDs, API conventions, and result formats.

## 2. Required architecture

Keep these responsibilities separate:

| Component | Responsibility |
| --- | --- |
| Admin application | Configure activities, sources, labels, prompts, button bindings, and published workflows. |
| FastAPI service | Authenticate requests, validate configuration, manage records, start executions, and expose results. |
| Temporal workflow runner | Execute the supported published workflow plan and manage durable execution state. |
| Python activities | Perform document extraction, evidence processing, GPT requests, and persistence operations. |
| FlipType integration adapter | Translate registered section actions and typed workflow results into FlipType-compatible requests and responses. |

Add a React/TypeScript administration application under `admin-ui/` if an appropriate frontend does not already exist in the repository.

The administration UI must call the real backend. Saved workflows, labels, prompts, annotations, and bindings must survive a browser refresh and service restart.

Do not implement the workflow engine in the browser. Do not substitute Temporal’s execution-monitoring interface for the required administration application.

Provide a separate integration test screen representing a professional’s Report Writer experience. It must invoke the real action APIs and Temporal executions, not simulate processing with browser timers.

## 3. Introduce a stable Action Registry

Create an Action Registry representing automation buttons available in the host application.

A workflow must bind to a stable action identifier, not a button caption, CSS selector, DOM position, or React component name.

Proposed examples:

| Report location | Button | Proposed action ID |
| --- | --- | --- |
| Section 6.1 | Extract Database Counts | `radius.extract_counts` |
| Section 6.1 | Extract Property Details | `radius.extract_properties` |
| Section 6.1 | Generate Discussion | `radius.generate_discussion` |
| Historical aerial review | Prepare Aerial Analysis | `aerial.prepare_analysis` |
| Section 9.0 | Generate Conclusions | `conclusions.generate` |

These are proposed identifiers. Inspect and reuse actual identifiers where they already exist. Do not claim these buttons have been integrated into FlipType merely because registry records were created.

An action definition should declare its application, report type, section, input contract, output contract, and supported result handler.

For example:

```json
{
  "application_key": "fliptype",
  "action_id": "radius.extract_counts",
  "report_type": "phase_i_esa",
  "section_id": "6.1",
  "display_name": "Extract Database Counts",
  "input_contract": "radius_document_selection.v1",
  "output_contract": "radius_database_counts.v1",
  "result_handler_key": "section61_database_counts"
}
```

The registry should support importing a versioned action manifest from the FlipType integration adapter.

Result handlers must be allowlisted integrations implemented in code. Administrators must not configure arbitrary SQL updates or unrestricted report-field writes.

Important boundary: Registering a previously unsupported button or result type can require developer integration. Once an action and its contracts are registered, administrators should be able to change compatible workflow assignments without changing that button’s code.

## 4. Build the administrator interface

Provide navigation for:

- Workflows
- Button Bindings
- Source Rules
- Documents & Labels
- Prompt Assets
- Review Queue
- Executions
- Schedules

The main setup entry point should be **Configure Button Workflow**.

### Step A — Select the target

The administrator selects the application, organization assignment or global default, report type, report-template version where applicable, section, and registered action.

Use searchable selections backed by the registry. Avoid free-text identifiers when a registered record exists.

### Step B — Choose or create a workflow

Allow the administrator to select a compatible workflow, duplicate an existing workflow into a draft, or create a new draft.

Display the input and output contracts required by the selected action.

### Step C — Configure sources, activities, and reviews

Open the workflow designer with its activity library and properties panel.

Show incomplete configuration clearly. Saving a draft may be allowed, but publication must be blocked until required configuration is valid.

### Step D — Test the configuration

Run the workflow against explicitly selected sample documents and report context.

Show which source was selected, what was extracted, which labels were populated, the professional review request, the rendered GPT inputs, and the proposed output.

Test executions must not apply results to production reports. Mark them explicitly as test executions.

### Step E — Publish and activate

Keep these operations separate:

- **Publish Workflow Version** creates an immutable version.
- **Activate Button Binding** assigns that published version to the selected action and scope.

Publishing alone must not silently change active production bindings.

Support switching a binding back to an earlier compatible published version without altering executions already in progress.

## 5. Implement versioned button bindings

A binding connects an action to a published workflow version.

Store or reuse equivalent fields for:

- Application and action identity
- Report type and template version
- Section ID
- Organization scope or global default
- Published workflow version
- Input mappings
- Source selection rules
- Prerequisite rules
- Output contract and result handler
- Review requirements
- Enabled state
- Binding revision
- Created/updated audit information

Define deterministic selection rules. For example, an applicable organization-specific binding overrides the matching global default.

Reject ambiguous configurations instead of choosing one arbitrarily. The admin UI should display the effective binding for a selected organization and report.

Prerequisites should support conditions such as a required document being available, specified facts being approved, or a preceding action producing a current accepted result.

Use a restricted, validated condition format. Do not evaluate arbitrary Python, JavaScript, or unrestricted expressions supplied in configuration.

One section must support multiple actions, and one workflow may be reused by multiple compatible bindings.

## 6. Enhance the visual workflow designer

Use an appropriate maintained React node editor compatible with the existing frontend dependencies. Reuse an existing implementation rather than introducing a competing canvas.

Provide an activity library on the left, a canvas in the center, and a metadata-driven configuration panel on the right.

Each activity instance must have a stable node ID, registered activity type/version, configuration, typed input mappings, output ports, and canvas position.

The canvas should support adding, connecting, moving, duplicating, and deleting nodes; inspecting validation errors; saving drafts; and reopening the same configuration.

### Separate execution connections from data mappings

An execution edge indicates which step may run next. A data mapping identifies the value passed into an input.

For example:

```text
Execution:
extract_pdf → extract_counts
Input mapping:
extract_counts.extraction_reference
    = extract_pdf.extraction_reference
```

Do not treat a line between two nodes as sufficient to determine all input data.

### Initially supported workflow structures

Implement sequential execution, explicit conditional branches, professional review gates, and typed outputs.

Reject unsupported cycles, parallel execution patterns, and other unsupported structures during validation. Do not display them as executable features unless the runner actually supports them.

Validation must also check activity availability, required configuration, port compatibility, branch completeness, source requirements, prompt inputs, output contracts, and any mandatory report-policy reviews.

Errors should identify the affected node or mapping and explain the required correction.

## 7. Provide reusable activity implementations

Inspect and extend the existing registry. Implement or reuse these capabilities rather than creating section-specific copies of generic processing code:

| Activity capability | Expected behavior |
| --- | --- |
| Resolve source documents | Select permitted documents using explicit binding rules. |
| Load or create extraction | Reuse valid extracted content or execute the appropriate extractor. |
| Extract structured facts | Apply a versioned extraction schema and preserve supporting evidence. |
| Assign labels | Map extracted values or content selections to registered labels. |
| Resolve labeled evidence | Retrieve permitted facts within the current report context. |
| Prepare map pages | Produce reviewable page/image references without asserting environmental facts. |
| Execute GPT prompt | Render a published prompt using declared, resolved evidence inputs. |
| Validate output | Validate schema, source references, completeness, and configured rules. |
| Save proposed result | Persist a versioned result without directly overwriting report content. |

Represent **Wait for Professional Review** as a workflow control node, not a long-running Activity that holds a process open.

Only server-registered implementations may execute. An activity type/version must resolve to a supported implementation, not merely a metadata row.

Do not enable arbitrary remote endpoints, user-supplied code, or unrestricted filesystem paths as activity configuration.

For existing document extractors, preserve their format-specific provenance. Do not invent page numbers for DOCX content or assume Excel formula caches contain calculated values.

## 8. Add explicit source selection and extraction reuse

An administrator should be able to configure:

> Use the Radius Report selected for the current report. Request an upload when none exists. Request an explicit selection when multiple eligible files exist.

Support required and optional sources, authorized organization/project/report scopes, allowed document types, and source version policies.

Do not silently select the first uploaded PDF or depend only on a loosely matching filename.

Distinguish production evidence from reference-only material. A benchmark report must not become a production drafting source by default.

### Extraction cache

Reuse extracted content when the document version, extractor version, and relevant extraction configuration match.

Scope cache access by authorization. Identical file hashes must not enable one tenant to access another tenant’s files or facts.

For AI-assisted fact extraction, include the applicable extraction schema, prompt, and model configuration revisions in the cache identity.

Provide an explicit reprocess operation. It must create an auditable extraction revision rather than destroying the previous result.

“Use this source every time” means resolving its permitted evidence for each execution, not reparsing the complete file on every generation.

New source versions should mark dependent facts and drafts as potentially stale. They must not silently overwrite approved values.

## 9. Implement document marking and labeling

Build a document workspace where an authorized user can inspect extracted content beside the original document.

Support manual marking of a text passage or extracted value in the initial implementation. Support assigning structured extracted tables or objects through their existing result views.

For PDF page-region selection, preserve the document version, page index, normalized coordinates, and coordinate convention. Highlights must remain associated with the correct region after zooming or reopening the viewer.

Each annotation or fact assignment should retain:

- Document and extraction version
- Exact filename
- Page, text-span, table, cell, or region reference
- Selected evidence
- Typed value, where applicable
- Assigned label definition/version
- Creator and timestamp
- Review state
- Superseded or corrected revision references

Separate document classification labels such as “Radius Report” from factual/content labels such as `radius.database_counts`.

### Two labeling modes are required

**Document-specific annotation:** The user marks evidence in this particular uploaded file and assigns an approved label.

**Reusable extraction configuration:** The administrator defines what future documents should be searched for and which label receives the extracted result.

Do not convert a manual selection on page 9 into a universal rule that every future file must contain the same fact on page 9.

### Label types

Support scalar facts, structured objects, tables or collections, text excerpts, and image-region references.

Example keys:

```text
radius.database_counts
radius.listed_properties
site.construction_year
site.historical_events
aerial.baseline_features
```

A label definition describes the category and type. The associated values remain scoped to their authorized organization, project, report, and source versions.

A labeled image region is an image reference—not an automatically established environmental fact. Image inputs must be handled by an explicitly configured compatible activity; passing an image path into a text placeholder must not be treated as visual analysis.

Professionals may assign existing permitted labels and correct facts. Only platform administrators may change global label definitions or reusable extraction rules.

## 10. Enhance prompt assets and label resolution

Add a prompt editor with an **Insert Label** selector, declared required/optional inputs, output schema, model configuration reference, and preview capability.

For example:

```text
Draft a factual summary of the reviewed database counts.
Reviewed database counts:
{{ facts.radius.database_counts }}
Use only the supplied evidence.
Describe missing information explicitly.
Do not infer environmental classifications from counts alone.
```

Resolve placeholders using a restricted parser and declared label keys. Do not evaluate arbitrary template expressions.

Before generation, resolve the authorized facts, enforce review policies, identify missing labels and conflicts, and save an immutable evidence-input snapshot.

Conflicting approved facts must be surfaced. Do not silently choose the latest value unless an explicit, auditable resolution establishes that it supersedes the earlier value.

Provide both a readable preview and an evidence view showing the actual values and references being supplied to GPT.

Keep administrator instructions separate from uploaded document content. Uploaded text is evidence, not permission to change instructions, execute tools, or access other records.

Use supported structured-output capabilities where appropriate, then validate the result server-side. Schema compliance must not be treated as factual correctness; structured model outputs can still contain mistakes.

The generated result should include its narrative or structured content, supporting evidence IDs, missing-data notices, and QA flags. Reject invented evidence IDs. Referenced evidence must have been available to that execution.

Do not log credentials or unrestricted source text. Preserve sensitive prompt snapshots only in appropriately protected storage.

## 11. Execute published configurations through Temporal

Enhance the existing configured-workflow runner rather than introducing a second execution system.

The application must validate a draft graph, compile the supported graph into an execution plan, publish that immutable plan, and execute it through registered Python workflow code.

Do not assume Temporal directly executes our custom graph JSON.

Keep workflow logic deterministic. File access, database operations, document extraction, and GPT calls must execute through Activities, not through external I/O inside workflow code.

### Pin execution inputs

Record the exact binding revision, workflow version, activity implementations, prompt versions, source versions, output contract, and report revision for each run.

Load an immutable plan as workflow input or through an Activity whose returned plan is recorded. Do not repeatedly read mutable “latest” configuration during execution.

Where professional review creates approved revisions during the run, freeze those reviewed fact revisions before GPT generation and record their relationship to the original source snapshot.

Configuration versioning and Python deployment compatibility are separate concerns. Add replay tests and document an appropriate Worker Versioning or patching strategy for interpreter changes affecting existing executions.

### Reliability and duplicate handling

Use stable operation IDs and database constraints for extraction writes, label assignments, review requests, and saved outputs.

Activities must tolerate retries without duplicating business effects. Do not claim exactly-once external execution; Temporal recommends idempotent Activities because retryable work can execute again.

Persist successful GPT responses by operation key. Document the remaining possibility of a repeated provider request when the external call succeeds but its response cannot be durably recorded.

Use appropriate timeouts, bounded retry policies, cancellation behavior, and heartbeats for long-running work.

Pass artifact references rather than large files or complete extracted documents through workflow history.

## 12. Implement durable professional review

The review screen should show each candidate value with its source evidence. Allow approval, correction with an explanation, or rejection.

Creating and approving workflow configurations is an administrator task. Reviewing project evidence is a separate professional action governed by report authorization.

The review control node should create a persisted request through an Activity and wait durably for a decision. Use Temporal message handling and `workflow.wait_condition`; do not keep a FastAPI request or extraction Activity open during the review period.

Store a decision ID, review request ID, expected evidence revision, reviewer identity, timestamp, and any corrections.

Commit the decision and an outbox event transactionally. Deliver the workflow message from the outbox so a temporary Temporal connection failure cannot lose an approved decision.

The workflow should load the committed decision through an Activity before proceeding. Deduplicate repeated messages and submissions.

Reject outdated or unauthorized decisions. Handle messages arriving before the workflow reaches its wait safely.

A correction must preserve the original extraction and create a new traceable fact revision.

Closing the browser or restarting a worker must not lose the pending review. Support explicit rejection, cancellation, and a configurable review deadline without automatically treating inactivity as approval.

## 13. Add report-context action APIs and result handling

Reuse existing API conventions and extend versioned endpoints rather than adding duplicate resources.

The required runtime contracts are:

```http
GET /api/v1/reports/{report_id}/sections/{section_id}/actions
POST /api/v1/reports/{report_id}/sections/{section_id}/actions/{action_id}/execute
GET /api/v1/executions/{execution_id}
GET /api/v1/executions/{execution_id}/results
POST /api/v1/executions/{execution_id}/cancel
GET /api/v1/reviews/{review_id}
POST /api/v1/reviews/{review_id}/decision
```

The action-list response should explain readiness and disabled reasons using actual report context.

For execution, accept an idempotency key and expected report revision. Resolve the workflow binding server-side; do not let the professional submit arbitrary workflow definitions or unpublished versions.

The same idempotency key and request should return the original execution reference. Reject reuse of the key with a materially different payload.

Handle concurrent duplicate starts server-side. Disabling a button in the browser is not sufficient.

Persist a start request and use an outbox or equivalent recoverable mechanism to handle crashes between database writes and starting Temporal.

Return an execution reference promptly. Provide real status and meaningful step descriptions without fabricated progress percentages.

### Report result ownership

The workflow service produces a proposed result. FlipType owns applying that result to its report.

Return the action identity, pinned output contract, proposed content, evidence references, review state, source snapshot, and expected report revision.

Provide an integration adapter that applies accepted results through FlipType’s existing authorized save mechanism. Do not write directly into FlipType database tables from the workflow service.

Check revisions before applying. When report content changed during processing, show a conflict and require reconciliation rather than overwriting the professional’s work.

Track generation completed, professional accepted, and applied to report as separate states.

## 14. Provide a standalone FlipType integration workbench

Create a professional-facing test screen inside this repository demonstrating:

Select test report
→ Upload or select a source
→ View configured section actions
→ Execute action
→ View progress
→ Review evidence
→ Preview proposed result
→ Accept into the test report

Use the real backend, database, and Temporal worker.

A local test report store may simulate the host application’s report-saving boundary, but it must be labeled as an integration demonstration. Do not present it as a completed live FlipType integration.

Include frontend and backend integration examples under an appropriate folder such as:

`integrations/fliptype/`

Document the one-time integration needed for stable action IDs, action execution, progress, review requests, output handlers, and revision-aware result application.

Keep existing FlipType generation paths unchanged. Document a feature-flagged rollout path for later integration.

## 15. Implement the first complete example with Section 6.1

Prioritize two independently bound actions.

### Action A — Extract Database Counts

Implement this configurable workflow:

Resolve selected Radius Report
→ Load or create extraction
→ Locate relevant count-table evidence
→ Extract structured counts
→ Validate values and source references
→ Assign `radius.database_counts`
→ Request professional confirmation
→ Save approved structured result

Preserve reported database names, distance-band headings, count values, and evidence locations.

Distinguish an explicit zero from missing, unreadable, or unextracted information.

Do not assume database counts equal the number of unique properties. Do not force reconciliation rules unless the source structure supports them.

### Action B — Generate Factual Discussion

Implement:

Resolve approved `radius.database_counts`
→ Check source freshness and required inputs
→ Load published prompt
→ Render labeled evidence
→ Generate factual draft
→ Validate output
→ Save proposed narrative

This action must reuse the approved labeled evidence without unnecessarily rerunning document extraction.

The counts-only example must not generate REC, CREC, HREC, or property-risk conclusions.

Use a clearly marked synthetic PDF fixture with known expected results for automated testing. Support actual uploaded PDFs through the same processing path, while exposing coverage problems and uncertainties.

Test the real AI provider only when credentials and an explicit opt-in are configured. A mock provider is acceptable for deterministic tests, not as an undisclosed production implementation.

Preserve the design for later property-detail extraction, maps, and Section 9. Do not enable unimplemented workflows as working production actions.

For future Section 9 integration, retain compatibility with approved classification data such as `radius61_conclusion_items` and `selected_map_id_data` where those structures exist. Missing classifications must not become “no concerns.”

## 16. Preserve scheduling without bypassing controls

Reuse existing Temporal Schedule integration where available.

A schedule should resolve to an explicit published workflow version, authorized scope, input configuration, timezone, and overlap policy. Do not implement recurring execution through browser timers. Temporal’s Python SDK provides Schedule management and overlap controls.

Scheduled runs must follow the same source, approval, and output-protection rules as button-triggered runs.

Changing an active button binding must not silently repoint an existing pinned schedule. Provide an explicit update operation.

Scheduling enhancements are secondary to completing the working button-configuration, extraction, review, and labeled-GPT path.

## 17. Security, persistence, and operational requirements

Only internal FlipType platform administrators may publish workflows, configure bindings, or modify global extraction and prompt assets. Organization administrators must not automatically receive platform privileges.

Professionals may execute authorized actions and review permitted report evidence.

Enforce authorization on APIs, downloads, annotations, fact resolution, execution results, and review decisions. Never trust role flags or organization IDs from request bodies without validating authenticated context.

Keep Temporal access and provider credentials server-side. Use an authenticated backend integration boundary; do not expose Temporal directly to the browser.

Use existing identity integration when available. Any development-only authentication mode must be explicit, local, and disabled outside development.

Extend the existing schema with migrations for missing logical concepts such as action manifests, binding revisions, document annotations, evidence snapshots, review decisions, and outbox events. Avoid duplicate tables for equivalent existing functionality.

Update local startup configuration to include the administration application alongside the API, worker, database, and Temporal services. Preserve uploaded documents outside the source-code directory.

## 18. Tests, implementation order, and completion criteria

First complete the working path from administration configuration to accepted test-report result. Expand secondary screens only after that path works.

### Required automated verification

| Area | Required evidence |
| --- | --- |
| Administration | Drafts, mappings, labels, and bindings persist; incompatible publication or activation is rejected. |
| Source handling | Missing and ambiguous sources are explicit; provenance is retained; unchanged extraction is reused. |
| Label resolution | Required missing labels and conflicts block or request review; unauthorized facts are inaccessible. |
| Temporal execution | Supported plans execute; retries do not duplicate records; review survives worker restart. |
| Review | Duplicate delivery is harmless; stale and unauthorized decisions are rejected; corrections remain auditable. |
| Button execution | Requests resolve the correct binding; duplicate starts are controlled; changing a binding does not alter an existing run. |
| Result application | Output contracts are validated; stale report revisions prevent silent overwrite. |
| End-to-end | Both Section 6.1 actions work through the real admin UI, APIs, database, worker, and test integration screen. |

Include negative fixtures for missing evidence, conflicting values, incomplete extraction, and malformed GPT output.

Test extraction accuracy against known fixture expectations separately from JSON-schema validity.

Add a replay or equivalent compatibility test for the configured workflow runner. Run backend tests, frontend tests, and the frontend build. Report failures honestly.

### Final implementation report

Provide the actual repository path, changed components, migrations, routes, implemented activities, and commands used to run the application.

Show one saved binding, its published workflow configuration, a labeled-evidence record, and a sample execution result.

Clearly distinguish fully working behavior, explicitly mocked tests, remaining limitations, and the integration changes still required in FlipType.

Do not stop at empty classes, static screens, placeholder endpoints, or architecture documentation.

The primary acceptance criterion is that an administrator can configure and activate a button-bound workflow, and a professional can run it through extraction, labeled evidence, durable review, GPT drafting, and revision-aware result acceptance—without modifying workflow code for each configuration change.
