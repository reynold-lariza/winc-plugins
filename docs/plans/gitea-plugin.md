# Gitea integration development plan

Status: roadmap. The initial `plugins/gitea` preview is implemented; see
[implementation status](../IMPLEMENTATION.md). No production mutations were performed.
Plugin ID: `reynold.gitea`. Default instance: `https://git.lariza.org`.
Depends on [the shared Winc host](shared-winc-host.md).

## 1. Product objective and meaning of full integration

Provide a native, account-aware Gitea workspace in Winc. Daily development should support
discovering a repository, cloning it, working from an issue, reviewing a pull request, seeing CI,
and merging or releasing with the same account permissions enforced by Gitea.

Full coverage means that every supported server feature has an intentional route: a first-class
native workflow, an advanced typed operation, or an explicitly documented browser/protocol route.
An endpoint existing in the schema is not proof that the token may call it or that it has been
tested. A generic REST request editor alone does not qualify as a complete integration.

The live instance reports `28.5.0`, 342 paths and 537 operations, including four deprecated ones.
Its API cap is 50 items per page. The [operation inventory](references/gitea-api-inventory.csv)
is the initial coverage ledger. It contains public API metadata, not private repository contents.

## 2. Architecture and code layout

```text
plugins/gitea/
  plugin.json                 versioned manifest for the selected host generation
  README.md, CHANGELOG.md      setup, limitations and release notes
  LICENSE                     license chosen before distribution
  locales/, icons/            native-facing assets
companions/gitea/
  account/                    profiles and credential lifecycle
  api/                        generated DTOs plus handwritten workflow clients
  capabilities/               server version, token scopes and repo permissions
  repositories/, issues/, pulls/, actions/
  projects/, releases/, packages/, wiki/, organizations/, admin/
  cache/, protocol/            account-scoped data and Winc host adapter
tests/gitea/
  fixtures/, contracts/, workflows/, packaged/
```

These paths are a proposed layout, not files already present. A shared Rust workspace may hold
the companions and protocol library. Reuse the existing GitHub/GitLab plugins for manifest,
localization, menu and browser-link patterns. Do not copy their giant shell command approach
for a 537-operation integration. Use a typed REST client and existing Git execution adapters.

API models are generated from a pinned, sanitized schema snapshot. Domain clients implement
pagination, scope checks, errors, workflow invariants, and user-facing views. Revalidate schema
changes before regenerating; never expose a new destructive endpoint solely because it appeared.

## 3. Account setup and token lifecycle

1. Open Gitea > Accounts > Add account. Prefill the Lariza instance, while supporting additional
   explicitly configured instances and profiles later.
