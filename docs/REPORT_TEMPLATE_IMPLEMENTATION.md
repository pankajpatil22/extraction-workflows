# Report Template Designer and Output Mapping

Repository: `pankajpatil22/extraction-workflows`, `/workspace/extraction-workflows`. This implements the uploaded specification saved as `docs/REPORT_TEMPLATE_ENHANCEMENT_PROMPT.md` in the existing standalone application. No original FlipType frontend/backend repository is changed.

## Working architecture

Three responsibilities remain distinct:

1. **Workflows** produce the same canonical structured result and evidence lineage as before.
2. **Output mappings** select typed values from that result and create a reviewable, revision-pinned proposal.
3. **Templates** arrange accepted semantic values into a document composition. DOCX and PDF consume that same composition.

The module is `app/report_templates/`: strict schemas, scoped/versioned services, APIs, the seven registered report Activities, shared composition, and two renderers. It deliberately avoids conflicting with the preexisting `app/templates.py` workflow starter module or replacing the existing Temporal runner. The React module is `admin-ui/src/report-templates.tsx` with its own styles, lazy-loaded from the existing application.

Templates, assignments, components, raster assets, output mappings, proposals, content revisions, render snapshots, compositions, artifacts and export records reuse the existing scoped `records` model, its uniqueness constraints and foreign-key provenance links. Styles, sections, fields and slots form a validated template-version aggregate rather than competing document/workflow stores. Migration **004** adds the target/relation index for these provenance lookups; no new dependency or lockfile change is needed.

## Run and restart

From the existing checkout on Windows:

```powershell
git pull origin main
uv sync --frozen
uv run python -m scripts.init_local
docker compose up -d --build
```

`init_local` preserves existing credentials. If port 5432 is blocked, change only the `app-db` host mapping to `127.0.0.1:15432:5432` and change the native `.env` DATABASE_URL host port to 15432. Container services keep `app-db:5432`. Keep existing database passwords and volumes; do not remove volumes to resolve a port conflict. Compose applies migration 004 through the existing migrate service.

The administration/workbench runs on local port **3000**, API/OpenAPI on **8000**, and the separate Temporal monitoring UI on **8233**. Cloud onboarding does not provide a browser preview. Local authentication bypass still requires **both** `APP_ENV=local` and `AUTH_ENABLED=false`; defaults enforce JWT authentication. Separate signed admin/professional identities are recommended for authorization testing.

```powershell
uv run python -m scripts.create_dev_token
uv run python -m scripts.create_dev_token --role professional
```

For native UI development: `cd admin-ui`, `npm ci`, `npm run dev` (5173); run API/worker against the existing services as documented in README. Avoid competing workers with different registered implementations on the same task queue.

## Administrator walkthrough

1. Complete/publish the existing Section 6.1 counts and factual-discussion workflows and publish their prompt. Activate their base button bindings in **Configure Button Workflow**. Existing bootstrap remains draft-only.
2. Create/select a report in **Professional Workbench**.
3. Open **Report Templates → Templates → Create Section 6.1 sample template**. This creates a real draft, not a static screen.
4. In the three-panel designer, select sections/blocks. Drag sections to reorder. Change displayed numbering while preserving stable IDs, choose parent sections, edit headings/boilerplate, add blocks, and configure styles/slots.
5. In **Styles & Branding**, upload a PNG/JPEG logo and edit shared styles, header/footer, paper and margins. Save/validate the draft, then **Publish template version**.
6. In **Templates**, activate an assignment (organization-specific or global where applicable) separately. **Pin to selected report** explicitly selects the immutable template version for the current report. Activating a default never silently changes existing reports.
7. In **Workflow Output Mappings**, select that published template, the counts action and its published workflow. Connect `/counts` to form field `section_6_1.database_counts` and content slot `report.section_6_1.database_table`. Validate/publish the mapping, then activate it on the button binding.
8. Select the discussion action and published workflow; map `/narrative` to `report.section_6_1.discussion`, publish and activate it separately.

