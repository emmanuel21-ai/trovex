"""
A practice trading account for markets whose prices don't come from Alpaca
(crypto from Binance, forex from Twelve Data).

Orders fill instantly at the price shown on screen. Each market has its own
$100,000 practice balance, saved to a small JSON file so it survives restarts.
"""
import json
import os
import threading

STARTING_CASH = 100_000.0
DATA_DIR = "."
_EPS = 1e-9


class PracticeBook:
    def __init__(self, name):
        self.name = name
        self.path = os.path.join(DATA_DIR, f"practice_{name}.json")
        self.lock = threading.Lock()
        self.cash = STARTING_CASH
        self.positions = {}   # symbol -> {"units": float, "avg": float}
        self.orders = []      # newest first
        self.counter = 0
        self._load()

    def _load(self):
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path) as f:
                data = json.load(f)
            self.cash = float(data["cash"])
            self.positions = data["positions"]
            self.orders = data["orders"]
            self.counter = int(data.get("counter", len(self.orders)))
        except (OSError, ValueError, KeyError):
            pass  # unreadable file: start fresh rather than crash

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"cash": self.cash, "positions": self.positions,
                       "orders": self.orders[:500], "counter": self.counter}, f)
        os.replace(tmp, self.path)

    def account(self, prices):
        with self.lock:
            equity = self.cash + sum(p["units"] * prices.get(s, p["avg"]) for s, p in self.positions.items())
            return {"cash": round(self.cash, 2), "equity": round(equity, 2), "buying_power": round(self.cash, 2)}

    def get_positions(self, prices):
        with self.lock:
            out = []
            for s, p in self.positions.items():
                last = prices.get(s, p["avg"])
                out.append({
                    "symbol": s,
                    "qty": p["units"],
                    "avg_entry_price": p["avg"],
                    "current_price": last,
                    "market_value": round(p["units"] * last, 2),
                    "unrealized_pl": round(p["units"] * (last - p["avg"]), 2),
                })
            return out

    def list_orders(self):
        with self.lock:
            return list(self.orders[:50])

    def place_order(self, symbol, qty, side, price):
        if not price or price <= 0:
            raise ValueError("No live price for this symbol yet — try again in a moment")
        with self.lock:
            cost = qty * price
            pos = self.positions.get(symbol)
            if side == "buy":
                if cost > self.cash + _EPS:
                    raise ValueError("Not enough practice cash for this order")
                self.cash -= cost
                if pos:
                    total = pos["units"] + qty
                    pos["avg"] = (pos["avg"] * pos["units"] + price * qty) / total
                    pos["units"] = total
                else:
                    self.positions[symbol] = {"units": qty, "avg": price}
            else:
                if not pos or pos["units"] + _EPS < qty:
                    raise ValueError("You don't hold enough of this to sell that much")
                self.cash += cost
                pos["units"] -= qty
                if pos["units"] <= _EPS:
                    del self.positions[symbol]

            self.counter += 1
            order = {"id": f"{self.name}-{self.counter}", "symbol": symbol, "qty": qty, "side": side,
                     "status": "filled", "filled_avg_price": price}
            self.orders.insert(0, order)
            self._save()
            return {k: order[k] for k in ("id", "symbol", "qty", "side", "status")}


_books = {}


def get_book(name):
    if name not in _books:
        _books[name] = PracticeBook(name)
    return _books[name]