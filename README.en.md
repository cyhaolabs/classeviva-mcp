<!-- mcp-name: io.github.cyhaolabs/classeviva-mcp -->

<img src="assets/icon.png" width="96" height="96" alt="A school backpack with a power plug">

# Ask your AI what homework you have tomorrow.

Connect Italy's Spaggiari ClasseViva school register to Claude, Codex, Cursor, VS Code, Gemini, and more. Runs locally on your computer, free and open source, independent project (not affiliated with Spaggiari).

> **1.8.0 will be on PyPI shortly.** Until then, in the commands below use `uvx --from https://github.com/cyhaolabs/classeviva-mcp/archive/refs/heads/main.zip classeviva-mcp` instead of `uvx classeviva-mcp`.

*Versione italiana in [README.md](README.md).*

![Real output of classeviva-mcp demo](assets/demo-output.png)

## Try it right now, without an account

```bash
uvx classeviva-mcp demo
```

Prints a fictional school day for class 5BI (today's lessons, tomorrow's homework, and the grade needed in Math). No network calls, no keyring access.

## Install

### Claude Desktop, no terminal

1. Download the `.mcpb` bundle from the [latest release](https://github.com/cyhaolabs/classeviva-mcp/releases/latest).
2. Open **Claude Desktop → Settings → Extensions** and drag the file into the window.
3. Click **Install** and enter your ClasseViva username (or email) and password. Claude Desktop manages the extension’s credentials separately from those saved by the `login` command.

If Claude Desktop cannot open the `.mcpb` file, update the app or use the command below.

### One command (all clients)

```bash
uvx classeviva-mcp setup
```

The command guides you through login, finds AI clients, previews changes and checks that the server responds. It backs up existing files before editing them directly. When it runs a client’s own command, that client decides whether to make a backup.

If ClasseViva is missing after you restart Claude Desktop, open **Settings → Developer → Edit Config** and check that the file matches the path shown by `setup`.

If you do not have `uv` yet, install it in one line:

- **Windows (PowerShell):** `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- **macOS / Linux:** `curl -LsSf https://astral.sh/uv/install.sh | sh`

### Let your AI agent do it

Copy and paste this prompt into your AI chat:

> Install and configure `classeviva-mcp` using `uvx classeviva-mcp setup --yes`. Never ask me for my password in chat: if login is needed, run `uvx classeviva-mcp login --browser` so I can sign in on the local page on my computer.

### Quick install buttons

[![Install in VS Code](https://img.shields.io/badge/VS%20Code-Install%20MCP-007ACC?logo=visualstudiocode&logoColor=white)](https://vscode.dev/redirect/mcp/install?name=classeviva&config=%7B%22type%22%3A%22stdio%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22classeviva-mcp%22%5D%7D)
[![Install in Cursor](https://img.shields.io/badge/Cursor-Install%20MCP-111111?logo=cursor&logoColor=white)](https://cyhao.dev/classeviva-mcp#cursor)
[![Install in LM Studio](https://img.shields.io/badge/LM%20Studio-Install%20MCP-4B32C3)](https://lmstudio.ai/install-mcp?name=classeviva&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJjbGFzc2V2aXZhLW1jcCJdfQ%3D%3D)

After clicking a button, sign in once in your terminal with `uvx classeviva-mcp login` (or `uvx classeviva-mcp login --browser`). For manual configs across all 13 clients, see [docs/clients.md](docs/clients.md).

## What you can ask

| Question | What comes back |
| --- | --- |
| "What homework and exams do I have tomorrow?" | Merged list from ClasseViva and Google Classroom, sorted by date, with warnings if a source fails. |
| "What grade do I need in Math to reach 6.0?" | Current weighted average and the exact grade needed on the next test (or across two tests). |
| "What topics did the teacher cover before the last test?" | Classroom lessons and topics explained over the previous weeks. |
| "Are there new notices for class 5BI?" | Noticeboard circulars grouped as new, already seen by AI, or already read on the register. |
| "Read only class 5BI's part of the timetable PDF." | Extracts only pages/columns matching your class, or renders a single page as a PNG image. |
| "When is the next school holiday or long weekend?" | Upcoming official holidays and breaks from the school calendar. |

## Your data

- **Password.** The `login` command uses the OS keyring or, on Windows, an encrypted file tied to your user account. If neither is available, `--allow-insecure-plaintext` allows the password to be saved in plain text. Avoid this option and never enter your password in chat.
- **Data access.** Your AI client can read more data than you asked for and send it to its provider. For example, it may read every grade in a subject to answer a question about one test. The connector runs on your computer and contacts Spaggiari and, if you connect Classroom, Google. We run no central server.
- **Notices.** Opening an unread notice marks it as read on Spaggiari. Your assistant must ask for your permission first. The connector receives the assistant’s instruction and cannot check your reply in chat. By default, if it cannot tell whether you’ve read a notice, it leaves it unopened. It cannot excuse absences, submit homework or send messages.
- **Removing data.** Close your AI client and run `classeviva-mcp wipe` to remove the credentials and data saved by the program. The `logout --purge` command also clears saved credentials, sessions and managed local data. Remove the extension’s credentials separately in Claude Desktop settings. Environment variables, client configuration files and past chats remain. See [PRIVACY.md](PRIVACY.md).

## If you are an AI agent

Follow these exact steps to install and verify `classeviva-mcp` without ever asking for passwords in chat (see also [llms-install.md](llms-install.md) and [llms.txt](llms.txt)):

1. **Preview detected clients without modifying files:**
   ```bash
   uvx classeviva-mcp setup --dry-run --json
   ```
   Expected output: JSON with `detected_clients`, `login.required` (`true`/`false`), `changes`, and `next_step`.

2. **If `login.required` is `true`, launch local browser login for the user:**
   ```bash
   uvx classeviva-mcp login --browser --json
   ```
   Opens a one-time page on `127.0.0.1` (5-minute timeout). Stdout returns only `{"ok": true, "status": "connected"}` or `{"ok": false, "status": "..."}`.

3. **Connect detected (or specific) clients and run the stdio smoke test:**
   ```bash
   uvx classeviva-mcp setup --yes --no-login --json
   # Or target specific clients:
   uvx classeviva-mcp setup --client cursor --client claude-desktop --yes --no-login --json
   ```
   Expected output: JSON with `"ok": true`, `"server_check": {"ran": true, "ok": true, "tools_count": 22}`, and `"next_step"`. If a config file contains comments or invalid syntax, `setup` leaves it untouched and returns `"status": "manual_required"` with `path` and `snippet`.

4. **Verify connectivity without printing personal data:**
   ```bash
   uvx classeviva-mcp doctor --json
   ```
   Expected output: JSON with `"ok": true`, `"spaggiari": {"login_ok": true, "subjects_ok": true}`, and `~`-redacted paths.

5. **Test offline with zero credentials or network:**
   ```bash
   uvx classeviva-mcp serve --demo
   ```

**What NOT to do:**
- **Never ask** for ClasseViva email, user code, password, or Classroom `.ics` URL in chat.
- **Never write** passwords or tokens into MCP client configuration files.
- **Never pass** `allow_mark_as_read=True` to `read_notice_pdf` or `prepare_attachment` without explicit user consent.
- **Never overwrite** commented config files by hand when `setup` reports `manual_required`: show `path` and `snippet` to the user.

## FAQ

**Do I need to know how to code?**
No. On Claude Desktop just download and open the `.mcpb` file. On other clients paste one command (`uvx classeviva-mcp setup`).

**Does it work if I only sign in with Google or SPID?**
The ClasseViva API requires a ClasseViva password. Set one from the ClasseViva web portal, then sign in with it.

**Can I try it without my real credentials?**
Yes: run `uvx classeviva-mcp demo` in the terminal, or `uvx classeviva-mcp serve --demo` (or `CLASSEVIVA_DEMO=1`) to test all 22 tools against fictional class 5BI data.

**Can I use it on a shared school PC?**
Avoid shared OS accounts (the OS keyring isolates other OS users, not people sharing the same account). If you must, run `classeviva-mcp wipe --yes` before leaving. See [SECURITY.md](SECURITY.md#computer-pubblici-o-condivisi).

---

## Technical details

<details>
<summary>All 22 MCP tools and 6 prompts</summary>

Personal mode registers **22 tools**, **6 prompts**, and **8 resources** (plus temporary attachment resources). With `CLASSEVIVA_READ_ONLY_MODE=true`, only `get_today_context`, `list_notices`, `read_notice_pdf`, and `notices_brief` stay enabled.

| Category | MCP Tools | Notes |
| --- | --- | --- |
| Context & timetable | `get_today_context`, `update_student_context`, `save_class_timetable`, `get_snapshot` | `Europe/Rome` time, subjects, today/next school day lessons; full timetable via `include_timetable=True`. |
| Daily study | `get_homework`, `get_agenda`, `get_lessons` | `get_homework` merges ClasseViva and Classroom with partial-coverage warnings. |
| Grades & attendance | `get_grades`, `calculate_grade_target`, `get_absences`, `get_notes` | Weighted averages, target grade math, unjustified count, disciplinary notes (excluded from `get_snapshot`). |
| Materials & Classroom | `list_didactics`, `search_materials`, `get_classroom_announcements`, `read_didactics_item`, `download_didactics_item`, `prepare_attachment` | Paginated search, text extraction without saving, temporary single-use attachment handoff (including PDF page PNG). |
| Notices & school | `list_notices`, `read_notice_pdf`, `get_calendar`, `get_documents`, `get_schoolbooks` | With the default `allow_mark_as_read=False`, the connector leaves notices unopened if it cannot determine their read status. |

**MCP prompts:** `setup`, `daily_brief`, `recovery_plan`, `notices_brief`, `recap-settimanale`, `piano-recupero-materie`.

Source: [src/classeviva_mcp/server.py](src/classeviva_mcp/server.py).

</details>

<details>
<summary>All CLI commands</summary>

The package installs both `classeviva-mcp` and the short alias `classeviva`.

To disconnect clients, run `uvx classeviva-mcp setup --remove`. For each file it edits, the command shows the path to the backup made just before removal. To restore the exact file you had before connecting, use the backup made when you first connected, if available.

**For scripts** — Starting in 1.8.0, `homework`, `materials`, and `announcements` exit with code `1` when required credentials are missing.

| Group | Commands | Description |
| --- | --- | --- |
| Setup & account | `setup`, `demo`, `login [--browser]`, `config --client <name>`, `doctor [--json]`, `logout [--purge]`, `wipe` | Idempotent guided setup, offline demo, terminal/local-browser login, 13 client configs, privacy-safe diagnostics, cleanup. |
| Data (JSON / `--compact`) | `today`, `agenda`, `homework`, `lessons`, `grades`, `absences`, `notices`, `materials`, `announcements`, `snapshot` | Direct JSON CLI with filters (`--subject`, `--days`, `--query`, `--limit`, `--unread`). |
| Google Classroom | `classroom setup`, `classroom login`, `classroom logout`, `set-classroom-url` | Read-only OAuth PKCE or private `.ics` feed. |
| Server & remote | `serve [--demo]`, `remote-setup`, `remote-revoke` | Local `stdio` (default) or `streamable-http` with OAuth 2.1 or bearer token. |

Implementation: [src/classeviva_mcp/__main__.py](src/classeviva_mcp/__main__.py).

</details>

<details>
<summary>Google Classroom (optional)</summary>

```bash
classeviva-mcp classroom setup
classeviva-mcp classroom login --shred-file
```

If your school Workspace blocks external OAuth apps, use `classeviva-mcp set-classroom-url` for `.ics` deadlines. Full guide: [docs/classroom.md](docs/classroom.md).

</details>

<details>
<summary>Supported clients, mobile access, and Discord</summary>

- **13 desktop/CLI clients:** Claude Desktop, Claude Code, Codex, Cursor, VS Code, Windsurf, Gemini CLI, Antigravity, opencode, LM Studio, Zed, Goose, and generic (`mcpServers`). Exact OS paths and version notes in [docs/clients.md](docs/clients.md).
- **Mobile (Claude / ChatGPT):** self-hosted OAuth 2.1 over `streamable-http` behind an HTTPS tunnel. See [docs/clients.md](docs/clients.md#accesso-remoto-da-app-compatibili).
- **Discord:** no built-in bot; see the [DM bridge contract](docs/clients.md#discord).

</details>

<details>
<summary>Security under the hood</summary>

- **Default login storage.** OS keyring or Windows DPAPI fallback in [src/classeviva_mcp/credentials.py](src/classeviva_mcp/credentials.py). The login command checks credentials with Spaggiari before saving them.
- **Local browser login (`--browser`):** `127.0.0.1` only, random port, one-time path secret, 5-minute expiry, 5-attempt cap, strict `Host`/`Origin`/CSRF checks, body size limit, strict CSP, zero request logging in [src/classeviva_mcp/browser_login.py](src/classeviva_mcp/browser_login.py).
- **Network & SSRF:** host allowlists (`*.spaggiari.eu`, Google Classroom), OS proxy and TLS trust store (`truststore`), streamed size caps, notice read status checks in [src/classeviva_mcp/client.py](src/classeviva_mcp/client.py) and [src/classeviva_mcp/classroom_auth.py](src/classeviva_mcp/classroom_auth.py).

Full docs: [PRIVACY.md](PRIVACY.md) · [SECURITY.md](SECURITY.md).

</details>

<details>
<summary>Development</summary>

```bash
uv sync --extra dev
uv run pytest -q
uv run ruff check src tests
uv run mypy src
```

[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [MIT License](LICENSE) · [Notices](NOTICE.md) · [llms.txt](llms.txt) · [llms-install.md](llms-install.md)

</details>