**Configure Button Workflow → Output Mapping** links to this editor. The binding screen also selects compatible published mappings. Mapping publication alone does not activate or change a binding. The mapping editor's activation uses the existing binding's scope and revision; configure the correct base binding first.

## Formatting controls

- Stable sections and parent hierarchy, heading text/level, manual/automatic/no numbering, drag ordering, enable/optional flags, TOC inclusion, professional edit policy and section page breaks.
- Text, headings, dynamic slots, flow images/logos, explicit page breaks, contents lists, signatures, appendix text/references and pinned reusable components. Components are versioned single-block building blocks; compose multiple instances for larger layouts. Conditions support declared-slot existence or equality; the UI offers existence conditions.
- Shared style inheritance with cycle checks: Arial, Times New Roman, Courier New; explicit point sizes, normal/bold weight, color, alignment, before/after spacing, line-spacing multiplier, point indentation and keep-with-next. Blocks may use explicit overrides.
- Letter/A4 and explicit millimeter margins. Primary/secondary branding assets, organization display name, header/footer, confidentiality text, page numbers, default font and restricted cover metadata placeholders.
- Image width/height bounds, aspect-ratio preservation, alternative text and document-flow placement. Arbitrary URLs, HTML, CSS, SVG, JavaScript, filesystem paths and template expressions are not accepted.
- Typed slots: text, normalized rich-text paragraphs, number, date, boolean, table, image asset reference, object and collection. Fields are reusable views of slots, with label/description, display order, edit policy and validation inherited from the slot schema. Advanced structured schemas remain editable as JSON; the overall designer and counts editor are visual.

Stable IDs are separate from display labels/numbers. The browser test changes `6.1` to displayed `6.3` and still executes/matches the Section 6.1 workflow binding correctly.

## Mapping and professional flow

Output sources use **RFC 6901 JSON Pointer relative to `result.data.output`**. `result_id` is an artifact port, not a document-ready value. The editor lists the actual allowlisted action-result contract. Source/target structural schemas are checked at mapping publication, and actual transformed values are validated again before proposal creation and acceptance. Narrow target constraints can still reject particular runtime values.

Registered transformations are identity, scalar prefix/suffix string formatting, ISO-date formatting (`iso`, `long`, `short`), explicit object-field selection and validated counts-table column renaming. No expression/code evaluator is used. Missing output blocks by default; API rules may explicitly skip an optional mapping. All mappings require review and use `propose_revision`; no automatic overwrite mode exists.

The form-table and report-table mappings resolve to **one canonical slot revision**, not independently editable copies. The proposal retains one original workflow result, target aliases, original proposed values and evidence IDs. The professional opens **Report Templates → Professional Report** to:

1. Fill authorized cover/report metadata before generating proposals.
2. Execute counts in **Professional Workbench**, review its evidence in **Review Queue**, then review/accept/reject the mapped proposal in **Professional Report**.
3. Execute discussion, which reuses approved labels without another extraction. Accept or correct its mapped text.
4. Edit permitted accepted content separately, with an explanation. Each save creates new immutable content revisions with previous-revision links and preserved original generated values.
5. Generate DOCX/PDF and download or view the actual rendered PDF. Only accepted content is included; pending proposals are never exported.

Every write uses the expected report revision. Changed report/template versions or stale evidence block acceptance instead of overwriting. Duplicate identical decisions are harmless; materially different repeated decisions conflict. Unsaved metadata/content drafts keep the revision at which editing started; background refresh cannot silently rebase those edits. Metadata should be completed before executing workflows, since changing it also advances the report revision.

An execution pins exact binding, workflow, output mapping and report-template versions. Report exports additionally pin template JSON, accepted content, metadata, component/asset references and report revision before Temporal starts. Editing a draft or publishing a successor cannot change an existing run. Explicit template migrations preserve accepted values only when their stable slot types/schemas remain compatible; incompatible migration is rejected. Issued reports, when marked by the authoritative host, reject content/template changes; this module does not add an issuance/approval ceremony.

