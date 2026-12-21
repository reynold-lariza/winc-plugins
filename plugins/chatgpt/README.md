# ChatGPT Coding Assistant

`reynold.chatgpt` provides a native right-hand dock beside your source code in the Reynold Winc fork.
It uses the official Codex app-server with ChatGPT browser or device-code sign-in. No API key is
required or used as a fallback.
Source: [reynold-lariza/winc-plugins](https://github.com/reynold-lariza/winc-plugins/tree/main/plugins/chatgpt).

## Requirements

- The Reynold Winc fork with the ChatGPT dock. Build the current `dev` branch with `cargo xtask app` on macOS.
- Python 3.10 or later: `python3` on macOS/Linux, `python` on Windows.
- The official Codex CLI with app-server support. Protocol development targets `0.179.0`.
- An eligible ChatGPT account/workspace and available Codex usage allowance.
- Git for isolated code-edit snapshots.

The helper uses the Python standard library. It does not download Codex, install packages, alter
your global Codex installation, or sign into the ChatGPT website by extracting browser cookies.

## Setup and sign-in

1. Install the plugin in Settings → Plugins → Add Plugin, enable it, and approve its script.
2. Configure the Codex executable if `codex` is not on Winc's PATH.
3. Open a local project and click the **ChatGPT sparkle icon** in the bottom status bar. Click it again to hide the dock. **Open ChatGPT Coding Assistant** is also in the command palette.
4. Choose **Sign in in browser** or **Sign in with device code** and complete the official flow.
5. Type in the composer and press **Enter** to send or **Shift+Enter** for a newline. Use **Add selection to ChatGPT** in the source editor’s context menu to attach code before sending.

Codex uses a dedicated configuration location under Winc's per-user integration data. Its
credential policy defaults to the OS keyring. Your existing CLI/IDE login is not copied or signed
out. A machine without a working credential store must fix that configuration before login;
the plugin does not silently fall back to a plaintext credential file. Device login may need to
be enabled in the account or workspace. Account/usage errors are shown in the native tab.

This is ChatGPT-authenticated Codex coding access, not access to all ChatGPT web conversations,
personal memory, every web feature, or unlimited API usage. Models and allowance depend on the
signed-in account. Open **Account** to inspect models, usage and sign-in status.

## Configure a session

The model and reasoning controls in the composer open menus over the conversation. Choices come from the signed-in account and selected model. The gear opens service tier, reasoning summary, and approval options. Session choices apply to subsequent work. Set defaults in the plugin's Winc settings.

The approval control above the composer also opens these choices, as does `/permissions`.

- **Ask for approval** prompts when Codex requests an exception to its sandbox.
- **Sandboxed · no prompts** runs allowed commands without prompts and denies requests to go beyond the sandbox.
- **Full access (YOLO)** removes sandbox restrictions and approval prompts from Edit commands after confirmation for the current window. Those commands start in the edit snapshot and can access or change files outside it. Ask, Plan, and Review keep their read-only sandbox.

Type `/` for the command menu. Start typing to filter, use the arrow keys to highlight a command, and press **Tab** to complete its name. Press **Enter** to run an exact command. Arguments such as `/reasoning high` may be entered directly.

| Commands | Purpose |
| --- | --- |
| `/model`, `/reasoning`, `/tier`, `/fast` | Use model, effort and speed choices advertised by the runtime |
| `/config`, `/summary`, `/permissions` | Set session controls |
| `/status`, `/usage`, `/account` | Inspect runtime, usage and sign-in status |
| `/new`, `/resume`, `/rename`, `/compact` | Manage this project's conversation |
| `/plan <task>`, `/review`, `/diff`, `/stop`, `/close`, `/help` | Plan, review Git changes, inspect proposed edits, interrupt, close the dock or list commands |

When edits are pending, **Enter** in an empty composer or `/diff` opens review. In review, **Enter** opens the Apply confirmation and **Escape** returns to chat. Close the dock with **×**. Reopen it with **Open ChatGPT Coding Assistant** from Winc's command palette.

## Coding and edit review

- **Ask** uses read-only coding execution and streams the answer into the conversation. **Stop** requests interruption.
- Explain sends the selected editor text explicitly; it does not save the document first.
- **Edit** copies a bounded set of Git-listed text files to a private snapshot for the requested changes.
  Invoked from an editor, it overlays the active document's unsaved content. Other unsaved files
  block the operation rather than being overwritten or silently ignored.
- On completion, choose **Review**, inspect the diff for every proposed file, then choose **Apply** and confirm.
- Winc validates the workspace, paths, current contents and open-window ownership before applying
  a group of text changes. Changed destinations are rejected. Applied buffers remain unsaved so
  ordinary save/conflict/undo behavior is preserved.
- Stop waits for a runtime interruption acknowledgement. It does not claim to undo commands that
  already ran. Approvals are single-use native confirmations; unsupported tool requests fail closed.
- **New** starts a fresh conversation. **History** lists only conversations created by this plugin under the current account and project.
  Read-only conversations can be resumed; isolated edit sessions are intentionally transient.

The local history index stores up to 30 conversations and about 3 MiB per account/project scope,
with private file permissions. It may contain code and prompts. Codex maintains its own runtime
session files in the dedicated profile. Ending the Winc integration session discards transient edit snapshots;
apply or inspect a proposal before closing the tab. Changing integration settings stops that session.

Snapshots exclude typical credential files, ignored files, binaries, symlinks, dependency/build
folders and oversized files. These filters are not an OS security boundary. Effective filesystem
and network access is governed by Codex's actual sandbox/policy. Review the task and attachments
before sending private code. Snapshot limits are 5,000 entries, 1 MiB per text file and 32 MiB total.
Deletion proposals currently require manual review in the retained snapshot. Inline completions, rename and delete application, and remote workspaces remain on the roadmap.

## Development

```sh
python3 plugins/chatgpt/chatgpt.py --check
winc plugin check plugins/chatgpt
winc plugin pack plugins/chatgpt -o chatgpt.zip
python3 -m unittest discover -s tests
```

Tests cover a fake runtime, real private stdio transport and a signed-out official runtime handshake.
Live verification exercised the official model catalog, reasoning selection and a model request in a disposable project with an existing ChatGPT sign-in.
No real OAuth cache, device code or personal token belongs in fixtures, logs, Git or CI secrets.
