# Contributing to xOncode

Thanks for wanting to help. Bug reports, ideas and pull requests are welcome.

## Before you start

- For a large change, open an issue first so we can agree on the approach.
- Keep the core on the Python standard library. Optional features may depend on
  a package, as `rich` does for markdown, but must still work without it.
- The project must keep working on Termux (Android, armv7 and arm64). Avoid
  anything that needs a compiler or a package that only ships compiled wheels.

## Running the tests

```sh
python3 -m unittest discover -s tests -v
```

The tests need no internet. They start a fake model server and run the real CLI.

## Making a change

1. Fork the repository and create a branch.
2. Add or update tests for what you change.
3. Run the test suite and make sure it passes.
4. Open a pull request and fill in the template. Explain what changed and why.

## Commit messages

Use a short first line in the imperative mood, such as `Add /undo for edits`.
Add a body when the reason is not obvious from the diff.

## Code style

- Plain Python, no framework.
- Short functions, clear names, no clever tricks.
- Comments explain why, not what.
