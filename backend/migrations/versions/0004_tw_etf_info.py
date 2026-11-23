"""tw etf info: official TWSE / TPEx ETF data

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-24 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tw_etf_info",
        sa.Column("code", sa.String(length=10), nullable=False),
        sa.Column("symbol", sa.String(length=20), nullable=False),
        sa.Column("market", sa.String(length=10), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("index_name", sa.String(length=200), nullable=False),
        sa.Column("issuer", sa.String(length=200), nullable=False),
        sa.Column("manager", sa.String(length=100), nullable=False),
        sa.Column("inception_date", sa.Date(), nullable=True),
        sa.Column("listing_date", sa.Date(), nullable=True),
        sa.Column("has_foreign", sa.Boolean(), nullable=True),
        sa.Column("units", sa.Float(), nullable=True),
        sa.Column("nav", sa.Float(), nullable=True),
        sa.Column("nav_estimate", sa.Float(), nullable=True),
        sa.Column("price", sa.Float(), nullable=True),
        sa.Column("premium_pct", sa.Float(), nullable=True),
        sa.Column("quote_date", sa.Date(), nullable=True),
        sa.Column("aum", sa.Float(), nullable=True),
        sa.Column("holders", sa.Integer(), nullable=True),
        sa.Column("dividends", sa.JSON(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_index(op.f("ix_tw_etf_info_symbol"), "tw_etf_info", ["symbol"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_tw_etf_info_symbol"), table_name="tw_etf_info")
    op.drop_table("tw_etf_info")
