# xOncode

A coding agent for the terminal, built for Termux (Android, armv7 or arm64).
It reads and edits files, searches code, runs commands, fetches web pages, and
works with models from **OpenRouter**, **Hugging Face**, **Ollama** (local), or
any OpenAI-compatible server.

The core uses only the Python standard library. The optional package `rich`
adds styled markdown in the terminal.

## Install on Termux

One command. It also reinstalls over an existing copy and keeps your configuration:

```sh
curl -fsSL https://raw.githubusercontent.com/Lh29007/xOncode/main/install.sh | sh
```

To remove everything, including keys and sessions:

```sh
curl -fsSL https://raw.githubusercontent.com/Lh29007/xOncode/main/install.sh | sh -s -- --purge
```

Manual install:

```sh
pkg install -y git
git clone https://github.com/Lh29007/xOncode
cd xOncode
sh scripts/install-termux.sh
xoncode setup          # default provider and key (hidden input)
xoncode check          # checks the key and model with a minimal request
```

Or set keys as environment variables, without writing them to disk:

```sh
export OPENROUTER_API_KEY=sk-or-...
export HF_TOKEN=hf_...
```

## Update

```sh
xoncode update --check    # compare the installed and published versions
xoncode update            # ask for confirmation, then reinstall through install.sh (curl)
xoncode update --yes      # no confirmation
xoncode update --force --yes   # reinstall even when the version is the same
```

The update uses the same script as the installation. Your configuration and
keys are kept.

## Markdown display

Model answers are shown with markdown styling (bold, headings, lists, tables,
highlighted code) using the `rich` package. The installer adds it with pip, from
`requirements.txt`. If pip fails, xOncode still works and prints plain text.
To retry:

```sh
python3 -m pip install -r requirements.txt
xoncode doctor        # shows "rich (stylé)" when styling is active
```

When the output is not a terminal (a pipe, a file, `--output json`), the text is
always plain.

Set `XONCODE_NO_RICH=1` to force plain text.

## Usage

```sh
cd ~/my-project
xoncode                                        # interactive session
xoncode "add a test for parse_date"            # one request, then exit
xoncode "explain @src/main.py"                 # @file adds the file's content
cat build.log | xoncode "why does this fail?"
xoncode --output json "list the TODOs"         # JSON output for scripts
xoncode --continue "and the tests?"            # resume the last session in this folder
xoncode --resume 20261129-150826               # resume a specific session
xoncode --plan "propose a refactoring"         # read-only
xoncode -p ollama -m qwen2.5-coder:7b          # local model
```

### Session commands

| Command | Effect |
|---|---|
| `/model` | list the provider's models; pick one by number or name |
| `/model NAME` | switch model directly |
| `/provider NAME` | switch provider without restarting |
| `/mode ask\|edits\|yolo` | confirmation level |
| `/plan` | turn plan mode on or off (read-only) |
| `/allow COMMAND` | allow a command without asking; saved in the config |
| `/undo` | revert the last file change |
| `/sessions`, `/resume ID` | list and resume saved sessions |
| `/clear` | forget the current conversation |
| `/init` | create `XONCODE.md` with starter instructions |
| `/context` | approximate context size |
| `/help`, `/exit` | help, quit |

## Agent tools

| Tool | Purpose | Asks first (ask mode) |
|---|---|---|
| `read_file` | read a file with line numbers | no |
| `list_dir`, `glob` | list and find files | no |
| `grep` | search file contents with a regular expression | no |
| `fetch_url` | read a web page (http/https) as text | no |
| `write_file` | create or overwrite a file | yes |
| `edit_file` | replace exact text (must be unique, or `replace_all`) | yes |
| `run_command` | run a shell command in the working folder | yes |

All paths stay inside the working folder (`--root`, default: current folder),
unless you use `--allow-outside`. Every file change is recorded for `/undo`.

## Confirmation modes

- `ask` (default): writes and commands ask `y/N`.
- `edits`: writes go through, commands ask.
- `yolo` (or `--yes`): everything runs without asking.
- `--plan`: no writes and no commands, whatever the mode.

Commands listed in `allow_commands` run without asking. By default:
`git status`, `git diff`, `git log`, `ls`, `pwd`, `python3 -m unittest`.

## Providers

| Name | Endpoint | Key |
|---|---|---|
| `openrouter` | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| `huggingface` | `https://router.huggingface.co/v1` | `HF_TOKEN` |
| `ollama` | `http://localhost:11434/v1` | none |
| `custom` | set with `xoncode config set custom.base_url URL` | `XONCODE_API_KEY` (optional) |

Editing files requires a model that handles tool calls well. If the agent only
answers and never changes anything, try another model with `/model`.

## Configuration

File: `~/.config/xoncode/config.json` (or `$XONCODE_CONFIG`), created with mode 600.

```sh
xoncode config show
xoncode config set mode edits
xoncode config set openrouter.model openai/gpt-oss-120b
xoncode config set context_chars 80000    # budget before old results are shortened
```

Sessions are stored in `~/.local/state/xoncode/sessions` (or `$XONCODE_STATE`).

## Project instructions

A file named `XONCODE.md` (or `AGENTS.md`) at the root of a project is read on
every launch and added to the agent's instructions. Run `/init` to create one.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The suite does not need the internet. It starts a fake model server, runs the
real CLI, and checks files, commands, sessions, and the model picker.

## Known limitations

- No streaming yet: the answer appears all at once.
- No MCP server and no custom commands yet.
- Answer quality depends on the model you choose.
