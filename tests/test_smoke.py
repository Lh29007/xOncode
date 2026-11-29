"""Smoke tests for xOncode. Standard library only, no network access needed.

What is covered:
- the workspace guard (no path escape), read/write/edit/grep/glob/list tools
- the confirmation policy (refused actions are not executed)
- the HTTP client against a local fake OpenAI-compatible server
- a full end-to-end run of the real CLI: the fake model asks for tool calls
  (write a file, edit it, run it), the agent executes them, and the final
  answer comes back. This is the check to run on the phone.

Run: python3 -m unittest discover -s tests -v
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from xoncode import tools  # noqa: E402
from xoncode.agent import Agent  # noqa: E402
from xoncode.providers import OpenAICompatProvider, ProviderError  # noqa: E402


def tool_call(call_id, name, arguments):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


class FakeModelServer:
    """Serves scripted chat completions and records what the client sent."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                server.requests.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
                if not server.script:
                    reply = {"role": "assistant", "content": "(script exhausted)"}
                else:
                    reply = server.script.pop(0)
                payload = json.dumps({"choices": [{"message": reply}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/v1" % self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


class WorkspaceCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="xoncode-test-")
        self.ws = tools.Workspace(self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class ToolTests(WorkspaceCase):
    def test_write_then_read_roundtrip(self):
        ok, text = tools.execute(self.ws, "write_file", {"path": "sub/a.txt", "content": "one\ntwo\n"}, auto_approve=True)
        self.assertTrue(ok, text)
        ok, text = tools.execute(self.ws, "read_file", {"path": "sub/a.txt"}, auto_approve=True)
        self.assertTrue(ok)
        self.assertIn("     2\ttwo", text)

    def test_edit_requires_unique_match(self):
        tools.execute(self.ws, "write_file", {"path": "f.py", "content": "x = 1\nx = 1\n"}, auto_approve=True)
        ok, text = tools.execute(self.ws, "edit_file", {"path": "f.py", "old_string": "x = 1", "new_string": "x = 2"}, auto_approve=True)
        self.assertFalse(ok)
        self.assertIn("matches 2 times", text)
        ok, text = tools.execute(self.ws, "edit_file", {"path": "f.py", "old_string": "x = 1", "new_string": "x = 2", "replace_all": True}, auto_approve=True)
        self.assertTrue(ok, text)
        with open(os.path.join(self.dir, "f.py")) as handle:
            self.assertEqual(handle.read(), "x = 2\nx = 2\n")

    def test_edit_single_unique_match(self):
        tools.execute(self.ws, "write_file", {"path": "g.txt", "content": "alpha\nbeta\n"}, auto_approve=True)
        ok, _ = tools.execute(self.ws, "edit_file", {"path": "g.txt", "old_string": "beta", "new_string": "gamma"}, auto_approve=True)
        self.assertTrue(ok)
        with open(os.path.join(self.dir, "g.txt")) as handle:
            self.assertEqual(handle.read(), "alpha\ngamma\n")

    def test_path_escape_is_blocked(self):
        ok, text = tools.execute(self.ws, "read_file", {"path": "../../etc/passwd"}, auto_approve=True)
        self.assertFalse(ok)
        self.assertIn("outside the workspace", text)

    def test_grep_glob_list(self):
        tools.execute(self.ws, "write_file", {"path": "src/mod.py", "content": "def hello():\n    return 'world'\n"}, auto_approve=True)
        ok, text = tools.execute(self.ws, "grep", {"pattern": "hello"}, auto_approve=True)
        self.assertTrue(ok)
        self.assertIn("src/mod.py:1:", text)
        ok, text = tools.execute(self.ws, "glob", {"pattern": "*.py"}, auto_approve=True)
        self.assertIn("src/mod.py", text)
        ok, text = tools.execute(self.ws, "list_dir", {"path": "."}, auto_approve=True)
        self.assertIn("src/", text)

    def test_run_command_reports_exit_and_output(self):
        ok, text = tools.execute(self.ws, "run_command", {"command": "echo hi && exit 3"}, auto_approve=True)
        self.assertTrue(ok)
        self.assertIn("exit code: 3", text)
        self.assertIn("hi", text)

    def test_refused_action_is_not_executed(self):
        ok, text = tools.execute(self.ws, "write_file", {"path": "nope.txt", "content": "x"}, confirm=lambda d: False)
        self.assertFalse(ok)
        self.assertIn("refused", text)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "nope.txt")))

    def test_confirm_is_asked_for_dangerous_tools_only(self):
        asked = []

        def confirm(description):
            asked.append(description)
            return True

        tools.execute(self.ws, "list_dir", {}, confirm=confirm)
        self.assertEqual(asked, [])
        tools.execute(self.ws, "run_command", {"command": "true"}, confirm=confirm)
        self.assertEqual(len(asked), 1)
        self.assertIn("run: true", asked[0])


