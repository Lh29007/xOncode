"""Smoke tests for xOncode. Standard library only, no internet needed.

Covered:
- workspace guard, read/write/edit/grep/glob/list, undo
- permission policy (ask, edits, yolo, plan, allowed commands)
- web fetch against a local server, @file references, project instructions
- context compaction, saved sessions
- HTTP client against a fake OpenAI-compatible server (chat, tools, models)
- the real CLI end to end: one-shot, JSON output, --continue, /model picker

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

from xoncode import context as ctx  # noqa: E402
from xoncode import sessions  # noqa: E402
from xoncode import tools  # noqa: E402
from xoncode.agent import Agent  # noqa: E402
from xoncode.policy import Policy  # noqa: E402
from xoncode.providers import OpenAICompatProvider, ProviderError  # noqa: E402


def tool_call(call_id, name, arguments):
    return {"id": call_id, "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)}}


class FakeModelServer:
    """Serves scripted chat replies and a model list, and records requests."""

    def __init__(self, script=(), models=("fake/alpha", "fake/beta")):
        self.script = list(script)
        self.models = list(models)
        self.requests = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, payload):
                data = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                server.requests.append({"path": self.path, "method": "GET", "auth": self.headers.get("Authorization"), "body": None})
                self._send({"data": [{"id": m} for m in server.models]})

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                server.requests.append({"path": self.path, "method": "POST", "auth": self.headers.get("Authorization"), "body": body})
                reply = server.script.pop(0) if server.script else {"role": "assistant", "content": "(fin du script)"}
                self._send({"choices": [{"message": reply}]})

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

    def path(self, name):
        return os.path.join(self.dir, name)


class ToolTests(WorkspaceCase):
    def test_write_then_read_roundtrip(self):
        ok, text = tools.execute(self.ws, "write_file", {"path": "sub/a.txt", "content": "one\ntwo\n"}, Policy(mode="yolo"))
        self.assertTrue(ok, text)
        ok, text = tools.execute(self.ws, "read_file", {"path": "sub/a.txt"})
        self.assertTrue(ok)
        self.assertIn("     2\ttwo", text)

    def test_edit_requires_unique_match(self):
        tools.execute(self.ws, "write_file", {"path": "f.py", "content": "x = 1\nx = 1\n"}, Policy(mode="yolo"))
        ok, text = tools.execute(self.ws, "edit_file", {"path": "f.py", "old_string": "x = 1", "new_string": "x = 2"}, Policy(mode="yolo"))
        self.assertFalse(ok)
        self.assertIn("matches 2 times", text)
        ok, text = tools.execute(self.ws, "edit_file", {"path": "f.py", "old_string": "x = 1", "new_string": "x = 2", "replace_all": True}, Policy(mode="yolo"))
        self.assertTrue(ok, text)
        with open(self.path("f.py")) as handle:
            self.assertEqual(handle.read(), "x = 2\nx = 2\n")

    def test_path_escape_is_blocked(self):
        ok, text = tools.execute(self.ws, "read_file", {"path": "../../etc/passwd"})
        self.assertFalse(ok)
        self.assertIn("outside the workspace", text)

    def test_grep_glob_list(self):
        tools.execute(self.ws, "write_file", {"path": "src/mod.py", "content": "def hello():\n    return 'world'\n"}, Policy(mode="yolo"))
        ok, text = tools.execute(self.ws, "grep", {"pattern": "hello"})
        self.assertIn("src/mod.py:1:", text)
        ok, text = tools.execute(self.ws, "glob", {"pattern": "*.py"})
        self.assertIn("src/mod.py", text)
        ok, text = tools.execute(self.ws, "list_dir", {"path": "."})
        self.assertIn("src/", text)

    def test_run_command_reports_exit_and_output(self):
        ok, text = tools.execute(self.ws, "run_command", {"command": "echo hi && exit 3"}, Policy(mode="yolo"))
        self.assertTrue(ok)
        self.assertIn("exit code: 3", text)
        self.assertIn("hi", text)

    def test_undo_reverts_write_and_edit(self):
        policy = Policy(mode="yolo")
        tools.execute(self.ws, "write_file", {"path": "a.txt", "content": "v1"}, policy)
        tools.execute(self.ws, "edit_file", {"path": "a.txt", "old_string": "v1", "new_string": "v2"}, policy)
        self.assertIn("reverted", self.ws.undo())
        with open(self.path("a.txt")) as handle:
            self.assertEqual(handle.read(), "v1")
        self.assertIn("reverted", self.ws.undo())
        self.assertFalse(os.path.exists(self.path("a.txt")))
        self.assertIsNone(self.ws.undo())


class PolicyTests(WorkspaceCase):
    def test_ask_mode_refuses_without_confirm(self):
        ok, text = tools.execute(self.ws, "write_file", {"path": "x", "content": "y"}, Policy(mode="ask"))
        self.assertFalse(ok)
        self.assertIn("refused", text)
        self.assertFalse(os.path.exists(self.path("x")))

    def test_ask_mode_runs_when_user_approves(self):
        asked = []
        policy = Policy(mode="ask", confirm=lambda d: asked.append(d) or True)
        ok, _ = tools.execute(self.ws, "run_command", {"command": "echo ok"}, policy)
        self.assertTrue(ok)
        self.assertEqual(asked, ["run: echo ok"])

    def test_edits_mode_allows_writes_but_asks_for_commands(self):
        ok, _ = tools.execute(self.ws, "write_file", {"path": "x", "content": "y"}, Policy(mode="edits"))
        self.assertTrue(ok)
        ok, text = tools.execute(self.ws, "run_command", {"command": "echo no"}, Policy(mode="edits"))
        self.assertFalse(ok)

    def test_plan_mode_denies_changes_and_commands(self):
        policy = Policy(mode="yolo", plan=True)
        ok, text = tools.execute(self.ws, "write_file", {"path": "x", "content": "y"}, policy)
        self.assertFalse(ok)
        self.assertIn("plan mode", text)
        ok, text = tools.execute(self.ws, "run_command", {"command": "echo a"}, policy)
        self.assertFalse(ok)
        ok, _ = tools.execute(self.ws, "list_dir", {}, policy)
        self.assertTrue(ok)

    def test_allowed_command_prefix_runs_without_asking(self):
        policy = Policy(mode="ask", allow_commands=["git status"])
        tools.execute(self.ws, "run_command", {"command": "git status"}, policy)  # no confirm callback needed
        self.assertEqual(policy.decide("run_command", {"command": "git status --short"})[0], "allow")
        self.assertEqual(policy.decide("run_command", {"command": "git statusX"})[0], "ask")


class ContextTests(WorkspaceCase):
    def test_at_references_include_file_content(self):
        with open(self.path("notes.md"), "w") as handle:
            handle.write("contenu secret")
        text, included = ctx.expand_references("lis @notes.md et @absent.txt", self.ws)
        self.assertEqual(included, ["notes.md"])
        self.assertIn("contenu secret", text)

    def test_project_instructions_are_loaded(self):
        self.assertEqual(ctx.load_instructions(self.dir), "")
        with open(self.path("XONCODE.md"), "w") as handle:
            handle.write("Utilise pytest.")
        self.assertIn("Utilise pytest.", ctx.load_instructions(self.dir))

    def test_agent_system_prompt_contains_instructions_and_plan_note(self):
        with open(self.path("AGENTS.md"), "w") as handle:
            handle.write("Règle projet X")
        agent = Agent(ScriptedProvider([]), self.ws, policy=Policy(plan=True),
                      instructions=ctx.load_instructions(self.dir))
        system = agent.messages[0]["content"]
        self.assertIn("Règle projet X", system)
        self.assertIn("PLAN MODE", system)

    def test_compaction_shortens_old_results_only(self):
        messages = [{"role": "system", "content": "s"}]
        for index in range(12):
            messages.append({"role": "tool", "tool_call_id": str(index), "content": "x" * 5000})
        messages.append({"role": "user", "content": "fin"})
        changed = ctx.compact(messages, budget=10000, keep_recent=4)
        self.assertGreater(changed, 0)
        self.assertEqual(messages[0]["content"], "s")
        self.assertEqual(messages[-1]["content"], "fin")
        self.assertEqual(messages[-2]["content"], "x" * 5000)  # recent result kept intact


class WebTests(unittest.TestCase):
    def test_fetch_url_returns_readable_text(self):
        page = b"<html><head><style>p{}</style></head><body><h1>Titre</h1><p>Bonjour &amp; bienvenue</p><script>evil()</script></body></html>"

        class Page(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)

        httpd = HTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:%d/" % httpd.server_address[1]
            text = tools.fetch_url(None, url)
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertIn("Titre", text)
        self.assertIn("Bonjour & bienvenue", text)
        self.assertNotIn("evil()", text)
        self.assertNotIn("<p>", text)

    def test_fetch_url_rejects_other_schemes(self):
        with self.assertRaises(tools.ToolError):
            tools.fetch_url(None, "file:///etc/passwd")


class SessionTests(unittest.TestCase):
    def test_save_load_and_list_per_workspace(self):
        directory = tempfile.mkdtemp(prefix="xoncode-sess-")
        try:
            sessions.save({"id": "20260101-000001", "workspace": "/a", "messages": [{"role": "user", "content": "premier"}]}, directory)
            sessions.save({"id": "20260101-000002", "workspace": "/b", "messages": [{"role": "user", "content": "second"}]}, directory)
            loaded = sessions.load("20260101-000001", directory)
            self.assertEqual(loaded["messages"][0]["content"], "premier")
            only_a = sessions.list_sessions(workspace="/a", directory=directory)
            self.assertEqual([s["id"] for s in only_a], ["20260101-000001"])
            self.assertEqual(len(sessions.list_sessions(directory=directory)), 2)
        finally:
            shutil.rmtree(directory, ignore_errors=True)


class ScriptedProvider:
    def __init__(self, replies):
        self.replies = list(replies)
        self.model = "scripted"

    def chat(self, messages, tools=None):
        return self.replies.pop(0)


class AgentTests(WorkspaceCase):
    def test_agent_runs_tool_loop_and_returns_text(self):
        provider = ScriptedProvider([
            {"role": "assistant", "content": "", "tool_calls": [tool_call("c1", "write_file", {"path": "a.txt", "content": "hi"})]},
            {"role": "assistant", "content": "done", "tool_calls": []},
        ])
        agent = Agent(provider, self.ws, policy=Policy(mode="yolo"))
        self.assertEqual(agent.ask("make a.txt"), "done")
        self.assertEqual(agent.steps, 2)
        self.assertTrue(os.path.exists(self.path("a.txt")))

    def test_bad_json_arguments_are_reported_to_model(self):
        provider = ScriptedProvider([
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c9", "type": "function",
                                                                 "function": {"name": "read_file", "arguments": "{not json"}}]},
            {"role": "assistant", "content": "ok", "tool_calls": []},
        ])
        agent = Agent(provider, self.ws)
        agent.ask("x")
        tool_messages = [m for m in agent.messages if m["role"] == "tool"]
        self.assertIn("could not parse", tool_messages[0]["content"])

    def test_step_limit_stops_loops(self):
        looping = {"role": "assistant", "content": "", "tool_calls": [tool_call("c", "list_dir", {})]}
        provider = ScriptedProvider([dict(looping) for _ in range(5)])
        agent = Agent(provider, self.ws, max_steps=3)
        self.assertIn("Stopped after 3 steps", agent.ask("loop"))


class ProviderHttpTests(unittest.TestCase):
    def test_chat_sends_auth_tools_and_parses_tool_calls(self):
        script = [{"role": "assistant", "content": None, "tool_calls": [tool_call("x1", "list_dir", {"path": "."})]}]
        with FakeModelServer(script) as server:
            client = OpenAICompatProvider("fake", server.url, "sk-test", "m1")
            reply = client.chat([{"role": "user", "content": "hi"}], tools=tools.tool_schemas())
        self.assertEqual(reply["tool_calls"][0]["function"]["name"], "list_dir")
        sent = server.requests[0]
        self.assertEqual(sent["path"], "/v1/chat/completions")
        self.assertEqual(sent["auth"], "Bearer sk-test")
        self.assertEqual(sent["body"]["model"], "m1")
        self.assertIn("fetch_url", [t["function"]["name"] for t in sent["body"]["tools"]])

    def test_list_models_and_ping(self):
        with FakeModelServer([{"role": "assistant", "content": "OK"}], models=("zeta", "alpha")) as server:
            client = OpenAICompatProvider("fake", server.url, "", "m")
            self.assertEqual(client.list_models(), ["alpha", "zeta"])
            self.assertEqual(client.ping(), "OK")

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
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            client = OpenAICompatProvider("fake", "http://127.0.0.1:%d/v1" % httpd.server_address[1], "bad", "m")
            with self.assertRaises(ProviderError) as ctx_error:
                client.chat([{"role": "user", "content": "hi"}])
            self.assertIn("HTTP 401", str(ctx_error.exception))
        finally:
            httpd.shutdown()
            httpd.server_close()


class UpdateTests(unittest.TestCase):
    """`xoncode update` against a local server that plays GitHub's raw files."""

    def _serve(self, files):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                body = files.get(self.path)
                if body is None:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        httpd = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        return httpd

    def _update(self, args, base):
        env = dict(os.environ, XONCODE_UPDATE_URL=base)
        return subprocess.run([sys.executable, "-m", "xoncode", "update"] + args, cwd=ROOT,
                              capture_output=True, text=True, timeout=60, env=env, stdin=subprocess.DEVNULL)

    def test_version_comparison(self):
        from xoncode.update import is_newer
        self.assertTrue(is_newer("0.10.0", "0.9.0"))
        self.assertFalse(is_newer("0.1.0", "0.1.0"))
        self.assertFalse(is_newer("0.1.0", "0.2.0"))

    def test_check_reports_available_update(self):
        httpd = self._serve({"/x/xoncode/__init__.py": '__version__ = "9.9.9"\n'})
        try:
            proc = self._update(["--check"], "http://127.0.0.1:%d/x" % httpd.server_address[1])
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Version publiée   : 9.9.9", proc.stdout)
        self.assertIn("Mise à jour disponible", proc.stdout)

    def test_update_runs_install_script_through_curl(self):
        httpd = self._serve({
            "/x/xoncode/__init__.py": '__version__ = "9.9.9"\n',
            "/x/install.sh": "echo INSTALL-SCRIPT-RAN\n",
        })
        try:
            proc = self._update(["--yes"], "http://127.0.0.1:%d/x" % httpd.server_address[1])
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("INSTALL-SCRIPT-RAN", proc.stdout)

    def test_update_is_skipped_when_already_up_to_date(self):
        httpd = self._serve({
            "/x/xoncode/__init__.py": '__version__ = "%s"\n' % __import__("xoncode").__version__,
            "/x/install.sh": "echo INSTALL-SCRIPT-RAN\n",
        })
        try:
            proc = self._update(["--yes"], "http://127.0.0.1:%d/x" % httpd.server_address[1])
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Déjà à jour", proc.stdout)
        self.assertNotIn("INSTALL-SCRIPT-RAN", proc.stdout)

    def test_update_without_confirmation_does_nothing(self):
        httpd = self._serve({
            "/x/xoncode/__init__.py": '__version__ = "9.9.9"\n',
            "/x/install.sh": "echo INSTALL-SCRIPT-RAN\n",
        })
        try:
            proc = self._update([], "http://127.0.0.1:%d/x" % httpd.server_address[1])
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("annulée", proc.stdout)
        self.assertNotIn("INSTALL-SCRIPT-RAN", proc.stdout)

    def test_update_reports_unreachable_server(self):
        proc = self._update(["--check"], "http://127.0.0.1:9/x")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Impossible de lire la version", proc.stdout)


