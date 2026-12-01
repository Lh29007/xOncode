"""Markdown rendering for the terminal.

With the optional package `rich` (pure Python, installed by the installer), model
answers are shown with real styling: bold, italic, headings, lists, aligned
tables and highlighted code. Without it, or when the output is not a terminal
(a pipe, a file, --output json), the answer is cleaned to plain text by
textout.to_plain, so nothing breaks and nothing is styled by accident.

Set XONCODE_NO_RICH=1 to force the plain-text path.
"""

import io
import os
import shutil

from . import textout

MAX_WIDTH = 100
_rich_state = None  # None = not checked yet, otherwise a (Console, Markdown) pair or False


def _load_rich():
    global _rich_state
    if _rich_state is not None:
        return _rich_state
    if os.environ.get("XONCODE_NO_RICH"):
        _rich_state = False
        return _rich_state
    try:
        from rich.console import Console
        from rich.markdown import Markdown
    except ImportError:
        _rich_state = False
    else:
        _rich_state = (Console, Markdown)
    return _rich_state


def available():
    """True when rich can be used for styled output."""
    return bool(_load_rich())


def render(text, color=True):
    """Return text ready to print.

    color=True means the destination is a terminal. Styling is used only then,
    and only when rich is installed. Otherwise the output is plain text.
    """
    if not text:
        return ""
    loaded = _load_rich()
    if not color or not loaded:
        return textout.to_plain(text)
    Console, Markdown = loaded
    width = min(shutil.get_terminal_size((80, 24)).columns, MAX_WIDTH)
    buffer = io.StringIO()
    console = Console(file=buffer, force_terminal=True, color_system="standard",
                      width=max(width, 40), highlight=False)
    console.print(Markdown(text))
    return buffer.getvalue().rstrip("\n")
