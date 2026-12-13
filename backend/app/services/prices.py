"""行情快取：從資料來源抓取並寫入 PostgreSQL，再由 DB 讀出做分析。"""

import logging
from datetime import UTC, datetime, timedelta

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.crawler import tw_market, twse
from app.models import Asset, PriceBar, TwSecurity
from app.services import classify
from app.services.market_data import (
    FetchResult,
    MarketDataError,
    SymbolNotFound,
    fetch_history,
    period_bars,
    search_symbols,
)

logger = logging.getLogger(__name__)

FETCH_PERIOD = "5y"
STALE_AFTER = timedelta(hours=12)
# 台股單日漲跌限制 10%（槓桿、海外 ETF 沒有限制，實測最大約 ±20%）；
# 收盤價一天內變成 3 倍以上或三分之一以下，只可能是資料來源沒還原的分割或反分割
SPLIT_JUMP = 3.0


def adjust_unrecorded_splits(symbol: str, frame: pd.DataFrame) -> pd.DataFrame:
    """台股：資料來源沒記錄的分割／反分割（例：00632R 2024-12 反分割），

    把之前的價格換算成同一基準，報酬與波動才不會在那一天跳一大段。
    """
    if not classify.tw_code(symbol) or len(frame) < 2:
        return frame
    ratio = frame["close"] / frame["close"].shift(1)
    jumps = ratio[(ratio >= SPLIT_JUMP) | (ratio <= 1 / SPLIT_JUMP)]
    if jumps.empty:
        return frame
    out = frame.copy()
    for day, r in jumps.items():
        before = out.index < day
        out.loc[before, ["open", "high", "low", "close"]] *= r
        out.loc[before, "volume"] = (out.loc[before, "volume"] / r).round()
        logger.info("%s 在 %s 價格變為 %.2f 倍，視為分割並還原之前的價格", symbol, day, r)
    return out


def fill_missing_close(db: Session, asset: Asset, result: FetchResult) -> pd.DataFrame:
    """補上來源缺收盤價的日期，否則那一天會整個消失（例：2026-12-11 的 0050 等 10 檔 ETF）。

    台股用證交所、櫃買中心的官方收盤價；官方資料只有最新一天，之後更新時沿用當時補上的值。
    兩者都沒有就維持缺漏，不用推估值填補。
    """
    frame, gaps = result.frame, result.unclosed
    if gaps is None or gaps.empty:
        return frame
    code = classify.tw_code(asset.symbol)
    official = db.get(TwSecurity, code) if code else None
    stored = {
        b.date: b
        for b in db.scalars(
            select(PriceBar).where(PriceBar.asset_id == asset.id, PriceBar.date.in_(gaps.index))
        )
    }
    filled = {}
    for day, r in gaps.iterrows():
        if official is not None and official.close and official.quote_date == day:
            close = official.close
        elif (old := stored.get(day)) and old.open:
            # 之後若有除權息，開盤價會重新還原；收盤價按同一比例換算
            close = old.close * r.open / old.open
        else:
            continue
        filled[day] = {
            "open": r.open,
            "high": max(r.high, close),
            "low": min(r.low, close),
            "close": close,
            "volume": r.volume,
        }
    if not filled:
        return frame
    logger.info("%s 來源缺收盤價，已補上：%s", asset.symbol, ", ".join(map(str, filled)))
    return pd.concat([frame, pd.DataFrame.from_dict(filled, orient="index")]).sort_index()


def drop_closed_days(db: Session, symbol: str, frame: pd.DataFrame) -> pd.DataFrame:
    """台股：去掉休市日的假行情（例：2026-10-23，Yahoo 沿用前一天收盤價、成交量 0）。

    成交量 0、價格不動不等於休市：分割前的停牌、沒有成交的日子也是這樣，
    所以還要有證交所的休市標記。標記隔天才會寫入，之後更新行情時就會去掉。
    """
    if not classify.tw_code(symbol):
        return frame
    flat = (frame["volume"] == 0) & (frame["high"] == frame["low"])
    if not flat.any() or not (closed := tw_market.closed_days(db, frame.index[flat])):
        return frame
    logger.info("%s 略過休市日的行情：%s", symbol, ", ".join(map(str, sorted(closed))))
    return frame[~(flat & frame.index.isin(closed))]


def normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper()


def get_asset(db: Session, symbol: str) -> Asset | None:
    return db.scalar(select(Asset).where(Asset.symbol == normalize_symbol(symbol)))


def find_asset(db: Session, symbol: str) -> Asset | None:
    """依使用者輸入找目錄中的商品（台股只輸入數字時，比對 .TW 與 .TWO）。"""
    for cand in classify.candidates(symbol):
        if asset := get_asset(db, cand):
            return asset
    return None


def ensure_asset(db: Session, symbol: str, name: str = "", asset_type: str | None = None) -> Asset:
    """取得商品；目錄中沒有就先抓行情、判斷類型，成功後才建立。

    asset_type 只是提示：資料來源或代號規則能判斷時以判斷結果為準。
    查無代號拋出 SymbolNotFound（附建議代號），連線等錯誤拋出 MarketDataError。
    """
    if asset := find_asset(db, symbol):
        return asset
    tried = classify.candidates(symbol)
    result, found, last_exc = None, None, None
    for cand in tried:
        try:
            result, found = fetch_history(cand, FETCH_PERIOD), cand
            break
        except SymbolNotFound as exc:
            last_exc = exc
        except MarketDataError:
            raise
    if result is None:
        suggestions = search_symbols(symbol.strip())
        if len(tried) > 1:  # 輸入的是台股代號：只建議台股，避免出現無關的海外基金
            suggestions = [x for x in suggestions if classify.tw_code(x)]
        raise SymbolNotFound(" / ".join(tried), suggestions) from last_exc
    asset = Asset(symbol=found, name=name)
    _apply_result(asset, result, hint=asset_type)
    # 台股 ETF 以官方名稱為準（Yahoo 回傳的是投信英文名稱，例如 YUANTA SECURITIES INV TRUST CO）
    if official := twse.official_name(db, found):
        asset.name = official
    db.add(asset)
    try:
        db.flush()
    except IntegrityError:
        # 另一個請求同時建立了同一檔商品（高壓測試時發現）：改用已建立的那一筆
        db.rollback()
        if existing := get_asset(db, found):
            return existing
        raise
    _replace_bars(db, asset, result)
    db.commit()
    return asset


