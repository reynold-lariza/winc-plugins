# Integration implementation

The plugins share Python packaging and Winc manifest conventions. They use different interfaces because their workflows have different lifetimes.

| Plugin | Host | Interaction | Transport |
| --- | --- | --- | --- |
| [Gitea Workspace](../plugins/gitea/README.md) | Stock Winc 0.3.978 or the Reynold fork | Toolbar dialog, repository activity reports, typed issue and pull request forms | One-shot Python processes and Gitea HTTPS REST |
| [ChatGPT Coding Assistant](../plugins/chatgpt/README.md) | [Reynold Winc fork](https://github.com/reynold-lariza/Winc/tree/dev) with the assistant pane | Independent right dock, fixed composer, model and reasoning options, slash commands, streamed output and editor diff review | Persistent private JSONL to a Python companion and the official Codex app-server |

## Gitea

Gitea credentials come from Winc's secret settings. The helper rejects redirects and validates its repository and API parameters. Winc prompts before supported mutations. The helper sends one request and pins the pull request head on merge. The 537-operation schema catalog is searchable. Arbitrary endpoint execution is limited to GET; dedicated forms cover the common write actions.

## ChatGPT

ChatGPT authentication follows the official browser or device login using a dedicated Codex profile. Conversation history is scoped to the account and project. Ask uses read-only coding execution. Edit tasks run against isolated snapshots. The [integration protocol](INTEGRATION-PROTOCOL.md) owns bounded process transport, native actions and reviewed changes. Winc checks destination paths, current content and window ownership before applying unsaved buffer edits.

## Validation

Run `python3 -m unittest discover -s tests` for protocol, authentication, transport and Gitea fixture coverage. Use the stock CLI for `winc plugin check plugins/gitea` and the fork CLI for `winc plugin check plugins/chatgpt`. Run `python3 scripts/package_integrations.py` to create versioned ZIPs and checksums. The Winc fork tests the native pane against a subprocess fixture, including selection submission, diff review and applying changes to an unsaved buffer.

The [original plans](plans/README.md) describe the broader roadmap. Full Gitea administration, inline completions, remote workspaces and deletion/rename application remain outside the current implementation.
