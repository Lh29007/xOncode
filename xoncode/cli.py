"""Command line interface.

    xoncode                          interactive session in the current directory
    xoncode "fix the failing test"   one-shot request, then exit
    cat log.txt | xoncode "explique" read extra input from a pipe
    xoncode --continue               resume the last session of this directory
    xoncode --resume ID              resume a given session
    xoncode setup | providers | check | config | sessions | doctor
    xoncode update [--check] [--yes]   mise à jour via install.sh
"""

import argparse
import getpass
import json
import os
import platform
import sys

from . import __version__
from . import config as config_module
from . import context as ctx
from . import sessions as session_store
from .agent import Agent
from .policy import MODES, Policy
from .providers import PROVIDERS, ProviderError, build_provider, missing_key_message, resolve_settings
from .tools import Workspace
from .update import run_update
from .mdrender import available as markdown_available, render as render_markdown

HELP = """Commandes :
  /model              liste les modèles du fournisseur et laisse choisir (numéro ou nom)
  /model NOM          change de modèle ; le choix est mémorisé pour les prochains lancements
  /provider NOM       change de fournisseur ; il devient le fournisseur par défaut (openrouter, huggingface, ollama, custom)
  /mode ask|edits|yolo   niveau de confirmation
  /plan               active ou désactive le mode plan (lecture seule)
  /allow COMMANDE     autorise une commande sans demander (ajoutée à la config)
  /undo               annule la dernière modification de fichier
  /sessions           liste les sessions sauvegardées
  /resume ID          reprend une session
  /clear              oublie la conversation (la session reste sauvegardée)
  /init               crée XONCODE.md avec des instructions de base
  /context            taille approximative du contexte
  /help               cette aide
  /exit               quitte
Tout le reste est envoyé à l'agent. Utilise @chemin/fichier pour ajouter un fichier."""

INIT_TEMPLATE = """# Instructions pour xOncode

Décris ici le projet : langage, commandes de test, conventions.

- Tests : `python3 -m unittest discover -s tests`
- Style : ...
"""


def _confirm_interactive(description):
    try:
        answer = input("  autoriser %s ? [o/N] " % description).strip().lower()
    except EOFError:
        return False
    return answer in ("o", "oui", "y", "yes")


class Printer:
    """Routes agent events to the terminal, or stays silent in json mode."""

    def __init__(self, quiet=False):
        self.quiet = quiet
        self.tty = sys.stdout.isatty()

    def __call__(self, kind, text):
        if self.quiet:
            return
        if kind == "tool":
            print("\033[36m> %s\033[0m" % text if self.tty else "> " + text)
        elif kind == "error":
            print("  ! " + text)
        elif kind == "info":
            print("  · " + text)
        elif kind == "assistant" and text:
            print(render_markdown(text, color=self.tty))


def _instructions(root):
    return ctx.load_instructions(root)


def _make_agent(args, cfg, provider_name, model, session=None, quiet=False):
    root = os.path.realpath(args.root or os.getcwd())
    workspace = Workspace(root, allow_outside=args.allow_outside)
    provider = build_provider(provider_name, cfg, model=model)
    if PROVIDERS[provider_name]["key_required"] and not provider.api_key:
        raise ProviderError(missing_key_message(provider_name))
    mode = args.mode or cfg.get("mode", "ask")
    if args.yes:
        mode = "yolo"
    policy = Policy(
        mode=mode,
        plan=bool(args.plan),
        allow_commands=cfg.get("allow_commands", []),
        # No questions when output is JSON or when stdin is a pipe: refused by default.
        confirm=None if (args.yes or quiet or not sys.stdin.isatty()) else _confirm_interactive,
    )
    agent = Agent(
        provider=provider,
        workspace=workspace,
        policy=policy,
        max_steps=args.max_steps,
        on_event=Printer(quiet=quiet),
        context_budget=int(cfg.get("context_chars", 120000)),
        instructions=_instructions(root),
    )
    if session:
        agent.messages = session["messages"]
        agent.refresh_system()
    return agent


