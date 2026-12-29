"""Idempotent `classeviva-mcp setup` command for humans and AI agents."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from classeviva_mcp.clients import CLIENT_FORMATS, ClientSpec, get_client_spec


@dataclass
class ClientChange:
    client: str
    display_name: str
    status: str  # configured, already_configured, removed, not_present, would_configure, would_remove, manual_required, error
    method: str  # cli, file, manual
    path: str | None = None
    backup_path: str | None = None
    command: list[str] | None = None
    snippet: str | None = None
    message: str = ""


def _has_json_comments(text: str) -> bool:
    """Detects // or /* comments outside JSON string literals."""
    in_string = False
    escaped = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        else:
            if ch == '"':
                in_string = True
            elif ch == "/" and i + 1 < n and text[i + 1] in ("/", "*"):
                return True
        i += 1
    return False


def _has_hash_comments(text: str) -> bool:
    """Detects # comments outside single/double-quoted strings (TOML/YAML)."""
    in_single = False
    in_double = False
    escaped = False
    for ch in text:
        if in_double:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        else:
            if ch == '"':
                in_double = True
            elif ch == "'":
                in_single = True
            elif ch == "#":
                return True
    return False


def _copy_windows_permissions(source: Path, dest: Path) -> None:
    if os.name == "nt":
        import win32security as security

        flags = security.DACL_SECURITY_INFORMATION
        descriptor = security.GetFileSecurity(str(source), flags)
        if descriptor.GetSecurityDescriptorControl()[0] & security.SE_DACL_PROTECTED:
            flags |= security.PROTECTED_DACL_SECURITY_INFORMATION
        security.SetFileSecurity(str(dest), flags, descriptor)


def _backup_file(path: Path, now: datetime | None = None) -> Path:
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.name}.bak-{stamp}")
    counter = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak-{stamp}-{counter}")
        counter += 1
    # Create exclusively and protect the empty file before copying any secrets.
    with path.open("rb") as source, candidate.open("xb") as backup:
        _copy_windows_permissions(path, candidate)
        if os.name != "nt":
            shutil.copymode(path, candidate)
        shutil.copyfileobj(source, backup)
    shutil.copystat(path, candidate)
    return candidate


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    newline = "\n"
    if path.exists():
        with path.open("rb") as original:
            if original.readline().endswith(b"\r\n"):
                newline = "\r\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline=newline) as handle:
            if path.exists():
                _copy_windows_permissions(path, Path(tmp_name))
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _resolve_target_path(
    spec: ClientSpec,
    *,
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
) -> Path | None:
    primary = spec.config_path(platform=platform, env=env)
    legacy = spec.legacy_config_path(platform=platform, env=env)
    if primary is not None and primary.exists():
        return primary
    if legacy is not None and legacy.exists():
        return legacy
    return primary


def _format_toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(_format_toml_value(v) for v in value) + "]"
    raise TypeError(f"Unsupported TOML value: {type(value).__name__}")


def _dump_simple_toml(data: dict[str, Any]) -> str:
    """Minimal, lossless TOML serializer verified via tomllib round-trip before writing."""
    lines: list[str] = []

    def emit_table(mapping: dict[str, Any], prefix: list[str]) -> None:
        scalars: list[tuple[str, Any]] = []
        subtables: list[tuple[str, dict[str, Any]]] = []
        for k, v in mapping.items():
            if isinstance(v, dict):
                subtables.append((k, v))
            else:
                scalars.append((k, v))
        if prefix and (scalars or not subtables):
            header = ".".join(k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else json.dumps(k) for k in prefix)
            if lines and lines[-1] != "":
                lines.append("")
            lines.append(f"[{header}]")
        for k, v in scalars:
            key_s = k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else json.dumps(k)
            lines.append(f"{key_s} = {_format_toml_value(v)}")
        for k, sub in subtables:
            emit_table(sub, [*prefix, k])

    emit_table(data, [])
    return "\n".join(lines).strip() + "\n"


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return obj


