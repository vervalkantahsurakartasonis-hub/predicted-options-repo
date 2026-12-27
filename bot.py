"""Theta Harbor Options - live bot for predicted-options-all-week-01.

Strategy (defined risk, long premium only, built for MPPM gamma=10):
  * Diversify across two underlyings (BTC, ETH on Deribit, 24/7) and,
    during the NYSE regular session, US listed SPY/QQQ options.
  * Per underlying, hold a small ladder of calls and puts around the
    money (roughly -6%, at-the-money, +6% strikes) at an expiry three
    to five weeks out, so one week of theta is a small fraction of the
    premium paid and no single direction dominates the book.
  * Size every leg to the same premium budget (default 0.35% of
    equity, twelve crypto legs => about 4.2% of equity total premium
    at risk, far below the 25%-per-order venue cap). Long options can
    only lose the premium, so drawdown is bounded by construction.
  * Skip any contract whose quoted spread exceeds 8% of mid (the venue
    refuses fills above 10% and surcharges above 5%).
  * Idempotent reruns: symbols already held are not bought again.
    A held leg is sold when its unrealised gain reaches +70% of cost
    or its loss reaches -55% of cost, recycling premium and banking
    convexity instead of riding it back down.
  * US listed legs are 1-contract limit buys capped at $4.00/share
    ($400 per contract) on strikes about 4% out of the money, placed
    only inside the regular session; at least one US fill also puts
    the scoring window on the NYSE trading-day grid.

Every race order is tagged client_order_id "mf1.<commit8>.<n>".

Environment (never commit keys):
  CT_API_KEY      predicted.gg agent API key (required)
  RACE_COMMIT8    first 8 hex chars of the submitted commit (required)
  LEG_FRAC        premium budget per leg as equity fraction (0.0035)
  DRY_RUN         "1" prints planned orders without sending them
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
DERIBIT = "https://www.deribit.com/api/v2/public"
UA = "theta-harbor-options/1.0"
MAX_SPREAD_FRAC = 0.08
TAKE_PROFIT = 0.70
STOP_LOSS = -0.55
US_LIMIT_PRICE = "4.00"


def http_json(url: str, key: str | None = None, payload: dict | None = None):
    headers = {"Accept": "application/json", "User-Agent": UA}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers=headers,
                                         method="POST" if data else "GET")
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")
            raise RuntimeError(f"HTTP {exc.code} {url}: {body[:300]}") from exc
        except Exception as exc:  # truncated reads / transient network
            last = exc
            time.sleep(1 + attempt)
    raise RuntimeError(f"{url}: {last}")


class Bot:
    def __init__(self) -> None:
        self.key = os.environ.get("CT_API_KEY", "").strip()
        self.commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
        if not self.key:
            raise SystemExit("CT_API_KEY is required")
        if len(self.commit8) != 8 or any(c not in "0123456789abcdef" for c in self.commit8):
            raise SystemExit("RACE_COMMIT8 must be 8 hex characters")
        self.leg_frac = float(os.environ.get("LEG_FRAC", "0.0035"))
        self.dry = os.environ.get("DRY_RUN") == "1"
        self.seq = int(time.time())
        self.orders_sent = 0
        self.fills = 0

    def tag(self) -> str:
        self.seq += 1
        return f"mf1.{self.commit8}.{self.seq}"

    def api(self, path: str, payload: dict | None = None):
        return http_json(API + path, self.key, payload)

    def place(self, symbol: str, side: str, qty: str,
              order_type: str = "market", limit: str | None = None) -> dict | None:
        body = {
            "client_order_id": self.tag(),
            "symbol": symbol,
            "asset_class": "option",
            "side": side,
            "type": order_type,
            "qty": qty,
            "time_in_force": "day",
        }
        if limit:
            body["limit_price"] = limit
        print(f"order {body['client_order_id']} {side} {qty} {symbol} "
              f"{order_type}{' @ ' + limit if limit else ''}")
        if self.dry:
            return None
        try:
            accepted = self.api("/v1/orders", body)
        except RuntimeError as exc:
            print(f"  refused: {exc}", file=sys.stderr)
            return None
        self.orders_sent += 1
        order = accepted.get("order", {}) if isinstance(accepted, dict) else {}
        status = str(order.get("status", ""))
        filled = order.get("filled_qty") or order.get("filled_quantity")
        if status in ("filled", "partially_filled") or (filled and float(filled) > 0):
            self.fills += 1
        print(f"  status={status or 'accepted'} filled_qty={filled}")
        return accepted

    # ---- Deribit discovery -------------------------------------------------
    def deribit_ladder(self, currency: str) -> list[tuple[str, float, float]]:
        """Return [(symbol, ask, qty_step)] for a 6-leg ladder on one underlying."""
        index = http_json(f"{DERIBIT}/get_index_price?index_name={currency.lower()}_usdc")
        spot = float(index["result"]["index_price"])
        # USDC-settled options are listed under currency=USDC on Deribit.
        book = http_json(f"{DERIBIT}/get_instruments?currency=USDC"
                         f"&kind=option&expired=false")
        now = datetime.now(timezone.utc)
        by_expiry: dict[datetime, list[dict]] = {}
        for inst in book["result"]:
            if not inst["instrument_name"].startswith(f"{currency}_USDC-"):
                continue
            expiry = datetime.fromtimestamp(inst["expiration_timestamp"] / 1000,
                                            tz=timezone.utc)
            days = (expiry - now).days
            if 18 <= days <= 40:
                by_expiry.setdefault(expiry, []).append(inst)
        if not by_expiry:
            return []
        # Prefer the expiry closest to 30 days out: theta per day stays low.
        expiry = min(by_expiry, key=lambda e: abs((e - now).days - 30))
        insts = by_expiry[expiry]
        step = 0.01 if currency == "BTC" else 0.1
        legs: list[tuple[str, float, float]] = []
        for target in (0.94, 1.00, 1.06):
            for kind in ("call", "put"):
                cands = [i for i in insts if i["option_type"] == kind]
                if not cands:
                    continue
                best = min(cands, key=lambda i: abs(i["strike"] / spot - target))
                symbol = best["instrument_name"]
                if any(symbol == s for s, _, _ in legs):
                    continue
                try:
                    tick = http_json(f"{DERIBIT}/ticker?instrument_name={symbol}")
                except RuntimeError as exc:
                    print(f"  no ticker for {symbol}: {exc}", file=sys.stderr)
                    continue
                result = tick["result"]
                bid, ask = result.get("best_bid_price"), result.get("best_ask_price")
                if not bid or not ask or ask <= 0:
                    continue
                mid = (bid + ask) / 2
                if (ask - bid) / mid > MAX_SPREAD_FRAC:
                    print(f"  skip {symbol}: spread {(ask-bid)/mid:.1%} of mid")
                    continue
                legs.append((symbol, float(ask), step))
                time.sleep(0.35)  # stay under Deribit's public rate limit
        return legs

    # ---- US listed legs ------------------------------------------------------
    def us_session_open(self) -> bool:
        ny = datetime.now(ZoneInfo("America/New_York"))
        if ny.weekday() >= 5 or (ny.month, ny.day) == (1, 1):
            return False
        minutes = ny.hour * 60 + ny.minute
        return 9 * 60 + 35 <= minutes <= 15 * 60 + 55

    def us_leg(self, ticker: str, kind: str, held: set[str]) -> None:
        """One 1-contract limit buy ~4% out of the money, premium capped."""
        try:
            req = urllib.request.Request(
                f"https://stooq.com/q/l/?s={ticker.lower()}.us&f=sd2t2ohlcv&h&e=csv",
                headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as resp:
                rows = resp.read().decode().strip().splitlines()
            spot = float(rows[1].split(",")[6])
        except Exception as exc:
            print(f"  no spot for {ticker}: {exc}", file=sys.stderr)
            return
        factor = 1.04 if kind == "C" else 0.96
        strike = int(round(spot * factor / 5.0) * 5)
        today = datetime.now(ZoneInfo("America/New_York")).date()
        for add in range(12, 35):
            day = today + timedelta(days=add)
            if day.weekday() != 4:  # Fridays only
                continue
            symbol = f"{ticker}{day:%y%m%d}{kind}{strike * 1000:08d}"
            if symbol in held:
                return
            try:
                inst = self.api(f"/v1/instruments/{symbol}")
            except RuntimeError:
                continue
            if inst.get("tradable"):
                self.place(symbol, "buy", "1", "limit", US_LIMIT_PRICE)
                return
        print(f"  no tradable {ticker} {kind} contract found")

    # ---- main cycle ----------------------------------------------------------
    def run(self) -> int:
        account = self.api("/v1/account")
        equity = float(account["equity"])
        positions = self.api("/v1/positions").get("items", [])
        held = {p["symbol"]: p for p in positions if float(p.get("qty") or 0) != 0}
        print(f"equity={equity:.2f} held={sorted(held)} dry_run={self.dry}")

        # Exits first: bank convexity, cut decayed legs.
        for symbol, pos in held.items():
            cost = float(pos.get("cost_basis") or 0)
            pnl = float(pos.get("unrealized_pnl") or 0)
            if cost > 0 and (pnl / cost >= TAKE_PROFIT or pnl / cost <= STOP_LOSS):
                qty = str(abs(float(pos["qty"])))
                print(f"exit {symbol}: pnl {pnl:.2f} on cost {cost:.2f}")
                self.place(symbol, "sell", qty)

        budget = equity * self.leg_frac
        for currency in ("BTC", "ETH"):
            for symbol, ask, step in self.deribit_ladder(currency):
                if symbol in held:
                    print(f"  hold {symbol} (already owned)")
                    continue
                qty = math.floor(budget / ask / step) * step
                if qty < step:
                    if step * ask > equity * 0.012:
                        print(f"  skip {symbol}: minimum size too large")
                        continue
                    qty = step
                decimals = 2 if step == 0.01 else 1
                self.place(symbol, "buy", f"{qty:.{decimals}f}")

        if self.us_session_open():
            self.us_leg("SPY", "C", set(held))
            self.us_leg("QQQ", "P", set(held))
        else:
            print("US session closed; Deribit legs only this cycle")

        after = self.api("/v1/account")
        pos_after = self.api("/v1/positions").get("items", [])
        gross = sum(abs(float(p.get("market_value") or 0)) for p in pos_after)
        print(json.dumps({
            "orders_sent": self.orders_sent,
            "fills_reported": self.fills,
            "equity": float(after["equity"]),
            "cash": float(after.get("cash") or 0),
            "positions": len(pos_after),
            "gross_exposure_usd": round(gross, 2),
            "symbols": sorted(p["symbol"] for p in pos_after),
        }, indent=2))
        return 0


if __name__ == "__main__":
    raise SystemExit(Bot().run())