def _new_session(agent, provider_name):
    return {
        "id": session_store.new_id(),
        "workspace": agent.workspace.root,
        "provider": provider_name,
        "model": agent.provider.model,
        "messages": agent.messages,
    }


def _save(agent, session, provider_name, save_enabled=True):
    # Only sessions with at least one request are written, so /sessions stays useful.
    if not save_enabled or not any(m.get("role") == "user" for m in agent.messages):
        return
    session["messages"] = agent.messages
    session["provider"] = provider_name
    session["model"] = agent.provider.model
    session_store.save(session)


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------

def cmd_setup(cfg):
    print("Configuration de xOncode. Les clés sont dans %s (lisibles par toi seul)." % config_module.config_path())
    names = sorted(PROVIDERS)
    for index, name in enumerate(names, 1):
        print("  %d. %s" % (index, name))
    choice = input("Fournisseur par défaut [%s] : " % cfg["default_provider"]).strip()
    if choice:
        if choice.isdigit() and 1 <= int(choice) <= len(names):
            choice = names[int(choice) - 1]
        if choice not in PROVIDERS:
            print("Fournisseur inconnu : " + choice)
            return 1
        cfg["default_provider"] = choice
    provider = cfg["default_provider"]
    if PROVIDERS[provider]["key_required"] or provider == "custom":
        key = getpass.getpass("Clé API pour %s (saisie masquée, vide pour garder l'actuelle) : " % provider).strip()
        if key:
            config_module.set_provider_value(cfg, provider, "api_key", key)
    path = config_module.save(cfg)
    print("Enregistré dans " + path)
    return 0


def cmd_providers(cfg):
    for name in sorted(PROVIDERS):
        spec = PROVIDERS[name]
        settings = cfg.get("providers", {}).get(name, {})
        has_key = bool(settings.get("api_key") or os.environ.get(spec["key_env"]))
        marker = "*" if name == cfg.get("default_provider") else " "
        model = settings.get("model") or spec["default_model"] or "(non défini)"
        if not spec["key_required"] and not has_key:
            key_state = "non requise"
        else:
            key_state = "oui" if has_key else "non"
        print("%s %-12s modèle=%-38s clé=%s" % (marker, name, model, key_state))
    return 0


def cmd_check(cfg, provider_name):
    try:
        provider = build_provider(provider_name, cfg)
    except ProviderError as exc:
        print("Échec : " + str(exc))
        return 1
    if PROVIDERS[provider_name]["key_required"] and not provider.api_key:
        print("Échec : " + missing_key_message(provider_name))
        return 1
    print("Test de %s (%s) avec le modèle %s..." % (provider_name, provider.base_url, provider.model))
    try:
        reply = provider.ping()
    except ProviderError as exc:
        print("Échec : " + str(exc))
        return 1
    print("Réponse : %s" % (reply[:200] or "(vide)"))
    return 0


def cmd_config(cfg, argv):
    if not argv or argv[0] == "show":
        shown = json.loads(json.dumps(cfg))
        for settings in shown.get("providers", {}).values():
            if "api_key" in settings:
                settings["api_key"] = "***"
        print(json.dumps(shown, indent=2, ensure_ascii=False))
        print("(fichier : %s)" % config_module.config_path())
        return 0
    if argv[0] == "set" and len(argv) >= 3:
        key, raw = argv[1], " ".join(argv[2:])
        try:
            if key in config_module.KNOWN_KEYS:
                cfg[key] = config_module.parse_value(key, raw)
            elif "." in key:
                provider, field = key.split(".", 1)
                if provider not in PROVIDERS or field not in ("base_url", "model", "api_key"):
                    raise ValueError("use provider.base_url, provider.model or provider.api_key")
                config_module.set_provider_value(cfg, provider, field, raw)
            else:
                raise ValueError("unknown key %r" % key)
        except ValueError as exc:
            print("Erreur : " + str(exc))
            return 2
        print("Enregistré dans " + config_module.save(cfg))
        return 0
    if argv[0] == "get" and len(argv) == 2:
        key = argv[1]
        if "." in key:
            provider, field = key.split(".", 1)
            print(cfg.get("providers", {}).get(provider, {}).get(field, ""))
        else:
            print(cfg.get(key, ""))
        return 0
    print("Usage : xoncode config show | get CLÉ | set CLÉ VALEUR")
    print("Clés : " + ", ".join(config_module.KNOWN_KEYS) + ", provider.base_url, provider.model, provider.api_key")
    return 2


