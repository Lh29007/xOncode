"""Tools the agent can call: read/write/edit files, search, list, run commands,
fetch web pages.

Every path is resolved against the workspace root and must stay inside it
unless ``allow_outside`` is set. What runs without asking is decided by
``policy.Policy``. Every file change is recorded so ``/undo`` can revert it.
"""

import fnmatch
import html
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request

from .policy import Policy

MAX_OUTPUT = 20000        # characters returned to the model per tool result
MAX_FILE_BYTES = 2000000  # files larger than this are skipped by grep/read
MAX_FETCH_BYTES = 2000000
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv"}


class ToolError(Exception):
    """A tool failed; the message is sent back to the model as the result."""


def _truncate(text, limit=MAX_OUTPUT):
    if len(text) <= limit:
        return text
    return text[:limit] + "\n... [truncated %d characters]" % (len(text) - limit)


class Workspace:
    def __init__(self, root, allow_outside=False):
        self.root = os.path.realpath(root)
        self.allow_outside = allow_outside
        self.undo_stack = []  # (full_path, previous_content or None, label)

    def resolve(self, path):
        path = path or "."
        full = os.path.realpath(os.path.join(self.root, os.path.expanduser(path)))
        if not self.allow_outside and not (full == self.root or full.startswith(self.root + os.sep)):
            raise ToolError("Path %r is outside the workspace %s" % (path, self.root))
        return full

    def record(self, full, label):
        """Remember the previous state of a file before changing it."""
        previous = None
        if os.path.isfile(full):
            with open(full, "r", encoding="utf-8", errors="surrogateescape") as handle:
                previous = handle.read()
        self.undo_stack.append((full, previous, label))

    def undo(self):
        """Revert the last recorded change. Returns a description or None."""
        if not self.undo_stack:
            return None
        full, previous, label = self.undo_stack.pop()
        if previous is None:
            if os.path.exists(full):
                os.remove(full)
        else:
            with open(full, "w", encoding="utf-8", errors="surrogateescape") as handle:
                handle.write(previous)
        return "reverted: %s" % label


# ---------------------------------------------------------------------------
# Tool implementations. Each takes the workspace and keyword arguments from the
# model and returns a string (the tool result).
# ---------------------------------------------------------------------------

def read_file(ws, path, offset=1, limit=2000):
    full = ws.resolve(path)
    if not os.path.isfile(full):
        raise ToolError("No such file: %s" % path)
    if os.path.getsize(full) > MAX_FILE_BYTES:
        raise ToolError("File too large to read (%d bytes)" % os.path.getsize(full))
    with open(full, "r", encoding="utf-8", errors="replace") as handle:
        lines = handle.read().splitlines()
    start = max(int(offset or 1), 1)
    end = start - 1 + max(int(limit or 2000), 1)
    numbered = ["%6d\t%s" % (i + 1, line) for i, line in enumerate(lines) if start - 1 <= i < end]
    if not numbered:
        return "(empty range; file has %d lines)" % len(lines)
    return _truncate("\n".join(numbered))


def write_file(ws, path, content):
    full = ws.resolve(path)
    parent = os.path.dirname(full)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    existed = os.path.exists(full)
    ws.record(full, "write " + path)
    with open(full, "w", encoding="utf-8") as handle:
        handle.write(content)
    return "%s %s (%d bytes)" % ("Overwrote" if existed else "Created", path, len(content.encode("utf-8")))


def edit_file(ws, path, old_string, new_string, replace_all=False):
    full = ws.resolve(path)
    if not os.path.isfile(full):
        raise ToolError("No such file: %s" % path)
    if old_string == new_string:
        raise ToolError("old_string and new_string are identical")
    with open(full, "r", encoding="utf-8") as handle:
        text = handle.read()
    count = text.count(old_string)
    if count == 0:
        raise ToolError("old_string not found in %s. Read the file again and copy the text exactly." % path)
    if count > 1 and not replace_all:
        raise ToolError("old_string matches %d times in %s. Add more context to make it unique, or set replace_all." % (count, path))
    ws.record(full, "edit " + path)
    updated = text.replace(old_string, new_string) if replace_all else text.replace(old_string, new_string, 1)
    with open(full, "w", encoding="utf-8") as handle:
        handle.write(updated)
    replaced = count if replace_all else 1
    return "Edited %s (%d replacement%s)" % (path, replaced, "s" if replaced != 1 else "")


