# xOncode

A coding agent for your terminal, made for Termux on an old Android phone that
nobody thought would ever run one. It reads your code, edits files, runs
commands, searches the web, and talks to models from **OpenRouter**,
**Hugging Face**, **Ollama** (local), or any OpenAI-compatible server.

The core is pure Python standard library, so there is nothing heavy to compile.
The optional `rich` package makes the answers look nice. Without it, you get
plain text and no hard feelings.

## Install on Termux

One command. It also works as a reinstall, and it keeps your config and keys:

```sh
curl -fsSL https://raw.githubusercontent.com/Lh29007/xOncode/main/install.sh | sh
```

Want to start over with a clean slate, keys and sessions included?

```sh
curl -fsSL https://raw.githubusercontent.com/Lh29007/xOncode/main/install.sh | sh -s -- --purge
```

Prefer to do it by hand? Fine by us:

```sh
pkg install -y git
git clone https://github.com/Lh29007/xOncode
cd xOncode
sh scripts/install-termux.sh
xoncode setup          # pick a provider and paste your key (input is hidden)
xoncode check          # sends a tiny request to make sure the key and model work
```

Or export your keys as environment variables, so nothing lands on disk:

```sh
export OPENROUTER_API_KEY=sk-or-...
export HF_TOKEN=hf_...
```

## Update

```sh
xoncode update --check         # is there something newer? (no changes made)
xoncode update                 # asks first, then reinstalls through install.sh
xoncode update --yes           # no questions asked
xoncode update --force --yes   # reinstall even when you are already up to date
```

It uses the same script as the installer, so your config and keys survive.
The agent will not update itself behind your back.

## Markdown display

Answers come out bold, with headings, lists, tables and highlighted code, when
the `rich` package is installed. The installer tries to add it with pip. If pip
sulks, xOncode still works and prints plain text.

To retry by hand:

```sh
python3 -m pip install -r requirements.txt
xoncode doctor        # shows "rich (stylé)" when the styling is active
```

Plain text is always used when the output is not a terminal (a pipe, a file, or
`--output json`). To force plain text everywhere, set `XONCODE_NO_RICH=1`.

## Usage

```sh
cd ~/my-project
xoncode                                        # interactive session
xoncode "add a test for parse_date"            # one request, then goodbye
xoncode "explain @src/main.py"                 # @file drops the file into the prompt
cat build.log | xoncode "why does this fail?"  # pipes work too
xoncode --output json "list the TODOs"         # JSON, for scripts
xoncode --continue "and the tests?"            # pick up the last session in this folder
xoncode --resume 20261129-150826               # pick up a specific session
xoncode --plan "propose a refactoring"         # look, don't touch
xoncode -p ollama -m qwen2.5-coder:7b          # a local model, no internet needed
```

### Session commands

| Command | What it does |
|---|---|
| `/model` | lists the provider's models, you pick one by number or name |
| `/model NAME` | switches model right away (and remembers it) |
| `/provider NAME` | switches provider without restarting |
| `/mode ask\|edits\|yolo` | how much it asks before acting |
| `/plan` | toggles read-only mode |
| `/allow COMMAND` | stops asking for that command; saved in the config |
| `/undo` | takes back the last file change |
| `/sessions`, `/resume ID` | lists and resumes saved sessions |
| `/clear` | wipes the current conversation, not your files |
| `/init` | creates a `XONCODE.md` with starter instructions |
| `/context` | roughly how full the context is |
| `/help`, `/exit` | help, and the way out |

## What the agent can do

| Tool | Purpose | Asks first (ask mode) |
|---|---|---|
| `read_file` | reads a file, with line numbers | no |
| `list_dir`, `glob` | lists and finds files | no |
| `grep` | searches contents with a regular expression | no |
| `fetch_url` | reads a web page (http/https) as text | no |
| `write_file` | creates or overwrites a file | yes |
| `edit_file` | replaces exact text (it must be unique, or use `replace_all`) | yes |
| `run_command` | runs a shell command in the working folder | yes |

The agent stays inside the working folder (`--root`, default: the current one),
unless you pass `--allow-outside` and really mean it. Every file change is
recorded, so `/undo` can rescue you from a bad idea.

## Confirmation modes

- `ask` (default): writes and commands wait for a `y/N`. Trust, but verify.
- `edits`: writes go through, commands still ask.
- `yolo` (or `--yes`): everything runs without asking. Bold choice.
- `--plan`: no writes and no commands, whatever the mode says.

Commands in `allow_commands` run without asking. By default that is
`git status`, `git diff`, `git log`, `ls`, `pwd` and `python3 -m unittest`.

## Providers

| Name | Endpoint | Key |
|---|---|---|
| `openrouter` | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| `huggingface` | `https://router.huggingface.co/v1` | `HF_TOKEN` |
| `ollama` | `http://localhost:11434/v1` | none, it is local |
| `custom` | `xoncode config set custom.base_url URL` | `XONCODE_API_KEY` (optional) |

A word of honesty: editing files needs a model that is good at tool calls. If
your agent talks a lot and changes nothing, try another model with `/model`.

## Configuration

The config lives in `~/.config/xoncode/config.json` (or wherever `$XONCODE_CONFIG`
points), and it is created with mode 600 so only you can read it.

```sh
xoncode config show
xoncode config set mode edits
xoncode config set openrouter.model openai/gpt-oss-120b
xoncode config set context_chars 80000    # how much context before old results get shortened
```

Sessions are kept in `~/.local/state/xoncode/sessions` (or `$XONCODE_STATE`).

## Project instructions

Drop a file named `XONCODE.md` (or `AGENTS.md`) at the root of your project and
it gets read on every launch and added to the agent's instructions. Use `/init`
if you would rather not write it from scratch.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

No internet needed. The suite starts a fake model server, runs the real CLI, and
checks files, commands, sessions and the model picker. Yes, the tests are
allowed to be a little dramatic.

## Known limitations

- No streaming yet: the answer shows up all at once, like a letter in the post.
- No MCP servers and no custom commands yet.
- The quality of the answer depends on the model. The agent is clever, not magic.

## Contributing, security, license

- [CONTRIBUTING.md](CONTRIBUTING.md): how to send a change
- [SECURITY.md](SECURITY.md): how to report a vulnerability privately
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md): be kind, be specific
- [CHANGELOG.md](CHANGELOG.md): what changed, version by version

Released under the [MIT License](LICENSE). Use it, fork it, improve it, just keep
the copyright notice.
