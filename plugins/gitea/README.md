# Gitea Workspace

Open repository activity, issues, pull requests and workflow runs from Winc. Gitea Workspace 0.2.0 uses Winc's v1 plugin API and supports the stock Winc 0.3.978 and the Reynold fork.

## Setup

1. In **Settings → Plugins → Add Plugin**, add `https://github.com/reynold-lariza/winc-plugins.git` and select **Gitea Workspace**. You can also install the plugin folder or ZIP.
2. Enable the plugin and approve its Python script. It needs Python 3.10 or later on the editor's PATH.
3. Set the HTTPS instance in the plugin settings. The default is `https://git.lariza.org`. Create a personal access token under **Settings → Applications** on your Gitea instance and paste it into **Personal access token** in Winc. Winc uses its credential store. Grant the scopes needed for the features you use.
4. In a local Winc project, run **Gitea: Workspace** from the command palette and choose **Test connection**. Alternatively, run **Gitea: Test connection** from the command palette. The report shows the server version and, when authenticated, the account and available scope information.

## Daily use

- Open **Gitea: Workspace** from the command palette or choose **Gitea** on the toolbar. Select **Overview** for recent pull requests, issues and Actions runs. Winc uses an explicit repository, the saved default, or the current Git origin if it matches the configured instance. Without a repository, Overview opens **My repositories**.
- Choose **Issues**, **Pull requests** or **Workflow runs** for a focused list. Open a linked item in Gitea or use **Gitea: Open issue, pull request or run** from the command palette to read the details in Winc.
- Use the project context menu or command palette to create an issue. Palette commands also provide forms for creating a pull request, commenting, updating an issue, reviewing a pull request and merging. Write forms require an explicit target repository and Winc confirmation. Merge requests include the observed head commit. A failed or ambiguous write is not automatically retried.
- The toolbar also offers notifications, organizations, projects, releases, wiki pages, packages, branches, tags, labels, milestones, hooks, collaborators, variables and secret metadata. Availability depends on the instance, account and token.
- **Gitea: List API operations** lists 537 operations from the bundled schema. **Gitea: Run API read** accepts an operation ID and JSON parameters for GET requests. Use the Gitea web UI or package tooling for uploads, downloads that are not JSON, and administration without a dedicated form.

Reports open as Markdown documents in the editor. Use Winc's Markdown preview for formatted lists and links. Git transport credentials are managed by Git. The plugin needs access to the configured Gitea instance and runs in local workspaces.

## Development

```sh
python3 plugins/gitea/gitea.py --check
winc plugin check plugins/gitea
python3 -m unittest discover -s tests
python3 scripts/package_integrations.py
```

`api.json` includes public endpoint metadata and definitions. It is included in the package with the Python standard-library helper.
