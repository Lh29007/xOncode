"""Permission policy: decides whether a tool call runs, is refused, or asks.

Modes (set with --mode or in the config):
  ask    (default) read tools run; writes and commands ask first
  edits  file writes/edits run; commands ask first
  yolo   everything runs without asking (same as --yes)

Plan mode (/plan or --plan) refuses every change and command, so the model can
only read and propose. Commands whose text starts with an entry of
``allow_commands`` run without asking in any mode except plan.
"""

MODES = ("ask", "edits", "yolo")
WRITE_TOOLS = ("write_file", "edit_file")
EXEC_TOOLS = ("run_command",)


class Policy:
    def __init__(self, mode="ask", plan=False, allow_commands=(), confirm=None):
        if mode not in MODES:
            raise ValueError("mode must be one of: %s" % ", ".join(MODES))
        self.mode = mode
        self.plan = plan
        self.allow_commands = [c.strip() for c in allow_commands if c and c.strip()]
        self.confirm = confirm

    def _command_allowed(self, command):
        command = (command or "").strip()
        for prefix in self.allow_commands:
            if command == prefix or command.startswith(prefix + " "):
                return True
        return False

    def decide(self, name, args):
        """Return ("allow", None), ("deny", reason) or ("ask", None)."""
        if name in WRITE_TOOLS or name in EXEC_TOOLS:
            if self.plan:
                return "deny", "plan mode is on: no changes or commands. Describe the plan instead."
        if name in WRITE_TOOLS:
            if self.mode in ("edits", "yolo"):
                return "allow", None
            return "ask", None
        if name in EXEC_TOOLS:
            if self._command_allowed(args.get("command")):
                return "allow", None
            if self.mode == "yolo":
                return "allow", None
            return "ask", None
        return "allow", None

    def approve(self, description):
        if self.confirm is None:
            return False
        return bool(self.confirm(description))
