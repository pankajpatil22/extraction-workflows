"""Transactional review outbox and administration lookup index.

Actions, immutable binding revisions, annotations, evidence snapshots, decision
revisions and test reports reuse the existing scoped records/links model.
"""

from alembic import op
import sqlalchemy as sa

revision = "003"
down_revision = "002"


def upgrade():
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("operation_key", sa.String(200), nullable=False, unique=True),
        sa.Column(
            "execution_id",
            sa.String(36),
            sa.ForeignKey("records.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "decision_id",
            sa.String(36),
            sa.ForeignKey("records.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_outbox_events_status", "outbox_events", ["status"])
    op.create_index(
        "ix_records_administration", "records", ["kind", "org", "status", "created"]
    )


def downgrade():
    op.drop_index("ix_records_administration", table_name="records")
    op.drop_table("outbox_events")
