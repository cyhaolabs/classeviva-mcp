from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import shutil
import sys
import webbrowser
from contextlib import redirect_stdout
from pathlib import Path

from classeviva_mcp import __version__, server
from classeviva_mcp.classroom_auth import ClassroomAuthError, connect, disconnect
from classeviva_mcp.classroom_ical import validate_ical_url
from classeviva_mcp.client import ClasseVivaAuthError, ClasseVivaError, SpaggiariClient
from classeviva_mcp.clients import CLIENT_FORMATS, format_client_guidance, get_client_spec
from classeviva_mcp.credentials import (
    CredentialStore,
    MissingCredentialsError,
    StoredCredentials,
    find_google_desktop_secret_files,
)
from classeviva_mcp.network import detected_proxy, tls_backend_label
from classeviva_mcp.server import _normalize_class_code, mcp

_HELP_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Avvio e configurazione", ("setup", "demo", "login", "config", "doctor", "logout", "wipe")),
    (
        "Dati dal terminale (JSON)",
        ("today", "agenda", "homework", "lessons", "grades", "absences", "notices", "materials", "announcements", "snapshot"),
    ),
    ("Google Classroom", ("classroom", "set-classroom-url")),
    ("Server e accesso remoto", ("serve", "remote-setup", "remote-revoke")),
)


class _GroupedHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Renders subcommands grouped by topic instead of one flat alphabetical list."""

    def _format_action(self, action: argparse.Action) -> str:
        if isinstance(action, argparse._SubParsersAction):
            by_name = {choice.dest: choice.help or "" for choice in action._choices_actions}
            seen: set[str] = set()
            lines: list[str] = []
            for group_title, names in _HELP_GROUPS:
                present = [name for name in names if name in by_name]
                if not present:
                    continue
                lines.append(f"\n  {group_title}:")
                for name in present:
                    seen.add(name)
                    lines.append(f"    {name:<20} {by_name[name]}")
            leftover = [name for name in by_name if name not in seen]
            if leftover:
                lines.append("\n  Altri comandi:")
                for name in leftover:
                    lines.append(f"    {name:<20} {by_name[name]}")
            return "\n".join(lines).lstrip("\n") + "\n"
        return super()._format_action(action)


def _looks_ephemeral(path: Path) -> bool:
    """True when ``path`` lives inside uv's cache (e.g. an ``uvx`` throwaway env).

    ``uvx classeviva-mcp login`` runs from ``<uv cache>/archive-v0/<hash>/`` and
    puts that folder's ``Scripts``/``bin`` first on PATH. Pointing an MCP
    client at that executable works once, then breaks as soon as uv prunes or
    refreshes its cache (``uv cache clean``, a new release, a school PC that
    wipes AppData at logoff...).
    """
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    parts = [p.lower() for p in resolved.parts]
    if any(p.startswith(("archive-v", "builds-v", "environments-v")) for p in parts):
        return True
    for first, second in zip(parts, parts[1:], strict=False):
        if (first, second) in {("uv", "cache"), (".cache", "uv")}:
            return True
    cache_dir = os.environ.get("UV_CACHE_DIR", "").strip()
    if cache_dir:
        try:
            resolved.relative_to(Path(cache_dir).resolve())
            return True
        except (ValueError, OSError):
            pass
    return False


def _running_from_ephemeral_env() -> bool:
    return _looks_ephemeral(Path(sys.prefix)) or _looks_ephemeral(Path(sys.executable))


def _cli_cmd() -> str:
    """Command prefix matching how the user invoked this process."""
    if _running_from_ephemeral_env():
        return "uvx classeviva-mcp"
    return "classeviva-mcp"


def _redact_home_path(value: Path | str) -> str:
    """Replaces the current user's home directory prefix with ``~``."""
    text = str(value)
    home = Path.home()
    candidates: list[str] = []
    for raw in (home,):
        s = str(raw)
        if s and s not in candidates:
            candidates.append(s)
        try:
            resolved = str(raw.resolve())
            if resolved and resolved not in candidates:
                candidates.append(resolved)
        except OSError:
            pass
    for home_str in sorted(candidates, key=len, reverse=True):
        if sys.platform == "win32":
            for variant in (home_str, home_str.replace("\\", "/")):
                if text.lower().startswith(variant.lower()):
                    rest = text[len(variant):]
                    if not rest or rest[0] in ("\\", "/"):
                        return "~" + rest
        else:
            if text == home_str:
                return "~"
            if text.startswith(home_str + os.sep) or text.startswith(home_str + "/"):
                return "~" + text[len(home_str):]
    return text


def _find_uvx() -> str:
    uvx = shutil.which("uvx")
    if uvx:
        return uvx
    uv = shutil.which("uv")
    if uv:
        sibling = Path(uv).with_name("uvx.exe" if sys.platform == "win32" else "uvx")
        if sibling.exists():
            return str(sibling)
    return "uvx"


def _resolve_launch_command() -> tuple[str, list[str], str]:
    """Returns ``(command, args, kind)`` for a stable way to start the server.

    ``kind`` is ``dev`` (local checkout), ``installed`` (``uv tool install`` /
    pip, stable path) or ``uvx`` (run on demand, survives cache cleanups).
    """
    pkg_dir = Path(__file__).resolve().parent.parent.parent
    if (pkg_dir / "pyproject.toml").exists() and not _looks_ephemeral(pkg_dir):
        uv_bin = shutil.which("uv") or "uv"
        return uv_bin, ["run", "--directory", str(pkg_dir), "classeviva-mcp"], "dev"

    installed_bin = shutil.which("classeviva-mcp")
    if installed_bin and not _running_from_ephemeral_env() and not _looks_ephemeral(Path(installed_bin)):
        return str(Path(installed_bin).absolute()), [], "installed"

    return _find_uvx(), ["classeviva-mcp"], "uvx"


def _build_ready_mcp_config(client: str = "generic") -> str:
    """Builds a copy-pasteable MCP config with absolute paths for ``client``.

    GUI clients that spawn the server directly cannot resolve bare command names,
    so we always point to a concrete executable (``classeviva-mcp``, ``uv`` or
    ``uvx``) and never to a file inside uv's cache.
    """
    command, args, _kind = _resolve_launch_command()
    return get_client_spec(client).render_snippet(command, args)


def _launch_advice(client: str = "generic") -> list[str]:
    """Human hints about the chosen launch method (printed by login/config/doctor)."""
    _command, _args, kind = _resolve_launch_command()
    cmd = _cli_cmd()
    label = get_client_spec(client).format_label
    if kind == "uvx":
        return [
            f"Stai usando `uvx`: questo {label} avvia il server tramite uvx e non punta alla",
            "cache di uv (che viene svuotata e cambierebbe percorso). Il primo avvio",
            "dal client AI può richiedere ~30 secondi per scaricare le dipendenze.",
            "Per un avvio istantaneo e un percorso fisso installalo una volta con:",
            "    uv tool install classeviva-mcp",
            f"e rigenera la configurazione con `{cmd} config --client {client}`.",
        ]
    return []


def _credential_backend_label(backend: str) -> tuple[str, str]:
    """Returns a friendly name and a short description for the storage backend."""
    if backend == "keyring":
        return (
            "Keyring di sistema",
            "Gestione Credenziali Windows / Portachiavi macOS / Secret Service Linux",
        )
    if backend == "dpapi":
        return ("Archivio cifrato Windows (DPAPI)", "Protezione legata al tuo account utente")
    return ("File locale in chiaro", "Attivato esplicitamente con --allow-insecure-plaintext")


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _stored_username(store: CredentialStore) -> str:
    """Username of the credentials currently stored (env excluded), or ''."""
    try:
        creds = store.load()
    except Exception:  # noqa: BLE001 - nothing stored
        return ""
    return creds.username if creds.source != "env" else ""


