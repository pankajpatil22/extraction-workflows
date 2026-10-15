"""Revision-aware decisions, corrections, and transactional Temporal delivery intents."""

from datetime import datetime, timezone
from sqlalchemy import select
from fastapi import HTTPException
from jsonschema import validate
from .db import Record, OutboxEvent, put, get_record
from .domain import fetch, digest, audit, fact_fresh
from .activities import resolve


def decide(s, r, body, u):
    if body.decision_id is None or body.expected_revision is None:
        raise HTTPException(
            422, "A decision_id and expected_revision are required for this review"
        )
    if body.decision == "correction_requested" and not body.comment:
        raise HTTPException(422, "Explain the requested correction")
    content = {
        "review_id": r.id,
        "decision": body.decision,
        "corrections": body.corrections,
        "comment": body.comment,
        "expected_revision": body.expected_revision,
    }
    old = s.scalar(
        select(Record).where(
            Record.kind == "review_decision",
            Record.org == u.org,
            Record.key == body.decision_id,
        )
    )
    if old:
        if old.data["request"] != content:
            raise HTTPException(409, "Decision ID reused with different content")
        return r
    if r.status not in {"pending", "correction_requested"}:
        raise HTTPException(409, "Review is already finalized")
    if r.data["revision"] != body.expected_revision:
        raise HTTPException(409, "Outdated review revision; reload evidence")
    e = get_record(s, r.data["execution_id"], "execution")
    if e.status in {"cancelled", "cancel_requested", "failed", "completed"}:
        raise HTTPException(409, "Execution is no longer awaiting review")
    deadline = r.created
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    if r.data.get("deadline_seconds") is not None and (
        datetime.now(timezone.utc) - deadline
    ).total_seconds() > r.data["deadline_seconds"]:
        raise HTTPException(409, "Review deadline has expired")
    facts = [fetch(s, id, u, "fact", lock=True) for id in r.data["fact_ids"]]
    if (
        digest(
            [
                {"id": f.id, "value": f.data["value"], "version": f.version}
                for f in facts
            ]
        )
        != r.data["fingerprint"]
    ):
        raise HTTPException(409, "Evidence revision changed; reload the review")
    if any(not fact_fresh(s, f) for f in facts):
        raise HTTPException(
            409, "Review evidence was superseded or its source is stale"
        )
    if set(body.corrections) - {f.id for f in facts}:
        raise HTTPException(422, "Correction targets must belong to this review")
    if body.corrections and (body.decision != "approved" or not body.comment):
        raise HTTPException(422, "Corrections require approval and an explanation")
    approved = []
    for f in facts:
        if f.id in body.corrections:
            value = body.corrections[f.id]
            for label in f.data["labels"]:
                from .domain import metadata

                version = f.data.get("label_versions", {}).get(
                    label, f.data.get("label_version", 1)
                )
                choices = [
                    l
                    for l in metadata(s, "label", u.org)
                    if l.key == label and l.version == version
                ]
                own = [l for l in choices if l.org == u.org]
                pinned_id = f.data.get("label_definition_ids", {}).get(
                    label
                ) or f.data.get("label_id")
                definition = (
                    get_record(s, pinned_id, "label")
                    if pinned_id
                    else (own or choices or [None])[0]
                )
                if definition is None:
                    raise HTTPException(409, "Pinned label definition is unavailable")
                validate(value, definition.data["validation_schema"])
            replacement = put(
                s,
                kind="fact",
                org=f.org,
                project=f.project,
                report=f.report,
                key=body.decision_id + ":" + f.id,
                status="approved",
                version=f.version + 1,
                data={
                    **f.data,
                    "value": value,
                    "supersedes": [f.id],
                    "correction_actor": u.sub,
                    "correction_explanation": body.comment,
                    "original_fact_id": f.id,
                },
            )
            f.data = {**f.data, "superseded_by": replacement.id}
            approved.append(replacement.id)
        else:
            if body.decision in {"approved", "rejected"} and f.status in {
                "pending",
                "correction_requested",
            }:
                f.status = body.decision
            approved.append(f.id)
    decision = put(
        s,
        kind="review_decision",
        org=r.org,
        project=r.project,
        report=r.report,
        key=body.decision_id,
        status=body.decision,
        data={
            "request": content,
            "review_id": r.id,
            "execution_id": e.id,
            "actor": u.sub,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "original_fact_ids": r.data["fact_ids"],
            "fact_ids": approved,
            "expected_revision": body.expected_revision,
        },
    )
    r.status = body.decision
    r.data = {
        **r.data,
        "revision": r.data["revision"] + 1,
        "decision_id": decision.id,
        "approved_fact_ids": approved,
        "actor": u.sub,
        "comment": body.comment,
    }
    if body.decision == "approved":
        labels = sorted(
            {l for id in approved for l in get_record(s, id, "fact").data["labels"]}
        )
        resolved = resolve(s, e, labels, "approved_only")
        # Freeze the actual reviewed revisions, not mutable future "latest" values.
        facts_map = {}
        for label in labels:
            group = [
                get_record(s, id, "fact")
                for id in approved
                if label in get_record(s, id, "fact").data["labels"]
            ]
            if len({digest(f.data["value"]) for f in group}) != 1:
                raise HTTPException(
                    409, "Review contains conflicting values for the same label"
                )
            facts_map[label] = {
                "value": group[0].data["value"],
                "status": "approved",
                "fact_ids": [f.id for f in group],
                "sources": [
                    {
                        "document_id": f.data["document_id"],
                        "location": f.data["location"],
                        "evidence": f.data["evidence"],
                    }
                    for f in group
                ],
            }
        snap = put(
            s,
            kind="evidence_snapshot",
            org=e.org,
            project=e.project,
            report=e.report,
            key=e.id + ":review:" + decision.id,
            data={
                "facts": facts_map,
                "missing_labels": [],
                "conflicts": [],
                "fact_ids": approved,
                "review_id": r.id,
                "decision_id": decision.id,
                "execution_id": e.id,
            },
        )
        e.data = {
            **e.data,
            "evidence_snapshot_id": snap.id,
            "reviewed_fact_ids": approved,
        }
    s.add(
        OutboxEvent(
            operation_key="review:" + decision.id,
            execution_id=e.id,
            decision_id=decision.id,
        )
    )
    audit(s, u, "decide_evidence_review", r)
    return r