def _edit_json_config(
    spec: ClientSpec,
    path: Path,
    command: str,
    args: list[str],
    *,
    remove: bool,
    dry_run: bool,
) -> ClientChange:
    snippet = spec.render_snippet(command, args)
    root_key = spec.json_root_key
    if not root_key:
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="manual_required",
            method="manual",
            path=str(path),
            snippet=snippet,
            message="Configurazione automatica non applicabile: incolla il blocco manualmente.",
        )

    existed = path.exists()
    data: dict[str, Any] = {}
    if existed:
        try:
            raw_text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="manual_required",
                method="manual",
                path=str(path),
                snippet=snippet,
                message=f"Impossibile leggere il file ({exc}): non è stato modificato.",
            )
        if _has_json_comments(raw_text):
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="manual_required",
                method="manual",
                path=str(path),
                snippet=snippet,
                message="Il file contiene commenti (JSONC): non è stato toccato. Aggiungi il blocco a mano.",
            )
        if raw_text.strip():
            try:
                parsed = json.loads(raw_text, object_pairs_hook=_unique_json_object)
            except ValueError:
                return ClientChange(
                    client=spec.id,
                    display_name=spec.display_name,
                    status="manual_required",
                    method="manual",
                    path=str(path),
                    snippet=snippet,
                    message="Il file non è JSON valido: non è stato modificato. Aggiungi il blocco a mano.",
                )
            if not isinstance(parsed, dict):
                return ClientChange(
                    client=spec.id,
                    display_name=spec.display_name,
                    status="manual_required",
                    method="manual",
                    path=str(path),
                    snippet=snippet,
                    message="Struttura JSON inattesa (radice non oggetto): file non modificato.",
                )
            data = parsed

    # Locate target container without touching unrelated keys.
    if spec.json_nested_key:
        root_section = data.get(root_key)
        if root_section is None:
            if remove:
                return ClientChange(
                    client=spec.id,
                    display_name=spec.display_name,
                    status="not_present",
                    method="file",
                    path=str(path),
                    message="Voce `classeviva` non presente.",
                )
            root_section = {}
            data[root_key] = root_section
        if not isinstance(root_section, dict):
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="manual_required",
                method="manual",
                path=str(path),
                snippet=snippet,
                message=f"Sezione `{root_key}` non è un oggetto JSON: file non modificato.",
            )
        # Protect opencode v1 files that put servers directly under `mcp` without `servers`.
        if (
            spec.id == "opencode"
            and spec.json_nested_key not in root_section
            and any(
                isinstance(val, dict) and "type" in val and "command" in val
                for val in root_section.values()
            )
        ):
            if remove and "classeviva" in root_section:
                target_map = root_section
            else:
                return ClientChange(
                    client=spec.id,
                    display_name=spec.display_name,
                    status="manual_required",
                    method="manual",
                    path=str(path),
                    snippet=snippet,
                    message=(
                        "Rilevata struttura opencode v1 (`mcp.<server>` senza `servers`): "
                        "file non modificato per evitare conflitti di versione."
                    ),
                )
        else:
            nested = root_section.get(spec.json_nested_key)
            if nested is None:
                if remove:
                    return ClientChange(
                        client=spec.id,
                        display_name=spec.display_name,
                        status="not_present",
                        method="file",
                        path=str(path),
                        message="Voce `classeviva` non presente.",
                    )
                nested = {}
                root_section[spec.json_nested_key] = nested
            if not isinstance(nested, dict):
                return ClientChange(
                    client=spec.id,
                    display_name=spec.display_name,
                    status="manual_required",
                    method="manual",
                    path=str(path),
                    snippet=snippet,
                    message=f"Sezione `{root_key}.{spec.json_nested_key}` non valida: file non modificato.",
                )
            target_map = nested
    else:
        section = data.get(root_key)
        if section is None:
            if remove:
                return ClientChange(
                    client=spec.id,
                    display_name=spec.display_name,
                    status="not_present",
                    method="file",
                    path=str(path),
                    message="Voce `classeviva` non presente.",
                )
            section = {}
            data[root_key] = section
        if not isinstance(section, dict):
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="manual_required",
                method="manual",
                path=str(path),
                snippet=snippet,
                message=f"Sezione `{root_key}` non è un oggetto JSON: file non modificato.",
            )
        target_map = section

    if remove:
        if "classeviva" not in target_map:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="not_present",
                method="file",
                path=str(path),
                message="Voce `classeviva` non presente.",
            )
        if dry_run:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="would_remove",
                method="file",
                path=str(path),
                message=f"Rimuoverebbe `classeviva` da {path} (con copia di riserva).",
            )
        backup = _backup_file(path)
        target_map.pop("classeviva", None)
        _atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="removed",
            method="file",
            path=str(path),
            backup_path=str(backup),
            message=f"Voce `classeviva` rimossa da {path}.",
        )

    entry = spec.entry_payload(command, args)
    if spec.id == "opencode" and "$schema" not in data:
        data = {"$schema": "https://opencode.ai/config.json", **data}
        # Re-bind target_map inside the new outer dict
        target_map = data["mcp"]["servers"]

    if target_map.get("classeviva") == entry:
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="already_configured",
            method="file",
            path=str(path),
            message=f"Già configurato in {path}.",
        )

    if dry_run:
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="would_configure",
            method="file",
            path=str(path),
            snippet=snippet,
            message=f"Scriverebbe la voce `classeviva` in {path}" + (" (con backup)." if existed else " (nuovo file)."),
        )

    backup_str: str | None = None
    if existed:
        backup_str = str(_backup_file(path))
    target_map["classeviva"] = entry
    _atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return ClientChange(
        client=spec.id,
        display_name=spec.display_name,
        status="configured",
        method="file",
        path=str(path),
        backup_path=backup_str,
        message=f"Configurato in {path}.",
    )


