import os
from dotenv import load_dotenv

load_dotenv()

ALPACA_API_KEY = os.getenv("ALPACA_API_KEY", "").strip()
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY", "").strip()
ALPACA_PAPER = os.getenv("ALPACA_PAPER", "true").lower() == "true"


def _list(name, default):
    return [s.strip() for s in os.getenv(name, default).split(",") if s.strip()]


STOCK_SYMBOLS = _list("WATCHLIST", "AAPL,MSFT,TSLA")
CRYPTO_SYMBOLS = _list("CRYPTO_WATCHLIST", "BTC/USD,ETH/USD,SOL/USD")
# Practice trades are settled in USD, so only pairs quoted in USD are supported.
FOREX_SYMBOLS = [s.upper() for s in _list("FOREX_WATCHLIST", "EUR/USD,GBP/USD,AUD/USD") if s.upper().endswith("/USD")]

# Crypto prices come from Binance's public market-data host (no key needed).
BINANCE_BASE_URL = os.getenv("BINANCE_BASE_URL", "https://data-api.binance.vision").rstrip("/")

# Forex prices come from Twelve Data. Get a free key at twelvedata.com and put it in .env.
TWELVEDATA_API_KEY = os.getenv("TWELVEDATA_API_KEY", "").strip()
try:
    FOREX_REFRESH_SECONDS = max(20, int(os.getenv("FOREX_REFRESH_SECONDS", "30")))
except ValueError:
    FOREX_REFRESH_SECONDS = 30