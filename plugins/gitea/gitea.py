"""Gitea integration companion using the Winc native JSONL protocol."""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MAX_RESPONSE = 8 * 1024 * 1024
MAX_MESSAGE = 4 * 1024 * 1024
SENSITIVE = re.compile(r"password|secret|token|authorization|private_key", re.I)


class IntegrationError(Exception):
    pass


def literal(value):
    return re.sub(r"([\\`*_{}\[\]()<>#!|])", r"\\\1", str(value).replace("\n", " "))[:1000]


def block(value):
    content = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
    fence = "`" * max(3, max((len(match[0]) + 1 for match in re.finditer(r"`+", content)), default=3))
    return f"\n{fence}\n{content}\n{fence}\n"


def redacted(value):
    if isinstance(value, dict):
        return {key: "[redacted]" if SENSITIVE.search(key) else redacted(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redacted(item) for item in value]
    return value


class SameOriginRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, target):
        if urllib.parse.urlsplit(request.full_url)[:2] != urllib.parse.urlsplit(target)[:2]:
            raise IntegrationError("Cross-origin redirect refused. Open the destination in your browser.")
        if request.get_method() not in {"GET", "HEAD"}:
            raise IntegrationError("Redirected write refused. Verify its outcome in Gitea before preparing another request.")
        return super().redirect_request(request, response, code, message, headers, target)


class Client:
    def __init__(self, base, token, *, allow_local_http=False):
        parsed = urllib.parse.urlsplit(base.strip().rstrip("/"))
        if parsed.username or parsed.password or parsed.query or parsed.fragment or not parsed.hostname:
            raise IntegrationError("Use an instance URL without credentials, a query, or a fragment.")
        local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if parsed.scheme != "https" and not (allow_local_http and local and parsed.scheme == "http"):
            raise IntegrationError("The Gitea instance must use HTTPS.")
        if any(character in token for character in "\r\n\x00"):
            raise IntegrationError("Invalid access token.")
        self.base = urllib.parse.urlunsplit(parsed)
        self.token = token
        self.opener = urllib.request.build_opener(SameOriginRedirect())

    def request(self, method, path, *, query=None, body=None):
        if not path.startswith("/") or "?" in path or "#" in path or "\\" in path:
            raise IntegrationError("Invalid API path.")
        if any(urllib.parse.unquote(part) in {".", ".."} for part in path.split("/")):
            raise IntegrationError("API paths cannot contain dot segments.")
        url = self.base + "/api/v1" + path
        if query:
            url += "?" + urllib.parse.urlencode(query, doseq=True)
        headers = {"Accept": "application/json", "User-Agent": "Winc-Gitea/0.1.0"}
        if self.token:
            headers["Authorization"] = "token " + self.token
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            if len(data) > MAX_MESSAGE // 2:
                raise IntegrationError("The request body is too large.")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=25) as response:
                content = response.read(MAX_RESPONSE + 1)
                content_type = response.headers.get_content_type()
        except urllib.error.HTTPError as error:
            code = error.code
            error.close()
            reasons = {
                401: "Authentication failed. Check or replace the access token.",
                403: "Permission denied. Check token scopes, repository role, and instance policy.",
                404: "The target is absent, private, or this API feature is unavailable.",
                409: "The server state changed. Refresh before retrying.",
                422: "The server rejected the request fields. Review the operation schema.",
                429: "The instance is rate limiting requests. Wait before retrying.",
            }
            raise IntegrationError(reasons.get(code, f"Gitea returned HTTP {code}.")) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise IntegrationError("Cannot reach Gitea. Check the network, gateway, certificate, and instance URL.") from None
        if len(content) > MAX_RESPONSE:
            raise IntegrationError("The response exceeds the integration limit. Download it in the browser.")
        if not content:
            return None
        if content_type in {"text/html", "application/xhtml+xml"}:
            raise IntegrationError("A gateway login page was returned instead of Gitea API data.")
        try:
            return json.loads(content)
        except (UnicodeError, ValueError):
            raise IntegrationError("This operation returns a file or non-JSON data. Open it in the browser.") from None

    def pages(self, path, *, query=None):
        results = []
        for page in range(1, 201):
            response = self.request("GET", path, query={**(query or {}), "limit": 50, "page": page})
            values = response
            if isinstance(response, dict):
                values = next((response[key] for key in ("data", "workflow_runs", "jobs", "artifacts", "repositories") if isinstance(response.get(key), list)), None)
            if not isinstance(values, list):
                return response
            results.extend(values)
            if len(values) < 50:
                return results
        raise IntegrationError("More than 10,000 results. Narrow the query before continuing.")