def _apply_result(asset: Asset, result: FetchResult, hint: str | None = None) -> None:
    """把資料來源回報的名稱、幣別、類型寫回商品。"""
    if not asset.name or asset.name == asset.symbol:
        asset.name = result.name
    asset.currency = result.currency
    asset.data_source = result.source
    asset.exchange = result.exchange or asset.exchange or ""
    if hint is None and asset.type_source == "user":
        hint = asset.asset_type  # 更新行情時保留使用者指定的類型，直到資料來源能判斷為止
    c = classify.classify(asset.symbol, result.instrument_type, hint)
    # 已有自動判斷結果時，不被「判斷不出來」的結果蓋掉（例如資料來源暫時沒回傳類型）
    if c.source == "auto" or asset.type_source != "auto":
        # 代號判斷不出子類型時（例如 0050），保留證交所「基金類型」補上的子類型
        keep = asset.asset_subtype if asset.asset_type == c.asset_type else ""
        asset.asset_type, asset.type_source = c.asset_type, c.source
        asset.asset_subtype = c.subtype or keep
    asset.updated_at = datetime.now(UTC)


def _replace_bars(db: Session, asset: Asset, result: FetchResult) -> None:
    frame = drop_closed_days(db, asset.symbol, fill_missing_close(db, asset, result))
    frame = adjust_unrecorded_splits(asset.symbol, frame)
    db.execute(delete(PriceBar).where(PriceBar.asset_id == asset.id))
    db.add_all(
        PriceBar(
            asset_id=asset.id,
            date=d,
            open=float(r.open),
            high=float(r.high),
            low=float(r.low),
            close=float(r.close),
            volume=int(r.volume),
        )
        for d, r in frame.iterrows()
    )


def refresh_prices(db: Session, asset: Asset) -> int:
    """重新抓取行情並更新類型。失敗時拋出例外，已快取的資料不會被動到。

    個股頁會同時送出好幾個請求，爬蟲也可能正在更新同一檔。兩邊都「刪除舊行情再寫入」會撞到
    uq_price_asset_date（500 錯誤），所以寫入前先鎖住商品這一列；抓取期間不鎖，避免互相等待連線。
    """
    started = datetime.now(UTC)
    result = fetch_history(asset.symbol, FETCH_PERIOD)
    # key_share：只擋其他更新，不擋加入觀察清單、持倉等參照這一列的寫入
    db.refresh(asset, with_for_update={"key_share": True})
    if (updated := _updated_at(asset)) and updated > started:
        db.commit()  # 等待期間別的請求已經寫入更新的行情
        return len(result.frame)
    _replace_bars(db, asset, result)
    _apply_result(asset, result)
    db.commit()
    return len(result.frame)


def _updated_at(asset: Asset) -> datetime | None:
    updated = asset.updated_at
    if updated is not None and updated.tzinfo is None:  # SQLite 不存時區
        updated = updated.replace(tzinfo=UTC)
    return updated


def _is_stale(asset: Asset) -> bool:
    updated = _updated_at(asset)
    return updated is None or datetime.now(UTC) - updated > STALE_AFTER


def ensure_fresh(db: Session, asset: Asset) -> None:
    """行情超過 STALE_AFTER 就重新抓取；失敗時沿用快取（完全沒有資料才拋出例外）"""
    if _is_stale(asset):
        try:
            refresh_prices(db, asset)
        except MarketDataError as exc:
            db.rollback()
            if not db.scalar(select(PriceBar.id).where(PriceBar.asset_id == asset.id).limit(1)):
                raise
            logger.warning("%s 行情更新失敗，沿用快取資料：%s", asset.symbol, exc)


def load_prices(db: Session, asset: Asset, period: str | None = "1y") -> pd.DataFrame:
    """period=None 時回傳全部快取資料（技術指標需要較長的暖機區間）。"""
    ensure_fresh(db, asset)
    rows = db.execute(
        select(
            PriceBar.date,
            PriceBar.open,
            PriceBar.high,
            PriceBar.low,
            PriceBar.close,
            PriceBar.volume,
        )
        .where(PriceBar.asset_id == asset.id)
        .order_by(PriceBar.date)
    ).all()
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume"])
    df = df.set_index("date")
    return df if period is None else df.tail(period_bars(period))


def load_close(db: Session, asset: Asset, period: str = "1y") -> pd.Series:
    return load_prices(db, asset, period)["close"]


def last_change(db: Session, asset: Asset) -> tuple[float | None, float | None]:
    rows = db.scalars(
        select(PriceBar.close)
        .where(PriceBar.asset_id == asset.id)
        .order_by(PriceBar.date.desc())
        .limit(2)
    ).all()
    if not rows:
        return None, None
    if len(rows) == 1:
        return rows[0], None
    return rows[0], rows[0] / rows[1] - 1
