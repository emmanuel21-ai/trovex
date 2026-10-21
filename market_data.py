"""
Live price feeds.

  Crypto: Binance's public market-data host (free, no key). If Binance doesn't
          answer (some countries are blocked), prices fall back to Alpaca.
  Forex:  Twelve Data. The free plan allows 8 requests a minute and 800 a day,
          so prices are refreshed every FOREX_REFRESH_SECONDS and shared by
          everyone using the site. Without a key, forex is simulated.
"""
import json
import random
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone

import requests

import broker
from config import (BINANCE_BASE_URL, CRYPTO_SYMBOLS, FOREX_REFRESH_SECONDS,
                    FOREX_SYMBOLS, TWELVEDATA_API_KEY)

TIMEOUT = 5
_lock = threading.Lock()


# ---------------------------------------------------------------- crypto ----
_crypto = {"prices": {}, "at": 0.0, "source": None, "note": ""}
_binance_retry_at = 0.0


def _binance_symbol(sym):
    """'BTC/USD' -> 'BTCUSDT'"""
    return sym.split("/")[0].upper() + "USDT"


def _binance_prices(symbols):
    pairs = {_binance_symbol(s): s for s in symbols}
    r = requests.get(
        f"{BINANCE_BASE_URL}/api/v3/ticker/price",
        params={"symbols": json.dumps(list(pairs), separators=(",", ":"))},
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    out = {pairs[row["symbol"]]: float(row["price"]) for row in r.json() if row["symbol"] in pairs}
    if not out:
        raise ValueError("Binance returned no prices")
    return out


def crypto_quotes():
    global _binance_retry_at
    with _lock:
        if _crypto["prices"] and time.time() - _crypto["at"] < 1.0:
            return dict(_crypto["prices"])

    prices, source, note, binance_error = None, None, "", ""
    if time.time() >= _binance_retry_at:
        try:
            prices, source = _binance_prices(CRYPTO_SYMBOLS), "binance"
        except Exception as e:
            _binance_retry_at = time.time() + 60      # don't retry for a minute
            binance_error = f"{e.__class__.__name__}: {e}"
            note = "Binance did not answer, so prices are coming from Alpaca for now."
    else:
        note = "Binance did not answer recently, so prices are coming from Alpaca for now."

    if prices is None:
        try:
            prices, source = broker.get_latest_crypto_quotes(CRYPTO_SYMBOLS), "alpaca"
        except Exception as e:
            raise RuntimeError(f"No crypto price source is working. Binance: {binance_error or 'skipped'}. Alpaca: {e}")

    with _lock:
        _crypto.update(prices=prices, at=time.time(), source=source, note=note)
    return dict(prices)


def crypto_status():
    with _lock:
        source, note = _crypto["source"], _crypto["note"]
    label = "LIVE · ALPACA" if source == "alpaca" else "LIVE · BINANCE"
    return {"state": "live", "label": label, "next_open": None, "note": note}


def crypto_history(symbol, n=40):
    if time.time() >= _binance_retry_at:
        try:
            r = requests.get(
                f"{BINANCE_BASE_URL}/api/v3/klines",
                params={"symbol": _binance_symbol(symbol), "interval": "1m", "limit": n},
                timeout=TIMEOUT,
            )
            r.raise_for_status()
            return [{"t": datetime.fromtimestamp(k[0] / 1000, timezone.utc).isoformat(), "c": float(k[4])}
                    for k in r.json()]
        except Exception:
            pass
    return broker.get_recent_bars(symbol, "crypto", n)


# ----------------------------------------------------------------- forex ----
MINUTE_BUDGET = 7      # Twelve Data free plan: 8 credits a minute
DAILY_BUDGET = 780     # ...and 800 a day (one credit per symbol per request)

_forex = {"prices": {}, "next_at": 0.0, "ok_at": 0.0, "error": ""}
_credit_log = deque()  # (timestamp, credits) for the last minute
_day = {"date": None, "used": 0}
_fx_history = {}       # symbol -> (time fetched, points)


def _can_spend(credits):
    now = time.time()
    today = datetime.now(timezone.utc).date()
    with _lock:
        if _day["date"] != today:
            _day.update(date=today, used=0)
        while _credit_log and now - _credit_log[0][0] > 60:
            _credit_log.popleft()
        in_minute = sum(c for _, c in _credit_log)
        return in_minute + credits <= MINUTE_BUDGET and _day["used"] + credits <= DAILY_BUDGET


def _spend(credits):
    with _lock:
        _credit_log.append((time.time(), credits))
        _day["used"] += credits


def _twelve_get(path, params, credits):
    if not _can_spend(credits):
        raise RuntimeError("Twelve Data's free-plan limit (8 requests a minute, 800 a day) has been reached for now")
    _spend(credits)
    r = requests.get(f"https://api.twelvedata.com/{path}",
                     params={**params, "apikey": TWELVEDATA_API_KEY}, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def _parse_prices(data, symbols):
    if isinstance(data, dict) and data.get("status") == "error":
        raise RuntimeError(data.get("message", "Twelve Data returned an error"))
    if len(symbols) == 1 and isinstance(data, dict) and "price" in data:
        data = {symbols[0]: data}
    out = {}
    for s in symbols:
        item = data.get(s)
        if isinstance(item, dict) and "price" in item:
            out[s] = float(item["price"])
    return out


def forex_quotes():
    if not TWELVEDATA_API_KEY:
        return _sim_quotes()
    with _lock:
        if _forex["prices"] and time.time() < _forex["next_at"]:
            return dict(_forex["prices"])
    try:
        data = _twelve_get("price", {"symbol": ",".join(FOREX_SYMBOLS)}, len(FOREX_SYMBOLS))
        prices = _parse_prices(data, FOREX_SYMBOLS)
        if not prices:
            raise RuntimeError("Twelve Data returned no prices")
        with _lock:
            _forex.update(prices=prices, next_at=time.time() + FOREX_REFRESH_SECONDS, ok_at=time.time(), error="")
    except Exception as e:
        with _lock:
            _forex["error"] = str(e)
            _forex["next_at"] = time.time() + 10       # try again shortly, not every 2 seconds
            if not _forex["prices"]:
                raise
    with _lock:
        return dict(_forex["prices"])


def forex_status():
    if not TWELVEDATA_API_KEY:
        return {"state": "sim", "label": "SIMULATED", "next_open": None,
                "note": "Forex is simulated because no TWELVEDATA_API_KEY is set in .env. "
                        "Add a free key from twelvedata.com to get real prices."}
    with _lock:
        error, ok_at = _forex["error"], _forex["ok_at"]
    if error:
        return {"state": "closed", "label": "FEED PAUSED", "next_open": None,
                "note": f"Twelve Data: {error}. Showing the last known prices."}
    age = f" Last update {int(time.time() - ok_at)}s ago." if ok_at else ""
    return {"state": "live", "label": "LIVE · TWELVE DATA", "next_open": None,
            "note": f"Real prices from Twelve Data, refreshed about every {FOREX_REFRESH_SECONDS}s because of the "
                    f"free plan limits.{age} The free plan is for private testing, not for showing prices to the public."}


def forex_history(symbol, n=40):
    if not TWELVEDATA_API_KEY:
        return _sim_history(symbol, n)
    cached = _fx_history.get(symbol)
    if cached and time.time() - cached[0] < 600:
        return cached[1]
    data = _twelve_get("time_series", {"symbol": symbol, "interval": "1min", "outputsize": n}, 1)
    if isinstance(data, dict) and data.get("status") == "error":
        raise RuntimeError(data.get("message", "Twelve Data returned an error"))
    points = [{"t": v["datetime"], "c": float(v["close"])} for v in reversed(data.get("values", []))]
    _fx_history[symbol] = (time.time(), points)
    return points


# ------------------------------------------ simulated forex (no key set) ----
_SIM_BASE = {"EUR/USD": 1.0850, "GBP/USD": 1.2700, "AUD/USD": 0.6600}
_sim_prices = {s: _SIM_BASE.get(s, 1.0) for s in FOREX_SYMBOLS}
_sim_last_step = 0.0


def _sim_step():
    global _sim_last_step
    now = time.time()
    if now - _sim_last_step < 0.9:
        return
    _sim_last_step = now
    for s in _sim_prices:
        base = _SIM_BASE.get(s, 1.0)
        pull_back = (base - _sim_prices[s]) * 0.01
        shock = random.gauss(0, 0.00008) * _sim_prices[s]
        _sim_prices[s] = max(0.0001, _sim_prices[s] + pull_back + shock)


def _sim_quotes():
    _sim_step()
    return {s: round(p, 5) for s, p in _sim_prices.items()}


def _sim_history(symbol, n):
    if symbol not in _sim_prices:
        raise ValueError("Unknown forex pair")
    p = _sim_prices[symbol]
    points = []
    for _ in range(n):
        points.append(p)
        p -= random.gauss(0, 0.00008) * p
    points.reverse()
    now = datetime.utcnow()
    return [{"t": (now - timedelta(minutes=n - i)).isoformat(), "c": round(v, 5)} for i, v in enumerate(points)]


# ---------------------------------------------------------------- shared ----
def last_prices(market):
    """The most recent prices already fetched. Never makes a network call."""
    with _lock:
        if market == "crypto":
            return dict(_crypto["prices"])
        if market == "forex":
            return dict(_forex["prices"]) if TWELVEDATA_API_KEY else {s: round(p, 5) for s, p in _sim_prices.items()}
    return {}