class Catalog:
    def __init__(self, path):
        self.schema = json.loads(Path(path).read_text(encoding="utf-8"))
        self.operations = {}
        for route, methods in self.schema["paths"].items():
            for method, operation in methods.items():
                if isinstance(operation, dict) and operation.get("operationId"):
                    self.operations[operation["operationId"]] = {**operation, "method": method.upper(), "path": route}

    def prepare(self, identifier, parameters, body):
        operation = self.operations.get(identifier)
        if operation is None:
            raise IntegrationError("Unknown operation. Use API Operations to find an exact operation ID.")
        if not isinstance(parameters, dict):
            raise IntegrationError("Parameters must be a JSON object.")
        if any(item.get("in") == "formData" for item in operation.get("parameters", [])):
            raise IntegrationError("This operation requires a file or multipart upload. Use the browser or a package tool.")
        route = operation["path"]
        query = {}
        declared = {item["name"]: item for item in operation.get("parameters", []) if item.get("in") in {"path", "query"}}
        unknown = parameters.keys() - declared.keys()
        if unknown:
            raise IntegrationError("Unknown parameter: " + ", ".join(sorted(unknown)))
        for name, item in declared.items():
            if name not in parameters:
                if item.get("required"):
                    raise IntegrationError("Missing required parameter: " + name)
                continue
            value = parameters[name]
            kind = item.get("type")
            if kind == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
                raise IntegrationError(name + " must be an integer.")
            if kind == "boolean" and not isinstance(value, bool):
                raise IntegrationError(name + " must be a boolean.")
            if kind == "string" and not isinstance(value, str):
                raise IntegrationError(name + " must be a string.")
            if "enum" in item and value not in item["enum"]:
                raise IntegrationError(name + " has an unsupported value.")
            if item["in"] == "path":
                if str(value) in {".", ".."}:
                    raise IntegrationError("Path parameters cannot be dot segments.")
                route = route.replace("{" + name + "}", urllib.parse.quote(str(value), safe=""))
            else:
                query[name] = str(value).lower() if isinstance(value, bool) else value
        if re.search(r"\{[^}]+\}", route):
            raise IntegrationError("A required path parameter is missing.")
        body_parameter = next((item for item in operation.get("parameters", []) if item.get("in") == "body"), None)
        if body_parameter and body_parameter.get("required") and body is None:
            raise IntegrationError("This operation requires a JSON request body.")
        if body is not None and body_parameter:
            self.validate(body, body_parameter.get("schema", {}))
        if operation["method"] == "GET" and body is not None:
            raise IntegrationError("GET operations do not accept a request body here.")
        return operation, route, query

    def validate(self, value, schema, depth=0):
        if depth > 30:
            raise IntegrationError("The request body is nested too deeply.")
        if "$ref" in schema:
            name = schema["$ref"].removeprefix("#/definitions/")
            schema = self.schema.get("definitions", {}).get(name, {})
        kind = schema.get("type")
        if value is None:
            return
        matches = {"object": isinstance(value, dict), "array": isinstance(value, list), "string": isinstance(value, str), "boolean": isinstance(value, bool), "integer": isinstance(value, int) and not isinstance(value, bool), "number": isinstance(value, (int, float)) and not isinstance(value, bool)}
        if kind in matches and not matches[kind]:
            raise IntegrationError("Request body type mismatch: expected " + kind)
        if "enum" in schema and value not in schema["enum"]:
            raise IntegrationError("Unsupported request body enum value.")
        if isinstance(value, dict):
            for name in schema.get("required", []):
                if name not in value:
                    raise IntegrationError("Missing request body field: " + name)
            for name, item in value.items():
                if name in schema.get("properties", {}):
                    self.validate(item, schema["properties"][name], depth + 1)
        if isinstance(value, list):
            for item in value:
                self.validate(item, schema.get("items", {}), depth + 1)


