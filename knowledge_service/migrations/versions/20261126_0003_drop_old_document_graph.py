"""Bỏ luồng graph cũ của pipeline tài liệu: graph KB dựng bằng standard_kb (kb_seed/README.md)."""
import sqlalchemy as sa
from alembic import op

revision = "0003_drop_old_document_graph"
down_revision = "0002_kb_unmapped_terms"
branch_labels = None
depends_on = None

UUID_DEFAULT = sa.text("gen_random_uuid()")


def upgrade() -> None:
    # Hai bảng danh mục quan hệ PrimeKG/DermO (rỗng), trạng thái hai bước graph cũ và cấu hình graph trong profile
    op.drop_table("graph_relations")
    op.drop_table("graph_entity_types")
    op.execute("DELETE FROM document_stages WHERE stage_id IN ('graph', 'graph_index')")
    op.execute("UPDATE documents SET profile = profile - 'graph' WHERE profile ? 'graph'")


def downgrade() -> None:
    # Chỉ dựng lại cấu trúc bảng; trạng thái bước và cấu hình graph cũ không khôi phục (code cũ tự coi là chưa chạy)
    op.create_table(
        "graph_entity_types",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("label", sa.String(40), nullable=False),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("hint", sa.Text(), nullable=False),
        sa.Column("case_sensitive", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("label"),
    )
    op.create_table(
        "graph_relations",
        sa.Column("id", sa.String(64), primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("slot_id", sa.String(50), nullable=False),
        sa.Column("relation_type", sa.String(50), nullable=False),
        sa.Column("topic", sa.String(16), nullable=False),
        sa.Column("object_type", sa.String(40), nullable=False),
        sa.Column("topic_is_head", sa.Boolean(), nullable=False),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("display", sa.String(100), nullable=False),
        sa.Column("hint", sa.Text(), nullable=False),
        sa.Column("entity_hint", sa.Text(), nullable=False, server_default=""),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("slot_id"),
        sa.UniqueConstraint("relation_type"),
    )
