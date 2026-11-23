"""asset type classification: subtype, exchange, type_source; clean up demo assets

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-24 10:00:00

- 新增 assets.asset_subtype / exchange / type_source
- 依代號規則修正能確定的類型（不連網路；其餘在下次行情更新時由資料來源修正）
- 刪除以模擬資料建立、且沒有任何觀察清單或持倉使用的商品（舊版查不到代號時會自動產生）
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 與 app/services/classify.py 相同的規則，複製一份以固定這次遷移的行為
_TW = re.compile(r"^(\d{4,6}[A-Z]?)\.(TW|TWO)$")
_TW_ETF_SUFFIX = {"A": "主動式", "B": "債券", "L": "槓桿", "R": "反向", "U": "期貨/商品"}


def _rule(symbol: str) -> tuple[str, str] | None:
    s = symbol.upper()
    if s.startswith("^"):
        return "index", ""
    if s.endswith("=X"):
        return "fx", ""
    if s.endswith("=F"):
        return "futures", ""
    if re.search(r"-(USD|USDT|USDC|EUR|TWD|BTC|ETH)$", s):
        return "crypto", ""
    m = _TW.match(s)
    if m and m.group(1).startswith("00"):
        code = m.group(1)
        return "etf", _TW_ETF_SUFFIX.get(code[-1], "") if code[-1].isalpha() else ""
    return None


def upgrade() -> None:
    with op.batch_alter_table("assets") as batch:
        batch.add_column(
            sa.Column("asset_subtype", sa.String(length=40), server_default="", nullable=False)
        )
        batch.add_column(
            sa.Column("exchange", sa.String(length=60), server_default="", nullable=False)
        )
        batch.add_column(
            sa.Column("type_source", sa.String(length=10), server_default="user", nullable=False)
        )

    conn = op.get_bind()
    assets = sa.table(
        "assets",
        sa.column("id", sa.Integer),
        sa.column("symbol", sa.String),
        sa.column("asset_type", sa.String),
        sa.column("asset_subtype", sa.String),
        sa.column("type_source", sa.String),
        sa.column("data_source", sa.String),
    )
    for row in conn.execute(sa.select(assets.c.id, assets.c.symbol)).all():
        if hit := _rule(row.symbol):
            conn.execute(
                assets.update()
                .where(assets.c.id == row.id)
                .values(asset_type=hit[0], asset_subtype=hit[1], type_source="auto")
            )

    # 假商品：模擬資料建立、沒人觀察也沒人持有（price_bars 以 ON DELETE CASCADE 一併刪除）
    conn.execute(
        sa.text(
            "DELETE FROM price_bars WHERE asset_id IN ("
            " SELECT id FROM assets WHERE data_source = 'demo'"
            " AND id NOT IN (SELECT asset_id FROM watchlist_items)"
            " AND id NOT IN (SELECT asset_id FROM holdings))"
        )
    )
    conn.execute(
        sa.text(
            "DELETE FROM assets WHERE data_source = 'demo'"
            " AND id NOT IN (SELECT asset_id FROM watchlist_items)"
            " AND id NOT IN (SELECT asset_id FROM holdings)"
        )
    )


def downgrade() -> None:
    # 刪除的模擬商品無法還原（它們本來就是假資料）；類型欄位保留修正後的值
    with op.batch_alter_table("assets") as batch:
        batch.drop_column("type_source")
        batch.drop_column("exchange")
        batch.drop_column("asset_subtype")
