"""portfolio base currency, TW chips (institutional / margin), dividend calendar, rating calibration

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-07 02:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("base_currency", sa.String(length=3), server_default="TWD", nullable=False),
    )
    op.create_table(
        "tw_chips",
        sa.Column("code", sa.String(length=12), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("market", sa.String(length=8), nullable=False),
        sa.Column("foreign_net", sa.BigInteger(), nullable=True),
        sa.Column("trust_net", sa.BigInteger(), nullable=True),
        sa.Column("dealer_net", sa.BigInteger(), nullable=True),
        sa.Column("total_net", sa.BigInteger(), nullable=True),
        sa.Column("margin_balance", sa.BigInteger(), nullable=True),
        sa.Column("margin_change", sa.BigInteger(), nullable=True),
        sa.Column("short_balance", sa.BigInteger(), nullable=True),
        sa.Column("short_change", sa.BigInteger(), nullable=True),
        sa.PrimaryKeyConstraint("code", "date"),
    )
    op.create_index("ix_tw_chips_date", "tw_chips", ["date"])
    op.create_table(
        "tw_dividend_events",
        sa.Column("code", sa.String(length=12), nullable=False),
        sa.Column("ex_date", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=4), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("market", sa.String(length=8), nullable=False),
        sa.Column("cash_dividend", sa.Float(), nullable=True),
        sa.Column("stock_dividend", sa.Float(), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("code", "ex_date", "kind"),
    )
    op.create_index("ix_tw_dividend_events_ex_date", "tw_dividend_events", ["ex_date"])
    op.create_table(
        "rating_calibration",
        sa.Column("factor", sa.String(length=20), nullable=False),
        sa.Column("horizon", sa.Integer(), nullable=False),
        sa.Column("ic", sa.Float(), nullable=True),
        sa.Column("t_stat", sa.Float(), nullable=True),
        sa.Column("weeks", sa.Integer(), nullable=False),
        sa.Column("samples", sa.Integer(), nullable=False),
        sa.Column("symbols", sa.Integer(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("factor", "horizon"),
    )


def downgrade() -> None:
    op.drop_table("rating_calibration")
    op.drop_index("ix_tw_dividend_events_ex_date", table_name="tw_dividend_events")
    op.drop_table("tw_dividend_events")
    op.drop_index("ix_tw_chips_date", table_name="tw_chips")
    op.drop_table("tw_chips")
    op.drop_column("users", "base_currency")