## Temporal rendering

The existing registered configured-workflow runner executes:

```text
report.resolve_template → report.load_content → report.compose
→ report.validate → report.render_docx → report.render_pdf → report.save_export
```

All seven are server-registered Activities with reference-only ports and version `1.0.0`. Rendering/database/artifact I/O stays outside deterministic workflow code. API validation performs preflight and commits an immutable start snapshot; the Activities load it, compose, validate and render the artifacts. The existing recoverable start dispatcher handles crashes between commit and Temporal start. Activity writes use execution/node operation keys; retries reuse stored outputs/artifacts. The workflow interpreter itself is unchanged; existing v1/v2 replay/review/retry tests continue to pass.

Missing required slots, malformed metadata placeholders and stale source evidence block final rendering. Draft previews explicitly contain missing-content markers and cannot be represented as accepted exports. Export history records template/version, report revision, branding asset versions, composition ID, timestamp, renderer version, both artifact references and preview status. Downloads require report authorization.

## API contracts

All routes are under `/api/v1`. Exact strict request models appear in OpenAPI.

| Resource | Operations |
| --- | --- |
| `/report-templates` | GET; POST `{key, configuration_scope, data}` |
| `/report-templates/{id}` | GET; PUT draft `{key, expected_revision, data}` |
| `/report-templates/{id}/validate`, `/publish`, `/archive` | POST |
| `/report-templates/{id}/duplicate` | POST `{key?}`; creates own-tenant draft/new version |
| `/report-template-starter` | POST; synthetic Phase I draft starter |
| `/report-template-assignments` | GET; POST `{template_id, expected_revision, global_default}` |
| `/reports/{id}/template` | POST `{template_id?, expected_revision, reason}`; resolve assignment or explicitly migrate |
| `/report-styles`, `/report-content-slots`, `/form-field-definitions` | GET `?template_id=...`; versioned aggregate registries |
| `/report-components` | GET; POST `{key, element}` creates immutable component version |
| `/report-brand-assets` | GET; multipart POST `file` PNG/JPEG, decoded and normalized |
| `/report-brand-assets/{id}/content` | Authorized GET image |
| `/workflow-output-mappings` | GET; POST `{key,template_id,workflow_id,action_id,mode,rules}` publishes checked version |
| `/workflow-output-mappings/{id}` | PUT same contract creates a successor version |
| `/report-mapping-contracts` | GET actual registered action output schemas |
| `/reports/{id}/content` | GET values/field aliases/history; PATCH `{expected_revision,changes,reason}` |
| `/reports/{id}/metadata` | PATCH `{expected_revision,values}` restricted metadata keys |
| `/executions/{id}/proposals`, `/reports/{id}/proposals` | Authorized GET |
| `/executions/{id}/proposals/{proposal_id}/accept` or `/reject` | POST `{expected_revision,decision_id,reason,corrections?}` |
| `/executions/{id}/proposals/{proposal_id}/integration-patch` | GET host integration DTO; proposal status is explicit |
| `/reports/{id}/render` | POST `{expected_revision,preview:false}` plus `Idempotency-Key`; returns execution promptly |
| `/report-templates/{id}/preview?report_id=...` | POST `{expected_revision,preview:true}`; actual Temporal render |
| `/reports/{id}/exports` | Authorized GET export history |
| `/report-exports/{id}/docx` or `/pdf` | Authorized binary GET |

The existing `/section-bindings` request adds optional `output_mapping_id`. Existing execution/results/review APIs are reused. Legacy results continue through the existing host handler; **mapped executions reject legacy acceptance**, so it cannot bypass destination policy.

## Examples and verified output

`examples/report_template_demo/` contains captures from a real HTTP → PostgreSQL → Temporal → professional acceptance → export run:

