# xOncode

Agent de code dans le terminal, pensé pour Termux (Android, armv7 ou arm64).
Il lit et modifie des fichiers, cherche dans le code, exécute des commandes et
utilise des modèles via **OpenRouter** ou **Hugging Face**.

Uniquement la bibliothèque standard Python : rien à compiler, rien à télécharger
en plus.

## Installation sur Termux

```sh
pkg install -y git
git clone <ton-dépôt> xoncode
cd xoncode
sh scripts/install-termux.sh
```

Puis configure une clé :

```sh
xoncode setup          # choisir le fournisseur et saisir la clé (masquée)
```

Ou via variables d'environnement, sans rien écrire sur disque :

```sh
export OPENROUTER_API_KEY=sk-or-...
export HF_TOKEN=hf_...
```

## Utilisation

```sh
cd ~/mon-projet
xoncode                                  # session interactive
xoncode "ajoute un test pour parse_date" # une requête, puis sortie
xoncode -p huggingface -m Qwen/Qwen2.5-Coder-32B-Instruct "explique main.py"
xoncode --yes "corrige les tests"        # sans demander confirmation
xoncode providers                        # état des fournisseurs
```

Commandes de session : `/help`, `/model NOM`, `/clear`, `/exit`.
`/provider` demande de relancer avec `-p`.

## Outils de l'agent

| Outil | Rôle | Confirmation |
|---|---|---|
| `read_file` | lire un fichier avec numéros de lignes (offset, limit) | non |
| `write_file` | créer ou écraser un fichier | oui |
| `edit_file` | remplacer un texte exact (unique, ou `replace_all`) | oui |
| `list_dir` | lister un dossier | non |
| `glob` | trouver des fichiers par motif | non |
| `grep` | chercher une regex dans le contenu | non |
| `run_command` | lancer une commande shell dans le dossier de travail | oui |

Tous les chemins restent dans le dossier de travail (`--root`, par défaut le
dossier courant), sauf avec `--allow-outside`. Les actions qui modifient la
machine demandent `y/N` avant exécution, sauf avec `--yes`.

## Fournisseurs

| Nom | Point d'accès | Clé |
|---|---|---|
| `openrouter` | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| `huggingface` | `https://router.huggingface.co/v1` | `HF_TOKEN` |

Les deux exposent une API compatible OpenAI avec appels d'outils. Le modèle par
défaut est modifiable avec `-m`, `/model` ou dans la configuration. Tous les
modèles ne gèrent pas bien les appels d'outils ; si l'agent n'arrive pas à
modifier de fichiers, choisis un modèle indiqué comme compatible « tool use ».

## Configuration

Fichier : `~/.config/xoncode/config.json` (ou `$XONCODE_CONFIG`), créé en mode
600 par `xoncode setup`.

```json
{
  "default_provider": "openrouter",
  "providers": {
    "openrouter": {"model": "openai/gpt-oss-120b"},
    "huggingface": {"model": "Qwen/Qwen2.5-Coder-32B-Instruct"}
  }
}
```

## Tests

```sh
python3 -m unittest discover -s tests -v
```

La suite n'a pas besoin de réseau. Elle lance un faux serveur de modèle, exécute
le vrai CLI en sous-processus, laisse le « modèle » écrire, modifier et exécuter
un fichier, puis vérifie les résultats.

## Limites connues

- Testé sur Linux x86-64 avec Python 3.13. Le code n'utilise que la bibliothèque
  standard et reste compatible Python 3.8+, mais le test sur le téléphone
  (armv7, Termux) reste à faire.
- Pas de sessions persistantes entre deux lancements.
- Pas de recherche web ni d'appel MCP pour l'instant.
