"""Le reporter : journal des ordres, courbe du compte, état et petit rapport HTML."""
import csv
import html
import json
import os
from datetime import datetime, timezone

import config

D = config.JOURNAL_DIR


def _path(name):
    os.makedirs(D, exist_ok=True)
    return os.path.join(D, name)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def load_state() -> dict:
    try:
        with open(_path("state.json")) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"peak_equity": 0, "paused": False}


def save_state(state: dict):
    with open(_path("state.json"), "w") as f:
        json.dump(state, f, indent=1)


def _append(name, header, row):
    p = _path(name)
    new = not os.path.exists(p)
    with open(p, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(header)
        w.writerow(row)


def trade(action, symbol, amount, price, reason, order_id, dry):
    _append("ordres.csv", ["date", "sens", "symbole", "montant_usd", "prix_estime", "raison", "id_ordre", "simulation_a_blanc"],
            [now(), action, symbol, round(amount, 2), round(price, 4), reason, order_id, "oui" if dry else "non"])


def equity(acc, n_pos, dd, level):
    _append("compte_test.csv", ["date", "valeur_eur", "valeur_usd", "cash_usd", "lignes", "baisse_depuis_plus_haut", "niveau_risque"],
            [now(), acc.get("equity_eur"), round(acc["equity"], 2), round(acc["cash"], 2), n_pos, round(dd, 4), level])


def report(acc, positions, signals, state, last_orders):
    """Écrit journal/rapport.html, un résumé lisible sur téléphone."""
    rows = "".join(
        f"<tr><td>{html.escape(p['symbol'])}</td><td>{p['market_value']:,.2f} $</td>"
        f"<td style='color:{'#12a05c' if p['unrealized_plpc'] >= 0 else '#c4302a'}'>{p['unrealized_plpc']*100:+.2f} %</td></tr>"
        for p in sorted(positions, key=lambda x: -x["market_value"]))
    ords = "".join(f"<li>{html.escape(o['side'])} {html.escape(o['symbol'])} : {html.escape(o['reason'])}</li>" for o in last_orders) or "<li>Aucun ordre</li>"
    top = "".join(f"<li>{s.rank}. {html.escape(s.symbol)} ({s.score*100:.1f}) {'en tendance' if s.eligible else 'hors tendance'}</li>" for s in signals[:15])
    page = f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dodo Bot</title><style>body{{font:16px/1.5 system-ui;margin:0;padding:20px;background:#f3f5f2;color:#0f1a14}}
.c{{background:#fff;border-radius:14px;padding:16px;margin:12px 0}}h1{{margin:0}}td{{padding:6px 10px;border-bottom:1px solid #eee}}</style></head><body>
<h1>Dodo Bot <span style="color:#12a05c">Paper Desk</span></h1><p>Compte de simulation Alpaca. Mis à jour {now()}.{' Bot en PAUSE.' if state.get('paused') else ''}</p>
<div class="c"><b style="font-size:32px">{acc.get('equity_eur', 0):,.2f} €</b> sur {acc.get('budget_eur')} € de départ<br><br>Cash {acc['cash']:,.2f} $ · {len(positions)} lignes · plus haut {state.get('peak_equity',0):,.2f} $</div>
<div class="c"><b>Derniers ordres</b><ul>{ords}</ul></div>
<div class="c"><b>Positions</b><table>{rows}</table></div>
<div class="c"><b>Top 15 du classement</b><ol style="list-style:none;padding:0">{top}</ol></div></body></html>"""
    with open(_path("rapport.html"), "w") as f:
        f.write(page)
    with open(_path("status.json"), "w") as f:
        json.dump(dict(updated=now(), equity=acc["equity"], cash=acc["cash"], budget_eur=acc.get("budget_eur"),
                       eurusd=acc.get("eurusd"), equity_eur=acc.get("equity_eur"), cash_eur=acc.get("cash_eur"),
                       test_start=acc.get("start"), paused=state.get("paused", False),
                       positions=positions, last_orders=last_orders), f, indent=1)
