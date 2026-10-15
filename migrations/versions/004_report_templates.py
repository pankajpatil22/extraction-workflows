"""Report template/content/mapping provenance lookup.

Template versions, components, semantic revisions, proposals and exports reuse
scoped records and foreign-key record_links. Embedded section/style/slot schemas
are immutable aggregates, not parallel document/workflow stores.
"""

from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.create_index(
        "ix_record_links_target_relation", "record_links", ["target_id", "relation"]
    )


def downgrade():
    op.drop_index("ix_record_links_target_relation", table_name="record_links")
