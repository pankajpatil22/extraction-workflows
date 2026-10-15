"""Host boundary: use an existing authorized, revision-aware save implementation."""

from typing import Protocol
from jsonschema import validate
from .contracts import HANDLERS


class AuthorizedReportSaver(Protocol):
    def save_section(
        self, *, report_id: str, section_id: str, expected_revision: int, fields: dict
    ) -> dict: ...


def apply_proposed_result(
    host: AuthorizedReportSaver, proposal: dict, expected_revision: int
):
    handler = HANDLERS[proposal["result_handler_key"]]
    validate(proposal["output"], handler["schema"])
    # Only code-declared fields can be written. Never accept an arbitrary field path.
    value = (
        proposal["output"]["counts"]
        if handler["field"] == "database_counts"
        else proposal["output"]["narrative"]
    )
    return host.save_section(
        report_id=proposal["report_id"],
        section_id=proposal["section_id"],
        expected_revision=expected_revision,
        fields={handler["field"]: value},
    )
