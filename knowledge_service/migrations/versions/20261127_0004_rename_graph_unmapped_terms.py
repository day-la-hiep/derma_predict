"""Đổi kb_unmapped_terms → graph_unmapped_terms; id node bỏ tiền tố "KB:" theo nhãn Neo4j mới."""
from alembic import op

revision = "0004_graph_unmapped_terms"
down_revision = "0003_drop_old_document_graph"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.rename_table("kb_unmapped_terms", "graph_unmapped_terms")
    op.execute("""UPDATE graph_unmapped_terms
        SET fact = regexp_replace(replace(fact::text, '"kb_', '"graph_'), '"KB:([A-Z])', '"\\1', 'g')::jsonb""")


def downgrade() -> None:
    op.rename_table("graph_unmapped_terms", "kb_unmapped_terms")
