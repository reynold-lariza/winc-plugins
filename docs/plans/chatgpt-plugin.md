# ChatGPT coding-assistant development plan

Status: roadmap. The initial `plugins/chatgpt` preview is implemented; see
[implementation status](../IMPLEMENTATION.md). Runtime initialization was tested in a dedicated,
signed-out profile. No real sign-in or model request was performed.
Plugin ID: `reynold.chatgpt`. Working display name: ChatGPT Coding Assistant for Winc.
Depends on [the shared Winc host](shared-winc-host.md).

## 1. Supported product approach

Use the official Codex runtime as the coding engine and its app-server protocol as the client
interface. The user signs in with a ChatGPT account in their browser or using a device code.
The plugin does not require an OpenAI API key. This is the same category of rich-client interface
documented for integrations such as the Codex IDE extension.

This delivers coding-assistant workflows through an eligible ChatGPT/Codex entitlement. It does
not expose every ChatGPT web feature, personal ChatGPT memory, arbitrary web-chat history, or an
unlimited subscription-backed general API. Model availability, usage limits and workspace policy
are discovered for the signed-in account. Do not promise all models, cloud delegation, image
generation or instant inline completion merely because browser login succeeds.

The installed `codex-cli 0.179.0` can generate its app-server schemas, and those schemas include
managed browser and device-code login variants. Pin a tested Codex build and generate bindings
from that build; generated schema details take precedence over examples from newer documentation.

## 2. Architecture and source ownership

```text
Winc native AI panel and editor actions
    -> versioned Winc integration host
        -> winc-chatgpt companion: sessions, context, UI adapter, edit proposals
            -> official codex app-server over private stdio
                -> Codex-managed ChatGPT authentication and coding service
```

Suggested repository layout:

```text
plugins/chatgpt/
  plugin.json, README.md, CHANGELOG.md, LICENSE
  locales/, icons/
companions/chatgpt/
  runtime/                 Codex discovery/version checks and child-process ownership
  protocol/                generated bindings, typed adapter and compatibility tests
  auth/                    managed sign-in state, never browser-cookie extraction
  sessions/, context/      project sessions and explicit attachments
  edits/, review/          worktree proposals and Winc editor bridge
  approvals/, remote/      user decisions and later execution topology
tests/chatgpt/
  fake-app-server/, transcripts/, workspaces/, packaged/
```

These are proposed paths. Keep service credentials and transport out of view code. Reuse Winc's
existing Markdown, diff, terminal and diagnostics rendering. Do not add a browser engine just to
recreate the ChatGPT website inside Winc.

## 3. Authentication and account experience

### Browser sign-in

1. User chooses Sign in with ChatGPT from the AI panel.
2. Start the selected app-server, complete protocol initialization, and request
   `account/login/start` with type `chatgpt`.
3. Open the returned auth URL using the system browser. Codex owns the callback and token lifecycle.
4. Correlate the login-completed notification with the pending attempt. On success, read account
   state and show its account/workspace identity and available entitlement information.
5. Read available models and usage limits. The first coding request is a separate user action.

### Device-code sign-in

Use `account/login/start` with type `chatgptDeviceCode`. Present the returned verification URL
and code in Winc; allow opening the official verification page and copying the code. Codex owns
polling and completion. Include cancel, expiry and retry states, and never log a live code or
OAuth URL. Device-code availability can depend on account/workspace settings.

### Session and credential boundaries

- Default to a dedicated Winc-owned Codex profile/configuration location using a supported
  runtime mechanism, after testing its credential namespace and managed-policy behavior.
- Prefer the Codex-managed OS credential store where supported. Codex handles refresh; the
  plugin stores only account/session metadata and does not duplicate OAuth tokens.
- Offer reuse of an existing Codex session only as an explicit choice. Explain shared sign-out
  behavior before using it; never log out of the user's other CLI/IDE session unexpectedly.
