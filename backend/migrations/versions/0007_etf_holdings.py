"""etf holdings: full holdings in shares from issuer disclosures

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-06 12:20:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "etf_holding_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=10), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("basis", sa.String(length=10), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("total_units", sa.Float(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", "as_of", name="uq_etf_holding_snapshot"),
    )
    op.create_index(
        op.f("ix_etf_holding_snapshots_code"), "etf_holding_snapshots", ["code"], unique=False
    )
    op.create_table(
        "etf_holding_lines",
        sa.Column("snapshot_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("shares", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["snapshot_id"], ["etf_holding_snapshots.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("snapshot_id", "code"),
    )


def downgrade() -> None:
    op.drop_table("etf_holding_lines")
    op.drop_index(op.f("ix_etf_holding_snapshots_code"), table_name="etf_holding_snapshots")
    op.drop_table("etf_holding_snapshots")
