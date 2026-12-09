"""Connexion au courtier. Le mode SIMULATION (paper) est forcé : aucun ordre réel possible."""
import math
import os
from datetime import datetime, timedelta, timezone

import pandas as pd


def norm(sym: str) -> str:
    """Alpaca écrit BTC/USD dans les données et BTCUSD dans les positions."""
    return sym.replace("/", "")


class AlpacaBroker:
    def __init__(self):
        from alpaca.data.historical import CryptoHistoricalDataClient, StockHistoricalDataClient
        from alpaca.trading.client import TradingClient

        key = os.environ.get("ALPACA_API_KEY", "").strip()
        secret = os.environ.get("ALPACA_SECRET_KEY", "").strip()
        if not key or not secret:
            raise SystemExit("Clés absentes : remplis ALPACA_API_KEY et ALPACA_SECRET_KEY (compte Paper Trading).")
        # paper=True en dur : le bot ne peut parler qu'au serveur de simulation.
        self.trading = TradingClient(key, secret, paper=True)
        base = getattr(self.trading, "_base_url", None)
        if "paper-api" not in str(getattr(base, "value", base)):
            raise SystemExit("Sécurité : le bot refuse tout autre serveur que la simulation Alpaca.")
        self.stocks = StockHistoricalDataClient(key, secret)
        self.crypto = CryptoHistoricalDataClient()

    # ----- Données -----
    def daily_closes(self, stocks: list[str], cryptos: list[str], days: int = 420) -> pd.DataFrame:
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import CryptoBarsRequest, StockBarsRequest
        from alpaca.data.timeframe import TimeFrame

        start = datetime.now(timezone.utc) - timedelta(days=days)
        frames = []
        for i in range(0, len(stocks), 50):  # par paquets de 50 symboles
            req = StockBarsRequest(symbol_or_symbols=stocks[i:i + 50], timeframe=TimeFrame.Day,
                                   start=start, feed=DataFeed.IEX)
            df = self.stocks.get_stock_bars(req).df
            if not df.empty:
                frames.append(df["close"])
        if cryptos:
            req = CryptoBarsRequest(symbol_or_symbols=cryptos, timeframe=TimeFrame.Day, start=start)
            df = self.crypto.get_crypto_bars(req).df
            if not df.empty:
                frames.append(df["close"])
        if not frames:
            return pd.DataFrame()
        flat = pd.concat(frames).reset_index()
        flat["timestamp"] = pd.to_datetime(flat["timestamp"], utc=True).dt.normalize()
        return flat.pivot_table(index="timestamp", columns="symbol", values="close", aggfunc="last").sort_index()

    def latest_prices(self, stocks: list[str], cryptos: list[str]) -> dict[str, float]:
        """Derniers prix échangés, en direct (IEX pour les actions)."""
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import CryptoLatestTradeRequest, StockLatestTradeRequest

        out = {}
        for i in range(0, len(stocks), 100):
            try:
                res = self.stocks.get_stock_latest_trade(
                    StockLatestTradeRequest(symbol_or_symbols=stocks[i:i + 100], feed=DataFeed.IEX))
                out.update({k: float(v.price) for k, v in res.items()})
            except Exception as e:  # un paquet en erreur ne doit pas bloquer le reste
                print("prix actions indisponibles :", e)
        if cryptos:
            try:
                res = self.crypto.get_crypto_latest_trade(CryptoLatestTradeRequest(symbol_or_symbols=cryptos))
                out.update({k: float(v.price) for k, v in res.items()})
            except Exception as e:
                print("prix crypto indisponibles :", e)
        return out

    # ----- Compte -----
    def account(self) -> dict:
        a = self.trading.get_account()
        return dict(equity=float(a.equity), cash=float(a.cash))

    def positions(self) -> list[dict]:
        out = []
        for p in self.trading.get_all_positions():
            out.append(dict(symbol=p.symbol, qty=float(p.qty), market_value=float(p.market_value),
                            avg_entry=float(p.avg_entry_price), price=float(p.current_price),
                            unrealized_plpc=float(p.unrealized_plpc), is_crypto="crypto" in str(p.asset_class).lower()))
        return out

    def market_open(self) -> bool:
        return bool(self.trading.get_clock().is_open)

    # ----- Ordres (simulation) -----
    def buy(self, symbol: str, notional: float, price: float) -> str:
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest

        crypto = "/" in symbol
        tif = TimeInForce.GTC if crypto else TimeInForce.DAY
        if crypto or self.trading.get_asset(symbol).fractionable:
            req = MarketOrderRequest(symbol=symbol, notional=round(notional, 2), side=OrderSide.BUY, time_in_force=tif)
        else:
            qty = math.floor(notional / price)
            if qty < 1:
                return "ignoré : montant inférieur à une action entière"
            req = MarketOrderRequest(symbol=symbol, qty=qty, side=OrderSide.BUY, time_in_force=tif)
        return str(self.trading.submit_order(req).id)

    def sell_all(self, symbol: str) -> str:
        return str(self.trading.close_position(norm(symbol)).id)


class FakeBroker:
    """Faux courtier en mémoire, pour les tests et les essais sans clés."""

    def __init__(self, closes: pd.DataFrame, cash: float = 100_000.0):
        self.closes, self.cash, self.pos, self.log, self.open = closes, cash, {}, [], True

    def daily_closes(self, stocks, cryptos, days=420):
        return self.closes

    def latest_prices(self, stocks, cryptos):
        return {s: self._price(s) for s in self.closes.columns}

    def _price(self, sym):
        return float(self.closes[sym].dropna().iloc[-1])

    def account(self):
        return dict(equity=self.cash + sum(q * self._price(s) for s, (q, _) in self.pos.items()), cash=self.cash)

    def positions(self):
        out = []
        for s, (q, entry) in self.pos.items():
            p = self._price(s)
            out.append(dict(symbol=norm(s), qty=q, market_value=q * p, avg_entry=entry, price=p,
                            unrealized_plpc=p / entry - 1, is_crypto="/" in s))
        return out

    def market_open(self):
        return self.open

    def buy(self, symbol, notional, price):
        q = notional / price
        self.cash -= notional
        self.pos[symbol] = (q, price)
        self.log.append(("buy", symbol, notional))
        return f"fake-{len(self.log)}"

    def sell_all(self, symbol):
        key = next(s for s in self.pos if norm(s) == norm(symbol))
        q, _ = self.pos.pop(key)
        self.cash += q * self._price(key)
        self.log.append(("sell", key, q))
        return f"fake-{len(self.log)}"