def _rich_installed():
    try:
        import rich  # noqa: F401
    except ImportError:
        return False
    return True


class MarkdownRenderTests(unittest.TestCase):
    def setUp(self):
        from xoncode import mdrender
        self.mdrender = mdrender
        self._saved_state = mdrender._rich_state
        self._saved_env = os.environ.pop("XONCODE_NO_RICH", None)
        mdrender._rich_state = None

    def tearDown(self):
        self.mdrender._rich_state = self._saved_state
        os.environ.pop("XONCODE_NO_RICH", None)
        if self._saved_env is not None:
            os.environ["XONCODE_NO_RICH"] = self._saved_env

    def test_not_a_terminal_gives_plain_text(self):
        out = self.mdrender.render("**gras** et `code`", color=False)
        self.assertEqual(out, "gras et code")

    def test_forced_plain_mode_when_rich_is_disabled(self):
        os.environ["XONCODE_NO_RICH"] = "1"
        self.mdrender._rich_state = None
        self.assertFalse(self.mdrender.available())
        self.assertEqual(self.mdrender.render("**gras**", color=True), "gras")

    @unittest.skipUnless(_rich_installed(), "rich is not installed")
    def test_terminal_output_is_styled(self):
        out = self.mdrender.render("# Titre\n\nUn **gras** et `code`.\n\n| a | b |\n|---|---|\n| 1 | 2 |", color=True)
        self.assertIn("\x1b[", out)           # ANSI styling present
        self.assertNotIn("**", out)            # markers consumed
        self.assertIn("Titre", out)
        self.assertIn("gras", out)
        self.assertIn("1", out)
        self.assertNotIn("|---", out)


