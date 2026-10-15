"""Revision-aware host boundary. Implement this against FlipType's authorized API.

No database connections, remote URL configuration, or role flags come from mapping
configuration. Host implementations must authorize report access and allowlist
stable targets independently before saving a patch.
"""

from typing import Protocol
from dataclasses import dataclass
from jsonschema import validate


@dataclass(frozen=True)
class ReportPatch:
    report_id: str
    expected_revision: int
    template_id: str
    mapping_id: str
    proposal_id: str
    semantic_values: dict
    field_views: dict[str, str]
    evidence_ids: tuple[str, ...]


class AuthorizedReportWriter(Protocol):
    def save_report_revision(
        self, patch: ReportPatch, *, authenticated_subject: str
    ) -> dict:
        """Authorize scope, deduplicate proposal ID, CAS revision, save atomically."""
        ...


def apply_patch(
    saver: AuthorizedReportWriter,
    patch: ReportPatch,
    *,
    authenticated_subject: str,
    allowed_slot_schemas: dict,
    allowed_field_slots: dict[str, str],
):
    # The host's registered contracts are authoritative, not arbitrary template keys.
    for slot, value in patch.semantic_values.items():
        if slot not in allowed_slot_schemas:
            raise ValueError("Host has not registered destination " + slot)
        validate(value, allowed_slot_schemas[slot])
    if any(
        allowed_field_slots.get(field) != slot
        for field, slot in patch.field_views.items()
    ):
        raise ValueError("Host has not registered the form-field destination")
    if set(patch.field_views.values()) - set(patch.semantic_values):
        raise ValueError("Field view has no canonical value")
    return saver.save_report_revision(
        patch, authenticated_subject=authenticated_subject
    )