def cmd_sessions(args):
    found = session_store.list_sessions(workspace=os.path.realpath(args.root or os.getcwd()) if not args.all else None)
    if not found:
        print("Aucune session sauvegardée.")
        return 0
    for session in found[:30]:
        print("%s  %-22s %s" % (session["id"], session.get("updated", ""), session_store.first_user_message(session)))
    return 0


def cmd_doctor():
    print("Python   : %s" % sys.version.split()[0])
    print("Machine  : %s (%s)" % (platform.machine(), platform.system()))
    print("Config   : %s" % config_module.config_path())
    print("Sessions : %s" % session_store.sessions_dir())
    print("Système  : %s" % platform.platform())
    print("Markdown : %s" % ("rich (stylé)" if markdown_available() else "texte brut (installe rich : pip install -r requirements.txt)"))
    sys.stdout.flush()
    try:
        import readline  # noqa: F401
        print("readline : oui")
    except ImportError:
        print("readline : non (l'historique des flèches sera désactivé)")
    return 0


# ---------------------------------------------------------------------------
# Interactive loop
# ---------------------------------------------------------------------------

def _pick_model(agent, provider_name, cfg):
    try:
        models = agent.provider.list_models()
    except ProviderError as exc:
        print("Impossible de lister les modèles : %s" % exc)
        print("Tape directement le nom : /model NOM")
        return None
    if not models:
        print("Le fournisseur n'a renvoyé aucun modèle. Tape le nom : /model NOM")
        return None
    shown = models[:40]
    for index, name in enumerate(shown, 1):
        marker = "*" if name == agent.provider.model else " "
        print("%s%2d. %s" % (marker, index, name))
    if len(models) > len(shown):
        print("   ... %d autres : tape le nom complet" % (len(models) - len(shown)))
    try:
        choice = input("Numéro ou nom du modèle (Entrée pour annuler) > ").strip()
    except EOFError:
        return None
    if not choice:
        return None
    if choice.isdigit() and 1 <= int(choice) <= len(shown):
        return shown[int(choice) - 1]
    return choice


def _enable_history():
    """Arrow keys and input history. Loaded only for the interactive session,
    so one-shot commands and --version never touch readline."""
    try:
        import readline  # noqa: F401
    except ImportError:
        pass


