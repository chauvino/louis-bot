"""Dodo Bot : trading AUTOMATIQUE sur le compte de SIMULATION Alpaca (argent fictif).

Commandes :
  python bot.py live                 surveillance continue 24 h/24 (sur un serveur)
  python bot.py cycle                un passage complet avec les cours en direct (GitHub, toutes les 5 min)
  python bot.py check                contrôle du risque seul (stop-loss, baisse du compte)
  python bot.py rebalance            alias de cycle
  python bot.py cycle --dry-run      calcule les ordres sans les envoyer
  python bot.py resume               relance le bot après une pause du coupe-circuit
"""
import argparse
import time

import config
import journal
import risk
import strategy
from broker import norm


def _load_env():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass


def run_check(broker, state, dry=False):
    """Agent de risque : coupe-circuit sur le compte, stop-loss sur chaque ligne."""
    acc = broker.account()
    positions = broker.positions()
    dd, level = risk.update_drawdown(state, acc["equity"])
    done = []
    is_open = None
    if level == "exit" and positions:
        for p in positions:
            oid = "a blanc" if dry else broker.sell_all(p["symbol"])
            journal.trade("vente", p["symbol"], p["market_value"], p["price"], f"coupe-circuit, compte à {dd*100:.1f} %", oid, dry)
            done.append(dict(side="sell", symbol=p["symbol"], notional=p["market_value"], reason="coupe-circuit"))
        state["paused"] = True
    else:
        for p in risk.stop_loss_hits(positions):
            if is_open is None and not p["is_crypto"]:
                is_open = broker.market_open()
            if p["is_crypto"] or is_open:
                oid = "a blanc" if dry else broker.sell_all(p["symbol"])
                journal.trade("vente", p["symbol"], p["market_value"], p["price"],
                              f"stop-loss {p['unrealized_plpc']*100:.1f} %", oid, dry)
                done.append(dict(side="sell", symbol=p["symbol"], notional=p["market_value"], reason="stop-loss"))
        if level == "pause":
            state["paused"] = True
    state["last_drawdown"] = round(dd, 4)
    state["risk_level"] = level
    return acc, done


def run_cycle(broker, state, dry=False, closes=None):
    """Un passage complet : risque, puis classement avec les cours en direct, puis ordres."""
    acc, done = run_check(broker, state, dry)
    if closes is None:
        closes = broker.daily_closes(config.ETF + config.STOCKS, config.CRYPTO)
    live = broker.latest_prices(config.ETF + config.STOCKS, config.CRYPTO)
    signals = strategy.compute_signals(closes, live)
    positions = broker.positions()
    to_signal = {norm(s.symbol): s.symbol for s in signals}  # BTCUSD -> BTC/USD
    held = {to_signal.get(p["symbol"], p["symbol"]): p["market_value"] for p in positions}
    orders = strategy.plan_orders(signals, held, acc["equity"], paused=state.get("paused", False))
    is_open = broker.market_open()
    price = {s.symbol: s.close for s in signals}
    for o in orders:
        if "/" not in o["symbol"] and not is_open:
            continue  # actions : on attend l'ouverture de Wall Street, les cryptos passent 24 h/24
        if o["side"] == "sell":
            oid = "a blanc" if dry else broker.sell_all(o["symbol"])
        else:
            oid = "a blanc" if dry else broker.buy(o["symbol"], o["notional"], price[o["symbol"]])
        journal.trade("achat" if o["side"] == "buy" else "vente", o["symbol"], o["notional"],
                      price.get(o["symbol"], 0), o["reason"], oid, dry)
        done.append(o)
    acc = broker.account()
    positions = broker.positions()
    journal.equity(acc, len(positions), state.get("last_drawdown", 0), state.get("risk_level", "ok"))
    journal.report(acc, positions, signals, state, done)
    state["last_cycle"] = journal.now()
    return orders


# Compatibilité avec la première version
run_rebalance = run_cycle


def run_live(broker, state, dry=False):
    """Boucle infinie pour un serveur allumé en permanence."""
    closes, closes_at, signal_at = None, 0.0, 0.0
    print("Dodo Bot en surveillance continue. Ctrl+C pour arrêter.")
    while True:
        t = time.time()
        try:
            if closes is None or t - closes_at > config.HISTORY_REFRESH_SECONDS:
                closes = broker.daily_closes(config.ETF + config.STOCKS, config.CRYPTO)
                closes_at = t
            if t - signal_at >= config.SIGNAL_SECONDS:
                orders = run_cycle(broker, state, dry, closes)
                signal_at = t
                print(f"{journal.now()} analyse complète, {len(orders)} ordre(s) prévu(s)")
            else:
                _, done = run_check(broker, state, dry)
                if done:
                    print(f"{journal.now()} {len(done)} vente(s) de sécurité")
            journal.save_state(state)
        except KeyboardInterrupt:
            raise
        except Exception as e:  # une panne réseau ne doit pas tuer le bot
            print(f"{journal.now()} erreur, nouvel essai dans 1 minute : {e}")
        time.sleep(config.CHECK_SECONDS)


def main():
    _load_env()
    ap = argparse.ArgumentParser(description="Dodo Bot, simulation Alpaca")
    ap.add_argument("command", choices=["live", "cycle", "rebalance", "check", "resume"])
    ap.add_argument("--dry-run", action="store_true", help="calcule sans envoyer d'ordre")
    args = ap.parse_args()
    state = journal.load_state()
    if args.command == "resume":
        state["paused"] = False
        state["peak_equity"] = 0
        journal.save_state(state)
        print("Bot relancé. Le plus haut du compte repart de la valeur actuelle.")
        return
    from broker import AlpacaBroker
    broker = AlpacaBroker()
    if args.command == "live":
        run_live(broker, state, args.dry_run)
    elif args.command == "check":
        acc, done = run_check(broker, state, args.dry_run)
        print(f"Compte {acc['equity']:,.2f} $ · {len(done)} vente(s) de sécurité")
    else:
        orders = run_cycle(broker, state, args.dry_run)
        print(f"{len(orders)} ordre(s) prévu(s)")
        for o in orders:
            print(f"  {o['side']:4} {o['symbol']:8} {o['notional']:>10,.2f} $  {o['reason']}")
    journal.save_state(state)


if __name__ == "__main__":
    main()
