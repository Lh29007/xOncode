# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.1.0] - 2026-12-01

### Added

- Terminal agent with tools to read, write and edit files, list and search
  files, grep, run commands, and fetch web pages.
- Providers: OpenRouter, Hugging Face, Ollama, and any OpenAI-compatible server.
- `/model` picker that lists the provider's models and remembers your choice.
- Confirmation modes `ask`, `edits` and `yolo`, plus a read-only plan mode.
- `/undo` for file changes, saved sessions with `--continue` and `--resume`.
- `@file` references, `XONCODE.md` project instructions, and `/init`.
- Styled markdown in the terminal through the optional `rich` package.
- One-line installer for Termux, `xoncode update`, and `xoncode doctor`.
- Test suite that runs the real CLI against a fake model server.