def _edit_toml_config(
    spec: ClientSpec,
    path: Path,
    command: str,
    args: list[str],
    *,
    remove: bool,
    dry_run: bool,
) -> ClientChange:
    snippet = spec.render_snippet(command, args)
    existed = path.exists()
    data: dict[str, Any] = {}
    if existed:
        try:
            raw_text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="manual_required",
                method="manual",
                path=str(path),
                snippet=snippet,
                message=f"Impossibile leggere il file ({exc}): non è stato modificato.",
            )
        if _has_hash_comments(raw_text):
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="manual_required",
                method="manual",
                path=str(path),
                snippet=snippet,
                message="Il file TOML contiene commenti: non è stato toccato. Aggiungi il blocco a mano.",
            )
        if raw_text.strip():
            try:
                parsed = tomllib.loads(raw_text)
            except tomllib.TOMLDecodeError:
                return ClientChange(
                    client=spec.id,
                    display_name=spec.display_name,
                    status="manual_required",
                    method="manual",
                    path=str(path),
                    snippet=snippet,
                    message="Il file TOML non è valido: non è stato modificato. Aggiungi il blocco a mano.",
                )
            data = parsed

    servers = data.get("mcp_servers")
    if servers is None:
        if remove:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="not_present",
                method="file",
                path=str(path),
                message="Voce `classeviva` non presente.",
            )
        servers = {}
        data["mcp_servers"] = servers
    if not isinstance(servers, dict):
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="manual_required",
            method="manual",
            path=str(path),
            snippet=snippet,
            message="Sezione `mcp_servers` non valida: file non modificato.",
        )

    entry = {"command": command, "args": args}
    if remove:
        if "classeviva" not in servers:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="not_present",
                method="file",
                path=str(path),
                message="Voce `classeviva` non presente.",
            )
        servers.pop("classeviva", None)
    else:
        if servers.get("classeviva") == entry:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="already_configured",
                method="file",
                path=str(path),
                message=f"Già configurato in {path}.",
            )
        servers["classeviva"] = entry

    try:
        serialized = _dump_simple_toml(data)
        if tomllib.loads(serialized) != data:
            raise ValueError("Round-trip mismatch")
    except Exception:
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="manual_required",
            method="manual",
            path=str(path),
            snippet=snippet,
            message="Struttura TOML complessa: file non modificato. Aggiungi il blocco a mano.",
        )

    if dry_run:
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="would_remove" if remove else "would_configure",
            method="file",
            path=str(path),
            snippet=None if remove else snippet,
            message=(
                f"Rimuoverebbe `classeviva` da {path}."
                if remove
                else f"Scriverebbe `[mcp_servers.classeviva]` in {path}."
            ),
        )

    backup_str = str(_backup_file(path)) if existed else None
    _atomic_write_text(path, serialized)
    return ClientChange(
        client=spec.id,
        display_name=spec.display_name,
        status="removed" if remove else "configured",
        method="file",
        path=str(path),
        backup_path=backup_str,
        message=f"Voce `classeviva` {'rimossa da' if remove else 'salvata in'} {path}.",
    )