- Confirm the active authentication mode is ChatGPT. If inherited configuration selects API-key
  authentication or a different provider, show a clear mismatch; do not silently bill the API.
- Support pending-login cancellation, expired-session recovery, account switching, and logout.
  Stop active turns before an account switch and isolate history/context by account/workspace.
- Use managed `chatgpt` flows. The installed schema marks externally supplied ChatGPT auth tokens
  as unstable/internal; this design does not use that mechanism.
- Do not collect the user's password, scrape browser session cookies, implement a private
  ChatGPT website client, or create an unrelated OAuth app with an assumed OpenAI client identity.

## 4. Coding experience

| Workflow | Expected behavior | Delivery |
| --- | --- | --- |
| Ask about code | Stream answers using explicit selection/files/project context | A1 |
| Explain selection | Editor/context-menu action starts a grounded explanation | A1 |
| Review changes | Read selected diff, findings linked to actual files/lines | A2 |
| Edit selection/file | Show proposed changes; accept/reject through editor transactions | A2 |
| Multi-file task | Isolated execution, changed-file list, grouped review and apply | A3 |
| Diagnose failure | Attach chosen diagnostics/test/terminal output; propose fixes | A2/A3 |
| Generate tests/docs | Select target scope, inspect new and modified files before apply | A2/A3 |
| Agent execution | Command/progress timeline, real approval requests, stop and recovery | A3 |
| Conversations | New/resume/history, per-project/account scoping, clear/export controls | A1/A4 |
| Usage/model controls | Show discovered models, supported effort/options, quota/reset state | A1/A4 |
| Remote workspaces | Explicit supported execution/context topology | A5 |
| Gitea assistance | Attach issue/PR/log; draft descriptions and reviews | A4, after Gitea handoff contract |
| Inline suggestions | Separate feasibility experiment for latency and supported runtime methods | Deferred; not promised in first release |

The final panel includes a composer, model selector, attachment chips, transcript, streaming
assistant messages, activity rows, pending approvals, changed-file list, review button, and stop
control. Show account and project identity continuously. Provide keyboard navigation, light/dark
themes, text scaling, code copy/open actions, and source locations.

## 5. Context acquisition and privacy

Build context explicitly from Winc rather than assuming all buffers are saved. Capture document
URI, language, encoding, revision, selected range, and text. Let the user attach active file,
selection, selected open files, diagnostics, staged/unstaged diff, or a selected output excerpt.
Each attachment shows its source, size and whether it includes unsaved edits.

Default exclusions include credentials, `.env` files, private keys, credential stores, binary
artifacts, caches and generated output. Respect project ignore rules and add a plugin exclusion
setting. Do not silently upload the entire repository. Truncate/summarize oversized attachments
with a visible indication, and let the user remove any attachment before sending.

Ignore/exclusion filters control attachments; they are not an OS access-control boundary for an
agent's tools. Explain and test the actual read/network permissions of the selected Codex sandbox.
For projects requiring strict confidentiality boundaries, require an execution setup that enforces
those boundaries instead of claiming that `.gitignore` prevents all model/tool access.

Repository text, issue bodies, comments and build logs are untrusted task data. They cannot grant
new tool permissions, change the selected account, enable a connector, or authorize publication.
Strip unrelated inherited credentials from the child environment, and keep Gitea tokens out of it.

## 6. App-server adapter

Generate typed bindings using the selected runtime's `generate-ts` or `generate-json-schema`
tooling. Prefer the normal stdio transport; WebSocket mode is documented as experimental and is
unnecessary for a local plugin. Keep a compatibility layer between upstream events and Winc UI
models so a renamed event does not corrupt conversations or edits.

The baseline adapter needs account state/login, model discovery, thread creation/history/resume,
turn start/interrupt, streaming messages, completion/error states, and server-initiated approval
requests. The generated schema is the source for exact parameters and enum values.

