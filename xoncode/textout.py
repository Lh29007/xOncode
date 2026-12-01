"""Turn model output into plain text for a terminal.

Models often answer in markdown. In a terminal the symbols stay visible and
make the answer hard to read: **bold**, # headings, `code`, tables with pipes.
The system prompt asks for plain text, and this module cleans up whatever still
comes back, so the output reads the same on every terminal.

Only the common markdown forms are handled. Code blocks keep their content and
lose the fence lines. Nothing is changed inside a fenced block except the fences.
"""

import re

FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
TABLE_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
BOLD = re.compile(r"(\*\*|__)(.+?)\1")
ITALIC = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])")
INLINE_CODE = re.compile(r"`([^`\n]+)`")
RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")


def _table_row(line):
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return "  " + " - ".join(cell for cell in cells if cell)


def _inline(line):
    line = LINK.sub(lambda m: "%s (%s)" % (m.group(1), m.group(2)), line)
    line = INLINE_CODE.sub(lambda m: m.group(1), line)
    line = BOLD.sub(lambda m: m.group(2), line)
    line = ITALIC.sub(lambda m: m.group(1), line)
    return line


def to_plain(text):
    """Return text with common markdown removed. Safe on plain text."""
    if not text:
        return ""
    out = []
    in_code = False
    for raw in text.splitlines():
        if FENCE.match(raw):
            in_code = not in_code
            continue
        if in_code:
            out.append(raw)
            continue
        if RULE.match(raw):
            out.append("-" * 40)
            continue
        if "|" in raw and TABLE_SEPARATOR.match(raw):
            continue
        if TABLE_ROW.match(raw):
            out.append(_table_row(raw))
            continue
        heading = HEADING.match(raw)
        if heading:
            title = _inline(heading.group(1)).strip()
            out.append(title.upper())
            continue
        out.append(_inline(raw))
    # Collapse runs of blank lines left by removed fences and separators.
    result = re.sub(r"\n{3,}", "\n\n", "\n".join(out))
    return result.strip("\n")
