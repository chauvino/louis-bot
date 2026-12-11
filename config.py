"""Réglages du Dodo Bot. Tout ce qui se modifie à la main est ici."""

# ---------- Univers : tout ce que le bot a le droit d'acheter ----------
ETF = [
    # Grands indices US
    "SPY", "QQQ", "IWM", "DIA",
    # Secteurs US
    "XLK", "XLF", "XLV", "XLE", "XLI", "XLY", "XLP", "XLU", "XLB", "XLRE", "XLC", "SMH",
    # Monde : Europe, France, Allemagne, Royaume-Uni, Japon, émergents...
    "VGK", "EWQ", "EWG", "EWU", "EWJ", "EEM", "EWZ", "INDA", "FXI", "EWT", "EWY", "EWC", "EWA",
    # Obligations
    "TLT", "IEF", "SHY", "LQD", "HYG", "TIP",
    # Matières premières et immobilier
    "GLD", "SLV", "USO", "DBA", "CPER", "GDX", "VNQ",
]

STOCKS = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "ORCL", "CRM", "AMD", "ADBE",
    "CSCO", "IBM", "QCOM", "TXN", "NFLX", "NOW", "INTU", "AMAT", "MU", "PLTR", "UBER", "SHOP",
    "JPM", "BAC", "WFC", "GS", "MS", "V", "MA", "AXP", "BRK.B", "COIN", "PYPL",
    "UNH", "JNJ", "LLY", "PFE", "MRK", "ABBV", "TMO", "ABT", "AMGN", "NVO",
    "XOM", "CVX", "COP", "SLB",
    "KO", "PEP", "PG", "WMT", "COST", "MCD", "NKE", "SBUX", "HD", "LOW", "DIS",
    "CAT", "DE", "BA", "GE", "HON", "LMT", "RTX",
    "T", "VZ", "NEE", "LIN", "TSM", "ASML", "SAP", "TM", "SONY", "BABA",
]

CRYPTO = ["BTC/USD", "ETH/USD", "SOL/USD"]

# ---------- Filtre qualité (choisi par Claude après lecture des comptes) ----------
# Seules ces entreprises peuvent entrer dans la poche : tendance haussière ET comptes solides
# (Piotroski >= 7, Altman >= 2,5, ventes en hausse). Liste revue par Claude chaque lundi.
# Liste vide = tout l'univers ci-dessus.
QUALITY = ["V", "AAPL", "CSCO", "PLTR", "KO", "ABBV", "DIS", "LMT"]
if QUALITY:
    ETF, STOCKS, CRYPTO = [], list(QUALITY), []

# ---------- Budget du test ----------
# Règle de Dodo : capital 500 €. Une seule poche de test, partie de 100 €
# le 8 déc. 2026, qui réutilise ce qu'elle gagne ou perd. Le 10 déc. à 11h30, la poche vaut 90,18 €
# et passe sous la garde du bot. Le compte Alpaca Paper contient plus : le bot n'utilise que la poche.
BUDGET_EUR = 90.18
FEE_EUR = 1.0                       # 1 € par ordre, comme chez Trade Republic
EURUSD = 1.089                      # taux figé au lancement du test, pour convertir en €
BUDGET_USD = round(BUDGET_EUR * EURUSD, 2)
# Apports en cours de test, ajoutés une seule fois au cash de la poche, sans revendre les lignes.
# 11 déc. 2026 : Dodo passe le test de 100 € à 500 €, les 400 € gardés au chaud entrent dans la poche.
APPORTS_EUR = 400.0
FEE_USD = round(FEE_EUR * EURUSD, 2)

# ---------- Stratégie (identique à la Rotation 100 du Desk) ----------
SMA_FAST = 50            # moyenne courte, en jours de bourse
SMA_SLOW = 200           # moyenne longue
MAX_POSITIONS = 4        # nombre maximum de lignes (4 depuis le 11 déc. : moitié moins d'ordres, plus d'argent par ligne)
MAX_WEIGHT = 0.25        # 25 % maximum par ligne
CRYPTO_MAX_TOTAL = 0.05  # 5 % maximum en crypto, toutes lignes confondues
CASH_RESERVE = 0.10      # 10 % gardés en cash, pour payer les frais
RANK_BUFFER = 5          # une ligne n'est vendue que si elle sort du top N + 5
MIN_ORDER_USD = 1        # minimum accepté par Alpaca pour un ordre en montant
SELL_ONLY_ON_AVIS = True  # vente seulement sur avis de Claude (raison d'achat cassée) ou stop-loss, jamais sur un mouvement de cours
BAND = 0.01              # marge anti-faux signaux : entrée à +1 % au-dessus de la moyenne 200 j, sortie à -1 % en dessous

# ---------- Surveillance continue (mode "live" et "cycle") ----------
CHECK_SECONDS = 60           # contrôle du risque : chaque minute (mode live sur serveur)
FAST_CHECK_SECONDS = 15      # contrôle du risque en session GitHub : toutes les 15 secondes
PUSH_SECONDS = 600           # journal publié dans le dépôt toutes les 10 minutes
SIGNAL_SECONDS = 300         # analyse complète avec les cours en direct : toutes les 5 minutes
HISTORY_REFRESH_SECONDS = 6 * 3600  # rechargement de l'historique quotidien : toutes les 6 heures

# ---------- Gestion du risque ----------
STOP_LOSS = -0.15        # vente d'une ligne à -15 % sous son prix moyen d'achat
DRAWDOWN_PAUSE = -0.12   # à -12 % sous le plus haut du compte : plus aucun achat
DRAWDOWN_EXIT = -0.25    # à -25 % : tout est vendu et le bot se met en pause
MAX_ORDER_USD = 150      # garde-fou : aucun ordre au-dessus de ce montant

# ---------- Fichiers ----------
JOURNAL_DIR = "journal"
