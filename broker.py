"""
The only file that talks to the broker (Alpaca). Handles stocks and crypto.
Forex is a simulated practice market in forex_sim.py (Alpaca has no forex).
"""
from datetime import datetime, timedelta
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest, GetOrdersRequest
from alpaca.trading.enums import OrderSide, TimeInForce, QueryOrderStatus
from alpaca.data.historical import StockHistoricalDataClient, CryptoHistoricalDataClient
from alpaca.data.requests import (
    StockLatestQuoteRequest,
    StockBarsRequest,
    CryptoLatestQuoteRequest,
    CryptoBarsRequest,
)
from alpaca.data.timeframe import TimeFrame
from alpaca.data.enums import DataFeed

from config import ALPACA_API_KEY, ALPACA_SECRET_KEY, ALPACA_PAPER

_trading_client = None
_stock_client = None
_crypto_client = None


def trading_client():
    global _trading_client
    if _trading_client is None:
        _trading_client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=ALPACA_PAPER)
    return _trading_client


def data_client():
    global _stock_client
    if _stock_client is None:
        _stock_client = StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY)
    return _stock_client


def crypto_client():
    global _crypto_client
    if _crypto_client is None:
        _crypto_client = CryptoHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY)
    return _crypto_client


def _asset_class(obj):
    ac = getattr(obj, "asset_class", None)
    return str(getattr(ac, "value", ac)).lower()


def _wanted_class(market):
    return "crypto" if market == "crypto" else "us_equity"


def _price_from_quote(q):
    bid = float(q.bid_price or 0)
    ask = float(q.ask_price or 0)
    if bid > 0 and ask > 0 and (ask - bid) / ask < 0.005:
        return (bid + ask) / 2
    return ask or bid or None


def get_account():
    a = trading_client().get_account()
    return {"cash": float(a.cash), "equity": float(a.equity), "buying_power": float(a.buying_power)}


def get_market_status():
    clock = trading_client().get_clock()
    if clock.is_open:
        return {"state": "live", "label": "LIVE", "next_open": None}
    return {"state": "closed", "label": "MARKET CLOSED", "next_open": clock.next_open.isoformat()}


def get_positions(market="stocks"):
    wanted = _wanted_class(market)
    return [
        {
            "symbol": p.symbol,
            "qty": float(p.qty),
            "avg_entry_price": float(p.avg_entry_price),
            "current_price": float(p.current_price),
            "market_value": float(p.market_value),
            "unrealized_pl": float(p.unrealized_pl),
        }
        for p in trading_client().get_all_positions()
        if _asset_class(p) == wanted
    ]


def get_latest_quotes(symbols):
    request = StockLatestQuoteRequest(symbol_or_symbols=symbols)
    quotes = data_client().get_stock_latest_quote(request)
    out = {}
    for sym, q in quotes.items():
        price = _price_from_quote(q)
        if price:
            out[sym] = price
    return out


def get_latest_crypto_quotes(symbols):
    request = CryptoLatestQuoteRequest(symbol_or_symbols=symbols)
    quotes = crypto_client().get_crypto_latest_quote(request)
    out = {}
    for sym, q in quotes.items():
        price = _price_from_quote(q)
        if price:
            out[sym] = price
    return out


def get_recent_bars(symbol, market="stocks", n=40):
    """Recent 1-minute closes, used to give the live chart some history to start from."""
    end = datetime.utcnow()
    if market == "crypto":
        request = CryptoBarsRequest(
            symbol_or_symbols=symbol, timeframe=TimeFrame.Minute,
            start=end - timedelta(hours=3), end=end,
        )
        bars = crypto_client().get_crypto_bars(request)
    else:
        request = StockBarsRequest(
            symbol_or_symbols=symbol, timeframe=TimeFrame.Minute,
            start=end - timedelta(days=4), end=end, feed=DataFeed.IEX,
        )
        bars = data_client().get_stock_bars(request)

    data = getattr(bars, "data", bars)
    symbol_bars = data.get(symbol, [])
    return [{"t": b.timestamp.isoformat(), "c": float(b.close)} for b in symbol_bars][-n:]


def submit_market_order(symbol, qty, side, market="stocks"):
    if side not in ("buy", "sell"):
        raise ValueError("side must be 'buy' or 'sell'")
    is_crypto = market == "crypto" or "/" in symbol
    order_request = MarketOrderRequest(
        symbol=symbol,
        qty=qty,
        side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
        time_in_force=TimeInForce.GTC if is_crypto else TimeInForce.DAY,
    )
    order = trading_client().submit_order(order_request)
    return {
        "id": str(order.id),
        "symbol": order.symbol,
        "qty": float(order.qty) if order.qty else qty,
        "side": str(order.side.value),
        "status": str(order.status.value),
    }


def list_orders(market="stocks", limit=50):
    wanted = _wanted_class(market)
    request = GetOrdersRequest(status=QueryOrderStatus.ALL, limit=limit)
    return [
        {
            "id": str(o.id),
            "symbol": o.symbol,
            "qty": float(o.qty) if o.qty else None,
            "side": str(o.side.value),
            "status": str(o.status.value),
            "filled_avg_price": float(o.filled_avg_price) if o.filled_avg_price else None,
        }
        for o in trading_client().get_orders(request)
        if _asset_class(o) == wanted
    ]