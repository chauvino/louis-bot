"""Le cerveau du bot : classement de l'univers et choix des lignes cibles.

Fonctions pures, sans appel réseau, donc testables hors ligne.
"""
from dataclasses import dataclass

import pandas as pd

import config


@dataclass
class Signal:
    symbol: str
    close: float
    sma_fast: float
    sma_slow: float
    score: float
    eligible: bool
    is_crypto: bool
    rank: int = 0
    enter: bool = False   # assez au-dessus de la moyenne pour ouvrir une ligne
    exit: bool = False    # assez en dessous pour fermer une ligne
    avis: bool = False    # Claude a exclu l'entreprise (comptes ou actualité) : avis.json


def compute_signals(closes: pd.DataFrame, live: dict | None = None) -> list[Signal]:
    """closes : une colonne par symbole, une ligne par jour (cours de clôture).

    live : {symbole: dernier prix}. Le prix en direct remplace le cours du jour,
    pour que l'analyse tourne en continu et pas seulement à la clôture.
    """
    live = live or {}
    out = []
    for sym in closes.columns:
        s = closes[sym].dropna()
        if len(s) < config.SMA_SLOW:
            continue  # pas assez d'historique pour juger la tendance
        if sym in live and live[sym] > 0:
            s = pd.concat([s.iloc[:-1], pd.Series([float(live[sym])])], ignore_index=True)
        c = float(s.iloc[-1])
        fast = float(s.iloc[-config.SMA_FAST:].mean())
        slow = float(s.iloc[-config.SMA_SLOW:].mean())
        score = 0.5 * (c / slow - 1) + 0.5 * (fast / slow - 1)
        trend = c > slow and fast > slow
        out.append(Signal(sym, c, fast, slow, score, trend, "/" in sym,
                          enter=trend and c > slow * (1 + config.BAND),
                          exit=c < slow * (1 - config.BAND) or fast < slow))
    out.sort(key=lambda x: x.score, reverse=True)
    for i, sig in enumerate(out, 1):
        sig.rank = i
    return out


def target_portfolio(signals: list[Signal]) -> dict[str, float]:
    """Renvoie {symbole: poids cible}. Les actifs hors tendance n'ont pas de place."""
    picks = [s for s in signals if s.eligible][: config.MAX_POSITIONS]
    if not picks:
        return {}
    w = min(config.MAX_WEIGHT, (1 - config.CASH_RESERVE) / len(picks))
    weights = {s.symbol: w for s in picks}
    crypto = [s.symbol for s in picks if s.is_crypto]
    total_crypto = w * len(crypto)
    if total_crypto > config.CRYPTO_MAX_TOTAL:
        for sym in crypto:
            weights[sym] = config.CRYPTO_MAX_TOTAL / len(crypto)
    return weights


def plan_orders(signals: list[Signal], held: dict[str, float], equity: float,
                paused: bool = False) -> list[dict]:
    """Compare le portefeuille actuel à la cible et renvoie la liste d'ordres.

    held : {symbole: valeur de marché en $}. Un ordre = {side, symbol, notional, reason}.
    """
    by_sym = {s.symbol: s for s in signals}
    targets = target_portfolio(signals)
    n = max(1, len(targets))
    orders = []
    # Ventes d'abord : elles libèrent du cash.
    for sym, value in held.items():
        sig = by_sym.get(sym)
        if sig is None:
            continue  # pas de donnée fraîche : on ne touche à rien
        if config.SELL_ONLY_ON_AVIS:
            # Règle de Dodo : chaque aller-retour coûte 2 €. On ne vend pas pour un mouvement de cours.
            # Ventes possibles : avis de Claude (ici), stop-loss et coupe-circuit (risk.py).
            if sig.avis:
                orders.append(dict(side="sell", symbol=sym, notional=value, reason="avis de Claude"))
            continue
        if sig.exit:
            orders.append(dict(side="sell", symbol=sym, notional=value,
                               reason=f"hors tendance (prix {sig.close:.2f} vs moy. 200 j {sig.sma_slow:.2f})"))
        elif sig.rank > n + config.RANK_BUFFER:
            orders.append(dict(side="sell", symbol=sym, notional=value,
                               reason=f"sortie du classement (rang {sig.rank})"))
    if paused:
        return orders
    selling = {o["symbol"] for o in orders}
    slots = config.MAX_POSITIONS - len([s for s in held if s not in selling])
    for sym, w in targets.items():
        if sym in held and sym not in selling:
            # déjà détenu : pas de rééquilibrage fin (frais). Renfort une seule fois si la ligne
            # pèse moins de la moitié de sa cible, par exemple après un apport d'argent.
            want = min(w * equity, config.MAX_ORDER_USD)
            if held[sym] < 0.5 * w * equity and want - held[sym] >= config.MIN_ORDER_USD:
                orders.append(dict(side="buy", symbol=sym, notional=round(want - held[sym], 2),
                                   reason=f"renfort, ligne à {held[sym]:.2f} $ pour une cible de {want:.2f} $"))
            continue
        if slots <= 0:
            break  # plus de place : on ne dépasse jamais MAX_POSITIONS lignes, même avec d'anciennes lignes en trop
        slots -= 1
        if not by_sym[sym].enter:
            continue  # en tendance mais trop près de sa moyenne : on attend la confirmation
        amount = min(w * equity, config.MAX_ORDER_USD)
        if amount >= config.MIN_ORDER_USD:
            sig = by_sym[sym]
            orders.append(dict(side="buy", symbol=sym, notional=round(amount, 2),
                               reason=f"en tendance, rang {sig.rank}, score {sig.score*100:.1f}"))
    return orders
