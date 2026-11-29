"""Configuration stored as JSON.

Location: $XONCODE_CONFIG, else $XDG_CONFIG_HOME/xoncode/config.json, else
~/.config/xoncode/config.json. The file is created with mode 600 because it may
contain API keys. Environment variables (OPENROUTER_API_KEY, HF_TOKEN) take
precedence over keys stored in the file.
"""

import json
import os

DEFAULTS = {"default_provider": "openrouter", "providers": {}}


def config_path():
    explicit = os.environ.get("XONCODE_CONFIG")
    if explicit:
        return explicit
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "xoncode", "config.json")


def load(path=None):
    path = path or config_path()
    if not os.path.exists(path):
        return json.loads(json.dumps(DEFAULTS))
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    merged = json.loads(json.dumps(DEFAULTS))
    merged.update({k: v for k, v in data.items() if k != "providers"})
    merged["providers"] = data.get("providers", {})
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
