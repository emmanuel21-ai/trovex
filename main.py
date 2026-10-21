
"""
Trovex API
Run with: python -m uvicorn main:app --reload
Open:     http://127.0.0.1:8000
"""

import logging

from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr

import broker
import market_data
import practice
import users

from config import STOCK_SYMBOLS, CRYPTO_SYMBOLS, FOREX_SYMBOLS

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("trovex-backend")

app = FastAPI(title="Trovex API")

SYMBOLS = {
    "stocks": STOCK_SYMBOLS,
    "crypto": CRYPTO_SYMBOLS,
    "forex": FOREX_SYMBOLS,
}

PRACTICE_MARKETS = ("crypto", "forex")


class LoginRequest(BaseModel):
    emailOrPhone: str
    password: str


class SignupRequest(BaseModel):
    name: str
    email: EmailStr
    phone: str
    password: str


class OrderRequest(BaseModel):
    symbol: str
    qty: float
    side: str
    market: str = "stocks"


def require_user(authorization: str | None = Header(default=None)):
    """Validate the Bearer token supplied by the frontend."""
    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Please log in to continue."
        )

    scheme, _, token = authorization.partition(" ")

    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=401,
            detail="Invalid authentication token."
        )

    user = users.get_user_by_token(token.strip())

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Your session is invalid. Please log in again."
        )

    return user


def _fail(label, error):
    log.exception("%s failed", label)
    raise HTTPException(
        status_code=502,
        detail=f"{label} service is temporarily unavailable."
    ) from error


def _quotes(market):
    if market == "crypto":
        return market_data.crypto_quotes()
    if market == "forex":
        return market_data.forex_quotes()
    if market == "stocks":
        return broker.get_latest_quotes(STOCK_SYMBOLS)

    raise HTTPException(status_code=400, detail="Unknown market.")


@app.post("/api/signup")
def signup(req: SignupRequest):
    if len(req.password) < 4:
        raise HTTPException(
            status_code=400,
            detail="Password must be at least 4 characters."
        )

    try:
        user = users.create_user(
            req.name,
            str(req.email),
            req.phone,
            req.password
        )
        return {"ok": True, **user}

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.post("/api/login")
def login(req: LoginRequest):
    user = users.verify_user(req.emailOrPhone, req.password)

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Incorrect email/phone or password."
        )

    token = users.create_token(user)

    return {
        "ok": True,
        "token": token,
        **user
    }


@app.post("/api/logout")
def logout(authorization: str | None = Header(default=None)):
    if not authorization:
        raise HTTPException(status_code=401, detail="Not logged in.")

    scheme, _, token = authorization.partition(" ")

    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="Invalid token.")

    if not users.get_user_by_token(token.strip()):
        raise HTTPException(status_code=401, detail="Invalid session.")

    users.revoke_token(token.strip())

    return {"ok": True, "message": "Logged out successfully."}


@app.get("/api/markets")
def markets():
    return SYMBOLS


@app.get("/api/quotes")
def quotes(market: str = "stocks"):
    try:
        return _quotes(market)
    except HTTPException:
        raise
    except Exception as error:
        _fail("Quotes", error)


@app.get("/api/history")
def history(symbol: str, market: str = "stocks"):
    try:
        if market == "crypto":
            return market_data.crypto_history(symbol)
        if market == "forex":
            return market_data.forex_history(symbol)
        if market == "stocks":
            return broker.get_recent_bars(symbol, "stocks")

        raise HTTPException(status_code=400, detail="Unknown market.")

    except HTTPException:
        raise
    except Exception:
        log.exception("History request failed")
        return []


@app.get("/api/status")
def status(market: str = "stocks"):
    try:
        if market == "crypto":
            return market_data.crypto_status()
        if market == "forex":
            return market_data.forex_status()
        if market == "stocks":
            return broker.get_market_status()

        raise HTTPException(status_code=400, detail="Unknown market.")

    except HTTPException:
        raise
    except Exception as error:
        _fail("Market status", error)


@app.get("/api/account")
def account(
    market: str = "stocks",
    user: dict = Depends(require_user)
):
    try:
        if market in PRACTICE_MARKETS:
            return practice.get_book(market).account(
                market_data.last_prices(market)
            )
        if market == "stocks":
            return broker.get_account()

        raise HTTPException(status_code=400, detail="Unknown market.")

    except HTTPException:
        raise
    except Exception as error:
        _fail("Account", error)


@app.get("/api/positions")
def positions(
    market: str = "stocks",
    user: dict = Depends(require_user)
):
    try:
        if market in PRACTICE_MARKETS:
            return practice.get_book(market).get_positions(
                market_data.last_prices(market)
            )
        if market == "stocks":
            return broker.get_positions("stocks")

        raise HTTPException(status_code=400, detail="Unknown market.")

    except HTTPException:
        raise
    except Exception as error:
        _fail("Positions", error)


@app.get("/api/orders")
def orders(
    market: str = "stocks",
    user: dict = Depends(require_user)
):
    try:
        if market in PRACTICE_MARKETS:
            return practice.get_book(market).list_orders()
        if market == "stocks":
            return broker.list_orders("stocks")

        raise HTTPException(status_code=400, detail="Unknown market.")

    except HTTPException:
        raise
    except Exception as error:
        _fail("Orders", error)


@app.post("/api/orders")
def place_order(
    req: OrderRequest,
    user: dict = Depends(require_user)
):
    if req.side not in ("buy", "sell"):
        raise HTTPException(
            status_code=400,
            detail="Side must be 'buy' or 'sell'."
        )

    if req.qty <= 0:
        raise HTTPException(
            status_code=400,
            detail="Quantity must be greater than zero."
        )

    market = req.market.lower()
    symbol = req.symbol.strip().upper()

    if market not in SYMBOLS:
        raise HTTPException(status_code=400, detail="Unknown market.")

    try:
        if market in PRACTICE_MARKETS:
            if symbol not in SYMBOLS[market]:
                raise HTTPException(
                    status_code=400,
                    detail=f"{symbol} is not available in the {market} market."
                )

            price = _quotes(market).get(symbol)

            return practice.get_book(market).place_order(
                symbol, req.qty, req.side, price
            )

        if symbol not in STOCK_SYMBOLS:
            raise HTTPException(
                status_code=400,
                detail=f"{symbol} is not in the stock watchlist."
            )

        return broker.submit_market_order(
            symbol, req.qty, req.side, "stocks"
        )

    except HTTPException:
        raise
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        log.exception("Order failed")
        raise HTTPException(
            status_code=502,
            detail="The order could not be completed. Please try again."
        ) from error


@app.get("/health")
def health():
    return {"status": "ok"}


app.mount("/", StaticFiles(directory="static", html=True), name="static")
