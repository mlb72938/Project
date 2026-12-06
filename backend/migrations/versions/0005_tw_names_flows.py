"""tw names and flows: ETF full names, daily creation/redemption, TWSE/TPEx securities

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-06 12:00:00

- tw_etf_info.full_name：法定全名（name 改存交易簡稱）
- tw_etf_info.units_change：與前一營業日相比的單位數增減（申贖）
- tw_etf_flows：每日已發行單位數與申贖，逐日累積
- tw_securities：上市櫃證券的交易簡稱、收盤價、產業別
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tw_etf_info",
        sa.Column("full_name", sa.String(length=300), server_default="", nullable=False),
    )
    op.add_column("tw_etf_info", sa.Column("units_change", sa.Float(), nullable=True))
    op.create_table(
        "tw_etf_flows",
        sa.Column("code", sa.String(length=10), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("units", sa.Float(), nullable=False),
        sa.Column("units_change", sa.Float(), nullable=True),
        sa.Column("nav", sa.Float(), nullable=True),
        sa.Column("price", sa.Float(), nullable=True),
        sa.Column("premium_pct", sa.Float(), nullable=True),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("gap", sa.Boolean(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("code", "date"),
    )
    op.create_table(
        "tw_securities",
        sa.Column("code", sa.String(length=10), nullable=False),
        sa.Column("market", sa.String(length=10), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("full_name", sa.String(length=300), nullable=False),
        sa.Column("industry_code", sa.String(length=4), nullable=False),
        sa.Column("close", sa.Float(), nullable=True),
        sa.Column("quote_date", sa.Date(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("code"),
    )


def downgrade() -> None:
    op.drop_table("tw_securities")
    op.drop_table("tw_etf_flows")
    op.drop_column("tw_etf_info", "units_change")
    op.drop_column("tw_etf_info", "full_name")
