"""Giữ dữ kiện chưa nối được vào KB để đọc lại và chuẩn hoá sau."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002_kb_unmapped_terms"
down_revision = "0001_init_knowledge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "kb_unmapped_terms",
        sa.Column("patient_id", sa.Text(), primary_key=True),
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("first_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_confirmed", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sources", JSONB(), nullable=False),
        sa.Column("fact", JSONB(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("kb_unmapped_terms")