class InstallerPipTests(unittest.TestCase):
    def test_pip_failure_does_not_break_the_install(self):
        base = tempfile.mkdtemp(prefix="xoncode-pip-")
        try:
            stubs = os.path.join(base, "stubs")
            home = os.path.join(base, "home")
            os.makedirs(stubs)
            os.makedirs(home)
            pkg = os.path.join(stubs, "pkg")
            with open(pkg, "w") as handle:
                handle.write("#!/bin/sh\nexit 0\n")
            os.chmod(pkg, 0o755)
            # A package index that cannot be reached: pip must fail, the install must not.
            env = dict(os.environ, HOME=home, PATH=stubs + os.pathsep + os.environ.get("PATH", ""),
                       PIP_INDEX_URL="http://127.0.0.1:9/simple", PIP_RETRIES="0", PIP_TIMEOUT="2")
            env.pop("XONCODE_SKIP_PIP", None)
            run = subprocess.run(["sh", os.path.join(ROOT, "scripts", "install-termux.sh")],
                                 capture_output=True, text=True, timeout=300, env=env, cwd=ROOT)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("pip a échoué", run.stdout)
            self.assertTrue(os.path.exists(os.path.join(home, "bin", "xoncode")))
        finally:
            shutil.rmtree(base, ignore_errors=True)


