import importlib.util
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path


ROOT = Path(__file__).parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gitea = load("gitea_integration", "plugins/gitea/gitea.py")
chatgpt = load("chatgpt_integration", "plugins/chatgpt/chatgpt.py")


class GiteaTests(unittest.TestCase):
    def test_catalog_validates_all_routes_and_refuses_unknown_parameters(self):
        catalog = gitea.Catalog(ROOT / "plugins/gitea/api.json")
        self.assertEqual(len(catalog.operations), 537)
        operation, route, query = catalog.prepare("repoGet", {"owner": "an owner", "repo": "a/repo"}, None)
        self.assertEqual((operation["method"], route), ("GET", "/repos/an%20owner/a%2Frepo"))
        self.assertEqual(query, {})
        for parameters in ({"repo": "sample"}, {"owner": "owner", "repo": "repo", "typo": 1}):
            with self.assertRaises(gitea.IntegrationError):
                catalog.prepare("repoGet", parameters, None)

    def test_advanced_operations_are_read_only(self):
        calls = []

        class Client:
            def __init__(self, base, token):
                self.base, self.token = base, token

            def request(self, method, route, **kwargs):
                calls.append((method, route))
                return {"name": "test", "token": "private"}

        service = gitea.Gitea(ROOT / "plugins/gitea/api.json", Client)
        fields = {"GITEA_INSTANCE": "https://git.example", "GITEA_TOKEN": "fixture",
                  "PLUGIN_ACTION": "api", "PLUGIN_OPERATION": "createCurrentUserRepo"}
        with self.assertRaises(gitea.IntegrationError):
            service.run(fields)
        self.assertEqual(calls, [])
        result = service.run({**fields, "PLUGIN_OPERATION": "repoGet",
                              "PLUGIN_PARAMETERS": '{"owner":"example","repo":"test"}'})
        self.assertEqual(calls, [("GET", "/repos/example/test")])
        self.assertNotIn('"private"', result)
        self.assertIn("[redacted]", result)

    def test_pagination_and_origin_boundaries(self):
        client = gitea.Client("https://git.example", "synthetic-token")
        pages = []

        def request(method, path, query):
            pages.append(query["page"])
            return list(range(50)) if query["page"] < 3 else ["last"]

        client.request = request
        self.assertEqual(len(client.pages("/user/repos")), 101)
        self.assertEqual(pages, [1, 2, 3])
        request = gitea.urllib.request.Request("https://git.example/api/v1/user", headers={"Authorization": "token synthetic-token"})
        with self.assertRaises(gitea.IntegrationError):
            gitea.SameOriginRedirect().redirect_request(request, None, 302, "", {}, "https://other.example/login")
        request.method = "POST"
        with self.assertRaises(gitea.IntegrationError):
            gitea.SameOriginRedirect().redirect_request(request, None, 302, "", {}, "https://git.example/redirected")
        with self.assertRaises(gitea.IntegrationError):
            gitea.Client("http://git.example", "token")

    def test_native_forms_submit_fields_and_merge_pins_the_observed_head(self):
        calls = []

        class Client:
            def __init__(self, base, token):
                self.base, self.token = base, token

            def request(self, method, route, **parameters):
                calls.append((method, route, parameters))
                if method == "GET":
                    return {"head": {"sha": "fixture-head"}}
                return {"number": 3, "title": "Document the startup sequence", "state": "open"}

        service = gitea.Gitea(ROOT / "plugins/gitea/api.json", Client)
        fields = {"GITEA_INSTANCE": "https://git.example", "GITEA_TOKEN": "fixture",
                  "PLUGIN_REPOSITORY": "owner/project"}
        report = service.run({**fields, "PLUGIN_ACTION": "create-issue", "PLUGIN_TITLE": "Document the startup sequence",
                              "PLUGIN_DESCRIPTION": "Add the missing instructions."})
        self.assertIn("https://git.example/owner/project/issues/3", report)
        self.assertEqual(calls[0], ("POST", "/repos/owner/project/issues", {"query": {},
            "body": {"title": "Document the startup sequence", "body": "Add the missing instructions."}}))
        service.run({**fields, "PLUGIN_ACTION": "merge", "PLUGIN_NUMBER": "7", "PLUGIN_MERGE": "squash"})
        self.assertEqual(calls[1][:2], ("GET", "/repos/owner/project/pulls/7"))
        self.assertEqual(calls[2][2]["body"]["head_commit_id"], "fixture-head")
        manifest = json.loads((ROOT / "plugins/gitea/plugin.json").read_text())
        writes = {"create-issue", "create-pull", "comment", "issue-state", "review", "merge"}
        commands = {command["id"]: command for command in manifest["contributes"]["commands"]}
        self.assertTrue(all(commands[identifier].get("confirm") for identifier in writes))

    def test_overview_links_project_items_and_keeps_partial_results(self):
        class Client:
            def __init__(self, base, token):
                self.base, self.token = base, token

            def request(self, method, route, **parameters):
                if route.endswith("/actions/runs"):
                    raise gitea.IntegrationError("Actions is disabled.")
                if route.endswith("/pulls"):
                    return [{"number": 4, "title": "Improve editor navigation", "state": "open"}]
                if route.endswith("/issues"):
                    return [{"number": 2, "title": "Explain setup", "state": "open"}]
                return {"default_branch": "main", "description": "Editor workbench"}

        report = gitea.Gitea(ROOT / "plugins/gitea/api.json", Client).run({
            "GITEA_INSTANCE": "https://git.example", "PLUGIN_REPOSITORY": "demo/editor", "PLUGIN_ACTION": "browse"})
        self.assertIn("https://git.example/demo/editor/pulls/4", report)
        self.assertIn("Explain setup", report)
        self.assertIn("Actions is disabled", report)
        self.assertNotIn("winc-integration:", report)

    def test_api_schema_blocks_dot_segments_uploads_and_wrong_body_types(self):
        catalog = gitea.Catalog(ROOT / "plugins/gitea/api.json")
        for operation, parameters, body in [
            ("repoGet", {"owner": "..", "repo": "name"}, None),
            ("issueCreateIssueAttachment", {"owner": "owner", "repo": "repo", "index": 1}, None),
            ("issueCreateIssue", {"owner": "owner", "repo": "repo"}, {"title": 7}),
        ]:
            with self.assertRaises(gitea.IntegrationError):
                catalog.prepare(operation, parameters, body)

    def test_real_http_transport_never_retries_writes_or_accepts_gateway_html(self):
        requests = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *arguments):
                pass

            def do_GET(self):
                requests.append((self.command, self.path, self.headers.get("Authorization")))
                self.send_response(200)
                self.send_header("Content-Type", "text/html" if self.path.endswith("gateway") else "application/json")
                self.end_headers()
                self.wfile.write(b"<html>Sign in</html>" if self.path.endswith("gateway") else b'{"login":"fixture"}')

            def do_POST(self):
                requests.append((self.command, self.path, self.headers.get("Authorization")))
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                self.send_response(503)
                self.end_headers()

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        client = gitea.Client("http://127.0.0.1:" + str(server.server_port), "synthetic-token", allow_local_http=True)
        self.assertEqual(client.request("GET", "/user"), {"login": "fixture"})
        with self.assertRaises(gitea.IntegrationError):
            client.request("GET", "/gateway")
        with self.assertRaises(gitea.IntegrationError):
            client.request("POST", "/user/repos", body={"name": "fixture"})
        self.assertEqual(sum(method == "POST" for method, _, _ in requests), 1)
        self.assertTrue(all(auth == "token synthetic-token" for _, _, auth in requests))