def _edit_yaml_config(
    spec: ClientSpec,
    path: Path,
    command: str,
    args: list[str],
    *,
    remove: bool,
    dry_run: bool,
) -> ClientChange:
    snippet = spec.render_snippet(command, args)
    existed = path.exists()
    if existed:
        try:
            raw_text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="manual_required",
                method="manual",
                path=str(path),
                snippet=snippet,
                message=f"Impossibile leggere il file ({exc}): non è stato modificato.",
            )
        if _has_hash_comments(raw_text):
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="manual_required",
                method="manual",
                path=str(path),
                snippet=snippet,
                message="Il file YAML contiene commenti: non è stato toccato. Aggiungi il blocco a mano.",
            )
        try:
            import yaml  # type: ignore[import-untyped]

            class UniqueKeyLoader(yaml.SafeLoader):
                def construct_mapping(self, node: Any, deep: bool = False) -> dict[Any, Any]:
                    mapping = super().construct_mapping(node, deep=deep)
                    if len(mapping) != len(node.value):
                        raise ValueError("Duplicate YAML keys")
                    return mapping

            parsed = yaml.load(raw_text, Loader=UniqueKeyLoader) if raw_text.strip() else {}
        except Exception:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="manual_required",
                method="manual",
                path=str(path),
                snippet=snippet,
                message="File YAML non modificabile in sicurezza: incolla il blocco a mano.",
            )
        if not isinstance(parsed, dict):
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="manual_required",
                method="manual",
                path=str(path),
                snippet=snippet,
                message="Struttura YAML inattesa: file non modificato.",
            )
        extensions = parsed.get("extensions")
        if extensions is None:
            if remove:
                return ClientChange(
                    client=spec.id,
                    display_name=spec.display_name,
                    status="not_present",
                    method="file",
                    path=str(path),
                    message="Voce `classeviva` non presente.",
                )
            extensions = {}
            parsed["extensions"] = extensions
        if not isinstance(extensions, dict):
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="manual_required",
                method="manual",
                path=str(path),
                snippet=snippet,
                message="Sezione `extensions` non valida: file non modificato.",
            )
        entry = spec.entry_payload(command, args)
        if remove:
            if "classeviva" not in extensions:
                return ClientChange(
                    client=spec.id,
                    display_name=spec.display_name,
                    status="not_present",
                    method="file",
                    path=str(path),
                    message="Voce `classeviva` non presente.",
                )
            extensions.pop("classeviva", None)
        else:
            if extensions.get("classeviva") == entry:
                return ClientChange(
                    client=spec.id,
                    display_name=spec.display_name,
                    status="already_configured",
                    method="file",
                    path=str(path),
                    message=f"Già configurato in {path}.",
                )
            extensions["classeviva"] = entry
        serialized = str(yaml.safe_dump(parsed, sort_keys=False, allow_unicode=True))
    else:
        if remove:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="not_present",
                method="file",
                path=str(path),
                message="File di configurazione non presente.",
            )
        serialized = snippet + "\n"

    if dry_run:
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="would_remove" if remove else "would_configure",
            method="file",
            path=str(path),
            snippet=None if remove else snippet,
            message=f"{'Rimuoverebbe' if remove else 'Scriverebbe'} `classeviva` in {path}.",
        )

    backup_str = str(_backup_file(path)) if existed else None
    _atomic_write_text(path, serialized)
    return ClientChange(
        client=spec.id,
        display_name=spec.display_name,
        status="removed" if remove else "configured",
        method="file",
        path=str(path),
        backup_path=backup_str,
        message=f"Voce `classeviva` {'rimossa da' if remove else 'salvata in'} {path}.",
    )


def apply_client_change(
    spec: ClientSpec,
    command: str,
    args: list[str],
    *,
    remove: bool = False,
    dry_run: bool = False,
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    run_proc: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> ClientChange:
    """Configures or removes ClasseViva MCP for one client using official CLI or safe file edit."""
    if spec.id == "generic":
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="manual_required",
            method="manual",
            snippet=spec.render_snippet(command, args),
            message="Client generico: incolla il blocco JSON nella sezione `mcpServers` del tuo client.",
        )

    # Prefer official CLI command when installed.
    cli_argv = spec.cli_remove_argv() if remove else spec.cli_add_argv(command, args)
    if cli_argv and spec.cli_binary and which(spec.cli_binary):
        if dry_run:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="would_remove" if remove else "would_configure",
                method="cli",
                command=cli_argv,
                message=f"Eseguirebbe il comando ufficiale: {' '.join(cli_argv)}",
            )
        try:
            proc = run_proc(cli_argv, capture_output=True, text=True, timeout=30, check=False)
        except OSError:
            proc = None
        if proc is not None and proc.returncode == 0:
            return ClientChange(
                client=spec.id,
                display_name=spec.display_name,
                status="removed" if remove else "configured",
                method="cli",
                command=cli_argv,
                message=f"{'Rimosso' if remove else 'Configurato'} con il comando ufficiale `{spec.cli_binary}`.",
            )
        # If CLI failed for a client that has a known file path, fall back safely to file edit.

    target = _resolve_target_path(spec, platform=platform, env=env)
    if target is None:
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="manual_required",
            method="manual",
            snippet=spec.render_snippet(command, args),
            message="Nessun percorso file predefinito: usa il blocco indicato.",
        )

    if target.is_symlink():
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="manual_required",
            method="manual",
            path=str(target),
            snippet=None if remove else spec.render_snippet(command, args),
            message="Il file è un collegamento simbolico. Modifica a mano il file di destinazione.",
        )

    if target.exists() and not (target.stat().st_mode & 0o222):
        return ClientChange(
            client=spec.id,
            display_name=spec.display_name,
            status="manual_required",
            method="manual",
            path=str(target),
            snippet=None if remove else spec.render_snippet(command, args),
            message="Il file è in sola lettura. Non è stato modificato.",
        )

    if spec.format_label == "TOML":
        return _edit_toml_config(spec, target, command, args, remove=remove, dry_run=dry_run)
    if spec.format_label == "YAML":
        return _edit_yaml_config(spec, target, command, args, remove=remove, dry_run=dry_run)
    return _edit_json_config(spec, target, command, args, remove=remove, dry_run=dry_run)