class AgentTests(WorkspaceCase):
    class ScriptedProvider:
        def __init__(self, replies):
            self.replies = list(replies)
            self.model = "scripted"

        def chat(self, messages, tools=None):
            return self.replies.pop(0)

    def test_agent_runs_tool_loop_and_returns_text(self):
        provider = self.ScriptedProvider([
            {"role": "assistant", "content": None,
             "tool_calls": [tool_call("c1", "write_file", {"path": "a.txt", "content": "hi"})]},
            {"role": "assistant", "content": "done", "tool_calls": []},
        ])
        agent = Agent(provider, self.ws, auto_approve=True)
        self.assertEqual(agent.ask("make a.txt"), "done")
        self.assertTrue(os.path.exists(os.path.join(self.dir, "a.txt")))

    def test_bad_json_arguments_are_reported_to_model(self):
        provider = self.ScriptedProvider([
            {"role": "assistant", "content": None,
             "tool_calls": [{"id": "c9", "type": "function",
                             "function": {"name": "read_file", "arguments": "{not json"}}]},
            {"role": "assistant", "content": "ok", "tool_calls": []},
        ])
        agent = Agent(provider, self.ws, auto_approve=True)
        agent.ask("x")
        tool_messages = [m for m in agent.messages if m["role"] == "tool"]
        self.assertIn("could not parse", tool_messages[0]["content"])

    def test_step_limit_stops_loops(self):
        looping = {"role": "assistant", "content": None,
                   "tool_calls": [tool_call("c", "list_dir", {})]}
        provider = self.ScriptedProvider([dict(looping) for _ in range(5)])
        agent = Agent(provider, self.ws, auto_approve=True, max_steps=3)
        self.assertIn("Stopped after 3 steps", agent.ask("loop"))


class ProviderHttpTests(unittest.TestCase):
    def test_client_sends_auth_tools_and_parses_tool_calls(self):
        script = [{"role": "assistant", "content": None,
                   "tool_calls": [tool_call("x1", "list_dir", {"path": "."})]}]
        with FakeModelServer(script) as server:
            client = OpenAICompatProvider("fake", server.url, "sk-test", "m1")
            reply = client.chat([{"role": "user", "content": "hi"}], tools=tools.tool_schemas())
        self.assertEqual(reply["tool_calls"][0]["function"]["name"], "list_dir")
        sent = server.requests[0]
        self.assertEqual(sent["path"], "/v1/chat/completions")
        self.assertEqual(sent["auth"], "Bearer sk-test")
        self.assertEqual(sent["body"]["model"], "m1")
        self.assertEqual(sent["body"]["tool_choice"], "auto")
        names = [t["function"]["name"] for t in sent["body"]["tools"]]
        self.assertIn("edit_file", names)

    def test_http_error_becomes_provider_error(self):
        class Refuse(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.send_response(401)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"no")

        httpd = HTTPServer(("127.0.0.1", 0), Refuse)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            client = OpenAICompatProvider("fake", "http://127.0.0.1:%d/v1" % httpd.server_address[1], "bad", "m")
            with self.assertRaises(ProviderError) as ctx:
                client.chat([{"role": "user", "content": "hi"}])
            self.assertIn("HTTP 401", str(ctx.exception))
        finally:
            httpd.shutdown()
            httpd.server_close()


