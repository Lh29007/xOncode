"""Configuration stored as JSON.

Location: $XONCODE_CONFIG, else $XDG_CONFIG_HOME/xoncode/config.json, else
~/.config/xoncode/config.json. Written with mode 600 because it may hold API
keys. Environment variables (OPENROUTER_API_KEY, HF_TOKEN, ...) take precedence
over keys stored in the file.
"""

import copy
import json
import os

DEFAULTS = {
    "default_provider": "openrouter",
    "mode": "ask",               # ask | edits | yolo
    "allow_commands": ["git status", "git diff", "git log", "ls", "pwd", "python3 -m unittest"],
    "context_chars": 120000,     # budget before old tool results are shortened
    "providers": {},
}

KNOWN_KEYS = ("default_provider", "mode", "allow_commands", "context_chars")


def config_path():
    explicit = os.environ.get("XONCODE_CONFIG")
    if explicit:
        return explicit
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "xoncode", "config.json")


def load(path=None):
    path = path or config_path()
    merged = copy.deepcopy(DEFAULTS)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        for key, value in data.items():
            merged[key] = value
    merged.setdefault("providers", {})
    return merged


def save(config, path=None):
    path = path or config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(config, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return path


def set_provider_value(config, provider, key, value):
    config.setdefault("providers", {}).setdefault(provider, {})[key] = value
    return config


def parse_value(key, raw):
    """Convert a command-line string to the type the key expects."""
    if key == "context_chars":
        value = int(raw)
        if value < 1000:
            raise ValueError("context_chars must be at least 1000")
        return value
    if key == "allow_commands":
        return [item.strip() for item in raw.split(";") if item.strip()]
    if key == "mode":
        if raw not in ("ask", "edits", "yolo"):
            raise ValueError("mode must be ask, edits or yolo")
        return raw
    return raw