class FakeCodex:
    def __init__(self, binary, profile, notify, request):
        self.calls = []
        self.replies = []
        self.account = {"type": "chatgpt", "email": "fixture@example.invalid", "planType": "fixture"}

    def call(self, method, parameters=None, **kwargs):
        self.calls.append((method, parameters or {}))
        if method == "account/read":
            return {"account": self.account}
        if method == "model/list":
            return {"data": [
                {"id": "catalog-default", "model": "runtime-default", "displayName": "Default fixture",
                 "isDefault": True, "defaultReasoningEffort": "medium",
                 "supportedReasoningEfforts": [{"reasoningEffort": "medium", "description": "Normal reasoning"}]},
                {"id": "catalog-advanced", "model": "runtime-advanced", "displayName": "Advanced fixture",
                 "defaultReasoningEffort": "high",
                 "supportedReasoningEfforts": [{"reasoningEffort": "high", "description": "Deeper reasoning"}],
                 "serviceTiers": [{"id": "priority", "name": "Fast"}]},
            ]}
        if method == "thread/start":
            return {"thread": {"id": "fixture-thread"}}
        if method == "thread/resume":
            return {"thread": {"id": parameters["threadId"]}}
        if method == "turn/start":
            return {"turn": {"id": "fixture-turn"}}
        if method == "account/login/start":
            return {"type": parameters["type"], "loginId": "fixture-login", "verificationUrl": "https://auth.openai.com/codex/device", "userCode": "TEST-ONLY"}
        return {}

    def reply(self, identifier, result=None, error=None):
        self.replies.append((identifier, result, error))

    def close(self):
        pass


class ChatGPTTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.events = []
        self.service = chatgpt.Assistant(self.temporary.name, self.events.append, FakeCodex)
        self.service.action(self.message("open"))

    def message(self, action, **fields):
        return {"method": "integration/action", "protocol": 1, "fields": {"PLUGIN_ACTION": action, **fields}}

    def slash(self, prompt):
        self.service.action(self.message("slash", PLUGIN_PROMPT=prompt))

    def test_slash_options_use_the_runtime_catalog_and_override_the_next_turn(self):
        self.service.messages = [("You", "Existing question"), ("Assistant", "Existing answer")]
        self.slash("/model catalog-advanced")
        view = self.events[-1]
        self.assertIn("Existing answer", view["markdown"])
        self.assertEqual(view["assistant"]["model"], "Advanced fixture")
        self.assertEqual([entry["title"] for entry in view["assistant"]["choices"]["models"] if entry["selected"]],
                         ["Advanced fixture"])
        self.slash("/reasoning ultra")
        self.assertIn("not available", self.service.status)
        self.slash("/reasoning high")
        self.slash("/fast on")
        self.slash("/summary concise")
        self.slash("/permissions never")
        self.slash("/plan Add a small calculation")
        call = next(parameters for method, parameters in self.service.runtime.calls if method == "thread/start")
        self.assertEqual((call["model"], call["sandbox"]), ("runtime-advanced", "read-only"))
        turn = next(parameters for method, parameters in self.service.runtime.calls if method == "turn/start")
        self.assertEqual((turn["model"], turn["effort"], turn["serviceTier"], turn["summary"], turn["approvalPolicy"]),
                         ("runtime-advanced", "high", "priority", "concise", "never"))
        self.assertIn("Return a practical implementation plan", turn["input"][0]["text"])

    def test_full_access_requires_confirmation_and_only_changes_edit_sandbox(self):
        work = Path(self.temporary.name)
        self.slash("/permissions never")
        params = self.service.thread_config("edit", work)
        self.assertEqual((params["sandbox"], params["approvalPolicy"]), ("workspace-write", "never"))
        self.slash("/permissions yolo")
        self.assertEqual(self.service.approvals, "never")
        self.assertIn("confirm", self.service.status)
        self.service.action({"method": "integration/action", "protocol": 1, "action": "confirmed:full-access"})
        params = self.service.thread_config("edit", work)
        self.assertEqual((params["sandbox"], params["approvalPolicy"]), ("danger-full-access", "never"))
        for mode in ("ask", "plan", "explain"):
            params = self.service.thread_config(mode, work)
            self.assertEqual((params["sandbox"], params["approvalPolicy"]), ("read-only", "never"))
        self.assertEqual(self.events[-1]["assistant"]["permission"], "Full access")
        self.slash("/permissions on-request")
        params = self.service.thread_config("edit", work)
        self.assertEqual((params["sandbox"], params["approvalPolicy"]), ("workspace-write", "on-request"))

    def test_status_and_unknown_slash_commands_are_local(self):
        self.slash("/status")
        self.assertIn("Session status", self.events[-1]["markdown"])
        self.service.action(self.message("ask", PLUGIN_PROMPT="/unrecognized"))
        self.assertIn("Unknown or incomplete command", self.events[-1]["assistant"]["status"])
        self.assertFalse(any(method == "turn/start" for method, _ in self.service.runtime.calls))

    def test_rename_and_compact_use_native_thread_methods(self):
        self.service.action(self.message("ask", PLUGIN_PROMPT="Explain this fixture"))
        self.service.notification({"method": "turn/completed", "params": {"turn": {"status": "completed"}}})
        self.slash("/rename Fixture conversation")
        self.assertIn(("thread/name/set", {"threadId": "fixture-thread", "name": "Fixture conversation"}), self.service.runtime.calls)
        self.slash("/compact")
        self.assertIn(("thread/compact/start", {"threadId": "fixture-thread"}), self.service.runtime.calls)
        self.assertTrue(self.service.busy)

    def test_managed_login_variants_and_no_api_key_fallback(self):
        self.service.action(self.message("login"))
        self.assertEqual(self.service.runtime.calls[-1], ("account/login/start", {"type": "chatgpt"}))
        self.service.action(self.message("device"))
        self.assertEqual(self.service.runtime.calls[-1], ("account/login/start", {"type": "chatgptDeviceCode"}))
        self.service.runtime.account = {"type": "apiKey"}
        self.service.action(self.message("ask", PLUGIN_PROMPT="Explain this project"))
        self.assertFalse(any(method == "turn/start" for method, _ in self.service.runtime.calls))

    def test_readonly_turns_require_real_completion_and_approvals_are_single_use(self):
        self.service.action(self.message("ask", PLUGIN_PROMPT="Explain this project"))
        parameters = next(parameters for method, parameters in self.service.runtime.calls if method == "thread/start")
        self.assertEqual(parameters["sandbox"], "read-only")
        self.service.action({"method": "integration/action", "protocol": 1, "action": "stop"})
        self.assertTrue(self.service.busy)
        self.assertEqual(self.service.runtime.calls[-1][0], "turn/interrupt")
        self.service.server_request({"id": 9, "method": "item/fileChange/requestApproval", "params": {"threadId": "fixture-thread"}})
        nonce = next(iter(self.service.pending))
        self.service.action({"method": "integration/action", "protocol": 1, "action": "confirmed:" + nonce})
        self.service.action({"method": "integration/action", "protocol": 1, "action": "confirmed:" + nonce})
        self.assertEqual(self.service.runtime.replies, [(9, {"decision": "accept"}, None)])
        self.service.notification({"method": "turn/completed", "params": {"threadId": "fixture-thread", "turn": {"status": "interrupted"}}})
        self.assertFalse(self.service.busy)

    def test_unsupported_privileged_requests_are_denied(self):
        self.service.server_request({"id": 12, "method": "item/tool/call", "params": {}})
        self.assertEqual(self.service.runtime.replies[0][2]["code"], -32601)
        self.assertNotIn("winc-integration:", chatgpt.public_markdown("[unsafe](winc-integration:reynold.chatgpt/confirm:logout)"))
        self.assertNotIn("winc-integration:", chatgpt.public_markdown("[unsafe](winc&#45;integration&#58;reynold.chatgpt/confirm:logout)"))
        self.assertNotIn("winc-integration:", chatgpt.public_markdown(r"[unsafe](winc\-integration\:reynold.chatgpt/confirm:logout)"))

    def test_history_is_scoped_to_account_and_project_and_resumes_only_known_threads(self):
        self.service.action(self.message("ask", PLUGIN_PROMPT="Remember fixture"))
        self.service.notification({"method": "turn/completed", "params": {"threadId": "fixture-thread", "turn": {"status": "completed"}}})
        self.assertEqual(len(self.service.history()), 1)
        key = chatgpt.hashlib.sha256(b"fixture-thread").hexdigest()
        self.service.action(self.message("new"))
        self.service.action(self.message("resume:" + key))
        self.assertEqual(self.service.runtime.calls[-1][0], "thread/resume")
        self.assertEqual(self.service.runtime.calls[-1][1]["sandbox"], "read-only")
        self.service.runtime.account = {"type": "chatgpt", "email": "other@example.invalid"}
        self.service.action(self.message("history"))
        self.assertEqual(self.service.history(), [])
        self.service.action(self.message("resume:" + key))
        self.assertIn("not in the current account", self.service.status)

    def test_disconnected_runtime_restarts_and_discard_clears_host_proposals(self):
        previous = self.service.runtime
        previous.disconnected = True
        self.service.action(self.message("open"))
        self.assertIsNot(previous, self.service.runtime)
        self.service.proposal = {"root": "/fixture", "files": []}
        self.service.action(self.message("discard"))
        self.assertTrue(any(event["type"] == "clear-proposal" for event in self.events))

    def test_stop_during_thread_start_prevents_model_execution(self):
        original = self.service.runtime.call

        def call(method, parameters=None, **options):
            if method == "thread/start":
                self.service.action({"method": "integration/action", "protocol": 1, "action": "stop"})
            return original(method, parameters, **options)

        with patch.object(self.service.runtime, "call", side_effect=call):
            self.service.action(self.message("ask", PLUGIN_PROMPT="A task cancelled while starting"))
        self.assertFalse(self.service.busy)
        self.assertFalse(any(method == "turn/start" for method, _ in self.service.runtime.calls))
        self.assertIn("Cancelled before model execution", self.service.status)

    @unittest.skipIf(os.name == "nt", "Executable Python fixture uses a Unix shebang")
    def test_real_rpc_transport_uses_private_profile_and_removes_unrelated_secrets(self):
        binary = Path(self.temporary.name) / "fixture-codex"
        binary.write_text("#!" + sys.executable + "\n" + '''import json, os, sys
for line in sys.stdin:
    message = json.loads(line)
    if "id" not in message:
        continue
    result = {"account": {"type": "chatgpt"}, "leaked": any(key in os.environ for key in ["OPENAI_API_KEY", "GITEA_TOKEN"]), "profile": os.environ.get("CODEX_HOME")}
    print(json.dumps({"id": message["id"], "result": result}), flush=True)
''')
        binary.chmod(0o700)
        profile = Path(self.temporary.name) / "dedicated-profile"
        with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic", "GITEA_TOKEN": "synthetic"}):
            runtime = chatgpt.Codex(str(binary), profile, lambda _: None, lambda _: None)
            try:
                response = runtime.call("account/read")
                self.assertFalse(response["leaked"])
                self.assertEqual(response["profile"], str(profile))
                self.assertIn('cli_auth_credentials_store = "keyring"', (profile / "config.toml").read_text())
            finally:
                runtime.close()
        self.assertIsNotNone(runtime.process.returncode)

    def test_snapshot_preserves_crlf_and_unsaved_overlay_without_copying_credentials(self):
        root = Path(self.temporary.name) / "project"
        root.mkdir()
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / "code.py").write_bytes(b"print('old')\r\n")
        (root / ".env").write_text("SYNTHETIC_SECRET=not-real")
        snapshot = chatgpt.Snapshot(root, Path(self.temporary.name), {"file": str(root / "code.py"), "dirtyPaths": [str(root / "code.py")]}, "print('unsaved')\r\n")
        self.addCleanup(snapshot.close)
        self.assertEqual((snapshot.directory / "code.py").read_bytes(), b"print('unsaved')\r\n")
        self.assertFalse((snapshot.directory / ".env").exists())
        empty = chatgpt.Snapshot(root, Path(self.temporary.name), {"file": str(root / "code.py"), "hasDocument": True}, "")
        self.addCleanup(empty.close)
        self.assertEqual((empty.directory / "code.py").read_bytes(), b"")
        (snapshot.directory / "code.py").write_bytes(b"print('new')\r\n")
        proposal = snapshot.proposal()
        self.assertEqual(proposal["files"][0]["base"], "print('unsaved')\r\n")
        self.assertEqual((root / "code.py").read_bytes(), b"print('old')\r\n")
        with self.assertRaises(chatgpt.IntegrationError):
            chatgpt.Snapshot(root, Path(self.temporary.name), {"dirtyPaths": [str(root / "another.py")]}, "")


if __name__ == "__main__":
    unittest.main()