def interactive(agent, session, provider_name, cfg, save_enabled):
    _enable_history()
    print("xOncode %s | fournisseur=%s | modèle=%s" % (__version__, provider_name, agent.provider.model))
    print("dossier : %s | mode : %s%s" % (
        agent.workspace.root, agent.policy.mode, " | PLAN" if agent.policy.plan else ""))
    print("Tape /help pour les commandes.")
    while True:
        try:
            line = input("\nxoncode> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        command, _, rest = line.partition(" ")
        rest = rest.strip()

        if line in ("/exit", "/quit"):
            return 0
        if line == "/help":
            print(HELP)
        elif line == "/clear":
            agent.reset()
            session = _new_session(agent, provider_name) if save_enabled else session
            print("Conversation effacée.")
        elif command == "/model":
            chosen = rest or _pick_model(agent, provider_name, cfg)
            if chosen:
                agent.provider.model = chosen
                # Remembered for the next launch of this provider.
                config_module.set_provider_value(cfg, provider_name, "model", chosen)
                config_module.save(cfg)
                print("Modèle : %s (mémorisé pour %s)" % (chosen, provider_name))
        elif command == "/provider":
            if not rest:
                print("Usage : /provider NOM")
                continue
            try:
                new_provider = build_provider(rest, cfg)
            except ProviderError as exc:
                print(str(exc))
                continue
            if PROVIDERS[rest]["key_required"] and not new_provider.api_key:
                print(missing_key_message(rest))
                continue
            agent.provider = new_provider
            provider_name = rest
            cfg["default_provider"] = rest
            config_module.save(cfg)
            print("Fournisseur : %s | modèle : %s (fournisseur par défaut mémorisé)" % (rest, new_provider.model))
        elif command == "/mode":
            if rest not in MODES:
                print("Usage : /mode ask|edits|yolo")
                continue
            agent.policy.mode = rest
            print("Mode : " + rest)
        elif line == "/plan":
            agent.policy.plan = not agent.policy.plan
            agent.refresh_system()
            print("Mode plan : " + ("activé (lecture seule)" if agent.policy.plan else "désactivé"))
        elif command == "/allow":
            if not rest:
                print("Usage : /allow COMMANDE")
                continue
            if rest not in agent.policy.allow_commands:
                agent.policy.allow_commands.append(rest)
                cfg.setdefault("allow_commands", []).append(rest)
                config_module.save(cfg)
            print("Commande autorisée : " + rest)
        elif line == "/undo":
            result = agent.workspace.undo()
            print(result or "Rien à annuler.")
        elif line == "/sessions":
            cmd_sessions(argparse.Namespace(root=agent.workspace.root, all=False))
        elif command == "/resume":
            loaded = session_store.load(rest) if rest else None
            if not loaded:
                print("Session introuvable. Voir /sessions.")
                continue
            agent.messages = loaded["messages"]
            agent.refresh_system()
            session = loaded
            print("Session %s reprise (%d messages)." % (loaded["id"], len(loaded["messages"])))
        elif line == "/init":
            path = os.path.join(agent.workspace.root, "XONCODE.md")
            if os.path.exists(path):
                print("XONCODE.md existe déjà.")
            else:
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(INIT_TEMPLATE)
                print("Créé : XONCODE.md (ses instructions seront lues au prochain lancement).")
        elif line == "/context":
            print("Contexte : ~%d caractères sur %d (budget). %d messages." % (
                ctx.size(agent.messages), agent.context_budget, len(agent.messages)))
        elif line.startswith("/"):
            print("Commande inconnue. /help liste les commandes.")
        else:
            try:
                agent.ask(line)
            except ProviderError as exc:
                print("Erreur fournisseur : %s" % exc)
            except KeyboardInterrupt:
                print("\n(interrompu)")
            _save(agent, session, provider_name, save_enabled)
            continue
        _save(agent, session, provider_name, save_enabled)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(
        prog="xoncode",
        description="Agent de code en terminal pour les modèles OpenRouter, Hugging Face et Ollama.",
    )
    parser.add_argument("prompt", nargs="*", help="requête ponctuelle ; sans elle, session interactive")
    parser.add_argument("-p", "--provider", help="openrouter, huggingface, ollama ou custom")
    parser.add_argument("-m", "--model", help="identifiant du modèle")
    parser.add_argument("--root", help="dossier de travail (défaut : dossier courant)")
    parser.add_argument("--mode", choices=MODES, help="ask (défaut), edits ou yolo")
    parser.add_argument("-y", "--yes", action="store_true", help="équivalent de --mode yolo")
    parser.add_argument("--plan", action="store_true", help="lecture seule : aucune modification ni commande")
    parser.add_argument("--continue", dest="cont", action="store_true", help="reprend la dernière session de ce dossier")
    parser.add_argument("--resume", metavar="ID", help="reprend la session ID")
    parser.add_argument("--no-save", action="store_true", help="ne pas sauvegarder la session")
    parser.add_argument("--output", choices=("text", "json"), default="text", help="format de sortie d'une requête ponctuelle")
    parser.add_argument("--max-steps", type=int, default=25, help="nombre maximal de tours d'outils")
    parser.add_argument("--allow-outside", action="store_true", help="autorise les chemins hors du dossier de travail")
    parser.add_argument("--version", action="version", version="xoncode " + __version__)
    return parser


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] in (["help"], ["aide"]):
        build_parser().print_help()
        print()
        print(HELP)
        return 0
    if argv[:1] == ["setup"]:
        return cmd_setup(config_module.load())
    if argv[:1] == ["providers"]:
        return cmd_providers(config_module.load())
    if argv[:1] == ["config"]:
        return cmd_config(config_module.load(), argv[1:])
    if argv[:1] == ["update"]:
        # Needs no API key and no config: it only checks the published version
        # and reinstalls with install.sh.
        return run_update(
            argv[1:], os.environ,
            confirm=lambda description: sys.stdin.isatty() and _confirm_interactive(description),
        )
    if argv[:1] == ["doctor"]:
        return cmd_doctor()
    if argv[:1] == ["sessions"]:
        parser = argparse.ArgumentParser(prog="xoncode sessions")
        parser.add_argument("--root")
        parser.add_argument("--all", action="store_true")
        return cmd_sessions(parser.parse_args(argv[1:]))
    if argv[:1] == ["check"]:
        cfg = config_module.load()
        parser = argparse.ArgumentParser(prog="xoncode check")
        parser.add_argument("-p", "--provider")
        opts = parser.parse_args(argv[1:])
        return cmd_check(cfg, opts.provider or cfg.get("default_provider", "openrouter"))

    args = build_parser().parse_args(argv)
    if args.mode and args.mode not in MODES:
        print("Mode inconnu : %s" % args.mode)
        return 2
    cfg = config_module.load()
    provider_name = args.provider or cfg.get("default_provider", "openrouter")
    if provider_name not in PROVIDERS:
        print("Fournisseur inconnu %r. Choix : %s" % (provider_name, ", ".join(sorted(PROVIDERS))))
        return 2

    # A prompt on the command line means one-shot. Text piped in is added as
    # context: `cat log.txt | xoncode "explique"`. With no prompt, a pipe feeds
    # the interactive session line by line, so scripts can drive it.
    one_shot = bool(args.prompt)
    one_shot_text = " ".join(args.prompt)
    if one_shot and not sys.stdin.isatty():
        piped = sys.stdin.read().strip()
        if piped:
            one_shot_text += "\n\n" + piped

    session = None
    if args.resume or args.cont:
        target = args.resume
        if args.cont and not target:
            found = session_store.list_sessions(workspace=os.path.realpath(args.root or os.getcwd()))
            target = found[0]["id"] if found else None
        session = session_store.load(target) if target else None
        if session is None:
            print("Aucune session à reprendre.")
            return 2
        provider_name = args.provider or session.get("provider", provider_name)

    try:
        agent = _make_agent(args, cfg, provider_name, args.model or (session or {}).get("model"),
                            session=session, quiet=one_shot and args.output == "json")
    except ProviderError as exc:
        print("xoncode : " + str(exc))
        return 2
    if session is None:
        session = _new_session(agent, provider_name)
    save_enabled = not args.no_save

    if one_shot:
        result = {"ok": True, "result": "", "error": None, "steps": 0, "model": agent.provider.model}
        try:
            result["result"] = agent.ask(one_shot_text)
        except ProviderError as exc:
            result.update(ok=False, error=str(exc))
        result["steps"] = agent.steps
        _save(agent, session, provider_name, save_enabled)
        if args.output == "json":
            print(json.dumps(result, ensure_ascii=False))
        return 0 if result["ok"] else 1

    return interactive(agent, session, provider_name, cfg, save_enabled)
