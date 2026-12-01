# xOncode

Agent de code en terminal, conçu pour Termux (Android, armv7 ou arm64).
Il lit et modifie des fichiers, cherche dans le code, exécute des commandes,
récupère des pages web et utilise des modèles **OpenRouter**, **Hugging Face**,
**Ollama** (en local) ou tout serveur compatible OpenAI.

Uniquement la bibliothèque standard Python : rien à compiler, rien à installer
en plus.

## Installation sur Termux

Une seule commande, réinstallation complète comprise (la configuration est conservée) :

```sh
curl -fsSL https://raw.githubusercontent.com/Lh29007/xOncode/main/install.sh | sh
```

Pour tout effacer, y compris les clés et les sessions :

```sh
curl -fsSL https://raw.githubusercontent.com/Lh29007/xOncode/main/install.sh | sh -s -- --purge
```

Installation à la main :

```sh
pkg install -y git
git clone https://github.com/Lh29007/xOncode
cd xOncode
sh scripts/install-termux.sh
xoncode setup          # fournisseur par défaut et clé (saisie masquée)
xoncode check          # vérifie la clé et le modèle avec un appel minimal
```

Ou par variables d'environnement, sans rien écrire sur disque :

```sh
export OPENROUTER_API_KEY=sk-or-...
export HF_TOKEN=hf_...
```

## Mise à jour

```sh
xoncode update --check    # compare la version installée et la version publiée
xoncode update            # demande confirmation, puis réinstalle via install.sh (curl)
xoncode update --yes      # sans confirmation
```

La mise à jour utilise le même script que l'installation. La configuration et
les clés sont conservées.

## Affichage markdown

Les réponses du modèle sont affichées avec le style markdown (gras, titres,
listes, tableaux, code colorisé) grâce au paquet `rich`. L'installateur l'ajoute
via pip (`requirements.txt`). Si pip échoue, xOncode fonctionne quand même et
affiche du texte brut. Pour réessayer :

```sh
python3 -m pip install -r requirements.txt
xoncode doctor        # indique "rich (stylé)" quand c'est actif
```

Quand la sortie n'est pas un terminal (tube, fichier, `--output json`), le
texte est toujours brut.

## Utilisation

```sh
cd ~/mon-projet
xoncode                                   # session interactive
xoncode "ajoute un test pour parse_date"  # une requête, puis sortie
xoncode "explique @src/main.py"           # @fichier ajoute le contenu
cat build.log | xoncode "pourquoi ça échoue ?"
xoncode --output json "liste les TODO"    # sortie JSON pour scripts
xoncode --continue "et les tests ?"       # reprend la dernière session de ce dossier
xoncode --resume 20261129-150826          # reprend une session précise
xoncode --plan "propose un refactoring"   # lecture seule
xoncode -p ollama -m qwen2.5-coder:7b     # modèle local
```

### Commandes de session

| Commande | Effet |
|---|---|
| `/model` | liste les modèles du fournisseur, choisis par numéro ou par nom |
| `/model NOM` | change de modèle directement |
| `/provider NOM` | change de fournisseur sans relancer |
| `/mode ask\|edits\|yolo` | niveau de confirmation |
| `/plan` | active ou désactive le mode plan (lecture seule) |
| `/allow COMMANDE` | autorise une commande sans demander, mémorisé dans la config |
| `/undo` | annule la dernière modification de fichier |
| `/sessions`, `/resume ID` | liste et reprend les sessions sauvegardées |
| `/clear` | oublie la conversation courante |
| `/init` | crée `XONCODE.md` avec des instructions de base |
| `/context` | taille approximative du contexte |
| `/help`, `/exit` | aide, sortie |

## Outils de l'agent

| Outil | Rôle | Confirmation (mode ask) |
|---|---|---|
| `read_file` | lire un fichier avec numéros de lignes | non |
| `list_dir`, `glob` | lister et chercher des fichiers | non |
| `grep` | chercher une expression régulière dans le contenu | non |
| `fetch_url` | lire une page web (http/https) en texte | non |
| `write_file` | créer ou écraser un fichier | oui |
| `edit_file` | remplacer un texte exact (unique, ou `replace_all`) | oui |
| `run_command` | lancer une commande shell dans le dossier de travail | oui |

Tous les chemins restent dans le dossier de travail (`--root`, défaut : dossier
courant), sauf avec `--allow-outside`. Chaque modification de fichier est
mémorisée pour `/undo`.

## Modes de confirmation

- `ask` (défaut) : écritures et commandes demandent `o/N`.
- `edits` : les écritures passent seules, les commandes demandent.
- `yolo` (ou `--yes`) : tout passe sans demander.
- `--plan` : aucune écriture ni commande, quel que soit le mode.

Les commandes listées dans `allow_commands` passent sans demander (par défaut :
`git status`, `git diff`, `git log`, `ls`, `pwd`, `python3 -m unittest`).

## Fournisseurs

| Nom | Point d'accès | Clé |
|---|---|---|
| `openrouter` | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| `huggingface` | `https://router.huggingface.co/v1` | `HF_TOKEN` |
| `ollama` | `http://localhost:11434/v1` | aucune |
| `custom` | à définir : `xoncode config set custom.base_url URL` | `XONCODE_API_KEY` (facultative) |

Les modèles qui gèrent bien les appels d'outils sont nécessaires pour modifier
des fichiers. Si l'agent ne fait que répondre sans rien changer, essaie un autre
modèle avec `/model`.

## Configuration

Fichier : `~/.config/xoncode/config.json` (ou `$XONCODE_CONFIG`), créé en mode
600.

```sh
xoncode config show
xoncode config set mode edits
xoncode config set openrouter.model openai/gpt-oss-120b
xoncode config set context_chars 80000    # budget avant de raccourcir les anciens résultats
```

Sessions : `~/.local/state/xoncode/sessions` (ou `$XONCODE_STATE`).

## Projet : instructions

Un fichier `XONCODE.md` (ou `AGENTS.md`) à la racine du dossier est lu à chaque
lancement et ajouté aux consignes de l'agent. Utilise `/init` pour le créer.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

La suite n'a pas besoin d'internet : elle lance un faux serveur de modèle,
exécute le vrai CLI et vérifie les fichiers, les commandes, les sessions et le
sélecteur de modèle.

## Limites connues

- Testé sur Linux x86-64 avec Python 3.13. Le code reste compatible Python 3.8+
  et n'utilise que la bibliothèque standard, mais le test réel sur téléphone
  (armv7, Termux) reste à faire.
- Pas encore de streaming : la réponse arrive d'un bloc.
- Pas de serveur MCP ni de commandes personnalisées.
- La qualité dépend du modèle choisi.
