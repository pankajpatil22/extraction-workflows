# FlipType integration boundary

This folder is an adapter contract, not a modification of the real FlipType application.

1. Verify/register stable host action IDs through a versioned action manifest; the bundled IDs are the proposed Section 6.1 demonstration identifiers.
2. Authenticate the workflow service using a trusted backend-issued identity with project/report memberships. Never send platform/admin flags from untrusted browser bodies.
3. Supply authorized report context and current revision. List contextual actions, display readiness, and execute only the server-selected published binding with an idempotency key and expected report revision.
4. Poll execution status/results and display review requests. Use stable decision IDs and expected evidence revisions; corrections retain originals.
5. On explicit professional acceptance, pass the allowlisted typed proposal to `apply_proposed_result`. Implement `AuthorizedReportSaver.save_section` using FlipType's **existing authorized revision-aware save mechanism**. The supplied runnable implementation is only the clearly labeled local test-report store.
6. Roll out the host button integration behind a feature flag. Leave existing generation paths unchanged until each registered contract/save mapping has been verified.

The workflow service does not accept an arbitrary report field path or SQL statement, expose Temporal to the browser, assert that a counts total is a unique-property total, or create environmental classifications. Property/map/Section 9 buttons are not enabled. When classification structures such as `radius61_conclusion_items` or `selected_map_id_data` are absent, the adapter must surface missing information rather than infer “no concerns.”
