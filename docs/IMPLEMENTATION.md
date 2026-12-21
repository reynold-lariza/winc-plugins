# Integration implementation — 0.1.0 preview

The Gitea and ChatGPT plugins have working initial implementations under `plugins/gitea` and
`plugins/chatgpt`. They require the integration host in `reynold-lariza/Winc` on `dev`. This is an
initial preview, with the broader feature plans retained as a roadmap. It is not full feature
parity with Gitea's web application or the VS Code Codex extension.

## Delivered

| Component | Implemented behavior |
| --- | --- |
| Winc host | Persistent local JSONL sessions, bounded queues/messages, native Markdown reading tabs, internal action routing, native confirmation, secret masking, process-group teardown and invalidation on workspace/plugin/settings changes |
| Editor bridge | Review before/after text, reject path traversal/symlinks, check all destination bases before editing, reject stale buffers/disk state/other-window ownership, apply text to unsaved undoable buffers |
| Gitea connection | Configurable HTTPS instance, OS-stored personal token, account/version/scope diagnostics, pagination, cross-origin redirect refusal and actionable API errors |
| Gitea daily workflows | Repositories, issue/PR lists and details, comments, PR files/reviews, Actions runs/jobs, issue/PR creation, issue updates, comments/reviews and head-pinned merge previews |
| Gitea extended access | Projects/releases/wiki/branches/tags/hooks/collaborators/variables/secret metadata; organization/package lists; inspectable catalog of 537 advertised operations and schema-checked JSON requests |
| Gitea mutations | Single-use preview bound to instance/account/target/body, five-minute expiry, native confirmation, no automatic write retries |
| ChatGPT authentication | Official Codex managed browser/device-code login, cancellation, account status, dedicated profile, OS-keyring credential policy, logout and no API-key fallback |
| Coding assistant | Streaming answers, explicit selected-code explanation, read-only questions, models/usage, interruption, native one-use approvals and rejection of unsupported privileged requests |
| Edit tasks | Bounded isolated Git snapshots with credential/binary/symlink exclusions, active unsaved-file overlay, proposal review, stale-base rejection, unsaved editor application and explicit discard |
| Conversation history | Private account/project-scoped index of plugin-created read-only conversations; resume without enumerating unrelated CLI/IDE threads |
| Packaging | Fork-specific schema, narrow Python script process declarations, localized manifest identity, SVG icons, licenses and native Winc check/pack support |

Daily Gitea write forms currently use editable JSON templates. Several extended resource views show
structured JSON. The operation catalog includes endpoints requiring uploads or non-JSON downloads;
those intentionally direct users to a browser/package tool. A catalog entry is not proof that the
signed-in user has the role or token scope needed for that endpoint.

## Architecture decision

The original plans proposed Rust companions, a v2 manifest and richer sidebar primitives. The
preview uses a small Rust transport/editor bridge plus Python standard-library companions and a
fork-specific `output: integration` target in the existing v1 manifest. This keeps ordinary v1
plugins working and gives both services persistent native tabs without introducing a web renderer
or a third-party dependency tree. The new target fails validation in incompatible upstream builds.

Service logic stays in this plugin repository. Winc owns document edits and native confirmations;
plugins never receive a generic editor command or arbitrary host-file write RPC. Python invokes
the official Codex app-server for AI, and Gitea uses HTTPS REST. Both services use private inherited
stdio, not a localhost HTTP listener. A plugin is a trusted local program after the user grants its
process permission; message framing and path checks do not turn it into an OS sandbox.

## Install and build

Build the Winc fork's `dev` branch with `cargo build --release -p winc`, or use a fork build that
contains the integration host. The upstream application with the same numeric version is insufficient.

In Winc, use Settings → Plugins → Add Plugin with
`https://github.com/reynold-lariza/winc-plugins.git`. Select the two new plugins from the list,
enable them, and grant their Python script invocation. Folder/ZIP installation also works.

Set Gitea's token through Winc's secret setting. Install the official Codex CLI separately, set
its executable if necessary, then use the ChatGPT plugin's browser or device sign-in. The plugin
never asks for a ChatGPT API token or copies the current desktop/CLI session's credentials.

To create installable ZIPs with the fork binary:

```sh
winc plugin check plugins/gitea
winc plugin check plugins/chatgpt
winc plugin pack plugins/gitea -o gitea-0.1.0.zip
winc plugin pack plugins/chatgpt -o chatgpt-0.1.0.zip
```

## Validation and acceptance boundary

Local validation on macOS includes the Winc build, full workspace tests, focused native integration
and editor proposal tests, manifest validation, native check/pack, Python regression tests, a real
local HTTP fixture and real stdio fixture. A dedicated signed-out profile successfully initialized
the installed official `codex-cli 0.179.0` and answered `account/read`. No model was invoked.

The final full project gate passed 1,183 tests with 18 existing ignored tests. The plugin suite
passed 20 tests and the repository validator accepted all 43 plugins. Both native packs and the
deterministic CI ZIPs passed Winc's actual manifest checker after extraction. The Gitea helper also
read the live public HTTPS `/version` endpoint successfully without a token (`28.5.0`).

The Validate plugins workflow publishes both ZIPs and SHA256 checksums as the
`winc-integration-previews` artifact after its platform checks pass. Locally, run
`python3 scripts/package_integrations.py` to build equivalent source packages in `dist/`.

The Python suite covers both login variants, API-key refusal, account/project history separation,
approval single use, stop acknowledgement, reconnection, empty unsaved overlays, CRLF preservation,
snapshot exclusions, Gitea pagination/redirect restrictions, typed operations and expiring mutations.
Winc tests cover process teardown, traversal/symlink rejection, multi-file stale-base rejection,
unsaved editor application and a live helper's native tab. CI runs Python checks on macOS, Linux and
Windows; Winc's existing CI checks the native host across its platform matrix.

Still unverified: personal-token onboarding against the real account, writes in a disposable Gitea
repository, completed OAuth/device sign-in, live ChatGPT streaming and agent tasks, OS-keyring behavior
on Linux/Windows, and interactive UX across all three platforms. Do not interpret mocked protocol
tests as successful live account acceptance.

## Remaining roadmap

- Rich issue/PR forms, anchored review comments, repository search, branch/checkout workflows and
  native Git handoffs with dirty-tree handling.
- Actions log/archive handling, artifacts, full project-board interaction, wiki editing, release
  asset/package uploads and dedicated permission-gated administration.
- Capability negotiation, typed service SDKs, richer panel layouts and complete localization.
- Assistant user-input/elicitation dialogs, diagnostics/terminal context pickers, inline completion,
  richer diffs, deletion/rename transactions and remote workspace execution.
- Live account acceptance, platform certification and signed release distributions.

The original API inventory marks planned delivery categories; it is not an endpoint-by-endpoint
runtime certification. No production Gitea configuration or real coding workspace was modified by
integration acceptance tests. The existing Winc review findings remain separate from this rollout.