def _env_overrides_active() -> bool:
    return bool(os.getenv("CLASSEVIVA_USER", "").strip() and os.getenv("CLASSEVIVA_PASSWORD", "").strip())


async def _cmd_login(args: argparse.Namespace) -> int:
    store = CredentialStore(allow_insecure_plaintext=args.allow_insecure_plaintext)
    if getattr(args, "browser", False):
        return await _cmd_login_browser(args, store)
    if not sys.stdin.isatty():
        cmd = _cli_cmd()
        print(
            "Errore: `login` va eseguito in un terminale interattivo (PowerShell, Terminale),\n"
            "non dalla chat o dagli strumenti dell'agente AI: la password non deve passare\n"
            f"dalla conversazione. Se sei un agente usa `{cmd} login --browser` così la persona\n"
            "inserisce le credenziali in una pagina locale del proprio computer.",
            file=sys.stderr,
        )
        return 1
    print()
    print("=" * 64)
    print("  ClasseViva MCP - Login sicuro")
    print("=" * 64)
    print()
    print("  Inserisci la tua email personale oppure il codice Studente (S...)")
    print("  o Genitore (G...). Le credenziali restano sul tuo computer.")
    print()

    # Fail fast if there is no secure place to store the credentials: better
    # to know before typing the password than after.
    try:
        backend = store.probe_storage()
    except RuntimeError as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        return 1

    username = input("1. Email o Codice Utente ClasseViva: ").strip()
    if not username:
        print("Errore: utente vuoto.", file=sys.stderr)
        return 1
    if any(ch.isspace() for ch in username) or _has_control_chars(username):
        print("Errore: l'utente non può contenere spazi o caratteri invisibili.", file=sys.stderr)
        return 1

    cmd = _cli_cmd()
    previous = _stored_username(store)
    if previous and previous.casefold() != username.casefold():
        print(f"Per cambiare account, arresta il server e usa prima `{cmd} logout --purge`.", file=sys.stderr)
        return 1
    retained = any(path.exists() for path in (store.context_file, store.attachments_dir, store.didactics_dir))
    if not previous and retained and not args.keep_local_data:
        print(
            f"Esistono dati conservati da un login precedente. Per un altro account usa `{cmd} logout --purge`; "
            f"per lo stesso account usa `{cmd} login --keep-local-data`.",
            file=sys.stderr,
        )
        return 1
    password = getpass.getpass("2. Password ClasseViva (nascosta mentre scrivi): ")
    # Pasting can append a newline/CR; never strip regular spaces, they may be real.
    password = password.rstrip("\r\n")
    if not password:
        print("Errore: password vuota.", file=sys.stderr)
        return 1
    if _has_control_chars(password):
        print(
            "Errore: la password contiene caratteri di controllo (es. ^V). Succede incollando\n"
            "con Ctrl+V in alcune console Windows: incolla col tasto destro del mouse,\n"
            "usa Windows Terminal oppure digitala a mano.",
            file=sys.stderr,
        )
        return 1
    if password != password.strip():
        print(
            "Attenzione: la password inizia o finisce con uno spazio. Se non è voluto,\n"
            "rilancia `login` e ricopiala senza spazi.",
            file=sys.stderr,
        )

    school_class = input("3. La tua Classe e Sezione [es. 5BI, premi Invio per configurarla dopo]: ").strip()
    if school_class:
        try:
            school_class = _normalize_class_code(school_class)
        except ValueError as exc:
            print(f"Errore classe: {exc}", file=sys.stderr)
            return 1
    course_name = input("4. Indirizzo di studio [es. Informatica, premi Invio per saltare]: ").strip()
    # Validate the credentials against Spaggiari BEFORE storing them: a wrong
    # password must never end up in the Keyring or in the fallback file.
    candidate = StoredCredentials(
        username=username,
        password=password,
        source="login",
    )

    probe_client = SpaggiariClient(store=store, credentials=candidate, persist_session=False)
    try:
        profile = await probe_client.get_profile()
    except ClasseVivaAuthError as exc:
        print(f"\n[ERRORE LOGIN] {exc}", file=sys.stderr)
        print("Nessuna nuova credenziale e' stata salvata.", file=sys.stderr)
        previous = _stored_username(store)
        if previous:
            print(
                "Restano salvate le credenziali precedenti: il server MCP\n"
                f"e `doctor` continueranno a usarle. Per rimuoverle: `{cmd} logout`.",
                file=sys.stderr,
            )
        return 1
    except ClasseVivaError as exc:
        print(f"\n[ERRORE CONNESSIONE] {exc}", file=sys.stderr)
        print("Nessuna credenziale e' stata salvata (password non verificata).", file=sys.stderr)
        return 1
    finally:
        await probe_client.aclose()

    try:
        backend = store.save(username=username, password=password)
    except (RuntimeError, OSError):
        print("Errore durante il salvataggio locale delle credenziali.", file=sys.stderr)
        return 1

    if school_class or course_name:
        ctx = store.load_student_context()
        if school_class:
            ctx.school_class = school_class
        if course_name:
            ctx.course_name = course_name
        store.save_student_context(ctx)

    backend_label, backend_detail = _credential_backend_label(backend)
    print()
    print("=" * 64)
    print("  LOGIN COMPLETATO")
    print("=" * 64)
    print()
    print(f"  Account    : {profile.account_type.upper()}")
    print(f"  Sicurezza  : {backend_label}")
    print(f"               {backend_detail}")
    print(f"  Google Classroom è separato: `{cmd} classroom login --help`.")
    if getattr(args, "quiet_config", False):
        print()
        return 0
    print()
    client_name = getattr(args, "client", "generic")
    spec = get_client_spec(client_name)
    print("-" * 64)
    print(f"  CONFIGURAZIONE MCP ({spec.display_name} - {spec.format_label})")
    print("-" * 64)
    print()
    for line in format_client_guidance(spec):
        print("  " + line)
    print()
    print("  La configurazione è specifica di questo computer: su un'altra")
    print(f"  macchina esegui di nuovo `{cmd} login` o `{cmd} config`.")
    print(f"  Altri client: `{cmd} config --client <nome>` (es. claude-desktop, cursor, vscode, codex).")
    print()
    print("-" * 64)
    for line in _build_ready_mcp_config(client_name).splitlines():
        print("  " + line)
    print("-" * 64)
    for line in _launch_advice(client_name):
        print("  " + line)
    if _env_overrides_active():
        print()
        print("  ATTENZIONE: CLASSEVIVA_USER/CLASSEVIVA_PASSWORD sono impostate e hanno")
        print("  la precedenza sulle credenziali appena salvate.")
    print()
    return 0