class Gitea:
    plugin = "reynold.gitea"

    def __init__(self, catalog, emit=None, client_factory=Client):
        self.catalog = Catalog(catalog)
        self.emit = emit or self.write
        self.client_factory = client_factory
        self.client = None
        self.identity = None
        self.repository = ""
        self.pending = {}
        self.lock = threading.Lock()

    @staticmethod
    def write(message):
        data = json.dumps(message, ensure_ascii=False)
        if len(data.encode()) > MAX_MESSAGE:
            data = json.dumps({"type": "view", "markdown": "Response too large. Narrow the query."})
        print(data, flush=True)

    def link(self, label, action):
        return f"[{literal(label)}](winc-integration:{self.plugin}/{action})"

    def view(self, title, content):
        navigation = " · ".join(self.link(label, action) for label, action in [
            ("Home", "home"), ("Repositories", "repositories"), ("Notifications", "notifications"),
            ("Organizations", "organizations"), ("Packages", "packages"),
            ("API operations", "operations"), ("Run operation", "command:api"),
        ])
        self.emit({"type": "view", "markdown": f"# Gitea — {literal(title)}\n\n{navigation}\n\n{content}"})

    def configure(self, fields):
        if not fields:
            return
        base = fields.get("GITEA_INSTANCE", "https://git.lariza.org")
        token = fields.get("GITEA_TOKEN", "")
        identity = (base, token)
        if identity != self.identity:
            self.client = self.client_factory(base, token)
            self.identity = identity
            self.pending.clear()
            self.repository = ""

    def action(self, message):
        with self.lock:
            try:
                if message.get("protocol") != 1 or message.get("method") != "integration/action":
                    raise IntegrationError("Unsupported integration protocol.")
                fields = message.get("fields", {})
                self.configure(fields)
                if self.client is None:
                    raise IntegrationError("Configure the instance and access token in Winc plugin settings.")
                action = message.get("action") or fields.get("PLUGIN_ACTION", "home")
                self.dispatch(action, fields)
            except (IntegrationError, ValueError, TypeError, KeyError) as error:
                description = str(error)
                if self.client and self.client.token:
                    description = description.replace(self.client.token, "[redacted]")
                self.view("Unable to complete action", literal(description))

    def dispatch(self, action, fields):
        if action == "home":
            self.view("Workspace", "Use Repositories to select a project, or open a typed operation.\n\n"
                + self.link("Test connection", "connection") + " · " + self.link("Select repository", "command:repository")
                + f"\n\nInstance: {literal(self.client.base)}\n\n"
                + f"[Create or manage a token]({self.client.base}/user/settings/applications)\n\n"
                + "The access token stays in Winc's OS credential store. Git uses your normal Git credentials. "
                + "Mutating API operations require a separate preview and confirmation.")
        elif action == "connection":
            version = self.client.request("GET", "/version")
            user = self.client.request("GET", "/user")
            token = self.client.request("GET", "/token")
            self.view("Connection", block({"instance": self.client.base, "version": version, "account": {key: user.get(key) for key in ("login", "is_admin")}, "scopes": token.get("scopes", [])}))
        elif action == "repositories":
            repos = self.client.pages("/user/repos")
            if not isinstance(repos, list):
                raise IntegrationError("Unexpected repository response.")
            rows = [self.link(repo.get("full_name", repo.get("name", "Repository")), "repository/" + urllib.parse.quote(repo.get("full_name", ""), safe="")) for repo in repos]
            self.view("Repositories", "\n\n".join(rows) or "No repositories are accessible to this account.")
        elif action.startswith("repository/") or action == "repository":
            name = urllib.parse.unquote(action.partition("/")[2]) if "/" in action else fields.get("PLUGIN_REPOSITORY", "")
            if not re.fullmatch(r"[^/\s?#]+/[^/\s?#]+", name):
                raise IntegrationError("Use an owner/repository name.")
            self.repository = name
            self.pending.clear()
            self.repository_view()
        elif re.fullmatch(r"(?:issue|pull|run)/[0-9]+", action):
            self.detail(*action.split("/"))
        elif action.startswith("operation/"):
            identifier = action.partition("/")[2]
            operation = self.catalog.operations.get(identifier)
            if not operation:
                raise IntegrationError("Unknown API operation.")
            body = next((item.get("schema") for item in operation.get("parameters", []) if item.get("in") == "body"), None)
            definition = self.catalog.schema.get("definitions", {}).get((body or {}).get("$ref", "").removeprefix("#/definitions/"), body)
            self.view(identifier, literal(operation.get("summary", "")) + block({"method": operation["method"], "path": operation["path"], "parameters": operation.get("parameters", []), "bodySchema": definition}) + "\n" + self.link("Run operation", "command:api"))
        elif action in {"issues", "pulls", "actions", "projects", "releases", "wiki", "branches", "tags", "hooks", "collaborators", "variables", "secrets"}:
            self.repository_list(action)
        elif action == "notifications":
            self.view("Notifications", block(redacted(self.client.pages("/notifications"))))
        elif action == "organizations":
            self.view("Organizations", block(redacted(self.client.pages("/user/orgs"))))
        elif action == "packages":
            user = self.client.request("GET", "/user")
            self.view("Packages", block(redacted(self.client.pages("/packages/" + urllib.parse.quote(user["login"], safe="")))))
        elif action == "operations":
            grouped = {}
            for identifier, operation in self.catalog.operations.items():
                grouped.setdefault(operation.get("tags", ["other"])[0], []).append(identifier)
            content = f"{len(self.catalog.operations)} operations from the pinned instance schema. "
            content += "Run operation accepts an exact ID, JSON parameters, and an optional JSON body.\n\n"
            content += "\n\n".join("## " + literal(group) + "\n\n" + "\n\n".join(self.link(name, "operation/" + name) for name in sorted(names)) for group, names in sorted(grouped.items()))
            self.view("API Operations", content)
        elif action == "api":
            identifier = fields.get("PLUGIN_OPERATION", "").strip()
            parameters = json.loads(fields.get("PLUGIN_PARAMETERS", "{}") or "{}")
            raw = fields.get("PLUGIN_BODY", "").strip()
            body = json.loads(raw) if raw else None
            operation, route, query = self.catalog.prepare(identifier, parameters, body)
            if operation["method"] == "GET":
                self.view(identifier, block(redacted(self.client.request("GET", route, query=query, body=body))))
            else:
                self.prepare_write(identifier, operation["method"], route, query, body)
        elif action in {"create-issue", "create-pull", "comment", "issue-state", "merge", "review"}:
            if not self.repository:
                raise IntegrationError("Select a repository first.")
            owner, repo = self.repository.split("/")
            parameters = {"owner": owner, "repo": repo}
            if action in {"comment", "issue-state", "merge", "review"}:
                parameters["index"] = int(fields.get("PLUGIN_NUMBER", "0"))
                if parameters["index"] < 1:
                    raise IntegrationError("Enter a positive issue or pull request number.")
            body = json.loads(fields.get("PLUGIN_CONTENT", "{}"))
            if action == "merge" and isinstance(body, dict):
                pull = self.client.request("GET", self.repository_path() + "/pulls/" + str(parameters["index"]))
                head = pull.get("head", {}).get("sha")
                if not head:
                    raise IntegrationError("Cannot determine the current pull request head. Refresh before merging.")
                if body.get("head_commit_id") and body["head_commit_id"] != head:
                    raise IntegrationError("The pull request head changed. Refresh before merging.")
                body["head_commit_id"] = head
            identifiers = {"create-issue": "issueCreateIssue", "create-pull": "repoCreatePullRequest", "comment": "issueCreateComment", "issue-state": "issueEditIssue", "merge": "repoMergePullRequest", "review": "repoCreatePullReview"}
            identifier = identifiers[action]
            operation, route, query = self.catalog.prepare(identifier, parameters, body)
            self.prepare_write(identifier, operation["method"], route, query, body)
        elif action.startswith("confirmed:"):
            identifier_nonce = action.partition(":")[2]
            pending = self.pending.pop(identifier_nonce, None)
            if pending is None or pending[0] != self.identity:
                raise IntegrationError("The action expired or the account changed. Prepare it again.")
            _, identifier, method, route, query, body, expiry = pending
            if time.monotonic() > expiry:
                raise IntegrationError("The preview expired. Prepare and review the action again.")
            result = self.client.request(method, route, query=query, body=body)
            self.view(identifier, "Action completed.\n" + block(redacted(result)))
        elif action.startswith("cancel:"):
            self.pending.pop(action.partition(":")[2], None)
            self.view("Cancelled", "The pending action was discarded.")
        else:
            raise IntegrationError("Unsupported action.")

    def prepare_write(self, identifier, method, route, query, body):
        nonce = secrets.token_hex(16)
        self.pending.clear()
        self.pending[nonce] = (self.identity, identifier, method, route, query, body, time.monotonic() + 300)
        preview = {"operation": identifier, "instance": self.client.base, "method": method, "path": route, "parameters": query, "body": redacted(body)}
        self.view("Confirm API action", block(preview) + "\n" + self.link("Confirm this exact action", "confirm:" + nonce) + " · " + self.link("Cancel", "cancel:" + nonce))

    def repository_path(self):
        if not self.repository:
            raise IntegrationError("Select a repository first.")
        return "/repos/" + "/".join(urllib.parse.quote(part, safe="") for part in self.repository.split("/"))

    def detail(self, kind, number):
        base = self.repository_path()
        if kind == "run":
            route = base + "/actions/runs/" + number
            content = block(redacted(self.client.request("GET", route)))
            content += "\n## Jobs\n" + block(redacted(self.client.pages(route + "/jobs")))
        else:
            route = base + ("/pulls/" if kind == "pull" else "/issues/") + number
            item = self.client.request("GET", route)
            content = "## " + literal(item.get("title", "")) + "\n\n" + block(item.get("body") or "")
            content += block({key: item.get(key) for key in ("number", "state", "user", "assignees", "labels", "milestone", "mergeable", "merged") if key in item})
            content += "\n## Comments\n" + block(self.client.pages(base + "/issues/" + number + "/comments"))
            content += "\n" + self.link("Comment", "command:comment") + " · " + self.link("Update issue", "command:issue-state")
            if kind == "pull":
                for suffix in ("files", "reviews"):
                    content += "\n## " + suffix.title() + "\n" + block(redacted(self.client.pages(route + "/" + suffix)))
                content += "\n" + self.link("Submit review", "command:review") + " · " + self.link("Merge pull request", "command:merge")
        self.view(self.repository + " / " + kind + " #" + number, content)

    def repository_view(self):
        path = "/repos/" + "/".join(urllib.parse.quote(part, safe="") for part in self.repository.split("/"))
        repo = self.client.request("GET", path)
        actions = ["issues", "pulls", "actions", "projects", "releases", "wiki", "branches", "tags", "hooks", "collaborators", "variables", "secrets"]
        content = " · ".join(self.link(action.title(), action) for action in actions)
        content += "\n\n" + self.link("Create issue", "command:create-issue") + " · " + self.link("Create pull request", "command:create-pull")
        content += "\n\n" + literal(repo.get("description") or "")
        content += block({key: repo.get(key) for key in ("full_name", "default_branch", "private", "archived", "permissions", "ssh_url", "clone_url")})
        content += f"\n[Open repository]({self.client.base}/{urllib.parse.quote(self.repository, safe='/')})"
        self.view(self.repository, content)

    def repository_list(self, action):
        if not self.repository:
            raise IntegrationError("Select a repository first.")
        suffix = {"actions": "actions/runs", "wiki": "wiki/pages", "variables": "actions/variables", "secrets": "actions/secrets"}.get(action, action)
        route = "/repos/" + "/".join(urllib.parse.quote(part, safe="") for part in self.repository.split("/")) + "/" + suffix
        response = self.client.pages(route)
        if isinstance(response, list) and action in {"issues", "pulls", "actions"}:
            kind = {"issues": "issue", "pulls": "pull", "actions": "run"}[action]
            content = "\n\n".join(self.link("#" + str(item.get("number", item.get("id", ""))) + " " + str(item.get("title", item.get("display_title", item.get("name", "Run")))) + " — " + str(item.get("state", item.get("status", ""))), kind + "/" + str(item.get("number") if kind != "run" else item.get("id"))) for item in response) or "No entries."
        else:
            content = block(redacted(response))
        self.view(self.repository + " / " + action, self.link("Repository", "repository/" + urllib.parse.quote(self.repository, safe="")) + "\n\n" + content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--service", action="store_true")
    parser.add_argument("--catalog", default=str(Path(__file__).with_name("api.json")))
    parser.add_argument("--check", action="store_true")
    arguments = parser.parse_args()
    if arguments.check:
        print(json.dumps({"protocol": 1, "operations": len(Catalog(arguments.catalog).operations)}))
        return 0
    if not arguments.service:
        parser.error("Use --service from the Winc integration host, or --check for diagnostics.")
    service = Gitea(arguments.catalog)
    for raw in iter(lambda: sys.stdin.buffer.readline(MAX_MESSAGE + 1), b""):
        if len(raw) > MAX_MESSAGE or not raw.endswith(b"\n"):
            return 2
        try:
            message = json.loads(raw)
            if not isinstance(message, dict):
                return 2
            service.action(message)
        except (ValueError, UnicodeError):
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
