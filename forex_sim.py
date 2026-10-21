"""
Simulated forex practice market.

Alpaca does not offer forex trading, so this module provides a practice feed:
prices drift randomly around realistic base rates, and orders fill instantly
against a separate practice balance. Everything lives in memory and resets
when the server restarts.
"""
import random
import time
from datetime import datetime, timedelta

BASE_RATES = {"EUR/USD": 1.0850, "GBP/USD": 1.2700, "AUD/USD": 0.6600}
STARTING_CASH = 100_000.0

_prices = dict(BASE_RATES)
_last_step = 0.0
_cash = STARTING_CASH
_positions = {}   # symbol -> {"units": float, "avg": float}
_orders = []      # newest first


def symbols():
    return list(BASE_RATES)


def _step():
    """Move every price a small random amount (at most about once a second)."""
    global _last_step
    now = time.time()
    if now - _last_step < 0.9:
        return
    _last_step = now
    for s, base in BASE_RATES.items():
        pull_back = (base - _prices[s]) * 0.01          # keeps prices near realistic levels
        shock = random.gauss(0, 0.00008) * _prices[s]   # roughly one pip per step
        _prices[s] = max(0.0001, _prices[s] + pull_back + shock)


def get_quotes():
    _step()
    return {s: round(p, 5) for s, p in _prices.items()}


def get_history(symbol, n=40):
    """A short made-up history that ends at the current price."""
    if symbol not in _prices:
        raise ValueError("Unknown forex pair")
    p = _prices[symbol]
    points = []
    for _ in range(n):
        points.append(p)
        p -= random.gauss(0, 0.00008) * p
    points.reverse()
    now = datetime.utcnow()
    return [
        {"t": (now - timedelta(minutes=n - i)).isoformat(), "c": round(v, 5)}
        for i, v in enumerate(points)
    ]


def get_account():
    _step()
    equity = _cash + sum(p["units"] * _prices[s] for s, p in _positions.items())
    return {"cash": round(_cash, 2), "equity": round(equity, 2), "buying_power": round(_cash, 2)}


def get_positions():
    _step()
    return [
        {
            "symbol": s,
            "qty": p["units"],
            "avg_entry_price": round(p["avg"], 5),
            "current_price": round(_prices[s], 5),
            "market_value": round(p["units"] * _prices[s], 2),
            "unrealized_pl": round(p["units"] * (_prices[s] - p["avg"]), 2),
        }
        for s, p in _positions.items()
    ]


def list_orders():
    return _orders[:50]


def place_order(symbol, units, side):
    global _cash
    if symbol not in _prices:
        raise ValueError("Unknown forex pair")
    _step()
    price = _prices[symbol]
    cost = units * price
    pos = _positions.get(symbol)

    if side == "buy":
        if cost > _cash:
            raise ValueError("Not enough practice cash for this order")
        _cash -= cost
        if pos:
            total = pos["units"] + units
            pos["avg"] = (pos["avg"] * pos["units"] + price * units) / total
            pos["units"] = total
        else:
            _positions[symbol] = {"units": units, "avg": price}
    else:
        if not pos or pos["units"] < units:
            raise ValueError("You don't hold enough of this pair to sell that much")
        _cash += cost
        pos["units"] -= units
        if pos["units"] <= 1e-9:
            del _positions[symbol]

    order = {
        "id": f"sim-{len(_orders) + 1}",
        "symbol": symbol,
        "qty": units,
        "side": side,
        "status": "filled",
        "filled_avg_price": round(price, 5),
    }
    _orders.insert(0, order)
    return {k: order[k] for k in ("id", "symbol", "qty", "side", "status")}