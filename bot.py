"""Dodo Bot : trading AUTOMATIQUE sur le compte de SIMULATION Alpaca (argent fictif).

Commandes :
  python bot.py live                 surveillance continue 24 h/24 (sur un serveur)
  python bot.py cycle                un passage complet avec les cours en direct (GitHub, toutes les 5 min)
  python bot.py check                contrôle du risque seul (stop-loss, baisse du compte)
  python bot.py rebalance            alias de cycle
  python bot.py cycle --dry-run      calcule les ordres sans les envoyer
  python bot.py resume               relance le bot après une pause du coupe-circuit
  python bot.py session --minutes 340  surveillance continue pendant 340 min (GitHub Actions) :
                                     risque toutes les 15 s, analyse complète toutes les 5 min,
                                     journal publié dans le dépôt toutes les 10 min
"""
import argparse
import json
import subprocess
import time
import urllib.request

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


# ---------- Budget de la poche de test ----------
def ensure_budget(state):
    """Démarre ou redémarre le test si le budget a changé : cash virtuel = budget, plus haut = budget."""
    if state.get("budget_eur") != config.BUDGET_EUR:
        state.update(budget_eur=config.BUDGET_EUR, v_cash=config.BUDGET_USD, peak_equity=config.BUDGET_USD,
                     own=[], paused=False, test_start=journal.now())


def apply_apports(state):
    """Ajoute à la poche l'argent versé en cours de test (config.APPORTS_EUR), une seule fois.

    Les lignes déjà achetées restent : pas de revente, donc pas de frais. Le plus haut du compte
    monte du même montant, pour que l'apport ne fausse pas le coupe-circuit.
    """
    done = state.get("apports_eur", 0)
    todo = round(getattr(config, "APPORTS_EUR", 0) - done, 2)
    if todo > 0:
        usd = round(todo * config.EURUSD, 4)
        state["v_cash"] = round(state["v_cash"] + usd, 4)
        state["peak_equity"] = round(state.get("peak_equity", 0) + usd, 4)
        state["apports_eur"] = round(done + todo, 2)
        journal.trade("apport", "CASH", usd, 1, f"apport de {todo:.2f} € dans la poche de test", "apport", False)


def own_positions(broker, state):
    """Seules les lignes achetées depuis le début du test comptent. Les autres sont l'ancien portefeuille."""
    own = set(state.get("own", []))
    allp = broker.positions()
    return [p for p in allp if p["symbol"] in own], [p for p in allp if p["symbol"] not in own]


def account(broker, state):
    """Compte du test : cash virtuel + valeur des lignes du test, en $ et en €."""
    mine, _ = own_positions(broker, state)
    eq = state["v_cash"] + sum(p["market_value"] for p in mine)
    return dict(equity=eq, cash=state["v_cash"], budget_eur=round(config.BUDGET_EUR + state.get("apports_eur", 0), 2),
                apports_eur=state.get("apports_eur", 0), eurusd=config.EURUSD,
                equity_eur=round(eq / config.EURUSD, 2), cash_eur=round(state["v_cash"] / config.EURUSD, 2),
                start=state.get("test_start"))


def bought(state, symbol, notional, oid):
    if str(oid).startswith("ignoré"):
        return
    state["v_cash"] = round(state["v_cash"] - notional - config.FEE_USD, 4)
    state["fees_usd"] = round(state.get("fees_usd", 0) + config.FEE_USD, 4)
    s = norm(symbol)
    if s not in state["own"]:
        state["own"].append(s)


def sold(state, p):
    state["v_cash"] = round(state["v_cash"] + p["market_value"] - config.FEE_USD, 4)
    state["fees_usd"] = round(state.get("fees_usd", 0) + config.FEE_USD, 4)
    state["own"] = [s for s in state["own"] if s != p["symbol"]]


def clear_legacy(broker, state, dry):
    """Vend l'ancien portefeuille de 100 000 $, sans le compter dans le test."""
    _, legacy = own_positions(broker, state)
    done = []
    if not legacy:
        return done
    is_open = broker.market_open()
    for p in legacy:
        if p["is_crypto"] or is_open:
            oid = "a blanc" if dry else broker.sell_all(p["symbol"])
            journal.trade("vente", p["symbol"], p["market_value"], p["price"], "ancien portefeuille, hors test 100 €", oid, dry)
            done.append(dict(side="sell", symbol=p["symbol"], notional=p["market_value"], reason="ancien portefeuille"))
    return done


def run_check(broker, state, dry=False):
    """Agent de risque : coupe-circuit sur le compte, stop-loss sur chaque ligne."""
    ensure_budget(state)
    apply_apports(state)
    acc = account(broker, state)
    positions, _ = own_positions(broker, state)
    dd, level = risk.update_drawdown(state, acc["equity"])
    done = []
    is_open = None
    if level == "exit" and positions:
        for p in positions:
            oid = "a blanc" if dry else broker.sell_all(p["symbol"])
            journal.trade("vente", p["symbol"], p["market_value"], p["price"], f"coupe-circuit, compte à {dd*100:.1f} %", oid, dry)
            sold(state, p)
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
                sold(state, p)
                done.append(dict(side="sell", symbol=p["symbol"], notional=p["market_value"], reason="stop-loss"))
        if level == "pause":
            state["paused"] = True
    state["last_drawdown"] = round(dd, 4)
    state["risk_level"] = level
    return acc, done


