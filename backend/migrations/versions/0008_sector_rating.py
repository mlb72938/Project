"""sector rating: asset sector / industry and TWSE industry index history

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-06 12:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "assets", sa.Column("sector", sa.String(length=40), server_default="", nullable=False)
    )
    op.add_column(
        "assets", sa.Column("industry", sa.String(length=100), server_default="", nullable=False)
    )
    op.create_table(
        "tw_industry_index",
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("close", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("name", "date"),
    )


def downgrade() -> None:
    op.drop_table("tw_industry_index")
    op.drop_column("assets", "industry")
    op.drop_column("assets", "sector")
