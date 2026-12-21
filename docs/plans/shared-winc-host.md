# Shared Winc integration host

Status: longer-term design. An initial native Markdown-tab host is implemented; see
[implementation status](../IMPLEMENTATION.md) for actual scope and deviations.

## 1. Existing capabilities and the extension gap

The current plugin parser accepts declarative v1 contributions for commands, buttons, menus,
dialogs, inputs, settings, snippets, themes, languages, language servers, formatters, fixers,
translations, and experimental debugger adapters. External commands can read selected/document
text and return a final result. Winc also supplies credential-backed secret settings.

It does not expose a general extension process protocol, persistent custom panels, a streaming
conversation view, document-change subscriptions, or a bidirectional approval channel to plugins.
Neither an oversized shell command nor the existing one-shot popup supplies those capabilities.

Use current manifests for early terminal/command proofs, then add a versioned native host. A
terminal-only Codex launcher is a useful bootstrap, but is not acceptance of the final AI plugin.

## 2. Architecture

```mermaid
flowchart LR
    User[Winc native panels] --> Host[Integration host and capability broker]
    Host --> Editor[Editor context, diffs and transactions]
    Host --> Secrets[OS credential store]
    Host <-->|private stdio JSON-RPC| Gitea[winc-gitea companion]
    Host <-->|private stdio JSON-RPC| AI[winc-chatgpt companion]
    Gitea --> REST[Gitea REST and package protocols]
    Gitea --> Git[Existing Git transport]
    AI <-->|stdio app-server protocol| Codex[Official Codex runtime]
    Codex --> Account[ChatGPT account and coding service]
```

Keep the helper processes local initially. Remote workspace support is an explicit later phase.
Each service has its own process and credential domain. A Gitea failure must not stop AI chat,
and an AI process must not inherit a Gitea token merely because both plugins are enabled.

Recommended implementation: Rust companions using typed serialization, async process/network
IO, and generated service types where useful. Prefer a small dependency set. Evaluate `reqwest`,
`serde`, `tokio`, and platform credential APIs during the spike; document binary-size/startup
tradeoffs rather than automatically adding an embedded web browser or JavaScript runtime.

## 3. Winc fork work packages

| Location | Proposed responsibility |
| --- | --- |
| New `winc-plugin-host` crate | Typed envelopes, process lifecycle, request correlation, limits, cancellation, capability checks |
| `winc-config` | Fork-native manifest version, permission declarations, schema/completion updates |
| `winc-app/app/plugins` | Integration lifecycle and event dispatch, permission prompts, settings |
| `winc-app/view` and `winc-layout` | Native sidebar/tab primitives, virtual lists, composer, activity rows, approval cards |
| `winc-editor` | Read-only context snapshots and validated workspace transactions |
| Existing credentials modules | Profile-scoped Gitea secret storage and credential broker |
| Existing Git/diff/terminal code | Reuse through explicit adapter interfaces; avoid duplicated editor state |
| `xtask` and release workflows | Layer rules, schema checks, companion inclusion, platform artifacts |

The new crate must remain GUI-independent; the app owns views and editor mutation. Register new
workspace dependencies in the repository's layer checker. Repair the existing 1,505-line remote
module violation before adopting `cargo xtask test` as a required check.

## 4. Compatibility and manifest design

Maintain existing v1 packages and behavior. Prototype a fork-native v2 manifest with a service
entrypoint, platform-specific executable references, supported host-protocol range, panels, and
declared editor/network/credential capabilities. Exact field names require an ADR and schema.

- Gate the new loader behind an explicit host feature and version negotiation.
- A v2 package must fail clearly on incompatible Winc builds, not silently lose its main features.
- Do not label v2 packages as compatible with the upstream v1 registry. Registry/schema support
  or a separately identified fork distribution channel is required.
- Ship a distinct v1 terminal/command package only if a fallback is useful. Keep its identity and
  limitations explicit instead of installing two active implementations under one ID.
- Extend `plugin check` and `plugin pack` together. Enumerate executables, assets, schemas, and
  runtime dependencies; test an extracted package without access to the source checkout.
- Do not silently repoint the editor's entire official marketplace to a personal fork.

## 5. Proposed host protocol

The following names describe a new Winc API; they are not available today.

| Method/event | Contract |
| --- | --- |
| `integration/initialize` | Negotiate protocol, plugin identity, capabilities, host build, limits |
| `integration/context/read` | Return explicit workspace, repo, document, selection, diagnostics snapshots |
| `integration/view/update` | Submit bounded native view models; host owns layout and interaction |
| `integration/action` | Deliver user actions with immutable target IDs and a workspace generation |
| `integration/editor/propose` | Show proposed edits with URI, revision/base content, ranges, provenance |
| `integration/editor/apply` | Apply only a still-valid, approved proposal through editor transactions |
| `integration/git/request` | Request supported local Git work through existing workspace machinery |
| `integration/credential/request` | Request a previously granted service-specific secret or action |
| `integration/progress` | Deliver batched streaming status/text updates |
| `integration/cancel` | Cancel a particular request or turn, with a confirmed terminal state |
| `integration/dispose` | End subscriptions and terminate the process tree |