- `configuration-and-results.json`: actual immutable template, field definitions, two mappings, binding revisions, proposals, accepted content/edit history and export metadata.
- `template.json`, `form-fields.json`, `output-mappings.json`: extracted configuration examples.
- `section61.docx` and `section61.pdf`: actual generated documents, not JSON placeholders.
- `page-1.png` through `page-3.png`: rasterized PDF pages for layout inspection.

The source and logo are explicitly synthetic. Drafting uses the **mock provider**, disclosed in the UI, result flags and capture; the final sample includes a traceable scripted professional edit of that proposal. This is not a live GPT or live FlipType integration claim. No benchmark/finished report was used as production evidence.

Programmatic checks verify headings/order, database table, explicit zero counts, edited narrative, logo image, three PDF pages, footer/page numbers, DOCX margin/font/size and PAGE field. Rendered cover and Section 6.1 pages were visually inspected for missing/clipped content and logo proportions.

## Validation

```bash
# Backend with real Temporal and optional disposable-schema PostgreSQL:
RUN_TEMPORAL_TESTS=1 uv run pytest -q
# Securely inject POSTGRES_TEST_URL for PostgreSQL-specific verification.
cd admin-ui
npm test
npm run build
cd ..
# Auth enabled; JWT settings must match backend. Uses short-lived separate identities:
UI_URL=http://127.0.0.1:3000 uv run python -m scripts.test_admin_e2e
# Explicit short-lived token environment variables, or strictly local bypass:
uv run python -m scripts.demo_report_templates
```

Final results are recorded below after the last container verification. Backend tests cover template publishing, style inheritance/cycles, stable IDs, default/org precedence, version pinning, components/conditions, mapping mismatch/missing destinations, proposals, duplicate decisions, tenant/role isolation, edited-value preservation, canonical form/content synchronization, stale revisions, incompatible template migration, required content, raster validation and actual DOCX/PDF rendering. Existing Temporal replay/review/retry/cancellation tests remain included. Frontend tests cover inherited style presentation, zero versus missing values and retention of dirty metadata/original edit revisions.

## Renderer and initial-scope limits

- The canvas is an **approximate** page-oriented view, not a word processor. Actual export preview uses the produced PDF. DOCX and PDF share canonical content/style values but exact visual/page parity is not claimed.
- DOCX uses python-docx and named fonts. PDF uses PyMuPDF Story with securely bundled font equivalents: Arial → Nimbus Sans, Times New Roman → serif/Charis SIL, Courier New → monospace. DOCX appearance depends on fonts installed in the consuming word processor.
- PDF/DOCX text, headings, tables, page breaks, flow images, margins and repeated page furniture work. PDF line wrapping/table splitting and keep-with-next behavior may differ from Word. PDF table headers are not guaranteed to repeat across pages. Long tables/complex Unicode/font wrapping need representative organization-specific QA; rendering is capped at 250 PDF pages.
- The TOC is a static heading list without synchronized page references or links. DOCX page numbering uses a PAGE field that Word/LibreOffice updates; PDF numbers are rendered immediately. Headers/footers are text and use bounded space; elaborate multi-column furniture, floating objects, tracked changes, footnotes, advanced signature signing and Word-like pagination are not implemented.
- Rich text is normalized paragraph text, not arbitrary HTML/formatting markup. Advanced structured slots/defaults are API/schema contracts; the initial professional visual table editor targets the counts contract. Defaults are not automatically treated as professionally accepted evidence.
- Global templates can be duplicated into a signed tenant scope and branded there. Administrators cannot impersonate another organization by putting its ID in a body; they must use an identity legitimately scoped to that organization. Brand references are versioned and cannot cross tenant boundaries.
- This initial UI demonstrates Phase I/Section 6.1; template APIs support other report types, but new host actions/result contracts still require registered developer integration. Existing extraction limitations (native supported tables; no OCR/general vendor-layout guarantees) remain unchanged.
- Live AI, S3 and live FlipType integration remain unverified. The local report store is always labeled an integration demonstration.