class PlainTextTests(unittest.TestCase):
    def test_markdown_is_removed(self):
        from xoncode.textout import to_plain
        text = "# Titre\n\nUn **gras**, du `code` et [lien](https://ex.com).\n\n- point"
        out = to_plain(text)
        self.assertEqual(out.splitlines()[0], "TITRE")
        self.assertIn("Un gras, du code et lien (https://ex.com).", out)
        self.assertNotIn("**", out)
        self.assertNotIn("`", out)
        self.assertIn("- point", out)

    def test_tables_become_plain_lines(self):
        from xoncode.textout import to_plain
        out = to_plain("| Outil | Rôle |\n|---|---|\n| read_file | lire |")
        self.assertNotIn("|", out)
        self.assertNotIn("---", out)
        self.assertIn("read_file - lire", out)

    def test_code_blocks_keep_their_content(self):
        from xoncode.textout import to_plain
        out = to_plain("Voici :\n```python\nprint('**x**')\n```\nFin")
        self.assertIn("print('**x**')", out)
        self.assertNotIn("```", out)

    def test_rules_and_plain_text_are_kept(self):
        from xoncode.textout import to_plain
        self.assertEqual(to_plain("---"), "-" * 40)
        self.assertEqual(to_plain("2 * 3 = 6, a_b_c"), "2 * 3 = 6, a_b_c")