def list_dir(ws, path="."):
    full = ws.resolve(path)
    if not os.path.isdir(full):
        raise ToolError("Not a directory: %s" % path)
    entries = []
    for name in sorted(os.listdir(full)):
        if name in SKIP_DIRS:
            continue
        entry = os.path.join(full, name)
        entries.append(name + ("/" if os.path.isdir(entry) else ""))
    return _truncate("\n".join(entries) or "(empty directory)")


def glob_files(ws, pattern, path="."):
    base = ws.resolve(path)
    matches = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            rel = os.path.relpath(os.path.join(dirpath, name), base).replace(os.sep, "/")
            if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(name, pattern):
                matches.append(rel)
            if len(matches) >= 500:
                break
    matches.sort()
    return _truncate("\n".join(matches) or "No files match %r" % pattern)


def grep(ws, pattern, path=".", file_glob=None, ignore_case=False, max_results=200):
    try:
        regex = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as exc:
        raise ToolError("Invalid regular expression: %s" % exc)
    base = ws.resolve(path)
    hits = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, base).replace(os.sep, "/")
            if file_glob and not (fnmatch.fnmatch(name, file_glob) or fnmatch.fnmatch(rel, file_glob)):
                continue
            try:
                if os.path.getsize(full) > MAX_FILE_BYTES:
                    continue
                with open(full, "rb") as handle:
                    raw = handle.read()
            except OSError:
                continue
            if b"\x00" in raw[:4096]:
                continue  # binary file
            for number, line in enumerate(raw.decode("utf-8", "replace").splitlines(), 1):
                if regex.search(line):
                    hits.append("%s:%d: %s" % (rel, number, line.strip()[:300]))
                    if len(hits) >= max_results:
                        return _truncate("\n".join(hits) + "\n... (stopped at %d results)" % max_results)
    return _truncate("\n".join(hits) or "No matches for %r" % pattern)


def run_command(ws, command, timeout=60):
    timeout = min(max(int(timeout or 60), 1), 600)
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=ws.root,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise ToolError("Command timed out after %d seconds" % timeout)
    out = proc.stdout.decode("utf-8", "replace")
    err = proc.stderr.decode("utf-8", "replace")
    parts = ["exit code: %d" % proc.returncode]
    if out:
        parts.append("stdout:\n" + out)
    if err:
        parts.append("stderr:\n" + err)
    return _truncate("\n".join(parts))


