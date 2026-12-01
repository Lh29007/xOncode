# Security policy

## Supported versions

Only the latest version on the `main` branch receives fixes.

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Use GitHub's private reporting instead: open the **Security** tab of the
repository and choose **Report a vulnerability**. Include:

- a description of the problem and its impact,
- the steps to reproduce it,
- the version or commit you tested.

I aim to reply within 7 days. This is a side project, so the timing is a goal, not a promise.

## Things to know

xOncode can run shell commands and write files on your machine when you allow
it. The default mode asks before each write or command. `--yes` and the `yolo`
mode skip those questions, so use them only in projects you trust.

API keys are stored in `~/.config/xoncode/config.json` with mode 600, or read
from environment variables. Do not commit that file.