2. Offer Open token settings, using the supplied
   [Applications page](https://git.lariza.org/user/settings/applications).
3. User creates a personal access token in the browser and pastes it into Winc's masked field.
   Do not ask for the token in a chat, repository file, command argument, or terminal history.
4. Validate the selected base URL, read `/version`, `/user`, and `/token` where supported. Show
   the actual account, instance, detected scopes, and whether administration is available.
5. Store the token in the OS credential store, keyed by plugin/profile/normalized origin and
   account identity. Store only non-secret profile references in user configuration.
6. Load repository permissions and enable controls accordingly. Report scope, account permission,
   instance policy, connectivity, and API availability as separate possible causes of denial.
7. Support replace token, test connection, and remove local credential. Server-side revocation
   is a separate deliberate action; local sign-out must not unexpectedly invalidate other clients.

Start with `read:user` and only the category scopes needed for enabled read views. Enable write
features by asking for corresponding category scopes such as `write:repository`, `write:issue`,
`write:notification`, `write:organization`, and `write:package`. Scope names and hierarchy must be
checked against the actual token UI/schema and denied-request behavior. Do not require `all` or
administrator authority for ordinary development. Use a separate optional admin profile.

The existing MCP account used for research is not the user's plugin identity and will not be
embedded or reused. Token issuance endpoints that require password/BasicAuth remain browser
workflows; an existing PAT is not a universal credential for minting other tokens.

TLS verification stays enabled. Keep configured proxy/CA behavior compatible with Winc, LAN
access, and the existing authenticated ingress. If the gateway returns an HTML login page or a
redirect, explain the gateway failure; do not treat it as a valid API result or change the proxy.
Send credentials in Authorization headers, and never forward them across origins on redirects.

## 4. Feature coverage and delivery surfaces

| Domain | Native capabilities | Additional route or limitation | Phase |
| --- | --- | --- | --- |
| Repositories | Search/list accessible repos, orgs, clone, publish, forks, templates, archive status, metadata | Mirrors/migrations and settings use permission-aware forms | G1/G4 |
| Git context | Resolve selected remote, branches, tags, commit/file links, compare, PR checkout | Local fetch/push use existing SSH/HTTPS Git credentials | G1 |
| Issues | Search, create, edit, close/reopen, labels, assignees, milestones, subscriptions | Dependencies, blockers, pins, time tracking, attachments, reactions | G2/G4 |
| Pull requests | List/create/draft, details, diff, status, reviewers, branch checkout | Head-aware inline review, request changes, resolve threads where supported | G2 |
| Merge | Eligibility, policy checks, allowed merge methods, head SHA confirmation, auto-merge | Protected rules remain server-authoritative | G2 |
| Actions | Repo/org/user runs and jobs, logs, artifacts, retries, cancellation, dispatch | Inputs validated from supported workflow data; uncertain writes are reconciled | G3 |
| Workflow configuration | Inspect/enable/disable workflows, variables and secret names | Secret values are write-only; explicit update/delete forms | G3/G4 |
| Notifications | Inbox, unread badges, filter, read/unread/pin, repo subscriptions | Polling with backoff initially | G1/G2 |
| Projects | Repo/org/user boards, columns, cards, move/default settings | Instance schema confirms board endpoints; implement native board navigation | G4 |
| Releases | Draft/create/edit release, tags, assets upload/download, latest version | Large files use streaming transfers and explicit output paths | G4 |
| Packages | Browse versions/files, metadata, owners, delete where permitted | Upload/publish uses each package protocol; not all registries use `/api/v1` | G4 |
| Wiki | List/read/revisions/create/edit pages, Markdown editor | Support returned content encoding and safe save conflicts | G4 |
| Organizations/teams | Membership, teams, repos, invitations, labels and settings as exposed | Roles constrain every write | G4 |
| Repository governance | Collaborators, protected branches/tags, hooks, deploy keys, topics and settings | Strong target review for permission/security changes | G4/G5 |
| Personal account | Profile, settings, follows/stars/watches, keys and account metadata as exposed | Password/token issuance and unsupported account settings open browser | G4 |
| Administration | Users/orgs, system hooks, cron, runners, unadopted repos, package administration | Separate admin workspace and credential; unavailable with ordinary account | G5 |
| Remaining API | Discoverable typed advanced operations, schema-backed forms and explicit response handling | Deprecated variants map to canonical workflows; unsupported UI is documented | G4/G5 |

No feature is represented as supported until its actual API, permissions, native interaction,
and failure behavior pass its acceptance tests. Maintain the CSV as endpoints move through
planned, implemented, fixture-tested, and live-validated states.

## 5. Main user journeys

### Connect an existing checkout

Parse HTTPS, SCP-style SSH and `ssh://` remotes, including ports and optional `.git`. Handle
multiple remotes, worktrees, fork parent/head repos, renamed repositories and SSH host aliases.
Ask the user to map an ambiguous remote to a profile instead of sending the token to a guessed
host. Match explicit origins/aliases, not a loose substring containing gitea. Cache this mapping
by stable repo identity and profile, invalidating it when Git remotes change.

### Issue to pull request

Select issue -> choose branch name/base -> validate working tree -> create branch without
discarding edits -> implement -> existing commit/push UI -> draft PR with issue reference.
Preview the exact body and repository before submission. Keep local Git credentials separate
from API authentication. Do not automatically commit all files or publish a new repository as
a side effect of simply connecting an account.

### Review and merge

Fetch base/head SHAs -> open Winc's diff -> draft comments anchored to file/side/line and head
SHA -> retain drafts locally -> submit the selected review explicitly. If the head changes,
refresh/re-anchor or mark drafts outdated. Render binary/renamed/deleted files appropriately.
Re-fetch merge eligibility and head before merge; expose only server-permitted methods and
preserve required checks, approvals and branch protection.

### Diagnose a failed workflow

Select repo/run/job -> stream/download bounded logs -> jump to parsed file locations -> inspect
artifacts -> rerun failed jobs or selected job after confirmation. Show run IDs and attempts so
the UI cannot retry an old run after a refresh. Artifact download redirects must not leak the
token to object-storage origins. Inspect archive paths before extraction; never execute downloads.

### Manage secrets and governance

Show secret names and metadata, never pretend to retrieve existing plaintext values. Replacing
a secret asks for a fresh value in a secret control. Hook/permission/protection edits display a
before/after preview. Repository deletion, transfer, destructive package operations and admin
actions require exact target review. They are not part of the first daily-workflow milestone.

## 6. API engine, caching and notifications

- Follow server pagination/Link headers, capped at the observed maximum of 50; test >50 and >200
  results, organization repositories, and access through collaborators and teams.
- Use ETag/conditional requests where the endpoint actually supports them. Otherwise use IDs,
  updated timestamps and bounded refreshes. Do not assume all endpoints support validators.
- Cache by normalized instance, account/profile, repo and relevant ref. Clear or isolate cache on
  sign-out, permission loss and account switch. Private data must not appear under another profile.
- Initial policy: visible details refresh on demand; active CI polls at 5-15 seconds with backoff;
  inbox at 30-60 seconds while active; pause/background-throttle and stop offline retries.
  Treat timings as tuneable defaults with measurement, not hard correctness requirements.
- Read-only operations may retry transient failures with jitter. Writes are never blindly retried
  after an unknown result. Reconcile by returned ID, client marker or a follow-up read first.
- Distinguish expired token, permission denied, not found, conflict, validation, rate limit,
  oversized response, gateway login, TLS, offline, and server errors in actionable UI.
- Stream large uploads/downloads with cancellation, safe filenames, temporary-file cleanup,
  and explicit size/disk limits. Preserve the old destination until the replacement is complete.
- Public webhook receivers are not required. Webhook-based instant updates are a later option
  needing a reachable service and separate deployment; no production webhook is created now.

## 7. Relationship with the AI plugin

Add an explicit Attach to AI action for an issue, PR, selected diff or CI log. Preview the content
and destination account before sending it. Gitea credentials, action secrets and arbitrary private
repository content are never forwarded automatically. The AI can draft a review/issue/PR body;
the Gitea integration retains control of the final write, target and confirmation.

Optional future tools expose narrow read/draft capabilities through the local integration broker.
Do not automatically register the entire Gitea API as model-callable tools or grant admin writes.

## 8. Implementation milestones

| Phase | Work packages | Acceptance gate |
| --- | --- | --- |
| G0: capability spike | Pin API schema, validate token/account flows, profile isolation, typed error mapping | Disposable account connects; missing scopes and gateway errors produce correct states |
| G1: daily foundation | Native account/repo/inbox views, remote mapping, clone/open, branch/file links | More than one page of repos visible; private clone works with normal Git auth |
| G2: collaboration | Issues, PR create/view/checkout, comments, reviews, merge controls | Complete issue-to-PR and review-to-merge journeys in a fixture repo |
| G3: Actions | Runs/jobs/logs/artifacts, dispatch/rerun/cancel, vars/secrets metadata | Diagnose and rerun a failed disposable workflow without duplicate executions |
| G4: extended coverage | Projects, wiki, releases, packages, governance, org/user features, remaining non-admin ledger | Every non-admin row has a tested implementation or an explicit supported route/limitation |
| G5: optional admin | Separate profile, all admin-tagged endpoints, hooks/runners/cron governance | Admin denial works; every destructive path has fixture evidence and exact target confirmation |
| G6: release | Platform binaries, extracted-package checks, docs, migration/update behavior | Install/update/remove and credential retention/deletion behavior documented and tested |

G1/G2 form the initial useful release. G4/G5 are necessary for the broader full-coverage target;
they must not be quietly reclassified as out of scope after shipping the first release.

## 9. Validation strategy

Use recorded synthetic API fixtures and a disposable Gitea test instance matching the advertised
API. Add contract tests against the pinned schema, with endpoint drift review in CI. Use only
read-only production checks during early validation. Later writes require a specifically selected
sandbox repository/account, and avoid email-delivering workflows where possible.

Required behavioral evidence:

- Expired/replaced token, denied scopes and account privileges are distinguishable; 403 does
  not erase credentials or trigger silent escalation.
- Two accounts/two instances do not share private results, draft comments or secrets.
- Paths with spaces, Unicode, case changes, worktrees, SSH aliases and host ports map correctly.
- Unsaved files survive checkout/branch/merge attempts; external edits produce conflicts.
- PR review anchoring survives or explicitly rejects a changed head; no wrong-line submission.
- Cancellation, timeout and reconnect do not duplicate an issue, review, release or workflow run.
- Artifact redirect, traversal, disk-full and download cancellation cases preserve local data.
- All mutating controls show the actual account, instance, owner/repo, and exact action target.
- macOS, Linux and Windows test both normal and packaged paths; SSH/WSL support has its own gate.

## 10. Open decisions to resolve during G0

Confirm desired personal account/organizations and a disposable test repository; token entry stays
in Winc. Confirm package ecosystems that deserve native publish forms first. Decide whether admin
functionality ships as a separately installable companion or a disabled workspace within this
plugin. None blocks building the read-only foundation with sensible defaults.

## Sources and implementation anchors

- [Live instance OpenAPI](https://git.lariza.org/swagger.v1.json), read 2026-12-21; its actual
  operation metadata drives the inventory, including Actions, projects, wiki and admin coverage.
- Authenticated connector reads: `/version` and `/settings/api`; non-admin research identity.
- [Gitea API usage](https://docs.gitea.com/development/api-usage/): PAT creation, Authorization
  headers, permissions and pagination. The live instance remains authoritative for exact behavior.
- Existing fork `plugins/github/` and `plugins/gitlab/`: UI/manifest patterns, not full API clients.
- Local Winc Git, diff, credential, background work and plugin modules: reuse targets.
