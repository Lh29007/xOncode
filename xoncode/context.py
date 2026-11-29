"""Context helpers: project instructions, @file references, and keeping the
conversation under a size budget.

Sizes are counted in characters, a rough stand-in for tokens (about 4
characters per token for English and code). That is accurate enough to keep
small models from overflowing.
"""

import json
import os
import re

INSTRUCTION_FILES = ("XONCODE.md", "AGENTS.md")
MAX_INSTRUCTIONS = 8000
MAX_REFERENCE = 40000
REFERENCE_PATTERN = re.compile(r"(?<!\S)@([^\s,;]+)")
OLD_RESULT_MARK = "[ancien résultat omis pour libérer du contexte]"


def load_instructions(root):
    """Return the text of XONCODE.md or AGENTS.md in the workspace, or ''."""
    for name in INSTRUCTION_FILES:
        path = os.path.join(root, name)
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read(MAX_INSTRUCTIONS + 1)
            if len(text) > MAX_INSTRUCTIONS:
                text = text[:MAX_INSTRUCTIONS] + "\n... (instructions tronquées)"
            return "\n\nProject instructions (%s):\n%s" % (name, text)
    return ""


def expand_references(text, workspace):
    """Append the content of each @path that names a readable file in the workspace.

    Returns (new_text, list_of_included_paths). Unknown @words are left alone,
    so an email address or a mention does not break the request.
    """
    included = []
    blocks = []
    for match in REFERENCE_PATTERN.finditer(text):
        raw = match.group(1).rstrip(".:!?)")
        try:
            full = workspace.resolve(raw)
        except Exception:
            continue
        if not os.path.isfile(full) or raw in included:
            continue
        with open(full, "r", encoding="utf-8", errors="replace") as handle:
            content = handle.read(MAX_REFERENCE + 1)
        if len(content) > MAX_REFERENCE:
            content = content[:MAX_REFERENCE] + "\n... (fichier tronqué)"
        included.append(raw)
        blocks.append("\n\n--- fichier %s ---\n%s\n--- fin ---" % (raw, content))
    return text + "".join(blocks), included


def size(messages):
    return sum(len(json.dumps(m, ensure_ascii=False)) for m in messages)


def compact(messages, budget, keep_recent=8, old_limit=400):
    """Shorten old tool results until the conversation fits the budget.

    The system prompt and the last ``keep_recent`` messages are never touched.
    Returns the number of results that were shortened.
    """
    if size(messages) <= budget:
        return 0
    changed = 0
    cutoff = max(len(messages) - keep_recent, 1)
    for index in range(1, cutoff):
        message = messages[index]
        if message.get("role") == "tool" and len(message.get("content") or "") > old_limit:
            message["content"] = OLD_RESULT_MARK
            changed += 1
            if size(messages) <= budget:
                break
    return changed
