# Gitea Workspace

`reynold.gitea` adds a persistent native Gitea tab to the Reynold Winc fork.
Source: [reynold-lariza/winc-plugins](https://github.com/reynold-lariza/winc-plugins/tree/main/plugins/gitea).

## Requirements

- The Reynold Winc build with `output: integration` support. Upstream Winc v1 does not implement
  that output target; a matching version number alone is not sufficient.
- Python 3.10 or later: `python3` on macOS/Linux, `python` on Windows.
- Network access to the configured HTTPS Gitea instance.

The companion uses only the Python standard library. No dependencies are downloaded at startup.

## Setup

1. Build/install [the Winc fork](https://github.com/reynold-lariza/Winc).
2. Use Settings → Plugins → Add Plugin to select this repository, this folder, or its packaged ZIP.
3. Enable Gitea Workspace and approve its Python script invocation.
4. Set the instance URL, initially `https://git.lariza.org`.
5. Create a personal access token in Gitea Settings → Applications and enter it in the plugin's
   Access Token setting. Winc stores it in the system credential store.
6. Run Open Gitea Workspace and then Test connection.

Use a personal account with only the scopes needed for the features you intend to use. Normal
development does not require administrator access. The plugin never creates or obtains your token
from another application. Git authentication remains managed by your ordinary Git credentials.

## Available workspace

The native tab lists accessible repositories and notifications. Selecting a repository exposes
issues, pull requests, Actions, projects, releases, wiki, branches, tags, hooks, collaborators,
variables and secret metadata. API Operations lists all 537 operations from the pinned Lariza
schema with inspectable parameter/body definitions. Run Gitea API operation accepts an exact
operation ID and typed JSON parameters. The daily actions provide separate commands for creating
issues/pull requests, commenting, updating issues, submitting reviews and merging pull requests.
Their editable JSON templates expose the instance's fields. Merge previews pin the current head
commit so a newly pushed commit cannot silently enter an already-reviewed merge request.

Read operations run immediately. Mutating operations first display the method, exact instance,
path, parameters and a redacted body. Confirming requires Winc's native confirmation dialog. A
pending action expires after five minutes, is single-use, and is invalidated when the account or
selected repository changes. Unknown
write outcomes are not retried automatically.

Example read:

```text
Operation: repoGet
Parameters: {"owner":"your-owner","repo":"your-repository"}
Body: leave empty
```

Request body input is masked and not remembered. Existing secret values cannot be read back from
Gitea. Non-JSON operations, package-specific uploads and browser-only account controls currently
require the appropriate browser or package tool. Schema coverage is not a claim of administrator
authority or polished native forms for every endpoint; remaining milestones are recorded in
`docs/plans/gitea-plugin.md`.

## Development

```sh
python3 plugins/gitea/gitea.py --check
winc plugin check plugins/gitea
winc plugin pack plugins/gitea -o gitea.zip
python3 -m unittest discover -s tests
```

`api.json` contains public endpoint metadata and definitions, not private repository data. The
manifest explicitly references both the helper and catalog so Winc's selective packer includes
them. The transport is bounded JSONL on private inherited stdio; stderr is not a credential log.
Sessions are scoped to the Winc window and workspace. SSH/WSL workspaces are not enabled yet.
Changing integration settings or closing its tab stops the session. Live personal-token onboarding
and write workflows still need acceptance testing with a disposable Gitea repository.
