"""Gitea integration companion using stock Winc v1 commands."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import subprocess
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
        headers = {"Accept": "application/json", "User-Agent": "Winc-Gitea/0.2.0"}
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
    def __init__(self, catalog, client_factory=Client):
        self.catalog = Catalog(catalog)
        self.client_factory = client_factory

    @staticmethod
    def repository_name(value):
        value = value.strip()
        if not re.fullmatch(r"[^/\\\s?#]+/[^/\\\s?#]+", value) or any(part in {".", ".."} for part in value.split("/")):
            raise IntegrationError("Enter an owner/repository name or configure a matching Git origin.")
        return value

    def detect_repository(self):
        try:
            response = subprocess.run(["git", "config", "--get", "remote.origin.url"], capture_output=True, text=True, timeout=5)
            value = response.stdout.strip()
            if response.returncode:
                return ""
            instance = urllib.parse.urlsplit(self.client.base)
            parsed = urllib.parse.urlsplit(value)
            if parsed.scheme in {"https", "ssh"} and parsed.hostname == instance.hostname:
                route = parsed.path.strip("/")
                prefix = instance.path.strip("/")
                if parsed.scheme == "https" and (parsed.port or 443) != (instance.port or 443):
                    return ""
                if parsed.scheme == "https" and prefix:
                    if not route.startswith(prefix + "/"):
                        return ""
                    route = route[len(prefix) + 1:]
            elif not parsed.scheme and ":" in value:
                host, route = value.split(":", 1)
                if host.rsplit("@", 1)[-1] != instance.hostname:
                    return ""
            else:
                return ""
            return self.repository_name(route.removesuffix(".git"))
        except (OSError, subprocess.SubprocessError, ValueError, IntegrationError):
            return ""

    def report(self, title, content):
        output = "# Gitea — " + literal(title) + "\n\nInstance: " + literal(self.client.base) + "\n\n" + content
        if self.client.token:
            output = output.replace(self.client.token, "[redacted]")
        if len(output.encode()) > MAX_MESSAGE:
            raise IntegrationError("The result is too large. Narrow the query or use the browser.")
        return output

    def repo_path(self):
        if not self.repository:
            raise IntegrationError("Enter an owner/repository name in the command dialog.")
        return "/repos/" + "/".join(urllib.parse.quote(part, safe="") for part in self.repository.split("/"))

    @staticmethod
    def label(resource):
        return {"issues": "Issues", "pulls": "Pull requests", "actions": "Workflow runs"}[resource]

    def browser_link(self, label, path):
        return "[" + literal(label) + "](<" + self.client.base + "/" + path + ">)"

    def item_link(self, item, resource):
        index = item.get("number") if resource != "actions" else item.get("index", item.get("run_number", item.get("id")))
        title = item.get("title") or item.get("display_title") or item.get("name") or self.label(resource)
        state = item.get("conclusion") or item.get("state") or item.get("status") or ""
        suffix = {"issues": "issues", "pulls": "pulls", "actions": "actions/runs"}[resource]
        label = ("#" + str(index) + "  " if index is not None else "") + str(title)
        if str(index).isdigit() and self.repository:
            label = self.browser_link(label, urllib.parse.quote(self.repository, safe="/") + "/" + suffix + "/" + str(index))
        else:
            label = literal(label)
        return label + (" · " + literal(state.replace("_", " ").capitalize()) if state else "")

    def item_list(self, rows, resource):
        if not isinstance(rows, list):
            raise IntegrationError("Unexpected response for " + self.label(resource).lower() + ".")
        if not rows:
            return "No " + self.label(resource).lower() + " found.\n"
        return "\n".join("- " + self.item_link(item, resource) for item in rows[:50])

    def resource_list(self, rows, resource):
        if isinstance(rows, dict):
            rows = next((items for items in rows.values() if isinstance(items, list)), [])
        if not isinstance(rows, list) or not rows:
            return "No " + resource + " found.\n"
        lines = []
        for row in rows[:50]:
            if isinstance(row, dict):
                label = row.get("title") or row.get("name") or row.get("full_name") or row.get("login") or row.get("tag_name") or row.get("id")
                status = row.get("state") or row.get("status") or row.get("description")
                if label:
                    lines.append("- " + literal(label) + (" · " + literal(status) if status else ""))
        return "\n".join(lines) or "Open this resource in Gitea for its full details.\n"

    def activity(self):
        path = self.repo_path()
        repo = self.client.request("GET", path)
        result = self.browser_link("Open repository in Gitea", urllib.parse.quote(self.repository, safe="/"))
        if repo.get("default_branch"):
            result += " · " + literal(repo["default_branch"])
        if repo.get("description"):
            result += "\n\n" + literal(repo["description"])
        for kind, endpoint in (("pulls", "pulls"), ("issues", "issues"), ("actions", "actions/runs")):
            result += "\n\n## " + self.label(kind) + "\n\n"
            try:
                rows = self.client.request("GET", path + "/" + endpoint, query={"limit": 6, "page": 1})
                if kind == "actions" and isinstance(rows, dict):
                    rows = rows.get("workflow_runs", rows.get("data", []))
                if kind == "issues" and isinstance(rows, list):
                    rows = [row for row in rows if not row.get("pull_request")]
                result += self.item_list(rows[:6] if isinstance(rows, list) else rows, kind)
            except IntegrationError as error:
                result += literal(error)
        return self.report(self.repository, result)

    def prepare(self, identifier, parameters, body):
        operation, route, query = self.catalog.prepare(identifier, parameters, body)
        if operation["method"] == "GET":
            return self.report(identifier, block(redacted(self.client.request("GET", route, query=query))))
        result = self.client.request(operation["method"], route, query=query, body=body)
        if identifier in {"repoCreatePullRequest", "issueCreateIssue"} and isinstance(result, dict) and result.get("number"):
            kind = "pulls" if identifier == "repoCreatePullRequest" else "issues"
            row = self.item_link(result, kind)
            return self.report("Saved to " + self.repository, row)
        return self.report("Action completed", "Gitea accepted the request.\n")

    def run(self, fields):
        self.client = self.client_factory(fields.get("GITEA_INSTANCE", "https://git.lariza.org"), fields.get("GITEA_TOKEN", ""))
        name = fields.get("PLUGIN_REPOSITORY", "").strip() or fields.get("GITEA_REPOSITORY", "").strip()
        self.repository = self.repository_name(name) if name else self.detect_repository()
        action = fields.get("PLUGIN_ACTION", "home")
        if action == "browse":
            resource = fields.get("PLUGIN_RESOURCE", "activity")
            if resource in {"repositories", "organizations", "notifications", "packages"}:
                action = resource
            elif resource == "activity":
                if self.repository:
                    return self.activity()
                action = "repositories"
        if action == "connection":
            version = self.client.request("GET", "/version")
            version_label = "Server version: " + literal(version.get("version", ""))
            if not self.client.token:
                return self.report("Gitea is reachable", version_label + "\n\n"
                    + "Enter a personal access token in **Settings → Plugins → Gitea Workspace** to check your account.\n\n"
                    + self.browser_link("Manage access tokens in Gitea", "user/settings/applications"))
            user = self.client.request("GET", "/user")
            try:
                token = self.client.request("GET", "/token")
                scopes = ", ".join(token.get("scopes", [])) or "Not reported"
            except IntegrationError:
                scopes = "Unavailable on this instance or with this token"
            return self.report("Connected as " + user.get("login", "Gitea user"),
                               version_label + "\n\nToken scopes: " + literal(scopes))
        if action == "repositories":
            repos = self.client.pages("/user/repos")
            if not isinstance(repos, list):
                raise IntegrationError("Unexpected repository response.")
            rows = []
            for repo in repos:
                full = self.repository_name(repo.get("full_name", ""))
                rows.append("- [" + literal(full) + "](<" + self.client.base + "/" + urllib.parse.quote(full, safe="/") + ">) — " + literal(repo.get("description") or ""))
            return self.report("Repositories", "\n".join(rows) or "No repositories are accessible to this token.")
        if action in {"organizations", "notifications", "packages"}:
            path = {"organizations": "/user/orgs", "notifications": "/notifications"}.get(action)
            if action == "packages":
                user = self.client.request("GET", "/user")
                path = "/packages/" + urllib.parse.quote(user["login"], safe="")
            return self.report(action.title(), self.resource_list(self.client.pages(path), action))
        if action == "repository":
            repo = self.client.request("GET", self.repo_path())
            return self.report(self.repository, block(redacted(repo)))
        if action == "browse":
            resource = fields.get("PLUGIN_RESOURCE", "issues")
            suffixes = {"issues": "issues", "pulls": "pulls", "actions": "actions/runs", "projects": "projects",
                        "releases": "releases", "wiki": "wiki/pages", "branches": "branches", "tags": "tags",
                        "hooks": "hooks", "collaborators": "collaborators", "variables": "actions/variables", "secrets": "actions/secrets",
                        "labels": "labels", "milestones": "milestones"}
            if resource not in suffixes:
                raise IntegrationError("Choose a supported repository resource.")
            rows = self.client.pages(self.repo_path() + "/" + suffixes[resource])
            if resource in {"issues", "pulls", "actions"}:
                return self.report(self.repository + " · " + self.label(resource), self.item_list(rows, resource))
            return self.report(self.repository + " · " + resource.title(), self.resource_list(rows, resource))
        if action == "detail":
            kind = fields.get("PLUGIN_KIND", "issue")
            number = int(fields.get("PLUGIN_NUMBER", "0"))
            if number < 1 or kind not in {"issue", "pull", "run"}:
                raise IntegrationError("Choose a valid kind and a positive number.")
            base = self.repo_path()
            route = base + {"issue": "/issues/", "pull": "/pulls/", "run": "/actions/runs/"}[kind] + str(number)
            item = self.client.request("GET", route)
            content = self.item_link(item, {"issue": "issues", "pull": "pulls", "run": "actions"}[kind])
            if item.get("body"):
                content += "\n\n" + literal(item["body"]) + "\n"
            if kind in {"issue", "pull"}:
                content += "\n## Comments\n" + block(redacted(self.client.pages(base + "/issues/" + str(number) + "/comments")))
            if kind == "pull":
                for part in ("files", "reviews"):
                    content += "\n## " + part.title() + "\n" + block(redacted(self.client.pages(route + "/" + part)))
            if kind == "run":
                content += "\n## Jobs\n" + block(redacted(self.client.pages(route + "/jobs")))
            return self.report(self.repository + " / " + kind + " #" + str(number), content)
        if action == "operations":
            rows = ["| Operation ID | Method | Path |", "| --- | --- | --- |"]
            for identifier, operation in sorted(self.catalog.operations.items()):
                rows.append("| " + literal(identifier) + " | " + operation["method"] + " | " + literal(operation["path"]) + " |")
            return self.report("API catalog", "\n".join(rows) + "\n\nUse **Inspect Gitea API operation schema** to view request fields.")
        if action == "schema":
            identifier = fields.get("PLUGIN_OPERATION", "").strip()
            operation = self.catalog.operations.get(identifier)
            if not operation:
                raise IntegrationError("Unknown operation ID. Use List Gitea API operations.")
            body = next((item.get("schema") for item in operation.get("parameters", []) if item.get("in") == "body"), None)
            definition = self.catalog.schema.get("definitions", {}).get((body or {}).get("$ref", "").removeprefix("#/definitions/"), body)
            return self.report(identifier, block({"method": operation["method"], "path": operation["path"], "parameters": operation.get("parameters", []), "bodySchema": definition}))
        if action == "api":
            body = fields.get("PLUGIN_BODY", "").strip()
            identifier = fields.get("PLUGIN_OPERATION", "").strip()
            operation = self.catalog.operations.get(identifier, {})
            if operation.get("method") != "GET" or body:
                raise IntegrationError("Use a dedicated Gitea command or the Gitea web interface for writes.")
            return self.prepare(identifier, json.loads(fields.get("PLUGIN_PARAMETERS", "{}") or "{}"), None)
        if action in {"create-issue", "create-pull", "comment", "issue-state", "merge", "review"}:
            owner, repo = self.repository_name(self.repository).split("/")
            parameters = {"owner": owner, "repo": repo}
            if not action.startswith("create-"):
                parameters["index"] = int(fields.get("PLUGIN_NUMBER", "0"))
                if parameters["index"] < 1:
                    raise IntegrationError("Enter a positive issue or pull request number.")
            body = {"body": fields.get("PLUGIN_DESCRIPTION", "")}
            if action in {"create-issue", "create-pull"}:
                title = fields.get("PLUGIN_TITLE", "").strip()
                if not title:
                    raise IntegrationError("Enter a title.")
                body["title"] = title
            if action == "create-pull":
                body.update(head=fields["PLUGIN_HEAD"], base=fields["PLUGIN_BASE"])
            if action == "comment" and not body["body"].strip():
                raise IntegrationError("Enter a comment.")
            if action == "issue-state":
                body = {"state": fields["PLUGIN_STATE"]}
            if action == "review":
                body["event"] = fields["PLUGIN_REVIEW"]
            if action == "merge":
                body = {"do": fields["PLUGIN_MERGE"]}
            if action == "merge":
                pull = self.client.request("GET", self.repo_path() + "/pulls/" + str(parameters["index"]))
                head = pull.get("head", {}).get("sha")
                if not head or (body.get("head_commit_id") and body["head_commit_id"] != head):
                    raise IntegrationError("Cannot pin this merge to the current head. Refresh the pull request.")
                body["head_commit_id"] = head
            identifier = {"create-issue": "issueCreateIssue", "create-pull": "repoCreatePullRequest",
                          "comment": "issueCreateComment", "issue-state": "issueEditIssue",
                          "merge": "repoMergePullRequest", "review": "repoCreatePullReview"}[action]
            return self.prepare(identifier, parameters, body)
        raise IntegrationError("Unsupported Gitea action.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--catalog", default=str(Path(__file__).with_name("api.json")))
    parser.add_argument("--check", action="store_true")
    arguments = parser.parse_args()
    if arguments.check:
        print(json.dumps({"winc": "upstream-v1", "operations": len(Catalog(arguments.catalog).operations)}))
        return 0
    if not arguments.run:
        parser.error("Use --run from Winc or --check for diagnostics.")
    os.umask(0o077)
    try:
        print(Gitea(arguments.catalog).run(os.environ), end="\n")
        return 0
    except (IntegrationError, ValueError, OSError, KeyError, TypeError) as error:
        message = str(error)
        token = os.environ.get("GITEA_TOKEN", "")
        if token:
            message = message.replace(token, "[redacted]")
        print("Gitea: " + message + "\nIf a write failed after submission, check its server outcome before preparing another request.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