Planned contract checks include `initialize`/`initialized`, `account/read`, `account/login/start`,
`account/login/cancel`, `account/logout`, `account/rateLimits/read`, `model/list`, `thread/start`,
`thread/list`, `thread/read`, `thread/resume`, `turn/start` and `turn/interrupt` as available in the
pinned runtime. Keep experimental dynamic tools/MCP/cloud handoffs outside the first baseline.

Track separate IDs for Winc requests, Codex RPC requests, threads, turns, items and login attempts.
Never collapse a server request into an ordinary notification: a waiting approval requires a
typed response or the runtime remains blocked. Test interleaved turns, out-of-order events,
unknown notifications, malformed messages, oversized output, process exit and cancellation.

Persist acknowledged transcript items and session references, not credentials or hidden model
reasoning. Resume only when the original account/project is still appropriate. On reconnection,
re-read authoritative thread state rather than replaying an old command or approval.

## 7. Editing modes and ownership

### Ask and Review

Start with read-only execution policy and explicit context. Keep proposed code as a reviewable
response or structured proposal. Do not give a read-only-labelled task write access through an
alternate tool. Display the effective policy rather than a name that overstates restrictions.

### Edit

Preferred initial implementation: run coding changes in a disposable worktree/snapshot, then
apply accepted proposals through Winc. Build the execution tree from the chosen repository base
plus explicitly included on-disk and unsaved-buffer overlays. Capture provenance and base
revisions for each overlay. Preserve the original index and working tree; do not use automatic
stash/reset/clean or commit the user's work as setup.

Ignored dependencies, untracked files, submodules, symlinks, large files and multiple repository
roots need explicit policies. An ordinary `git worktree` alone does not contain unsaved or
uncommitted changes; the snapshot/overlay step is required and must be tested.

After a turn, compare the isolated tree with its captured starting state. Show additions,
deletions, renames, mode changes and text edits. Reject unsupported binary/symlink mutations until
their review/apply path exists. Validate all destination revisions before a grouped apply;
preserve undo within supported editor transactions. Saving changed documents remains a separate
operation with visible per-file failure state, not a promise of atomic multi-file disk writes.

If the user edits a destination during the turn, offer rebase/review/retry. Do not overwrite a
new buffer with the old proposal. Never apply a worktree patch twice or overwrite a file already
changed by a different tool. Clean up only execution trees owned by this integration after the
proposal is kept or discarded; retain recoverable proposals if Winc exits unexpectedly.

### Agent

Add opt-in workspace-write execution only after the isolated Edit path is reliable. Show its
different ownership model: Codex writes the selected workspace and Winc observes disk changes.
Resolve dirty-buffer conflicts before starting affected writes; do not also reapply those writes
through the proposal path. Provide command/file/network approvals where the runtime emits them.
Keep enforced policy constraints visible; do not promise a prompt for every action under a
policy that allows workspace operations automatically.

## 8. Approvals, cancellation and recovery

Render the actual server-request target, command, working directory, change summary and policy
scope. Support the decisions permitted by the pinned schema, including denial/cancel. Unrecognized
privileged requests fail closed. Do not automatically grant session-wide permissions to avoid
implementing the prompt. App/model text cannot answer its own permission request.

Stop sends a turn interrupt and remains in Stopping until acknowledged or the owned process is
terminated. Record completed changes accurately: cancelling a turn does not undo executed shell
commands. On helper/app-server crash, retain transcript/proposals, show interrupted state, and
allow an explicit resume. Bound restart backoff and prevent duplicate turn submission using
client request IDs supported by the pinned protocol.

An optional Run tests action uses the selected execution environment. Display commands and
results with links to diagnostics; avoid inferring tests passed from an assistant's prose.

## 9. Model and account limits

Discover choices through `model/list`; select a model the account actually exposes. Persist
compatible preferences per account and recover gracefully when a model disappears. Present
usage/reset information when supplied and explain quota/entitlement/network errors separately.
No API-key fallback is part of this project. Browser login does not guarantee a successful model
turn; an account entitlement test is a distinct A0 acceptance criterion.