def html_to_text(raw):
    raw = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr)>", "\n", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    text = html.unescape(raw)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def fetch_url(ws, url, max_chars=15000):
    parsed = urllib.parse.urlparse(url or "")
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ToolError("Only absolute http(s) URLs are allowed")
    request = urllib.request.Request(url, headers={"User-Agent": "xOncode/0.1", "Accept": "text/html,text/plain,*/*"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            ctype = response.headers.get("Content-Type", "")
            raw = response.read(MAX_FETCH_BYTES)
    except urllib.error.HTTPError as exc:
        raise ToolError("HTTP %d for %s" % (exc.code, url))
    except (urllib.error.URLError, OSError) as exc:
        raise ToolError("Could not fetch %s: %s" % (url, exc))
    text = raw.decode("utf-8", "replace")
    if "html" in ctype or text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        text = html_to_text(text)
    limit = min(max(int(max_chars or 15000), 500), 60000)
    return _truncate(text, limit)


# ---------------------------------------------------------------------------
# Registry: JSON schemas sent to the model, plus the risk class.
# risk: "read" (always runs), "write" (policy decides), "exec" (policy decides)
# ---------------------------------------------------------------------------

def _schema(name, description, properties, required):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


STRING = {"type": "string"}
INTEGER = {"type": "integer"}
BOOLEAN = {"type": "boolean"}

TOOLS = {
    "read_file": {
        "fn": read_file, "risk": "read",
        "schema": _schema(
            "read_file",
            "Read a text file with line numbers. Use offset and limit for large files.",
            {"path": STRING, "offset": INTEGER, "limit": INTEGER},
            ["path"],
        ),
    },
    "write_file": {
        "fn": write_file, "risk": "write",
        "schema": _schema(
            "write_file",
            "Create or fully overwrite a file with the given content.",
            {"path": STRING, "content": STRING},
            ["path", "content"],
        ),
    },
    "edit_file": {
        "fn": edit_file, "risk": "write",
        "schema": _schema(
            "edit_file",
            "Replace an exact string in a file. old_string must match exactly once unless replace_all is true.",
            {"path": STRING, "old_string": STRING, "new_string": STRING, "replace_all": BOOLEAN},
            ["path", "old_string", "new_string"],
        ),
    },
    "list_dir": {
        "fn": list_dir, "risk": "read",
        "schema": _schema(
            "list_dir",
            "List the entries of a directory (directories end with /).",
            {"path": STRING},
            [],
        ),
    },
    "glob": {
        "fn": glob_files, "risk": "read",
        "schema": _schema(
            "glob",
            "Find files by name pattern, e.g. '*.py' or 'src/**/*.ts'.",
            {"pattern": STRING, "path": STRING},
            ["pattern"],
        ),
    },
    "grep": {
        "fn": grep, "risk": "read",
        "schema": _schema(
            "grep",
            "Search file contents with a regular expression. Returns file:line: text.",
            {"pattern": STRING, "path": STRING, "file_glob": STRING, "ignore_case": BOOLEAN},
            ["pattern"],
        ),
    },
    "run_command": {
        "fn": run_command, "risk": "exec",
        "schema": _schema(
            "run_command",
            "Run a shell command in the workspace root and return its exit code, stdout and stderr.",
            {"command": STRING, "timeout": INTEGER},
            ["command"],
        ),
    },
    "fetch_url": {
        "fn": fetch_url, "risk": "read",
        "schema": _schema(
            "fetch_url",
            "Download a web page or text file (http or https) and return its readable text.",
            {"url": STRING, "max_chars": INTEGER},
            ["url"],
        ),
    },
}


def tool_schemas():
    return [spec["schema"] for spec in TOOLS.values()]


def describe_call(name, args):
    """One-line summary shown to the user when asking for confirmation."""
    if name == "run_command":
        return "run: %s" % args.get("command", "")
    if name == "write_file":
        return "write %s (%d chars)" % (args.get("path", ""), len(args.get("content", "")))
    if name == "edit_file":
        return "edit %s" % args.get("path", "")
    if name == "fetch_url":
        return "fetch %s" % args.get("url", "")
    return "%s %s" % (name, args)


def execute(ws, name, args, policy=None):
    """Run one tool call. Returns (ok, text). Never raises for tool failures."""
    spec = TOOLS.get(name)
    if spec is None:
        return False, "Unknown tool %r" % name
    policy = policy or Policy()
    if spec["risk"] in ("write", "exec"):
        verdict, reason = policy.decide(name, args)
        if verdict == "deny":
            return False, "Refused: " + reason
        if verdict == "ask" and not policy.approve(describe_call(name, args)):
            return False, "The user refused this action. Choose another approach or ask what to do."
    try:
        return True, spec["fn"](ws, **args)
    except ToolError as exc:
        return False, "Error: %s" % exc
    except TypeError as exc:
        return False, "Error: bad arguments for %s: %s" % (name, exc)
    except OSError as exc:
        return False, "Error: %s" % exc
