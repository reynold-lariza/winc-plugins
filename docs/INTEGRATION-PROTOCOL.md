# Native integration protocol, version 1

This protocol belongs to the Reynold Winc fork. It is not an upstream plugin API. See the actual
host under `crates/winc-plugin-host` and `crates/winc-app/src/app/plugins/integration` in the Winc fork.

## Launch and lifetime

A v1 plugin command selects `in: background`, `shell: false` and `output: integration`. Its direct
program starts once per plugin/window/workspace. Later commands send their resolved environment
fields and explicit stdin text to the same service. Close the tab, disable/remove the plugin,
change its settings or change workspace to invalidate that session. No remote services are enabled.

For the native coding dock, set the command environment field `INTEGRATION_VIEW` to
`assistant`. Use `PLUGIN_ACTION: attach` with `stdin: selection` to stage selected text in
the composer. Winc sends it only when the user submits the draft. The native composer sends
`ask` or `edit` with `PLUGIN_PROMPT`, source context and explicit text. Native header controls
send `new`, `history`, `account` and `stop` actions. The composer sends `slash` with the command in `PLUGIN_PROMPT`. Some dock controls are handled directly by Winc.

Each stdin/stdout line is one UTF-8 JSON object, at most 4 MiB including its newline. Logs and
non-JSON data must never go to stdout. The host suppresses companion stderr. Input and output
queues each hold at most eight objects. The host UI never waits for a companion to read stdin.
Malformed, oversized, incomplete or disconnected output stops the session.

## Host to service

An invoked command sends:

```json
{
  "method": "integration/action",
  "protocol": 1,
  "fields": {"PLUGIN_ACTION": "open"},
  "context": {
    "root": "/absolute/project",
    "file": "/absolute/project/source.py",
    "hasDocument": true,
    "dirtyPaths": ["/absolute/project/source.py"]
  },
  "text": "explicit command stdin"
}
```

`fields` contains only resolved command environment entries, including secrets when that command
declares them. Do not persist/log it. `text` comes from the command's `stdin` declaration. An empty
document is still a valid attachment when `hasDocument` is true. Paths can be null without a local
project/source tab. The host does not attach other documents' contents implicitly.

A tab link sends the same method/protocol/context with `action` instead of `fields`/`text`. The
service must retain its validated configuration and reject unknown actions.

## Service to host

```json
{"type":"view","markdown":"# Native integration\n\nContent"}
{"type":"append","text":"Additional Markdown"}
{"type":"clear-proposal"}
```

`view` replaces a native read-only Markdown tab. `append` is bounded by the same aggregate content
limit. Treat remote/model text as untrusted: escape data, fence bodies safely, and prevent it from
constructing internal control links. The host masks configured secrets before displaying views.

Assistant views can include `"assistant": {"signedIn":true,"busy":false,"status":"Ready","follow":true}`.
These fields drive composer and stop availability, the status label and whether Winc follows the
transcript as it grows. Optional `model` and `effort` labels are shown in the dock footer. The `commands` list accepts command objects with `name` and `description` for the local slash menu. Native review controls use the same validated proposal flow as Markdown
control links.

Control links use `winc-integration:<plugin-id>/<action>` and are accepted only from that plugin's
active native tab. `command:<local-command-id>` invokes a declared command through Winc's normal
permissions, conditions and input dialogs. `confirm:<nonce>` opens a native confirmation and sends
`confirmed:<nonce>` only after approval. Services bind each unpredictable nonce to the exact pending
operation and reject expired, reused or wrong-account decisions. Other actions are application-defined.

## Editor proposals

```json
{
  "type":"proposal",
  "root":"/canonical/project",
  "files":[
    {"path":"source.py","base":"captured original text","text":"proposed replacement"},
    {"path":"new.py","base":null,"text":"new file content"}
  ]
}
```

The host accepts at most 100 distinct relative file paths; each base/replacement is at most 1 MiB.
No absolute paths, traversal or symlink destinations are accepted. A null base means a new file
whose destination must remain absent. Deletions/renames are not part of this protocol.

Winc supplies its own Review/Apply controls. Native confirmation is bound to the pending proposal's
host revision. Every destination is checked before any buffer changes: the current workspace,
canonical containment, other-window ownership, read-only/conflict/provisional state and exact base
content. The transaction is a preflighted group of ordinary undoable document edits, not a disk
commit or a cross-document undo unit. Files remain unsaved. Successful application sends the
service an `applied` action. `clear-proposal` invalidates pending host controls.

Services must not interpret an emitted proposal as successfully applied, and must not write the
original files while claiming editor-only review. ChatGPT edits a separate bounded snapshot and
Gitea writes require their independent preview/confirmation flow.