def run_cycle(broker, state, dry=False, closes=None):
    """Un passage complet : risque, puis classement avec les cours en direct, puis ordres."""
    acc, done = run_check(broker, state, dry)
    legacy = clear_legacy(broker, state, dry)
    done += legacy
    _, still_old = own_positions(broker, state)
    wait_old = bool(legacy or still_old)  # on n'achète rien tant que l'ancien portefeuille n'est pas vendu
    acc = account(broker, state)
    if closes is None:
        closes = broker.daily_closes(config.ETF + config.STOCKS, config.CRYPTO)
    live = broker.latest_prices(config.ETF + config.STOCKS, config.CRYPTO)
    signals = strategy.compute_signals(closes, live)
    exclus = apply_avis(signals, load_avis())
    positions, _ = own_positions(broker, state)
    to_signal = {norm(s.symbol): s.symbol for s in signals}  # BTCUSD -> BTC/USD
    held = {to_signal.get(p["symbol"], p["symbol"]): p["market_value"] for p in positions}
    orders = strategy.plan_orders(signals, held, acc["equity"], paused=state.get("paused", False))
    for o in orders:
        if o["side"] == "sell" and o["symbol"].upper() in exclus:
            o["reason"] = "avis de Claude : " + str(exclus[o["symbol"].upper()])
    is_open = broker.market_open()
    price = {s.symbol: s.close for s in signals}
    by_norm = {p["symbol"]: p for p in positions}
    for o in orders:
        if "/" not in o["symbol"] and not is_open:
            continue  # actions : on attend l'ouverture de Wall Street, les cryptos passent 24 h/24
        if o["side"] == "sell":
            oid = "a blanc" if dry else broker.sell_all(o["symbol"])
            if norm(o["symbol"]) in by_norm:
                sold(state, by_norm[norm(o["symbol"])])
        else:
            if wait_old or o["notional"] + config.FEE_USD > state["v_cash"] - 0.01:
                continue  # le test n'a plus assez de cash
            oid = "a blanc" if dry else broker.buy(o["symbol"], o["notional"], price[o["symbol"]])
            bought(state, o["symbol"], o["notional"], oid)
        journal.trade("achat" if o["side"] == "buy" else "vente", o["symbol"], o["notional"],
                      price.get(o["symbol"], 0), o["reason"], oid, dry)
        done.append(o)
    acc = account(broker, state)
    positions, _ = own_positions(broker, state)
    journal.equity(acc, len(positions), state.get("last_drawdown", 0), state.get("risk_level", "ok"))
    journal.report(acc, positions, signals, state, done)
    state["last_cycle"] = journal.now()
    return orders


AVIS_URL = "https://raw.githubusercontent.com/chauvino/louis-bot/main/avis.json"


def load_avis():
    """Lit les avis de Claude (actualité, comptes) : entreprises à exclure ou à vendre, avec la raison.

    Fichier avis.json du dépôt, relu à chaque analyse (toutes les 5 minutes) pendant une session.
    """
    try:
        url = getattr(config, "AVIS_URL", AVIS_URL) + f"?t={int(time.time())}"
        with urllib.request.urlopen(url, timeout=10) as r:
            return json.loads(r.read().decode())
    except Exception:
        try:
            with open("avis.json") as f:
                return json.load(f)
        except Exception:
            return {}


def apply_avis(signals, avis):
    """Une entreprise exclue par Claude n'est plus achetée, et elle est vendue si elle est détenue."""
    exclus = {k.upper(): v for k, v in (avis.get("exclus") or {}).items()}
    for s in signals:
        if s.symbol.upper() in exclus:
            s.eligible, s.enter, s.exit, s.avis = False, False, True, True
    return exclus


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


def push_journal():
    """Publie le journal dans le dépôt GitHub pendant une longue session (ignore les erreurs)."""
    cmds = [["git", "add", "journal"],
            ["git", "commit", "-q", "-m", f"Journal du bot ({journal.now()})"],
            ["git", "pull", "-q", "--rebase", "--autostash"],
            ["git", "push", "-q"]]
    for c in cmds:
        r = subprocess.run(c, capture_output=True, text=True)
        if r.returncode != 0 and c[1] == "commit":
            return  # rien de nouveau à publier


def run_session(broker, state, dry=False, minutes=340):
    """Surveillance continue bornée dans le temps : pour GitHub Actions (6 h maximum par passage)."""
    end = time.time() + minutes * 60
    closes, closes_at, signal_at, push_at = None, 0.0, 0.0, time.time()
    print(f"Session de {minutes} min : risque toutes les {config.FAST_CHECK_SECONDS} s.")
    while time.time() < end:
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
            if t - push_at >= config.PUSH_SECONDS:
                push_journal()
                push_at = t
        except Exception as e:  # une panne réseau ne doit pas tuer la session
            print(f"{journal.now()} erreur, nouvel essai : {e}")
        time.sleep(config.FAST_CHECK_SECONDS)
    journal.save_state(state)
    print("Fin de session.")


def main():
    _load_env()
    ap = argparse.ArgumentParser(description="Dodo Bot, simulation Alpaca")
    ap.add_argument("command", choices=["live", "cycle", "rebalance", "check", "resume", "session"])
    ap.add_argument("--minutes", type=int, default=340, help="durée d'une session")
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
    elif args.command == "session":
        run_session(broker, state, args.dry_run, args.minutes)
    elif args.command == "check":
        acc, done = run_check(broker, state, args.dry_run)
        print(f"Test {acc['equity_eur']:,.2f} € ({acc['equity']:,.2f} $) · {len(done)} vente(s) de sécurité")
    else:
        orders = run_cycle(broker, state, args.dry_run)
        print(f"{len(orders)} ordre(s) prévu(s)")
        for o in orders:
            print(f"  {o['side']:4} {o['symbol']:8} {o['notional']:>10,.2f} $  {o['reason']}")
    journal.save_state(state)


if __name__ == "__main__":
    main()
