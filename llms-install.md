# Installing `classeviva-mcp` (AI Agent Playbook)

Use this procedure to install, authenticate, configure, and verify `classeviva-mcp` on the user's machine.

> 1.8.0 will be on PyPI shortly. Until `uvx classeviva-mcp@latest --version` prints 1.8.0, run every command below as `uvx --from https://github.com/cyhaolabs/classeviva-mcp/archive/refs/heads/main.zip classeviva-mcp …`.

## Hard rules

1. **Never ask the user for their ClasseViva username, password, or Classroom `.ics` URL in chat.**
2. **Never write credentials into MCP client config files** (`claude_desktop_config.json`, `mcp.json`, `config.toml`, etc.).
3. **Never pass `allow_mark_as_read=True`** to `read_notice_pdf` or `prepare_attachment` without asking the user first (opening an unread notice marks it as read on Spaggiari).
4. **Never overwrite commented or malformed config files** — `classeviva-mcp setup` detects comments and returns `manual_required` with the exact snippet and path to show the user.

## Step 1: Verify `uv` / `uvx` is available

```bash
uvx --version
```

If missing, install `uv`:
- Windows (PowerShell): `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`

## Step 2: Dry-run setup to inspect installed clients and login state

```bash
uvx classeviva-mcp setup --dry-run --json
```

Inspect the JSON fields:
- `login.required`: `true` if ClasseViva credentials are not stored yet.
- `detected_clients`: list of detected client slugs.
- `changes`: exact commands or file edits that would be applied.

## Step 3: Authenticate locally (only if `login.required` is `true`)

```bash
uvx classeviva-mcp login --browser --json
```

Tell the user to enter their ClasseViva credentials in the local `127.0.0.1` browser tab that opens (expires in 5 minutes, max 5 attempts, credentials verified against Spaggiari and saved to OS keyring/DPAPI).

Expected stdout:
- Success: `{"ok": true, "status": "connected"}`
- Failure: `{"ok": false, "status": "expired" | "too_many_attempts" | "storage_error"}`

## Step 4: Configure the MCP client(s) and verify stdio startup

```bash
uvx classeviva-mcp setup --yes --no-login --json
```

Or target specific clients (repeatable `--client`):

```bash
uvx classeviva-mcp setup --client cursor --client claude-desktop --yes --no-login --json
```

Supported `--client` values: `claude-desktop`, `claude-code`, `codex`, `cursor`, `vscode`, `windsurf`, `gemini-cli`, `antigravity`, `opencode`, `lmstudio`, `zed`, `goose`, `generic`.

Expected JSON:
- `"ok": true`
- `"server_check": {"ran": true, "ok": true, "server_name": "classeviva-mcp", "tools_count": 22}`
- `"next_step"`: exact restart instruction for the user.

If any entry in `changes` has `"status": "manual_required"`, show `path` and `snippet` to the user without editing that file.

## Step 5: Privacy-safe health check

```bash
uvx classeviva-mcp doctor --json
```

Expected JSON: `"ok": true` and `"spaggiari": {"login_ok": true, "subjects_ok": true}` (home paths are automatically redacted as `~`).

## Offline demo (no account required)

To test all 22 MCP tools offline with fictional class `5BI` data (zero network, zero keyring):

```bash
uvx classeviva-mcp demo
uvx classeviva-mcp serve --demo
```

## Removing configuration or credentials

- Remove from MCP clients only: `uvx classeviva-mcp setup --remove --yes --json`
  Client commands handle their own backups and may create none.
  Report each `changes[].backup_path` when present. It points to the file as it was immediately before removal. Restoring the exact pre-installation file requires the backup made during installation, if available.
- Claude Desktop manages extension credentials separately. Remove them in the extension settings.
- Remove credentials and program data directory: `uvx classeviva-mcp wipe --yes` (note: external env vars and client config files are not removed by `wipe`).