Start with JSONL over private inherited stdio, explicit request IDs and typed errors. Do not listen
on a public port. Bound message sizes, queued events, transcript growth, concurrent jobs, and
binary output. Transfer large logs/artifacts through private temporary files with ownership and
lifetime checks. Coalesce streamed text before scheduling redraws.

Version all view/action payloads. Ignore unknown notifications safely, but reject unknown
privileged requests. Include window, profile, workspace, request, and generation IDs so stale
results cannot migrate to a different window or account. Separate stdout protocol from stderr logs.

## 6. Capabilities and credentials

Current process permissions control launching; they do not sandbox an allowed process's complete
filesystem/network access. Preserve that distinction in the UI and documentation.

Proposed host capabilities cover context read, editor edit proposals, terminal execution, native
panels, Gitea-origin network access, and per-profile credentials. Helper binaries are trusted code
running as the user; application-level capabilities alone are not an OS security boundary.

Use the existing OS credential mechanism. For a long-lived helper, add a narrow credential
broker/private startup channel rather than placing tokens in command arguments or storing them
in project JSON. Remove inherited unrelated secrets before launching either companion. Mask
sensitive output before logs, crash reports, and user-visible error text.

The Gitea REST adapter sends its own authenticated requests. The AI companion delegates managed
ChatGPT credentials to Codex. Neither plugin reads browser cookies or the other's credential store.

## 7. Editor and filesystem consistency

- Snapshot document identity, encoding, revision, selection, workspace generation, and disk base.
- Use character/byte/UTF-16 conversions deliberately; test non-ASCII and CRLF documents.
- Preview/apply structured edits using existing transaction and undo facilities.
- Reject overlapping edits, changed baselines, closed documents, renamed paths, and cross-window
  ownership conflicts. A stale result becomes a comparison/retry action, not forced replacement.
- Preserve unsaved buffers. Never overwrite or stash them merely to start an agent or PR checkout.
- For multi-file proposals, validate every target before committing the group.
- Distinguish an editor-applied proposal from an agent's direct filesystem changes. Never apply
  the same change through both paths.
- Resolve symlink destinations and workspace identities through backend-aware operations.
- Do not promise undo of an arbitrary shell command, external process, merge, or published action.

## 8. Native UI design

Use CPUI-backed components consistent with Winc's light/dark themes, keyboard navigation, text
scaling, and locales. Add reusable lists, detail panes, Markdown transcripts, prompt attachments,
progress rows, diff previews, and confirmation/approval cards. Preserve terminal output as a
separate surface. No arbitrary plugin-provided HTML/JavaScript execution is needed for v1 UX.

Start with Gitea and AI panels pinned in the sidebar and detachable into editor-area tabs. Reuse
existing tab/diff/notification concepts without pretending a panel is an editable text document.
Profile/account badges must remain visible when the selected workspace changes.

## 9. Lifecycle, performance, and remote support

- Start services lazily; retain per-profile sessions while relevant windows are open.
- On crash, preserve view state, fail pending writes explicitly, and restart with bounded backoff.
- Never replay an uncertain write or approval automatically after reconnect.
- Cancel work before plugin disable/uninstall and revoke subscriptions immediately.
- Pause polling in unfocused panels and while offline; do not create a full network fan-out at startup.
- Measure startup, scroll latency, typing, background CPU, and memory against the unmodified build.

Remote phase: transport editor context through Winc's backend; keep Gitea credentials and ChatGPT
login local by default. Choose either a documented Codex remote execution transport or a local
mirror/worktree with explicit synchronization. Existing v1 `${plugin:dir}` helpers are local-only;
they do not become remote binaries automatically. Do not copy cached auth files as the default
remote mechanism. Test WSL, SSH disconnects, offline edits, and path identities independently.

## 10. Foundation milestones and gates

| Gate | Deliverable | Exit evidence |
| --- | --- | --- |
| H0 | Host ADR, compatibility contract, two small protocol spikes | Native list and streaming panel run without service credentials |
| H1 | Process lifecycle and protocol | Crash/cancel/reconnect, bounded queues, no UI-thread IO |
| H2 | Credential and context bridge | Profile isolation and accurate dirty-buffer context |
| H3 | Proposed edits and review UI | Stale edits rejected; multi-file apply/undo validated |
| H4 | Package and platform pipeline | Extracted packages work on macOS, Linux, Windows |
| H5 | Remote boundary | Explicit supported topology, no silent credential transfer |

Keep regression tests focused on data loss, wrong-account actions, process ownership, permission
boundaries, and non-delivery after cancellation. Add UI snapshots/manual checks for layout and
keyboard operation rather than large collections of assertions about colors or wording.

## References

- Local Winc `crates/winc-config/src/plugin/keys.rs` and `plugin.schema.json` define current contributions.
- Local `crates/winc-app/src/app/plugins/secrets.rs` implements credential-backed plugin secrets.
- Local `crates/winc-app/src/app/plugins/background.rs` validates revisions for command output edits.
- Local `crates/winc-app/src/app/plugins/authoring/pack.rs` implements selective v1 packaging.
- [Upstream plugin specification](https://github.com/DEEIX-AI/winc-registry/blob/main/docs/plugins/README.md).