## FlipType integration

`integrations/fliptype/report_writer.py` defines a `ReportPatch` and `AuthorizedReportWriter` protocol. Implement it against FlipType's existing authenticated report/form save mechanism. The host must independently validate stable destination contracts, professional permission, proposal deduplication and expected report revision, then atomically update canonical values and form/report views. Do not let configuration supply SQL, arbitrary write paths or remote endpoints.

The proposal integration-patch API returns semantic values, form aliases, exact template/mapping IDs, original expected revision and evidence IDs. It is a proposal DTO, not permission to apply an unreviewed result. For accepted corrections, use the decided proposal's correction/audit record and host's own professional acceptance transaction. The host remains authoritative for report IDs, membership, current revisions, approved/issued status and accepted field/content storage. Existing standalone domain functions currently load only authorized demo reports; a live report-context/snapshot adapter must be supplied before enabling live use. Gate rollout behind a host feature flag and leave current generation paths intact until host authorization/revision tests pass.

## Files created and modified

- `admin-ui/nginx.conf`
- `README.md`
- `admin-ui/e2e/workbench.spec.ts`
- `admin-ui/src/main.tsx`
- `admin-ui/src/report-templates.css`
- `admin-ui/src/report-templates.test.tsx`
- `admin-ui/src/report-templates.tsx`
- `app/activities.py`
- `app/contracts.py`
- `app/db.py`
- `app/domain.py`
- `app/intelligence.py`
- `app/main.py`
- `app/report_templates/__init__.py`
- `app/report_templates/activities.py`
- `app/report_templates/api.py`
- `app/report_templates/renderers.py`
- `app/report_templates/sample.py`
- `app/report_templates/schemas.py`
- `app/report_templates/service.py`
- `app/security.py`
- `app/studio.py`
- `docs/REPORT_TEMPLATE_ENHANCEMENT_PROMPT.md`
- `docs/REPORT_TEMPLATE_IMPLEMENTATION.md`
- `examples/report_template_demo/configuration-and-results.json`
- `examples/report_template_demo/form-fields.json`
- `examples/report_template_demo/output-mappings.json`
- `examples/report_template_demo/page-1.png`
- `examples/report_template_demo/page-2.png`
- `examples/report_template_demo/page-3.png`
- `examples/report_template_demo/section61.docx`
- `examples/report_template_demo/section61.pdf`
- `examples/report_template_demo/template.json`
- `examples/synthetic_logo.png`
- `integrations/fliptype/README.md`
- `integrations/fliptype/report_writer.py`
- `migrations/versions/004_report_templates.py`
- `scripts/demo_report_templates.py`
- `tests/test_report_templates.py`

## Final verification record

- **90 backend tests passed, 1 skipped** with real Temporal and disposable-schema PostgreSQL integration enabled. Only live-AI opt-in was skipped.
- **9 frontend tests passed** and the TypeScript/Vite production build passed. The new template module is lazy-loaded.
- **2 real browser scenarios passed**: the existing extraction/review/workbench flow and visual template/style/logo/mapping configuration through accepted, professionally edited content and actual DOCX/PDF download. Native UI and container UI were both exercised.
- The separate synthetic HTTP/Temporal demonstration generated both documents and checked canonical form/report synchronization, extraction reuse, source counts, image embedding and edited narrative. Actual PDF pages were inspected.
- Migration 004 applied and Alembic model comparison reported no pending schema operations. Both final images were rebuilt; unused project build images/cache were cleared after a workspace disk-limit failure, without removing database or artifact volumes.

Live AI/S3 and live FlipType saves were not tested or claimed.

The UI proxy resolves the API through Docker DNS with a short refresh interval, so recreating the API container does not leave a stale upstream IP and persistent 502 responses.