def detect_installed_clients(
    *,
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
) -> list[ClientSpec]:
    return [
        get_client_spec(cid)
        for cid in CLIENT_FORMATS
        if cid != "generic" and get_client_spec(cid).is_installed(platform=platform, env=env)
    ]


def verify_mcp_stdio_server(
    command: str,
    args: list[str],
    *,
    timeout: float = 15.0,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Starts the MCP server over stdio like a real client and verifies initialize + tools/list."""
    import threading

    init_req = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "classeviva-setup-check", "version": "1.0"},
            },
        }
    )
    initialized_notif = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
    tools_req = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})

    proc_env = dict(os.environ if env is None else env)
    try:
        proc = subprocess.Popen(
            [command, *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=proc_env,
        )
    except OSError as exc:
        return {"ran": True, "ok": False, "tools_count": 0, "error": f"Avvio del server non riuscito: {exc}"}

    responses: dict[int, dict[str, Any]] = {}
    reader_error: list[str] = []

    def _exchange() -> None:
        assert proc.stdin is not None and proc.stdout is not None
        try:
            proc.stdin.write(init_req + "\n")
            proc.stdin.flush()
            while 1 not in responses:
                line = proc.stdout.readline()
                if not line:
                    return
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if isinstance(msg, dict) and isinstance(msg.get("id"), int):
                    responses[msg["id"]] = msg

            proc.stdin.write(initialized_notif + "\n" + tools_req + "\n")
            proc.stdin.flush()
            while 2 not in responses:
                line = proc.stdout.readline()
                if not line:
                    return
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if isinstance(msg, dict) and isinstance(msg.get("id"), int):
                    responses[msg["id"]] = msg
        except OSError as exc:
            reader_error.append(str(exc))
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

    worker = threading.Thread(target=_exchange, daemon=True)
    worker.start()
    worker.join(timeout=timeout)
    if worker.is_alive():
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
        return {"ran": True, "ok": False, "tools_count": 0, "error": "Timeout durante la verifica del server MCP."}
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()

    init_res = responses.get(1, {}).get("result")
    tools_res = responses.get(2, {}).get("result")
    if not isinstance(init_res, dict) or not isinstance(tools_res, dict):
        detail = f" ({reader_error[0]})" if reader_error else ""
        return {
            "ran": True,
            "ok": False,
            "tools_count": 0,
            "error": f"Il server non ha risposto al protocollo MCP (initialize/tools/list){detail}.",
        }
    tools = tools_res.get("tools") or []
    return {
        "ran": True,
        "ok": len(tools) > 0,
        "server_name": (init_res.get("serverInfo") or {}).get("name"),
        "tools_count": len(tools),
        "error": None if tools else "Nessuno strumento MCP esposto dal server.",
    }


def restart_hint(changes: list[ClientChange]) -> str:
    configured_names = [
        c.display_name for c in changes if c.status in ("configured", "already_configured", "manual_required")
    ]
    if configured_names:
        joined = ", ".join(configured_names)
        return f'Riavvia {joined} e chiedi: "che compiti ho domani?"'
    return 'Riavvia il tuo client AI e chiedi: "che compiti ho domani?"'


def changes_to_dicts(changes: list[ClientChange]) -> list[dict[str, Any]]:
    return [asdict(c) for c in changes]
