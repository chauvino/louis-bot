# Dodo Bot : trading automatique en argent fictif

Le bot trade tout seul sur un compte de **simulation** Alpaca : 100 000 $ fictifs, cours en direct, aucun argent réel.
Il tourne sur les serveurs de GitHub, gratuitement, même ordinateur éteint.

Le mode simulation est verrouillé dans le code : le bot refuse de se connecter à un vrai compte.

## Ce qu'il fait, 24 h/24 et 7 j/7

- **En continu** : il analyse environ 120 actifs (ETF US, Europe, Japon, émergents, obligations, or, pétrole, 80 grandes actions, Bitcoin, Ethereum, Solana) avec leurs cours en direct.
- **Un actif entre** dès qu'il passe nettement en tendance. **Il sort** dès qu'il la casse. Une marge de 1 % évite d'acheter et de revendre sur un simple frémissement.
- **Le risque est contrôlé chaque minute** sur un serveur, ou toutes les 5 minutes sur GitHub.
- **Les cryptos se traitent jour et nuit, week-end compris.** Les actions et ETF s'analysent aussi en continu, mais leurs ordres partent seulement quand Wall Street est ouverte (15h30 à 22h, heure de Paris) : hors séance, aucun courtier ne les exécute.
- **Chaque passage** : il note tout dans le dossier `journal` (ordres, valeur du compte, rapport lisible sur téléphone).

### Les règles

| Règle | Réglage |
|---|---|
| En tendance | prix au-dessus de sa moyenne 200 jours, et moyenne 50 jours au-dessus de la 200 jours |
| Entrée | prix au moins 1 % au-dessus de sa moyenne 200 jours |
| Sortie | prix 1 % sous sa moyenne 200 jours, ou moyenne 50 j passée sous la 200 j |
| Classement | moitié écart du prix à la moyenne 200 j, moitié écart de la 50 j à la 200 j |
| Lignes | 100 au maximum, poids égal, 5 % au maximum chacune |
| Crypto | 5 % au maximum au total |
| Cash | 2 % gardés de côté |
| Stop-loss | vente d'une ligne à -15 % sous son prix d'achat |
| Coupe-circuit | à -12 % sous le plus haut du compte, plus aucun achat. À -25 %, tout est vendu et le bot se met en pause |

Tous les réglages sont dans `config.py`.

## Installation (20 minutes, une seule fois)

### 1. Ouvre le compte de simulation Alpaca
1. Va sur https://alpaca.markets et crée un compte avec ton e-mail. Le compte « Paper Trading » suffit, sans justificatif ni dépôt.
2. Dans le tableau de bord, vérifie que tu es bien sur **Paper Trading** (en haut à gauche).
3. Dans la section **API Keys**, clique sur **Generate New Keys**. Note la *Key* et le *Secret* : le secret ne s'affiche qu'une fois.

### 2. Choisis où le bot tourne jour et nuit

| | GitHub (gratuit) | Petit serveur (environ 4 à 6 € par mois) |
|---|---|---|
| Analyse complète | toutes les 5 minutes | toutes les 5 minutes |
| Contrôle du risque | toutes les 5 minutes | chaque minute |
| Régularité | GitHub peut retarder ou sauter des passages aux heures chargées | continue, sans trou |
| Condition | dépôt **public** : seul un dépôt public a des minutes illimitées. Le journal de trades fictifs est visible par tous, tes clés restent secrètes | aucune |

Les deux marchent ordinateur éteint. Commence par GitHub, passe au serveur si les trous te gênent.

### 3. Option GitHub
1. Crée un compte sur https://github.com.
2. Clique sur **New repository**, nomme-le `dodo-bot`, coche **Public**, puis **Create repository**.
   Un dépôt privé n'a que 2 000 minutes gratuites par mois. Un passage toutes les 5 minutes en consomme environ 8 000.
3. Clique sur **uploading an existing file** et glisse tout le contenu du dossier `dodo_bot` (le dossier `.github` compris). Valide avec **Commit changes**.
   Si le dossier `.github` ne passe pas par glisser-déposer : **Add file > Create new file**, nomme-le `.github/workflows/bot.yml` et colles-y le contenu du fichier.

### 4. Donne tes clés au bot, en secret
1. Dans le dépôt : **Settings > Secrets and variables > Actions > New repository secret**.
2. Crée `ALPACA_API_KEY` avec ta *Key*, puis `ALPACA_SECRET_KEY` avec ton *Secret*.

### 5. Lance-le
1. Onglet **Actions** : si GitHub le demande, clique sur **I understand my workflows, go ahead and enable them**.
2. Choisis **Dodo Bot (simulation Alpaca)**, puis **Run workflow**, laisse `cycle`, et valide.
3. Ensuite, il repasse seul toutes les 5 minutes.

### Option serveur (surveillance à la minute)
1. Loue un petit serveur Linux (Ubuntu) chez un hébergeur. La plus petite offre suffit.
2. Connecte-toi, puis :
   ```
   sudo adduser dodo && sudo su - dodo
   git clone https://github.com/TON-PSEUDO/dodo-bot.git dodo_bot   # ou copie le dossier
   cd dodo_bot && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
   cp .env.example .env && nano .env    # colle tes clés de simulation
   exit
   sudo cp /home/dodo/dodo_bot/deploy/dodo-bot.service /etc/systemd/system/
   sudo systemctl enable --now dodo-bot
   ```
3. Le bot tourne alors en permanence et redémarre seul après une panne. Pour suivre : `sudo journalctl -u dodo-bot -f`.
4. Si tu prends le serveur, désactive le workflow GitHub (Actions > Disable workflow) pour ne pas faire tourner deux bots sur le même compte.

## Suivre le bot

- **En direct** : le tableau de bord Alpaca (https://app.alpaca.markets) affiche le compte de simulation, les positions et les ordres à la seconde.
- **Le journal** : dans le dépôt GitHub, dossier `journal`.
  - `ordres.csv` : chaque achat et vente avec sa raison. Il s'ouvre dans Excel.
  - `compte.csv` : la valeur du compte à chaque passage.
  - `rapport.html` : un résumé lisible.
  - `status.json` : l'état complet.

## Commandes utiles

- **Relancer après le coupe-circuit** : Actions > Run workflow > `resume`, puis `cycle`. Sur un serveur : `python bot.py resume` puis `sudo systemctl restart dodo-bot`.
- **Arrêter le bot** : Actions > Dodo Bot > les trois points > **Disable workflow**.
- **Essayer sur ton ordinateur** (Python 3.10 ou plus) :
  ```
  pip install -r requirements.txt
  cp .env.example .env        # puis colle tes clés de simulation dans .env
  python bot.py cycle --dry-run   # un passage complet, sans envoyer d'ordre
  python bot.py live             # surveillance continue tant que la fenêtre reste ouverte
  ```
- **Tests** : `pip install pytest && python -m pytest tests`

## Limites à connaître

- Les données gratuites d'Alpaca viennent de la place IEX. Les cours de clôture peuvent différer de quelques centimes des cours officiels.
- Pour les cryptos, la moyenne 200 jours compte aussi les week-ends : c'est une moyenne sur 200 jours calendaires.
- Sur GitHub, les passages planifiés peuvent glisser ou sauter aux heures chargées. Le serveur n'a pas ce défaut.
- Les actions ne s'échangent que pendant la séance de Wall Street : la nuit, le bot les analyse mais ne peut pas les vendre. Un stop-loss déclenché la nuit part à l'ouverture.
- Le passé ne garantit rien : cette stratégie peut perdre, et elle peut faire moins bien qu'un simple achat du S&P 500.