class EndToEndCliTests(unittest.TestCase):
    """Runs the real CLI in a subprocess against the fake model server."""

    def setUp(self):
        self.workdir = tempfile.mkdtemp(prefix="xoncode-e2e-")
        self.confdir = tempfile.mkdtemp(prefix="xoncode-conf-")
        self.statedir = tempfile.mkdtemp(prefix="xoncode-state-")

    def tearDown(self):
        for path in (self.workdir, self.confdir, self.statedir):
            shutil.rmtree(path, ignore_errors=True)

    def _config(self, base_url, model="fake/alpha"):
        path = os.path.join(self.confdir, "config.json")
        with open(path, "w") as handle:
            json.dump({"default_provider": "openrouter", "mode": "ask",
                       "providers": {"openrouter": {"api_key": "sk-e2e", "base_url": base_url, "model": model}}}, handle)
        return path

    def _run(self, args, stdin_text="", base_url=None, model="fake/alpha"):
        env = dict(os.environ, XONCODE_CONFIG=self._config(base_url or "http://127.0.0.1:9/v1", model),
                   XONCODE_STATE=self.statedir)
        return subprocess.run(
            [sys.executable, "-m", "xoncode"] + args, cwd=ROOT, env=env,
            input=stdin_text, capture_output=True, text=True, timeout=60)

    def test_full_task_writes_edits_runs_and_answers(self):
        script = [
            {"role": "assistant", "content": "Je crée le script.", "tool_calls": [
                tool_call("t1", "write_file", {"path": "hello.py", "content": "print('bonjour')\n"})]},
            {"role": "assistant", "content": "", "tool_calls": [
                tool_call("t2", "edit_file", {"path": "hello.py", "old_string": "bonjour", "new_string": "xoncode"})]},
            {"role": "assistant", "content": "", "tool_calls": [
                tool_call("t3", "run_command", {"command": "%s hello.py" % sys.executable})]},
            {"role": "assistant", "content": "Terminé : hello.py affiche xoncode.", "tool_calls": []},
        ]
        with FakeModelServer(script) as server:
            proc = self._run(["--root", self.workdir, "--yes", "crée hello.py puis modifie-le et exécute-le"],
                             base_url=server.url)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        with open(os.path.join(self.workdir, "hello.py")) as handle:
            self.assertEqual(handle.read(), "print('xoncode')\n")
        self.assertIn("Terminé", proc.stdout)
        last = server.requests[-1]["body"]["messages"]
        tool_results = [m["content"] for m in last if m["role"] == "tool"]
        self.assertIn("Created hello.py", tool_results[0])
        self.assertIn("Edited hello.py", tool_results[1])
        self.assertIn("xoncode", tool_results[2])

    def test_json_output_for_scripts(self):
        with FakeModelServer([{"role": "assistant", "content": "42", "tool_calls": []}]) as server:
            proc = self._run(["--root", self.workdir, "--output", "json", "--no-save", "combien ?"], base_url=server.url)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertTrue(data["ok"])
        self.assertEqual(data["result"], "42")
        self.assertEqual(data["steps"], 1)

    def test_stdin_pipe_is_used_as_context(self):
        with FakeModelServer([{"role": "assistant", "content": "vu", "tool_calls": []}]) as server:
            proc = self._run(["--root", self.workdir, "--output", "json", "--no-save", "résume"],
                             stdin_text="ligne importante du log", base_url=server.url)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        user_text = server.requests[0]["body"]["messages"][-1]["content"]
        self.assertIn("ligne importante du log", user_text)

    def test_continue_resumes_last_session(self):
        first = [{"role": "assistant", "content": "premier tour", "tool_calls": []}]
        with FakeModelServer(first) as server:
            self._run(["--root", self.workdir, "--output", "json", "premier message"], base_url=server.url)
        second = [{"role": "assistant", "content": "second tour", "tool_calls": []}]
        with FakeModelServer(second) as server:
            proc = self._run(["--root", self.workdir, "--output", "json", "--continue", "deuxième message"], base_url=server.url)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        sent = [m["content"] for m in server.requests[0]["body"]["messages"] if m["role"] == "user"]
        self.assertEqual(sent, ["premier message", "deuxième message"])

    def test_model_picker_lists_and_selects(self):
        script = [{"role": "assistant", "content": "réponse", "tool_calls": []}]
        with FakeModelServer(script, models=("vendor/one", "vendor/two")) as server:
            proc = self._run(["--root", self.workdir], stdin_text="/model\n2\nsalut\n/exit\n", base_url=server.url)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("vendor/one", proc.stdout)
        self.assertIn("vendor/two", proc.stdout)
        chat = [r for r in server.requests if r["method"] == "POST"][0]
        self.assertEqual(chat["body"]["model"], "vendor/two")

    def test_model_typed_name_is_used(self):
        with FakeModelServer([{"role": "assistant", "content": "ok", "tool_calls": []}]) as server:
            proc = self._run(["--root", self.workdir], stdin_text="/model mon/modele-perso\nsalut\n/exit\n", base_url=server.url)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        chat = [r for r in server.requests if r["method"] == "POST"][0]
        self.assertEqual(chat["body"]["model"], "mon/modele-perso")

    def test_model_choice_is_remembered_for_next_launch(self):
        with FakeModelServer([{"role": "assistant", "content": "ok", "tool_calls": []}]) as server:
            self._run(["--root", self.workdir], stdin_text="/model memorise/ce-modele\n/exit\n", base_url=server.url)
        with open(os.path.join(self.confdir, "config.json")) as handle:
            saved = json.load(handle)
        self.assertEqual(saved["providers"]["openrouter"]["model"], "memorise/ce-modele")
        self.assertEqual(saved["providers"]["openrouter"]["api_key"], "sk-e2e")  # other settings kept

        # Point the saved config at a new server, keeping the remembered model.
        with FakeModelServer([{"role": "assistant", "content": "ok", "tool_calls": []}]) as server:
            saved["providers"]["openrouter"]["base_url"] = server.url
            with open(os.path.join(self.confdir, "config.json"), "w") as handle:
                json.dump(saved, handle)
            proc = subprocess.run(
                [sys.executable, "-m", "xoncode", "--root", self.workdir, "--output", "json", "--no-save", "bonjour"],
                cwd=ROOT, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
                env=dict(os.environ, XONCODE_CONFIG=os.path.join(self.confdir, "config.json"), XONCODE_STATE=self.statedir))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(server.requests[0]["body"]["model"], "memorise/ce-modele")

    def test_model_markdown_is_printed_as_plain_text(self):
        reply = "## Résumé\n\nTout est **prêt** : voir `run.sh`.\n\n| Étape | État |\n|---|---|\n| build | ok |"
        with FakeModelServer([{"role": "assistant", "content": reply, "tool_calls": []}]) as server:
            proc = self._run(["--root", self.workdir], stdin_text="etat ?\n/exit\n", base_url=server.url)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        answer = proc.stdout
        self.assertIn("RÉSUMÉ", answer)
        self.assertIn("Tout est prêt", answer)
        self.assertNotIn("**", answer)
        self.assertNotIn("`", answer)
        self.assertNotIn("|---", answer)

    def test_system_prompt_allows_markdown(self):
        from xoncode.agent import SYSTEM_PROMPT
        self.assertIn("markdown", SYSTEM_PROMPT)

    def test_missing_key_fails_cleanly(self):
        path = os.path.join(self.confdir, "config.json")
        with open(path, "w") as handle:
            json.dump({"default_provider": "openrouter", "providers": {}}, handle)
        env = dict(os.environ, XONCODE_CONFIG=path, XONCODE_STATE=self.statedir)
        env.pop("OPENROUTER_API_KEY", None)
        proc = subprocess.run([sys.executable, "-m", "xoncode", "--root", self.workdir, "test"],
                              cwd=ROOT, env=env, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("No API key", proc.stdout)

    def test_launcher_script_runs(self):
        proc = subprocess.run([os.path.join(ROOT, "bin", "xoncode"), "--version"],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("xoncode 0.1.0", proc.stdout)

    def test_python_launcher_runs_directly(self):
        proc = subprocess.run([sys.executable, os.path.join(ROOT, "bin", "xoncode.py"), "--version"],
                              capture_output=True, text=True, timeout=30, cwd="/")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("xoncode 0.1.0", proc.stdout)

    def test_installer_wrapper_works_from_any_directory(self):
        # Runs scripts/install-termux.sh with a stub `pkg` and a temporary HOME,
        # then runs the ~/bin/xoncode it generated from another directory.
        home = tempfile.mkdtemp(prefix="xoncode-home-")
        stubs = tempfile.mkdtemp(prefix="xoncode-stubs-")
        try:
            pkg = os.path.join(stubs, "pkg")
            with open(pkg, "w") as handle:
                handle.write("#!/bin/sh\nexit 0\n")
            os.chmod(pkg, 0o755)
            env = dict(os.environ, HOME=home, PATH=stubs + os.pathsep + os.environ.get("PATH", ""), XONCODE_SKIP_PIP="1")
            install = subprocess.run(["sh", os.path.join(ROOT, "scripts", "install-termux.sh")],
                                     capture_output=True, text=True, timeout=120, env=env, cwd=ROOT)
            wrapper = os.path.join(home, "bin", "xoncode")
            self.assertTrue(os.path.exists(wrapper), install.stdout + install.stderr)
            with open(wrapper) as handle:
                self.assertIn(os.path.join(ROOT, "bin", "xoncode.py"), handle.read())
            run = subprocess.run(["sh", wrapper, "--version"], capture_output=True, text=True,
                                 timeout=30, env=env, cwd="/")
        finally:
            shutil.rmtree(home, ignore_errors=True)
            shutil.rmtree(stubs, ignore_errors=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("xoncode 0.1.0", run.stdout)

    def test_install_sh_full_reinstall_keeps_config_and_purge_removes_it(self):
        # Simulates the curl one-liner: a local git repo stands in for GitHub.
        base = tempfile.mkdtemp(prefix="xoncode-full-")
        try:
            origin = os.path.join(base, "origin")
            shutil.copytree(ROOT, origin, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            git = ["git", "-c", "user.name=test", "-c", "user.email=t@t"]
            subprocess.run(git + ["init", "-q"], cwd=origin, check=True)
            subprocess.run(git + ["add", "-A"], cwd=origin, check=True)
            subprocess.run(git + ["commit", "-q", "-m", "snapshot"], cwd=origin, check=True)

            home = os.path.join(base, "home")
            stubs = os.path.join(base, "stubs")
            os.makedirs(home)
            os.makedirs(stubs)
            pkg = os.path.join(stubs, "pkg")
            with open(pkg, "w") as handle:
                handle.write("#!/bin/sh\nexit 0\n")
            os.chmod(pkg, 0o755)
            env = dict(os.environ, HOME=home, PATH=stubs + os.pathsep + os.environ.get("PATH", ""),
                       XONCODE_REPO=origin, XONCODE_DIR=os.path.join(home, "xOncode"), XONCODE_SKIP_PIP="1")
            install = os.path.join(origin, "install.sh")

            # Old install with a config file the user must keep.
            os.makedirs(os.path.join(home, "xOncode", "old"))
            os.makedirs(os.path.join(home, ".config", "xoncode"))
            config_file = os.path.join(home, ".config", "xoncode", "config.json")
            with open(config_file, "w") as handle:
                handle.write("{}")
            os.makedirs(os.path.join(home, "bin"))
            with open(os.path.join(home, "bin", "xoncode"), "w") as handle:
                handle.write("old")

            # Run from inside the old install folder, which the script deletes.
            run = subprocess.run(["sh", install], capture_output=True, text=True, timeout=180, env=env,
                                 cwd=os.path.join(home, "xOncode"))
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertNotIn("getcwd", run.stderr)
            self.assertFalse(os.path.exists(os.path.join(home, "xOncode", "old")))
            self.assertTrue(os.path.exists(config_file))
            version = subprocess.run(["sh", os.path.join(home, "bin", "xoncode"), "--version"],
                                     capture_output=True, text=True, timeout=30, env=env, cwd="/")
            self.assertIn("xoncode 0.1.0", version.stdout, version.stderr)

            purge = subprocess.run(["sh", install, "--purge"], capture_output=True, text=True,
                                   timeout=180, env=env, cwd=base)
            self.assertEqual(purge.returncode, 0, purge.stdout + purge.stderr)
            self.assertFalse(os.path.exists(config_file))
        finally:
            shutil.rmtree(base, ignore_errors=True)

    def test_launcher_works_through_a_symlink(self):
        # Regression: ~/bin/xoncode -> repo/bin/xoncode failed with "No module named xoncode".
        linkdir = tempfile.mkdtemp(prefix="xoncode-link-")
        try:
            link = os.path.join(linkdir, "xoncode")
            os.symlink(os.path.join(ROOT, "bin", "xoncode"), link)
            proc = subprocess.run([link, "--version"], capture_output=True, text=True, timeout=30, cwd=linkdir)
        finally:
            shutil.rmtree(linkdir, ignore_errors=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("xoncode 0.1.0", proc.stdout)

    def test_help_subcommand_does_not_call_the_model(self):
        proc = self._run(["help"], base_url="http://127.0.0.1:9/v1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("/model", proc.stdout)
        self.assertNotIn("No API key", proc.stdout)


if __name__ == "__main__":
    unittest.main()
