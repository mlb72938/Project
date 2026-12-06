"""FinAnalyzer 高壓測試（Locust）。

請在獨立環境執行，後端設定 MARKET_DATA_PROVIDER=demo，避免對 Yahoo、TWSE、投信網站送出流量；
不要對正式環境施壓。用法見 README「高壓測試」或：

    make loadtest HOST=http://127.0.0.1:8765 USERS=100 SPAWN=10 DURATION=10m

情境比重（task 權重合計 100）：瀏覽 40%、分析 30%、ETF 20%、投資組合 10%。
通過標準與 Prometheus 告警一致：p95 < 2 秒、5xx < 1%（見 check_thresholds）。
"""

import os
import random
import uuid

from locust import HttpUser, between, events, task

STOCKS = ["AAPL", "MSFT", "NVDA", "JPM", "2330", "2454", "2881"]
ETFS = ["0050", "006208", "00981A", "00631L", "SPY", "QQQ"]
P95_LIMIT_MS = float(os.environ.get("P95_LIMIT_MS", 2000))
FAIL_LIMIT = float(os.environ.get("FAIL_LIMIT", 0.01))


class Investor(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        r = self.client.post(
            "/api/auth/register",
            json={"username": f"load-{uuid.uuid4().hex[:12]}", "password": "load-test-pass"},
            name="/api/auth/register",
        )
        self.client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        self.stocks, self.etfs = [], []
        for s in random.sample(STOCKS, 3):
            if (r := self.client.post("/api/assets", json={"symbol": s}, name="/api/assets [add]")).ok:
                self.stocks.append(r.json()["symbol"])
        for s in random.sample(ETFS, 3):
            if (r := self.client.post("/api/assets", json={"symbol": s}, name="/api/assets [add]")).ok:
                self.etfs.append(r.json()["symbol"])
        for s in (self.stocks + self.etfs)[:3]:
            self.client.post(
                "/api/portfolio/holdings",
                json={"symbol": s, "quantity": random.randint(1, 50) * 10, "avg_cost": 100},
                name="/api/portfolio/holdings [add]",
            )

    def _any(self):
        return random.choice(self.stocks + self.etfs)

    # ---------------- 瀏覽 40%
    @task(16)
    def watchlist(self):
        self.client.get("/api/assets")

    @task(16)
    def prices(self):
        self.client.get(f"/api/assets/{self._any()}/prices?period=1y", name="/api/assets/{symbol}/prices")

    @task(8)
    def market(self):
        self.client.get("/api/market/overview")
        self.client.get("/api/etf/flows/top?side=create", name="/api/etf/flows/top")

    # ---------------- 分析 30%
    @task(10)
    def indicators(self):
        self.client.get(f"/api/analysis/{self._any()}", name="/api/analysis/{symbol}")

    @task(10)
    def risk(self):
        self.client.get(f"/api/analysis/{self._any()}/risk", name="/api/analysis/{symbol}/risk")

    @task(10)
    def rating(self):
        self.client.get(f"/api/analysis/{self._any()}/rating", name="/api/analysis/{symbol}/rating")

    # ---------------- ETF 20%
    @task(6)
    def etf_profile(self):
        if self.etfs:
            self.client.get(f"/api/etf/{random.choice(self.etfs)}", name="/api/etf/{symbol}")

    @task(6)
    def etf_holdings_flows(self):
        tw = [e for e in self.etfs if e.endswith((".TW", ".TWO"))]
        if tw:
            e = random.choice(tw)
            self.client.get(f"/api/etf/{e}/holdings?compare=1", name="/api/etf/{symbol}/holdings")
            self.client.get(f"/api/etf/{e}/flows", name="/api/etf/{symbol}/flows")

    @task(4)
    def holders(self):
        self.client.get("/api/etf/holders/2330.TW", name="/api/etf/holders/{stock}")

    @task(4)
    def etf_compare(self):
        if len(self.etfs) >= 2:
            self.client.post("/api/etf/compare", json={"symbols": self.etfs[:3], "period": "1y"})

    # ---------------- 投資組合 10%
    @task(8)
    def portfolio(self):
        self.client.get("/api/portfolio")
        self.client.get("/api/portfolio/lookthrough")

    @task(2)
    def optimize(self):
        self.client.post("/api/portfolio/optimize", json={"period": "1y"})


@events.quitting.add_listener
def check_thresholds(environment, **_):
    """結束時檢查通過標準；不符合時以結束碼 1 讓 CI 或腳本判定失敗"""
    total = environment.stats.total
    if not total.num_requests:
        return
    p95 = total.get_response_time_percentile(0.95)
    fail = total.fail_ratio
    ok = p95 <= P95_LIMIT_MS and fail <= FAIL_LIMIT
    print(f"\n整體 p95 {p95:.0f} ms（門檻 {P95_LIMIT_MS:.0f}）、失敗率 {fail:.2%}（門檻 {FAIL_LIMIT:.0%}）：{'通過' if ok else '未通過'}")
    if not ok:
        environment.process_exit_code = 1
