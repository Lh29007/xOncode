"""Command line interface.

    xoncode                      interactive session in the current directory
    xoncode "fix the failing test"   one-shot request, then exit
    xoncode setup                store an API key and default provider
    xoncode providers            list providers and their status
"""

import argparse
import getpass
import os
import sys

from . import __version__
from . import config as config_module
from .agent import Agent
from .providers import PROVIDERS, ProviderError, build_provider
from .tools import Workspace

HELP = """Commands:
  /help                 show this help
  /provider NAME        switch provider (openrouter, huggingface)
  /model NAME           switch model for this session
  /clear                forget the conversation
  /exit                 quit
Anything else is sent to the agent."""


def _confirm_interactive(description):
    try:
        answer = input("  allow %s? [y/N] " % description).strip().lower()
    except EOFError:
        return False
    return answer in ("y", "yes", "o", "oui")


def _print_event(kind, text):
    if kind == "tool":
        print("\033[36m> %s\033[0m" % text if sys.stdout.isatty() else "> " + text)
    elif kind == "error":
        print("  ! " + text)
    elif kind == "assistant":
        if text:
            print(text)
    # "result" events are printed only in verbose mode, to keep output short.


def _make_agent(args, cfg, provider_name, model):
    workspace = Workspace(args.root or os.getcwd(), allow_outside=args.allow_outside)
    provider = build_provider(provider_name, cfg, model=model)
    if not provider.api_key:
        raise ProviderError(
            "No API key for %s. Run `xoncode setup` or set %s."
            % (provider_name, PROVIDERS[provider_name]["key_env"])
        )
    return Agent(
        provider=provider,
        workspace=workspace,
        confirm=None if args.yes else _confirm_interactive,
        auto_approve=args.yes,
        max_steps=args.max_steps,
        on_event=_print_event,
    )


def cmd_setup(cfg):
    print("xOncode setup. Keys are stored in %s (readable only by you)." % config_module.config_path())
    names = sorted(PROVIDERS)
    for index, name in enumerate(names, 1):
        print("  %d. %s" % (index, name))
    choice = input("Default provider [%s]: " % cfg["default_provider"]).strip()
    if choice:
        if choice.isdigit() and 1 <= int(choice) <= len(names):
            choice = names[int(choice) - 1]
        if choice not in PROVIDERS:
            print("Unknown provider: " + choice)
            return 1
        cfg["default_provider"] = choice
    provider = cfg["default_provider"]
    key = getpass.getpass("API key for %s (input hidden, empty to keep current): " % provider).strip()
    if key:
        config_module.set_provider_value(cfg, provider, "api_key", key)
    path = config_module.save(cfg)
    print("Saved to " + path)
    return 0


def cmd_providers(cfg):
    for name in sorted(PROVIDERS):
        spec = PROVIDERS[name]
        settings = cfg.get("providers", {}).get(name, {})
        has_key = bool(settings.get("api_key") or os.environ.get(spec["key_env"]))
        marker = "*" if name == cfg.get("default_provider") else " "
        print("%s %-12s model=%-40s key=%s" % (
            marker, name, settings.get("model") or spec["default_model"], "yes" if has_key else "no"))
    return 0


def interactive(agent, provider_name, model):
    print("xOncode %s | provider=%s model=%s" % (__version__, provider_name, agent.provider.model))
    print("workspace: %s" % agent.workspace.root)
    print("Type /help for commands. Tools that change files or run commands ask first%s."
          % (" (--yes is on: no confirmation)" if agent.auto_approve else ""))
    while True:
        try:
            line = input("\nxoncode> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        if line in ("/exit", "/quit"):
            return 0
        if line == "/help":
            print(HELP)
            continue
        if line == "/clear":
            agent.reset()
            print("Conversation cleared.")
            continue
        if line.startswith("/model "):
            agent.provider.model = line.split(None, 1)[1].strip()
            print("Model: " + agent.provider.model)
            continue
        if line.startswith("/provider "):
            print("Changing provider needs a restart: xoncode -p NAME")
            continue
        if line.startswith("/"):
            print("Unknown command. /help lists them.")
            continue
        try:
            agent.ask(line)
        except ProviderError as exc:
            print("Provider error: %s" % exc)
        except KeyboardInterrupt:
            print("\n(interrupted)")


def build_parser():
    parser = argparse.ArgumentParser(prog="xoncode", description="Terminal coding agent for OpenRouter and Hugging Face models.")
    parser.add_argument("prompt", nargs="*", help="one-shot request; omit for interactive mode")
    parser.add_argument("-p", "--provider", help="openrouter or huggingface")
    parser.add_argument("-m", "--model", help="model id for the chosen provider")
    parser.add_argument("--root", help="workspace directory (default: current directory)")
    parser.add_argument("-y", "--yes", action="store_true", help="do not ask before writing files or running commands")
    parser.add_argument("--max-steps", type=int, default=25, help="maximum tool rounds per request")
    parser.add_argument("--allow-outside", action="store_true", help="allow tools to touch paths outside the workspace")
    parser.add_argument("--version", action="version", version="xoncode " + __version__)
    return parser


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["setup"]:
        return cmd_setup(config_module.load())
    if argv[:1] == ["providers"]:
        return cmd_providers(config_module.load())

    args = build_parser().parse_args(argv)
    cfg = config_module.load()
    provider_name = args.provider or cfg.get("default_provider", "openrouter")
    if provider_name not in PROVIDERS:
        print("Unknown provider %r. Use one of: %s" % (provider_name, ", ".join(sorted(PROVIDERS))))
        return 2
    try:
        agent = _make_agent(args, cfg, provider_name, args.model)
    except ProviderError as exc:
        print("xoncode: " + str(exc))
        return 2

    if args.prompt:
        try:
            agent.ask(" ".join(args.prompt))
        except ProviderError as exc:
            print("Provider error: %s" % exc)
            return 1
        return 0
    return interactive(agent, provider_name, args.model)