class EndToEndCliTests(unittest.TestCase):
    """Runs the real CLI in a subprocess against the fake model server."""

    def setUp(self):
        self.workdir = tempfile.mkdtemp(prefix="xoncode-e2e-")
        self.confdir = tempfile.mkdtemp(prefix="xoncode-conf-")

    def tearDown(self):
        shutil.rmtree(self.workdir, ignore_errors=True)
        shutil.rmtree(self.confdir, ignore_errors=True)

    def _write_config(self, base_url):
        path = os.path.join(self.confdir, "config.json")
        with open(path, "w") as handle:
            json.dump({
                "default_provider": "openrouter",
                "providers": {"openrouter": {"api_key": "sk-e2e", "base_url": base_url, "model": "fake/model"}},
            }, handle)
        return path

    def test_full_task_writes_edits_runs_and_answers(self):
        script = [
            {"role": "assistant", "content": "Je crée le script.", "tool_calls": [
                tool_call("t1", "write_file", {"path": "hello.py", "content": "print('bonjour')\n"})]},
            {"role": "assistant", "content": None, "tool_calls": [
                tool_call("t2", "edit_file", {"path": "hello.py", "old_string": "bonjour", "new_string": "xoncode"})]},
            {"role": "assistant", "content": None, "tool_calls": [
                tool_call("t3", "run_command", {"command": "%s hello.py" % sys.executable})]},
            {"role": "assistant", "content": "Terminé : hello.py affiche xoncode.", "tool_calls": []},
        ]
        with FakeModelServer(script) as server:
            conf = self._write_config(server.url)
            env = dict(os.environ, XONCODE_CONFIG=conf)
            proc = subprocess.run(
                [sys.executable, "-m", "xoncode", "--root", self.workdir, "--yes",
                 "crée hello.py puis modifie-le et exécute-le"],
                cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
            )

        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        with open(os.path.join(self.workdir, "hello.py")) as handle:
            self.assertEqual(handle.read(), "print('xoncode')\n")
        self.assertIn("xoncode", proc.stdout)            # command output reached the agent...
        self.assertIn("Terminé", proc.stdout)            # ...and the final answer was printed

        # The last request must contain every tool result the agent produced.
        self.assertEqual(len(server.requests), 4)
        last = server.requests[-1]["body"]["messages"]
        tool_results = [m["content"] for m in last if m["role"] == "tool"]
        self.assertEqual(len(tool_results), 3)
        self.assertIn("Created hello.py", tool_results[0])
        self.assertIn("Edited hello.py", tool_results[1])
        self.assertIn("exit code: 0", tool_results[2])
        self.assertIn("xoncode", tool_results[2])

    def test_cli_without_key_fails_cleanly(self):
        path = os.path.join(self.confdir, "config.json")
        with open(path, "w") as handle:
            json.dump({"default_provider": "openrouter", "providers": {}}, handle)
        env = dict(os.environ, XONCODE_CONFIG=path)
        env.pop("OPENROUTER_API_KEY", None)
        proc = subprocess.run([sys.executable, "-m", "xoncode", "--root", self.workdir, "test"],
                              cwd=ROOT, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("No API key", proc.stdout)

    def test_launcher_script_runs(self):
        proc = subprocess.run([os.path.join(ROOT, "bin", "xoncode"), "--version"],
                              capture_output=True, text=True, timeout=30,
                              env=dict(os.environ, PATH=os.environ.get("PATH", "")))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("xoncode 0.1.0", proc.stdout)


if __name__ == "__main__":
    unittest.main()
