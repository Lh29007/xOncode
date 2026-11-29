"""Saved conversations, so a session survives closing Termux.

Files live in $XONCODE_STATE, else $XDG_STATE_HOME/xoncode/sessions, else
~/.local/state/xoncode/sessions. Each session is one JSON file named by its id.
"""

import json
import os
import time


def sessions_dir():
    explicit = os.environ.get("XONCODE_STATE")
    if explicit:
        return os.path.join(explicit, "sessions")
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "xoncode", "sessions")


def new_id():
    return time.strftime("%Y%m%d-%H%M%S")


def save(session, directory=None):
    """session: dict with id, workspace, provider, model, messages."""
    directory = directory or sessions_dir()
    os.makedirs(directory, exist_ok=True)
    session["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    path = os.path.join(directory, session["id"] + ".json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(session, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path


def load(session_id, directory=None):
    directory = directory or sessions_dir()
    path = os.path.join(directory, session_id + ".json")
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def list_sessions(workspace=None, directory=None):
    """Most recent first. If workspace is given, only sessions from it."""
    directory = directory or sessions_dir()
    if not os.path.isdir(directory):
        return []
    found = []
    for name in os.listdir(directory):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(directory, name), "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if workspace and data.get("workspace") != workspace:
            continue
        found.append(data)
    found.sort(key=lambda s: s.get("updated", ""), reverse=True)
    return found


def first_user_message(session, width=60):
    for message in session.get("messages", []):
        if message.get("role") == "user":
            text = " ".join((message.get("content") or "").split())
            return text[:width]
    return "(vide)"
