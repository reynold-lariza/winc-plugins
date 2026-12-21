# Gitea and ChatGPT integration plans

Status: roadmap with an initial `0.1.0` implementation. See [current implementation](../IMPLEMENTATION.md)
for delivered features, validation, and outstanding milestones. Research date: 2026-12-21.
No production Gitea mutations, personal token creation, ChatGPT sign-in, or real model calls were performed.

## Recommended outcome

Build two independent integrations, sharing a small native integration host in the Winc fork:

- `reynold.gitea`: a Gitea workspace with repositories, issues, pull requests, reviews, Actions,
  notifications, projects, releases, packages, wiki, organization tools, and optional administration.
- `reynold.chatgpt`: a coding assistant powered by the official Codex runtime and ChatGPT sign-in,
  with browser and device-code login, streaming chat, code context, edit review, and agent workflows.

The upstream v1 plugin format can deliver command launchers and terminal prototypes. It cannot
deliver the complete persistent sidebar, streaming UI, or bidirectional agent approvals requested
here. The native host is therefore a real dependency, not an optional cosmetic enhancement.

## Documents

1. [Shared Winc integration host](shared-winc-host.md): architecture, extension points, packaging,
   document safety, compatibility, and cross-platform behavior.
2. [Gitea plugin](gitea-plugin.md): instance integration, feature coverage, token handling, milestones,
   and acceptance tests.
3. [ChatGPT plugin](chatgpt-plugin.md): supported sign-in, Codex protocol, coding workflows,
   editor synchronization, milestones, and acceptance tests.
4. [Gitea API inventory](references/gitea-api-inventory.csv): all 537 operations advertised by the
   live instance, with proposed delivery categories. Every row is planned, not runtime-validated.

## Verified baseline

| Component | Observation |
| --- | --- |
| Winc fork | `https://github.com/reynold-lariza/Winc`, default branch `dev` |
| Winc fork head | `b68eea1ee6b43504c3884040368a6197f805fa54`, matching the existing local checkout |
| Local Winc version | `0.3.978` |
| Plugin fork | `https://github.com/reynold-lariza/winc-plugins`, branch `main` |
| Plugin baseline | `728e171`, existing GitHub/GitLab plugins available for patterns and reuse |
| Local Winc Git remote | Still points to upstream DEEIX-AI; no remote was changed |
| Gitea instance | `https://git.lariza.org` |
| Live reported version | `28.5.0`; use its actual schema rather than inferring features from upstream version numbers |
| API inventory | 342 paths, 537 operations; 261 GET, 119 POST, 38 PATCH, 27 PUT, 92 DELETE |
| Deprecated operations | Four; retain compatibility handling, not duplicate user-facing commands |
| Pagination | Instance reports maximum 50 items, default 30 |
| Research identity | Existing non-admin MCP connection; not the future plugin user's personal token |
| Local Codex | `codex-cli 0.179.0`; app-server schemas generated without signing in or running a model |
| Login protocol | Installed schemas include `chatgpt` and `chatgptDeviceCode` |

The supplied Applications URL was not accessible through public browsing. Existing authenticated
connector reads and the instance's public OpenAPI document established the Gitea baseline. No
personal token is needed to finish planning; implementation onboarding will collect it in Winc.

## Repository ownership

- Winc fork: generic integration host, native panel primitives, editor transaction bridge,
  credential brokerage, packaging support, and tests. Keep service-specific REST logic out of it.
- Plugin fork: manifests, localized UI definitions, companion binaries, service adapters, tests,
  platform packages, and documentation. Suggested new plugin directories are `plugins/gitea/`
  and `plugins/chatgpt/`; use the `reynold.*` IDs rather than the upstream `winc.*` namespace.
- The user subsequently authorized development and GitHub hosting. Implementation belongs in
  these two user forks. Production Gitea settings, token creation, and live write testing remain
  outside this development rollout.

## Delivery order and planning estimates

1. Feasibility gates and shared host: 4-6 engineer-weeks.
2. Gitea daily workflow release: 3-5 additional engineer-weeks.
3. ChatGPT coding-assistant release: 4-6 additional engineer-weeks, sharing the completed host.
4. Gitea extended feature coverage: 6-10 additional engineer-weeks.
5. ChatGPT advanced workflows and remote support: 4-8 additional engineer-weeks.
6. Optional Gitea administrator workspace: 2-4 additional engineer-weeks after permission testing.

These are initial engineering ranges for one experienced Rust developer with cross-platform test
access, not delivery promises. Some activities overlap; project-board UX, review anchoring, Codex
version changes, and remote execution can materially change them. Re-estimate after the first two
working vertical slices. Full delivery is a substantial editor integration effort.

## First implementation slice

Use a local Gitea fixture and a disposable coding repository. Prove account selection, a native
repository list, a persistent conversation panel, browser/device login state handling, and safe
editor edit application before expanding endpoint coverage. The seven issues identified in the
earlier Winc review remain unpatched; destructive rename/copy cases and large-remote-file save
safety need regression coverage before these workflows depend on them.

The primary design decisions below remain the longer-term roadmap. The first implementation uses
the fork's `output: integration` extension to v1 and Python standard-library companions; it does
not implement the proposed v2 manifest or Rust service SDK. See the implementation decision record.