async def _cmd_setup(args: argparse.Namespace) -> int:
    """Guided, idempotent end-to-end setup for humans and AI agents."""
    from classeviva_mcp.setup_cmd import (
        apply_client_change,
        changes_to_dicts,
        detect_installed_clients,
        restart_hint,
        verify_mcp_stdio_server,
    )

    as_json = bool(getattr(args, "json", False))
    dry_run = bool(getattr(args, "dry_run", False))
    remove = bool(getattr(args, "remove", False))
    yes = bool(getattr(args, "yes", False))
    no_login = bool(getattr(args, "no_login", False))
    requested_clients: list[str] = list(getattr(args, "client", None) or [])
    interactive = sys.stdin.isatty() and not yes and not as_json
    cmd = _cli_cmd()

    store = CredentialStore(allow_insecure_plaintext=args.allow_insecure_plaintext)
    command, launch_args, launch_kind = _resolve_launch_command()

    # Step 1: Login if missing (unless --no-login, --remove, or --dry-run).
    login_info: dict[str, object] = {"status": "skipped", "required": False}
    if not remove and not no_login:
        try:
            store.load()
            login_info = {"status": "already_configured", "required": False}
        except MissingCredentialsError:
            login_info = {"status": "needed", "required": True}
            if not dry_run:
                if sys.stdin.isatty():
                    login_ns = argparse.Namespace(
                        allow_insecure_plaintext=args.allow_insecure_plaintext,
                        keep_local_data=False,
                        client="generic",
                        quiet_config=True,
                        browser=False,
                    )
                    with redirect_stdout(sys.stderr if as_json else sys.stdout):
                        rc = await _cmd_login(login_ns)
                    if rc != 0:
                        login_info["status"] = "failed"
                        if as_json:
                            print(
                                json.dumps(
                                    {
                                        "ok": False,
                                        "dry_run": dry_run,
                                        "action": "setup",
                                        "login": login_info,
                                        "changes": [],
                                        "server_check": {"ran": False, "ok": False, "tools_count": 0, "error": None},
                                        "next_step": f"Riprova con `{cmd} login` nel terminale.",
                                    },
                                    ensure_ascii=False,
                                    indent=2,
                                )
                            )
                        return rc
                    login_info = {"status": "logged_in", "required": False}
                else:
                    with redirect_stdout(sys.stderr if as_json else sys.stdout):
                        rc = await _setup_non_interactive_login(args)
                    if rc != 0:
                        login_info["status"] = "failed"
                        if as_json:
                            print(
                                json.dumps(
                                    {
                                        "ok": False,
                                        "dry_run": dry_run,
                                        "action": "setup",
                                        "login": login_info,
                                        "changes": [],
                                        "server_check": {"ran": False, "ok": False, "tools_count": 0, "error": None},
                                        "next_step": f"Esegui `{cmd} login --browser` oppure riprova con `--no-login`.",
                                    },
                                    ensure_ascii=False,
                                    indent=2,
                                )
                            )
                        return rc
                    login_info = {"status": "logged_in", "required": False}

    # Step 2: Discover or select clients.
    detected = detect_installed_clients()
    if requested_clients:
        seen_ids: list[str] = []
        for c in requested_clients:
            spec = get_client_spec(c)
            if spec.id not in seen_ids:
                seen_ids.append(spec.id)
        selected = [get_client_spec(c) for c in seen_ids]
    else:
        selected = list(detected)

    if interactive:
        print()
        print("=" * 64)
        print("  ClasseViva MCP - Configurazione guidata" + (" (rimozione)" if remove else ""))
        print("=" * 64)
        if not selected:
            print("Nessun client MCP installato rilevato automaticamente.")
            print(f"Usa `{cmd} config --client <nome>` oppure `{cmd} setup --client <nome>`.")
            return 0
        if not requested_clients:
            print("\nClient rilevati su questo computer:")
            for idx, spec in enumerate(selected, start=1):
                print(f"  {idx}. {spec.display_name} ({spec.id})")
            raw_choice = input(
                "\nQuali vuoi collegare? [Invio = tutti, numeri separati da virgola es. 1,2, oppure 'n' per annullare]: "
            ).strip()
            if raw_choice.lower() in ("n", "no", "q"):
                print("Operazione annullata.")
                return 1
            if raw_choice:
                picked: list[int] = []
                for token in raw_choice.split(","):
                    token = token.strip()
                    if token.isdigit() and 1 <= int(token) <= len(selected):
                        picked.append(int(token) - 1)
                if not picked:
                    print("Selezione non valida: operazione annullata.", file=sys.stderr)
                    return 1
                selected = [selected[i] for i in dict.fromkeys(picked)]

    # Show preview before writing anything.
    previews = [apply_client_change(spec, command, launch_args, remove=remove, dry_run=True) for spec in selected]
    if interactive and not dry_run:
        print("\nModifiche previste:")
        for item in previews:
            target_desc = item.path or (" ".join(item.command) if item.command else item.display_name)
            print(f"  - {item.display_name}: {item.message} [{target_desc}]")
        confirm = input("\nProcedere? [S/n]: ").strip().lower()
        if confirm not in ("", "s", "si", "y", "yes"):
            print("Operazione annullata.")
            return 1

    if not interactive and not yes and not dry_run:
        msg = "Modalità non interattiva: passa `--yes` per applicare le modifiche o `--dry-run` per l'anteprima."
        if as_json:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "dry_run": False,
                        "action": "remove" if remove else "setup",
                        "login": login_info,
                        "detected_clients": [s.id for s in detected],
                        "selected_clients": [s.id for s in selected],
                        "changes": changes_to_dicts(previews),
                        "server_check": {"ran": False, "ok": False, "tools_count": 0, "error": None},
                        "next_step": msg,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(msg, file=sys.stderr)
        return 2

    # Step 3: Apply changes (or keep preview on dry-run).
    changes = previews if dry_run else [
        apply_client_change(spec, command, launch_args, remove=remove, dry_run=False) for spec in selected
    ]

    # Step 4: Verify server startup over stdio like a client does.
    server_check: dict[str, object] = {"ran": False, "ok": True, "tools_count": 0, "error": None}
    if not dry_run and not remove:
        server_check = verify_mcp_stdio_server(command, launch_args)

    if remove and dry_run:
        next_step = f"Anteprima della rimozione. Per confermare rilancia `{cmd} setup --remove --yes` con gli stessi client."
    elif remove:
        next_step = "Riavvia i client modificati."
        if any(change.backup_path for change in changes):
            next_step += (
                " La copia indicata contiene il file identico a com’era prima della rimozione. "
                "Per tornare alla configurazione originale usa la copia creata prima del collegamento, se esiste."
            )
    elif dry_run:
        next_step = f"Rilancia `{cmd} setup --yes` per applicare queste modifiche."
    elif login_info.get("status") == "needed":
        next_step = f"Completa il login con `{cmd} login`, poi {restart_hint(changes)}"
    else:
        next_step = restart_hint(changes)

    all_ok = all(c.status != "error" for c in changes) and bool(server_check.get("ok", True))

    if as_json:
        print(
            json.dumps(
                {
                    "ok": all_ok,
                    "dry_run": dry_run,
                    "action": "remove" if remove else "setup",
                    "login": login_info,
                    "launch": {
                        "kind": launch_kind,
                        "command": _redact_home_path(command),
                        "args": [_redact_home_path(a) for a in launch_args],
                    },
                    "detected_clients": [s.id for s in detected],
                    "selected_clients": [s.id for s in selected],
                    "changes": changes_to_dicts(changes),
                    "server_check": server_check,
                    "next_step": next_step,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if all_ok else 1

    if not changes:
        print("Nessun client selezionato o rilevato.")
        print(f"Puoi indicarlo a mano con `{cmd} setup --client <nome>` (es. claude-desktop, cursor, vscode).")
    else:
        print()
        for item in changes:
            tag = {
                "configured": "[OK]",
                "already_configured": "[OK]",
                "removed": "[OK]",
                "not_present": "[i] ",
                "would_configure": "[DRY]",
                "would_remove": "[DRY]",
                "manual_required": "[MAN]",
                "error": "[ERR]",
            }.get(item.status, "[i] ")
            print(f"{tag} {item.display_name}: {item.message}")
            if item.backup_path:
                print(f"     Copia di riserva: {item.backup_path}")
            if item.status == "manual_required" and item.snippet:
                if item.path:
                    print(f"     Percorso: {item.path}")
                print("     Blocco da incollare:")
                for line in item.snippet.splitlines():
                    print("       " + line)

    if server_check.get("ran"):
        if server_check.get("ok"):
            print(f"\n[OK] Server MCP verificato via stdio ({server_check.get('tools_count')} strumenti pronti).")
        else:
            print(f"\n[FAIL] Verifica avvio server MCP: {server_check.get('error')}", file=sys.stderr)

    print(f"\n{next_step}")
    return 0 if all_ok else 1


async def _cmd_login_browser(args: argparse.Namespace, store: CredentialStore) -> int:
    from classeviva_mcp.browser_login import run_browser_login

    as_json = bool(getattr(args, "json", False))
    try:
        backend = store.probe_storage()
    except RuntimeError:
        if as_json:
            print(json.dumps({"ok": False, "status": "storage_error"}, ensure_ascii=False))
        else:
            print("non riuscito (archivio credenziali non disponibile)")
        return 1

    backend_label, _ = _credential_backend_label(backend)

    def _announce(url: str) -> None:
        print(
            f"Apri nel browser su questo computer per il login locale (scade in 5 minuti): {url}",
            file=sys.stderr,
            flush=True,
        )

    outcome = await run_browser_login(
        store,
        backend_label=backend_label,
        keep_local_data=bool(getattr(args, "keep_local_data", False)),
        open_browser=not bool(getattr(args, "no_open", False)),
        on_ready=_announce,
    )
    if as_json:
        print(json.dumps({"ok": outcome.ok, "status": outcome.status}, ensure_ascii=False))
    else:
        print("collegato" if outcome.ok else "non riuscito")
    return 0 if outcome.ok else 1


async def _setup_non_interactive_login(args: argparse.Namespace) -> int:
    """Hook invoked by `setup` when stdin is non-interactive and credentials are missing."""
    store = CredentialStore(allow_insecure_plaintext=args.allow_insecure_plaintext)
    login_ns = argparse.Namespace(
        allow_insecure_plaintext=args.allow_insecure_plaintext,
        keep_local_data=False,
        no_open=False,
        json=bool(getattr(args, "json", False)),
        browser=True,
    )
    return await _cmd_login_browser(login_ns, store)


def _cmd_config(args: argparse.Namespace) -> int:
    """Prints the MCP configuration snippet (stdout) and OS path/format guidance (stderr)."""
    spec = get_client_spec(args.client)
    print(_build_ready_mcp_config(spec.id))
    print(file=sys.stderr)
    for line in format_client_guidance(spec):
        print(line, file=sys.stderr)
    advice = _launch_advice(spec.id)
    if advice:
        print(file=sys.stderr)
        for line in advice:
            print(line, file=sys.stderr)
    return 0


async def _cmd_demo(args: argparse.Namespace) -> int:
    """Runs an offline fake school day preview using the real server code and MockTransport."""
    from datetime import timedelta

    from classeviva_mcp.demo import format_demo_day_json, format_demo_day_text
    from classeviva_mcp.models import now_rome

    server.enable_demo_mode()
    today = now_rome().date()
    today_iso = today.isoformat()
    tomorrow_iso = (today + timedelta(days=1)).isoformat()

    today_ctx = await server.get_today_context()
    lessons_data = await server.get_lessons(start_date=today_iso, end_date=today_iso)
    homework_data = await server.get_homework(start_date=tomorrow_iso, end_date=tomorrow_iso)
    grades_data = await server.get_grades(subject="Matematica")
    math_target = await server.calculate_grade_target(subject="Matematica", target_average=6.0)

    if getattr(args, "json", False):
        print(
            format_demo_day_json(
                today_ctx=today_ctx,
                lessons_data=lessons_data,
                homework_data=homework_data,
                grades_data=grades_data,
                math_target=math_target,
            )
        )
    else:
        print(
            format_demo_day_text(
                today_ctx=today_ctx,
                lessons_data=lessons_data,
                homework_data=homework_data,
                grades_data=grades_data,
                math_target=math_target,
                cli_cmd=_cli_cmd(),
            )
        )
    return 0


async def _cmd_doctor(args: argparse.Namespace) -> int:
    """Runs a privacy-safe diagnostic check (never prints names, grades, or passwords)."""
    store = CredentialStore(allow_insecure_plaintext=args.allow_insecure_plaintext)
    as_json = bool(getattr(args, "json", False))
    cmd = _cli_cmd()
    command, cmd_args, kind = _resolve_launch_command()
    redacted_cmd = _redact_home_path(command)
    redacted_args = [_redact_home_path(part) for part in cmd_args]
    redacted_data_dir = _redact_home_path(store.data_dir)
    ephemeral = _running_from_ephemeral_env()
    proxy_label = detected_proxy()
    tls_label = tls_backend_label()

    report: dict[str, object] = {
        "ok": False,
        "version": __version__,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "invocation": cmd,
        "ephemeral_env": ephemeral,
        "launch": {"kind": kind, "command": redacted_cmd, "args": redacted_args},
        "network": {"proxy": proxy_label, "tls": tls_label},
        "credentials": {
            "available": False,
            "source": None,
            "identifier_kind": None,
            "data_dir": redacted_data_dir,
            "session_cached": store.session_file.exists(),
            "env_override": _env_overrides_active(),
        },
        "spaggiari": {"login_ok": False, "account_type": None, "subjects_ok": False, "error": None},
        "next_step": None,
    }

    if not as_json:
        print("=== ClasseViva MCP - Diagnostica (Privacy-Safe) ===")
        print(f"[i]  Versione {__version__}, Python {sys.version.split()[0]}, {sys.platform}")
        print(f"[i]  Avvio consigliato  : {kind} -> {' '.join([redacted_cmd, *redacted_args])}")
        if ephemeral:
            print("[i]  In esecuzione dalla cache di uv (uvx): non usare questo percorso nella configurazione MCP.")
        print(f"[i]  Rete               : proxy {proxy_label}; TLS {tls_label}")

    try:
        creds = store.load()
        ident_kind = "email" if "@" in creds.username else "codice utente"
        creds_info = report["credentials"]
        assert isinstance(creds_info, dict)
        creds_info.update(
            {
                "available": True,
                "source": creds.source,
                "identifier_kind": ident_kind,
                "session_cached": store.session_file.exists(),
            }
        )
        if not as_json:
            print(f"[OK] Credenziali trovate (sorgente: {creds.source}, {ident_kind})")
            print(f"     Cartella dati      : {redacted_data_dir}")
            print(f"     Sessione in cache  : {'presente' if store.session_file.exists() else 'assente'}")
            if creds.source == "env":
                print("[i]  CLASSEVIVA_USER/CLASSEVIVA_PASSWORD hanno la precedenza sul Keyring.")
    except Exception:
        report["next_step"] = f"{cmd} login"
        if as_json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"[FAIL] Credenziali ClasseViva non disponibili: esegui `{cmd} login`.")
        return 1

    spaggiari_info = report["spaggiari"]
    assert isinstance(spaggiari_info, dict)
    client = SpaggiariClient(store=store)
    try:
        profile = await client.get_profile()
        spaggiari_info["login_ok"] = True
        spaggiari_info["account_type"] = profile.account_type
        if not as_json:
            print(f"[OK] Login Spaggiari riuscito (tipo account: {profile.account_type})")
    except ClasseVivaAuthError as exc:
        spaggiari_info["error"] = str(exc)
        report["next_step"] = f"{cmd} login"
        await client.aclose()
        if as_json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"[FAIL] Login Spaggiari fallito: {exc}")
            print(f"       Le credenziali salvate non sono valide: esegui `{cmd} login`")
            print("       (le vecchie vengono sostituite solo se la nuova password è corretta).")
        return 1
    except Exception:
        spaggiari_info["error"] = "Connessione a Spaggiari non riuscita."
        report["next_step"] = "Controlla la connessione o il proxy scolastico e riprova."
        await client.aclose()
        if as_json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print("[FAIL] Login Spaggiari fallito. Controlla la connessione e riprova.")
        return 1

    try:
        await client.get_subjects()
        spaggiari_info["subjects_ok"] = True
        if not as_json:
            print("[OK] Endpoint Materie raggiungibile.")
    except Exception:
        spaggiari_info["error"] = "Endpoint Materie non raggiungibile."
        if as_json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print("[WARN] Endpoint Materie non raggiungibile.")
        return 1
    finally:
        await client.aclose()

    report["ok"] = True
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("\nTUTTI I CONTROLLI SUPERATI! Il server MCP è pronto per i tuoi agent.")
    return 0


def _cmd_set_classroom_url(args: argparse.Namespace) -> int:
    url = (args.url or "").strip()
    if url:
        print(
            "Attenzione: passare il link come argomento puo' lasciarlo nella cronologia del terminale.",
            file=sys.stderr,
        )
    else:
        url = getpass.getpass(
            "Link segreto .ics di Google Classroom (input nascosto): "
        ).strip()
    if not url:
        print("Errore: URL vuoto.", file=sys.stderr)
        return 1
    try:
        clean = validate_ical_url(url)
    except ValueError as exc:
        print(f"Errore link iCal: {exc}", file=sys.stderr)
        return 1
    store = CredentialStore(allow_insecure_plaintext=args.allow_insecure_plaintext)
    try:
        store.save_classroom_ical_url(clean)
    except RuntimeError as exc:
        print(f"Errore salvataggio URL iCal: {exc}", file=sys.stderr)
        return 1
    print("[OK] URL iCal salvato nel Keyring o nell'archivio cifrato.")
    return 0


def _warn_google_revocation(revoked: bool) -> None:
    if not revoked:
        print(
            "Revoca Google non confermata. Rimuovi l'accesso dell'app da https://myaccount.google.com/permissions.",
            file=sys.stderr,
        )


async def _cmd_classroom(args: argparse.Namespace) -> int:
    store = CredentialStore()
    if args.classroom_command == "setup":
        urls = (
            "https://console.cloud.google.com/apis/library/classroom.googleapis.com",
            "https://console.cloud.google.com/auth/overview",
        )
        print("Configurazione rapida Google Classroom (1 sola volta):")
        print("1) Abilita 'Google Classroom API' in Google Cloud Console.")
        print("2) In 'Google Auth Platform -> Panoramica' scegli 'Interno' (se consentito) oppure 'Esterno' + il tuo account in 'Utenti di test'.")
        print("3) In 'Client -> Crea client' scegli 'App desktop' e clicca 'Scarica JSON'.")
        print("4) Poi esegui: classeviva-mcp classroom login --shred-file")
        if not getattr(args, "no_open", False):
            for u in urls:
                webbrowser.open(u)
        return 0
    if args.classroom_command == "login":
        if not sys.stdin.isatty():
            print("Esegui `classroom login` in un terminale sul PC con il browser.", file=sys.stderr)
            return 1
        secret_path: Path | None = args.client_secrets
        if secret_path is None:
            found = find_google_desktop_secret_files()
            if not found:
                print(
                    "[ERRORE] Nessun file client_secret*.json trovato in Download.\n"
                    "Esegui `classeviva-mcp classroom setup` per crearlo, oppure passa `--client-secrets <percorso>`.",
                    file=sys.stderr,
                )
                return 1
            secret_path = found[0]
            print(f"Trovato file OAuth nei Download: {secret_path.name}")
        print("Si apre Google nel browser: scegli il tuo account scolastico.")
        try:
            await connect(store, secret_path)
        except ClassroomAuthError as exc:
            print(f"[ERRORE] {exc}", file=sys.stderr)
            return 1
        except Exception:
            print("[ERRORE] Google non collegato: controlla il browser e l'archivio sicuro del sistema.", file=sys.stderr)
            return 1
        print("Google Classroom collegato in sola lettura (inclusi annunci dello Stream).")
        should_shred = bool(getattr(args, "shred_file", False))
        if not should_shred and not getattr(args, "keep_file", False):
            ans = input("Eliminare il file JSON dai Download ora che e salvato nel Keyring? [S/n]: ").strip().lower()
            should_shred = ans in ("", "s", "si", "y", "yes")
        if should_shred:
            try:
                secret_path.unlink(missing_ok=True)
                print(f"File locale rimosso: {secret_path.name}")
            except OSError:
                print(f"[AVVISO] Impossibile rimuovere {secret_path.name}; eliminalo manualmente.", file=sys.stderr)
        return 0
    try:
        revoked = await disconnect(store)
    except Exception:
        print("[ERRORE] Rimozione locale Google incompleta; verifica il Keyring e riprova.", file=sys.stderr)
        return 1
    print("Configurazione locale Classroom rimossa. ClasseViva resta collegato.")
    print("Rimuovi manualmente CLASSROOM_ICAL_URL e GOOGLE_ACCESS_TOKEN se configurate.")
    _warn_google_revocation(revoked)
    return 0 if revoked else 1


async def _cmd_wipe(args: argparse.Namespace) -> int:
    if not args.yes:
        if not sys.stdin.isatty():
            print("Usa `classeviva-mcp wipe --yes` in modalita non interattiva.", file=sys.stderr)
            return 2
        ans = input("Rimuovere TUTTE le credenziali, sessioni, cache locali e token Classroom da questo PC? [s/N]: ").strip().lower()
        if ans not in ("s", "si", "y", "yes"):
            print("Operazione annullata.")
            return 1
    store = CredentialStore()
    revoked = False
    try:
        revoked = await disconnect(store, purge_all=True)
    except Exception:
        revoked = False
    report = store.wipe_all()
    removed_dl = 0
    if args.remove_downloads:
        for f in find_google_desktop_secret_files():
            try:
                f.unlink(missing_ok=True)
                removed_dl += 1
            except OSError:
                report["errors"].append(f.name)
    set_env = [
        name for name in (
            "CLASSEVIVA_USER", "CLASSEVIVA_PASSWORD", "CLASSROOM_ICAL_URL",
            "GOOGLE_ACCESS_TOKEN", "CLASSEVIVA_MCP_TOKEN",
        )
        if os.environ.get(name, "").strip()
    ]
    rev_label = "ok" if revoked else "non confermata (controlla account Google)"
    print(
        f"[OK] Keyring: {report['keyring_remaining']} voci residue | "
        f"Cartella dati rimossa: {report['data_dir_removed']} | "
        f"Revoca Google: {rev_label}"
        + (f" | JSON Download rimossi: {removed_dl}" if args.remove_downloads else "")
    )
    if set_env:
        print(f"[AVVISO] Variabili d'ambiente ancora presenti nella shell (rimuovile a mano): {', '.join(set_env)}", file=sys.stderr)
    if report["errors"]:
        print(f"[ERRORE] Residui non rimossi: {', '.join(report['errors'])}", file=sys.stderr)
        return 1
    return 0 if report["keyring_remaining"] == 0 and report["data_dir_removed"] else 1


async def _cmd_cli_tool(args: argparse.Namespace) -> int:
    cmd = args.command
    try:
        if cmd == "today":
            data = await server.get_today_context(include_timetable=args.timetable)
        elif cmd == "agenda":
            data = await server.get_agenda(start_date=args.start, end_date=args.end, kind=args.kind)
        elif cmd == "homework":
            data = await server.get_homework(
                days_ahead=args.days, start_date=args.start, end_date=args.end,
                limit=args.limit, include_details=args.details,
            )
        elif cmd == "lessons":
            data = await server.get_lessons(start_date=args.start, end_date=args.end, subject=args.subject)
        elif cmd == "grades":
            data = await server.get_grades(subject=args.subject, period=args.period)
        elif cmd == "absences":
            data = await server.get_absences()
        elif cmd == "notices":
            data = await server.list_notices(query=args.query, unread_only=args.unread, limit=args.limit)
        elif cmd == "materials":
            data = await server.search_materials(query=args.query, source=args.source, limit=args.limit)
        elif cmd == "announcements":
            data = await server.get_classroom_announcements(query=args.query, limit=args.limit)
        elif cmd == "snapshot":
            data = await server.get_snapshot(days_ahead=args.days)
        else:
            print(f"Comando sconosciuto: {cmd}", file=sys.stderr)
            return 2
    except (MissingCredentialsError, ClasseVivaError, PermissionError, ValueError) as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        return 1
    data = server._annotate_demo_result(data)
    if args.compact:
        print(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


async def _cmd_logout(args: argparse.Namespace) -> int:
    store = CredentialStore()
    try:
        revoked = await disconnect(store, purge_all=args.purge)
    except RuntimeError as exc:
        print(f"[ERRORE] {exc}", file=sys.stderr)
        return 1
    if args.purge:
        print("Credenziali, sessione, contesto, cache e configurazione remota gestita rimossi.")
    else:
        print("Credenziali e sessione rimosse. Orario e note conservati.")
        print("Usa `logout --purge` per rimuovere anche contesto, cache e configurazione remota gestita.")
    print("Arresta i processi MCP e i ponti collegati; Spaggiari non revoca la sessione lato server.")
    print("Nota: le variabili d'ambiente non vengono modificate; rimuovile a mano se le usi.")
    _warn_google_revocation(revoked)
    return 0 if revoked else 1


def _cmd_serve(args: argparse.Namespace) -> int:
    """Starts the MCP server on the requested transport."""
    if getattr(args, "demo", False) or os.getenv("CLASSEVIVA_DEMO", "").strip().lower() in ("1", "true", "yes", "on"):
        server.enable_demo_mode()
    if args.transport == "stdio":
        mcp.run()
        return 0

    from classeviva_mcp.http_server import is_loopback, normalize_public_url, resolve_token, run_http_server

    store = CredentialStore()
    if not is_loopback(args.host) and not args.allow_lan:
        print(
            "Errore: --host diverso da 127.0.0.1 espone HTTP non cifrato sulla rete.\n"
            "Pubblica il server con un tunnel HTTPS (Tailscale Funnel, Cloudflare Tunnel) lasciando\n"
            "--host 127.0.0.1, oppure aggiungi --allow-lan se sai cosa stai facendo (es. Docker).",
            file=sys.stderr,
        )
        return 2

    public_url: str | None = None
    if args.public_url:
        try:
            public_url = normalize_public_url(args.public_url)
        except ValueError as exc:
            print(f"Errore: {exc}", file=sys.stderr)
            return 2

    auth_mode = args.auth or ("oauth" if public_url else "token")
    if auth_mode == "oauth":
        from classeviva_mcp.oauth import LocalOAuthProvider

        if not public_url:
            print("Errore: --auth oauth richiede --public-url (l'indirizzo HTTPS del tunnel).", file=sys.stderr)
            return 2
        provider = LocalOAuthProvider(
            read_state=store.load_oauth_state,
            write_state=store.save_oauth_state,
            public_url=public_url,
            resource_url=f"{public_url}{args.mcp_path}",
        )
        if not provider.has_owner():
            print("Errore: esegui prima `classeviva-mcp remote-setup` per creare la passphrase.", file=sys.stderr)
            return 2
        run_http_server(
            mcp,
            host=args.host,
            port=args.port,
            path=args.mcp_path,
            public_url=public_url,
            oauth_provider=provider,
        )
        return 0

    token, source = resolve_token(args.token_file or None, store.data_dir, store.load_mcp_token())
    if source == "generato automaticamente":
        store.save_mcp_token(token)
        print(f"Token generato e salvato in: {store.mcp_token_file}", file=sys.stderr)
    if args.print_token:
        print(token, flush=True)
    run_http_server(mcp, host=args.host, port=args.port, token=token, path=args.mcp_path, public_url=public_url)
    return 0


def _cmd_remote_setup(args: argparse.Namespace) -> int:
    """Creates (or rotates) the owner passphrase used to approve remote connectors."""
    from classeviva_mcp.oauth import (
        MIN_OWNER_PHRASE_CHARS,
        OWNER_PHRASE_MESSAGES,
        owner_passphrase_problem,
        set_owner_passphrase,
    )

    store = CredentialStore()
    try:
        existing = bool(store.load_oauth_state().get("owner"))
    except Exception:  # noqa: BLE001 - unreadable state is replaced
        existing = False
    if existing and not args.rotate:
        print("Accesso remoto già configurato. Usa `remote-setup --rotate` per una nuova passphrase")
        print("(scollega anche tutte le app già collegate).")
        return 0
    if not sys.stdin.isatty():
        print("Errore: `remote-setup` va eseguito in un terminale interattivo.", file=sys.stderr)
        return 1
    print("Scegli la passphrase del proprietario: la userai per approvare ogni app collegata.")
    print(f"Almeno {MIN_OWNER_PHRASE_CHARS} caratteri; una frase di 4-5 parole è facile da digitare sul telefono.")
    passphrase = getpass.getpass("Passphrase (nascosta): ")
    problem = owner_passphrase_problem(passphrase)
    if problem:
        # Fixed text looked up by code: nothing derived from the secret is printed.
        print("Errore: " + OWNER_PHRASE_MESSAGES[problem], file=sys.stderr)
        return 1
    if getpass.getpass("Ripeti la passphrase: ") != passphrase:
        print("Errore: le due passphrase non coincidono.", file=sys.stderr)
        return 1
    set_owner_passphrase(store.load_oauth_state, store.save_oauth_state, passphrase)
    port = args.port
    print()
    print("=" * 64)
    print("  ACCESSO REMOTO (OAuth) CONFIGURATO")
    print("=" * 64)
    print()
    print("  Salva la passphrase nel tuo gestore di password: qui ne resta solo un hash.")
    print()
    print("  1. Pubblica il server in HTTPS con un tunnel gratuito, ad esempio:")
    print(f"       tailscale funnel --bg {port}")
    print("     (oppure un Cloudflare Tunnel con il tuo dominio).")
    print("  2. Avvia il server con l'URL HTTPS del tunnel:")
    print(f"       classeviva-mcp serve --transport streamable-http --port {port} \\")
    print("         --public-url https://<nome-pc>.<tailnet>.ts.net")
    print("  3. Nell'app (Claude: Impostazioni > Connettori > Aggiungi connettore")
    print("     personalizzato; ChatGPT: Connettori in modalità sviluppatore)")
    print("     incolla l'URL  https://<...>/mcp  e approva con la passphrase.")
    print()
    print("  Revoca tutte le app collegate: classeviva-mcp remote-revoke")
    print()
    return 0


def _cmd_remote_revoke(args: argparse.Namespace) -> int:
    from classeviva_mcp.oauth import revoke_all

    store = CredentialStore()
    count = revoke_all(store.load_oauth_state, store.save_oauth_state)
    store.mcp_token_file.unlink(missing_ok=True)
    print(f"Revocate {count} sessioni OAuth e il token bearer salvato. Le app dovranno ricollegarsi.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    cmd = _cli_cmd()
    description = (
        "Server MCP e CLI locale per Spaggiari ClasseViva e Google Classroom.\n\n"
        "Per partire in 3 passi:\n"
        f"  1. Provalo senza account : {cmd} demo\n"
        f"  2. Configura account e AI: {cmd} setup\n"
        f"  3. Controlla che funzioni: {cmd} doctor"
    )
    parser = argparse.ArgumentParser(
        prog="classeviva-mcp",
        description=description,
        formatter_class=_GroupedHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<comando>")

    setup_p = sub.add_parser(
        "setup",
        help="Configura login, collega i client AI rilevati e verifica il server (ripetibile senza danni)",
    )
    setup_p.add_argument(
        "--client",
        action="append",
        choices=CLIENT_FORMATS,
        default=None,
        help="Client da collegare (ripetibile): " + ", ".join(CLIENT_FORMATS),
    )
    setup_p.add_argument("--yes", "-y", action="store_true", help="Conferma senza chiedere input interattivo")
    setup_p.add_argument("--dry-run", action="store_true", help="Mostra che cosa verrebbe modificato senza scrivere nulla")
    setup_p.add_argument("--json", action="store_true", help="Stampa il riepilogo in formato JSON")
    setup_p.add_argument("--no-login", action="store_true", help="Salta il controllo/esecuzione del login")
    setup_p.add_argument("--remove", action="store_true", help="Rimuove la voce ClasseViva dai client selezionati")
    setup_p.add_argument(
        "--allow-insecure-plaintext",
        action="store_true",
        help="Consenti il fallback in chiaro se Keyring e DPAPI non sono disponibili",
    )

    login = sub.add_parser(
        "login", help="Salva le credenziali nel Keyring di sistema (terminale o --browser locale)"
    )
    login.add_argument(
        "--browser",
        action="store_true",
        help="Apre una pagina locale monouso su 127.0.0.1 per fare il login senza passare dalla chat",
    )
    login.add_argument(
        "--no-open",
        action="store_true",
        help="Con --browser stampa solo l'URL locale senza aprire il browser automaticamente",
    )
    login.add_argument(
        "--json",
        action="store_true",
        help="Con --browser stampa l'esito in JSON minimale (collegato / non riuscito)",
    )
    login.add_argument(
        "--allow-insecure-plaintext",
        action="store_true",
        help="Consenti il fallback in chiaro se Keyring e DPAPI non sono disponibili",
    )
    login.add_argument("--verbose", action="store_true", help=argparse.SUPPRESS)
    login.add_argument("--keep-local-data", action="store_true", help="Riusa i dati locali conservati per lo stesso account")
    login.add_argument(
        "--client",
        choices=CLIENT_FORMATS,
        default="generic",
        help="Formato della configurazione MCP stampata (default: generic / mcpServers)",
    )

    config = sub.add_parser("config", help="Stampa la configurazione MCP per questo computer (nessun login richiesto)")
    config.add_argument(
        "--client",
        choices=CLIENT_FORMATS,
        default="generic",
        help="Client MCP: " + ", ".join(CLIENT_FORMATS),
    )

    demo = sub.add_parser(
        "demo",
        help="Mostra una giornata scolastica di prova senza account né rete",
    )
    demo.add_argument("--json", action="store_true", help="Stampa i dati di prova in formato JSON")

    doctor = sub.add_parser(
        "doctor", help="Verifica la connessione a Spaggiari senza stampare dati personali"
    )
    doctor.add_argument(
        "--allow-insecure-plaintext",
        action="store_true",
        help="Consenti la lettura del fallback in chiaro",
    )
    doctor.add_argument("--json", action="store_true", help="Output JSON strutturato (privacy-safe)")
    doctor.add_argument("--verbose", action="store_true", help=argparse.SUPPRESS)

    set_url = sub.add_parser(
        "set-classroom-url", help="Salva il link segreto .ics di Google Classroom senza passare dalla chat"
    )
    set_url.add_argument(
        "url",
        nargs="?",
        help="URL .ics (sconsigliato: resta nella cronologia; se omesso viene chiesto con input nascosto)",
    )
    set_url.add_argument(
        "--allow-insecure-plaintext",
        action="store_true",
        help="Consenti il fallback in chiaro se Keyring e DPAPI non sono disponibili",
    )

    logout = sub.add_parser("logout", help="Rimuove le credenziali e la sessione salvata")
    logout.add_argument(
        "--purge",
        action="store_true",
        help="Rimuovi anche contesto, cache di file e configurazione remota gestita",
    )

    wipe = sub.add_parser(
        "wipe",
        help="Rimuove credenziali, Keyring e cartella dati del programma (restano variabili d'ambiente e file esterni)",
    )
    wipe.add_argument("--yes", "-y", action="store_true", help="Non chiedere conferma")
    wipe.add_argument("--remove-downloads", action="store_true", help="Elimina anche i file client_secret*.json dai Download")

    classroom = sub.add_parser("classroom", help="Collega o scollega Google Classroom")
    classroom_sub = classroom.add_subparsers(dest="classroom_command", required=True)
    classroom_setup = classroom_sub.add_parser("setup", help="Istruzioni rapide e apertura Cloud Console per creare il JSON Desktop")
    classroom_setup.add_argument("--no-open", action="store_true", help="Stampa solo i passi senza aprire il browser")
    classroom_login = classroom_sub.add_parser("login", help="Autorizza Google nel browser locale con OAuth e PKCE")
    classroom_login.add_argument("--client-secrets", required=False, default=None, type=Path, help="Percorso al JSON Google Desktop app (opzionale: auto-cerca in Download)")
    classroom_login.add_argument("--shred-file", action="store_true", help="Elimina automaticamente il file JSON dopo aver salvato il grant nel Keyring")
    classroom_login.add_argument("--keep-file", action="store_true", help="Conserva il file JSON senza chiedere")
    classroom_sub.add_parser("logout", help="Rimuove le credenziali Classroom e revoca l'autorizzazione Google gestita")

    # Agent & Human CLI commands (JSON output; zero bloat)
    p_today = sub.add_parser("today", help="Contesto odierno, materie e orario scolastico")
    p_today.add_argument("--timetable", action="store_true", help="Includi l'orario settimanale completo")
    p_today.add_argument("--compact", action="store_true", help="Output JSON compatto su una riga")

    p_agenda = sub.add_parser("agenda", help="Eventi agenda (compiti, verifiche, annotazioni)")
    p_agenda.add_argument("--start", default="", help="Data inizio YYYY-MM-DD")
    p_agenda.add_argument("--end", default="", help="Data fine YYYY-MM-DD")
    p_agenda.add_argument("--kind", default="all", help="all, exam, homework, note")
    p_agenda.add_argument("--compact", action="store_true", help="Output JSON compatto su una riga")

    p_hw = sub.add_parser("homework", help="Compiti e verifiche ClasseViva + Classroom")
    p_hw.add_argument("--days", type=int, default=7, help="Giorni futuri (default 7)")
    p_hw.add_argument("--start", default="", help="Data inizio YYYY-MM-DD")
    p_hw.add_argument("--end", default="", help="Data fine YYYY-MM-DD")
    p_hw.add_argument("--limit", type=int, default=20, help="Numero massimo risultati")
    p_hw.add_argument("--details", action="store_true", help="Includi istruzioni complete")
    p_hw.add_argument("--compact", action="store_true", help="Output JSON compatto su una riga")

    p_les = sub.add_parser("lessons", help="Lezioni svolte e argomenti spiegati")
    p_les.add_argument("--subject", default="", help="Filtro materia")
    p_les.add_argument("--start", default="", help="Data inizio YYYY-MM-DD")
    p_les.add_argument("--end", default="", help="Data fine YYYY-MM-DD")
    p_les.add_argument("--compact", action="store_true", help="Output JSON compatto su una riga")

    p_gr = sub.add_parser("grades", help="Voti e medie per materia")
    p_gr.add_argument("--subject", default="", help="Filtro materia")
    p_gr.add_argument("--period", default="", help="Filtro periodo")
    p_gr.add_argument("--compact", action="store_true", help="Output JSON compatto su una riga")

    p_abs = sub.add_parser("absences", help="Assenze, ritardi e uscite")
    p_abs.add_argument("--compact", action="store_true", help="Output JSON compatto su una riga")

    p_not = sub.add_parser("notices", help="Circolari in bacheca (sola lettura)")
    p_not.add_argument("--query", default="", help="Filtro testo/classe")
    p_not.add_argument("--unread", action="store_true", help="Solo circolari non viste")
    p_not.add_argument("--limit", type=int, default=10, help="Numero massimo risultati")
    p_not.add_argument("--compact", action="store_true", help="Output JSON compatto su una riga")

    p_mat = sub.add_parser("materials", help="Materiali didattici ClasseViva e Classroom")
    p_mat.add_argument("--query", default="", help="Filtro titolo/materia")
    p_mat.add_argument("--source", default="all", choices=("all", "classeviva", "classroom"), help="Origine")
    p_mat.add_argument("--limit", type=int, default=10, help="Numero massimo risultati")
    p_mat.add_argument("--compact", action="store_true", help="Output JSON compatto su una riga")

    p_ann = sub.add_parser("announcements", help="Annunci testuali nello Stream di Google Classroom")
    p_ann.add_argument("--query", default="", help="Filtro testo/materia")
    p_ann.add_argument("--limit", type=int, default=10, help="Numero massimo risultati")
    p_ann.add_argument("--compact", action="store_true", help="Output JSON compatto su una riga")

    p_snap = sub.add_parser("snapshot", help="Snapshot completo dello studente")
    p_snap.add_argument("--days", type=int, default=7, help="Giorni futuri (default 7)")
    p_snap.add_argument("--compact", action="store_true", help="Output JSON compatto su una riga")

    serve = sub.add_parser(
        "serve", help="Avvia il server MCP su trasporto stdio (default) o streamable-http"
    )
    serve.add_argument(
        "--demo",
        action="store_true",
        help="Modalità prova offline con dati inventati (nessuna rete, nessun portachiavi)",
    )
    serve.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default="stdio",
        help="Trasporto MCP: stdio (default, locale) oppure streamable-http (richiede un token)",
    )
    serve.add_argument(
        "--host",
        default="127.0.0.1",
        help="Indirizzo di ascolto per streamable-http (default: 127.0.0.1, solo locale)",
    )
    serve.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Porta di ascolto per streamable-http (default: 8765)",
    )
    serve.add_argument(
        "--mcp-path",
        default="/mcp",
        help="Percorso HTTP del server MCP (default: /mcp)",
    )
    serve.add_argument(
        "--token-file",
        default="",
        help="File con il bearer token (altrimenti CLASSEVIVA_MCP_TOKEN o token generato)",
    )
    serve.add_argument(
        "--print-token",
        action="store_true",
        help="Stampa il token bearer usato per streamable-http",
    )
    serve.add_argument(
        "--public-url",
        default="",
        help="Indirizzo HTTPS pubblico del tunnel (es. https://pc.tail1234.ts.net); attiva OAuth",
    )
    serve.add_argument(
        "--auth",
        choices=("oauth", "token"),
        default=None,
        help="oauth (default con --public-url: app Claude/ChatGPT) oppure token (header Bearer)",
    )
    serve.add_argument(
        "--allow-lan",
        action="store_true",
        help="Consenti --host diverso da 127.0.0.1 (HTTP non cifrato: solo reti fidate o Docker)",
    )

    remote_setup = sub.add_parser(
        "remote-setup", help="Configura l'accesso remoto OAuth (app mobile) con una passphrase nascosta"
    )
    remote_setup.add_argument("--rotate", action="store_true", help="Genera una nuova passphrase e scollega tutto")
    remote_setup.add_argument("--port", type=int, default=8765, help="Porta usata negli esempi (default 8765)")

    sub.add_parser("remote-revoke", help="Scollega tutte le app remote (OAuth e token bearer)")
    return parser


def _prepare_output() -> None:
    """Write UTF-8 to pipes and never crash on a legacy console.

    On Windows a redirected stream uses the ANSI code page, so programs reading the
    CLI (agents above all) would receive broken accents and invalid JSON.
    An explicit PYTHONIOENCODING still wins.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream.isatty() or os.environ.get("PYTHONIOENCODING"):
                stream.reconfigure(errors="replace")  # type: ignore[union-attr]
            else:
                stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> None:
    _prepare_output()
    parser = build_parser()
    args = parser.parse_args(argv)

    cli_tools = {
        "today", "agenda", "homework", "lessons", "grades",
        "absences", "notices", "materials", "announcements", "snapshot",
    }

    if args.command == "setup":
        sys.exit(asyncio.run(_cmd_setup(args)))
    elif args.command == "login":
        sys.exit(asyncio.run(_cmd_login(args)))
    elif args.command == "config":
        sys.exit(_cmd_config(args))
    elif args.command == "demo":
        sys.exit(asyncio.run(_cmd_demo(args)))
    elif args.command == "doctor":
        sys.exit(asyncio.run(_cmd_doctor(args)))
    elif args.command == "set-classroom-url":
        sys.exit(_cmd_set_classroom_url(args))
    elif args.command == "logout":
        sys.exit(asyncio.run(_cmd_logout(args)))
    elif args.command == "wipe":
        sys.exit(asyncio.run(_cmd_wipe(args)))
    elif args.command == "classroom":
        sys.exit(asyncio.run(_cmd_classroom(args)))
    elif args.command in cli_tools:
        sys.exit(asyncio.run(_cmd_cli_tool(args)))
    elif args.command == "serve":
        sys.exit(_cmd_serve(args))
    elif args.command == "remote-setup":
        sys.exit(_cmd_remote_setup(args))
    elif args.command == "remote-revoke":
        sys.exit(_cmd_remote_revoke(args))
    else:
        if sys.stdin.isatty():
            cmd = _cli_cmd()
            print("Questo è il server MCP di ClasseViva: di solito lo avvia il tuo client AI.")
            print(f"Per cominciare esegui `{cmd} setup` (oppure `{cmd} --help`).")
            sys.exit(0)
        mcp.run()


if __name__ == "__main__":
    main()