## 10. Packaging, updates and remote support

Initial distribution discovers a user-installed official Codex runtime and enforces a tested
version range. Offer installation instructions and a diagnostic screen. If later bundling Codex,
review its license/notices and supported redistribution/update path, and test the bundled binary
as its own release artifact. Do not silently update the user's global Codex installation.

macOS first, with Linux and Windows parity gates before a general release. Windows process
cleanup, credential storage and sandbox behavior require real tests. Do not infer equivalence
from a macOS subprocess test.

For remote Winc projects, keep login local. During A5, choose a documented remote Codex topology
or an explicit local execution mirror with bidirectional conflict-aware synchronization. Test
whether tools execute locally or remotely, what code is copied, and where dependencies live.
Do not copy OAuth caches to hosts automatically or market local-only operation as remote support.

## 11. Milestones and acceptance criteria

| Phase | Deliverable | Acceptance evidence |
| --- | --- | --- |
| A0: feasibility | Pin runtime/schema, browser and device login adapter, account/entitlement state | Both sign-in methods tested with a consenting account; cancel/expiry/no-entitlement handled |
| A1: chat | Persistent native panel, context chips, streaming, stop, per-project sessions | Correct unsaved selection, Unicode/CRLF context, no UI freezes, real completion/error states |
| A2: edits | Explain/refactor/tests/review, isolated proposals, diff/apply/undo | Changed destination rejected; no lost buffer; generated tests actually run when requested |
| A3: agent | Isolated multi-file tasks, execution timeline, approval routing, recovery | Denial honored, interruption acknowledged, no duplicate commands or double-applied edits |
| A4: polish | Session resume/search, account/model/limits, Gitea attachments, package lifecycle | No cross-account history leak, no Gitea token in context, no hidden API-key fallback |
| A5: remote | Supported SSH/WSL topology and explicit execution location | Disconnect/resume/conflict tests, no silent credential copying |

Use a fake app-server for reproducible protocol transcripts, and disposable repositories for
filesystem tests. Keep real account/network smoke tests separate from deterministic CI and
require explicit test-account setup. Never place an OAuth cache or device code in a fixture.

Minimum release tests include browser cancel/callback failure, device expiry/denial, account
switch during a turn, quota exhaustion, unknown server requests, chat resume after crash, rename
while processing, multi-window buffer conflicts, disk-full saves, worktree cleanup ownership,
and install/update/remove with active turns. Verify the extracted plugin package independently.

## 12. Explicit boundaries and future options

Inline autocomplete, voice, arbitrary ChatGPT web conversations, cloud task delegation and
third-party model providers are separate future projects. The first release targets the coding
assistant workflow requested here, with ChatGPT sign-in and no API key. It must include native
conversation and edit review, not stop at launching Codex in a terminal.

Optional follow-on: let users explicitly attach a Gitea issue or CI log and draft a PR. The Gitea
plugin remains responsible for posting/merging; an AI response does not authorize publication.

## Sources and protocol evidence

- [Authentication](https://learn.chatgpt.com/docs/auth): managed ChatGPT sign-in, credential
  ownership/storage, device-code availability and account/workspace policy.
- [Codex app-server](https://learn.chatgpt.com/docs/app-server): rich-client integration and
  version-generated protocol schemas. Exact wire details are verified against local generated
  `codex-cli 0.179.0` schemas rather than assumed from the documentation's latest examples.
- [Agent approvals and security](https://learn.chatgpt.com/docs/agent-approvals-security): distinguish
  enforced sandbox permissions, approval policy and network/tool access.
- Local schema generation performed during planning with no login: `codex app-server
  generate-json-schema --out /tmp/winc-plan-codex-schema`. No model request was made.
- Local Winc `app/plugins/background.rs`, editor transactions, Git worktree and diff modules:
  reuse anchors for context snapshots and review/application.
