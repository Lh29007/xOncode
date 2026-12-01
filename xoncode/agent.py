"""The agent loop: send the conversation to the model, run requested tools,
feed the results back, repeat until the model answers without tool calls."""

import json

from . import context as ctx
from . import tools as tool_registry
from .policy import Policy

SYSTEM_PROMPT = """You are xOncode, a terminal coding agent running on the user's machine.
Work inside the workspace directory shown below. Use the tools to inspect code,
edit files and run commands. Prefer small, exact edits (edit_file) over rewriting
whole files. Read a file before changing it. After changing code, run the relevant
tests or commands to verify. Be concise and say what you changed. Answer in the
language the user writes in. Answer in plain text for a terminal: no markdown
(no #, no **, no backticks, no tables, no links in brackets). Use short lines,
plain dashes for lists, and indentation for code.

Workspace: {root}{plan_note}{instructions}
"""

PLAN_NOTE = "\nPLAN MODE: changes and commands are disabled. Read, search and explain only; propose the plan and wait for approval."


class Agent:
    def __init__(self, provider, workspace, policy=None, max_steps=25,
                 on_event=None, context_budget=120000, instructions=""):
        self.provider = provider
        self.workspace = workspace
        self.policy = policy or Policy()
        self.max_steps = max_steps
        self.on_event = on_event or (lambda kind, text: None)
        self.context_budget = context_budget
        self.instructions = instructions
        self.steps = 0
        self.messages = [self._system()]

    def _system(self):
        return {
            "role": "system",
            "content": SYSTEM_PROMPT.format(
                root=self.workspace.root,
                plan_note=PLAN_NOTE if self.policy.plan else "",
                instructions=self.instructions,
            ),
        }

    def refresh_system(self):
        """Call after toggling plan mode so the model sees the new rules."""
        self.messages[0] = self._system()

    def reset(self):
        self.messages = [self._system()]
        self.steps = 0

    def _run_tool_call(self, call):
        call_id = call.get("id") or "call_0"
        function = call.get("function", {})
        name = function.get("name", "")
        raw_args = function.get("arguments") or "{}"
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            if not isinstance(args, dict):
                raise ValueError("arguments must be a JSON object")
        except ValueError as exc:
            ok, text = False, "Error: could not parse arguments as JSON: %s" % exc
        else:
            self.on_event("tool", tool_registry.describe_call(name, args))
            ok, text = tool_registry.execute(self.workspace, name, args, policy=self.policy)
        self.on_event("result" if ok else "error", text[:400])
        return {"role": "tool", "tool_call_id": call_id, "name": name, "content": text}

    def ask(self, user_text):
        """Handle one user request. Returns the assistant's final text.

        @path references in the text are expanded to the file contents first.
        """
        expanded, included = ctx.expand_references(user_text, self.workspace)
        if included:
            self.on_event("info", "contexte ajouté : " + ", ".join(included))
        self.messages.append({"role": "user", "content": expanded})
        schemas = tool_registry.tool_schemas()
        for _ in range(self.max_steps):
            shortened = ctx.compact(self.messages, self.context_budget)
            if shortened:
                self.on_event("info", "contexte réduit : %d anciens résultats raccourcis" % shortened)
            reply = self.provider.chat(self.messages, tools=schemas)
            self.steps += 1
            tool_calls = reply.get("tool_calls") or []
            message = {"role": "assistant", "content": reply.get("content") or ""}
            if tool_calls:
                message["tool_calls"] = tool_calls
            self.messages.append(message)

            if not tool_calls:
                text = reply.get("content") or ""
                self.on_event("assistant", text)
                return text

            if reply.get("content"):
                self.on_event("assistant", reply["content"])
            for call in tool_calls:
                self.messages.append(self._run_tool_call(call))

        note = "Stopped after %d steps without a final answer. Ask me to continue." % self.max_steps
        self.on_event("assistant", note)
        return note
