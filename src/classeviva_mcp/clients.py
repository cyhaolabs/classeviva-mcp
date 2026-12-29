"""Official MCP client definitions, paths, and configuration renderers."""

from __future__ import annotations

import json
import os
import shutil
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

FormatLabel = Literal["JSON", "TOML", "YAML", "comando"]

CLIENT_FORMATS: tuple[str, ...] = (
    "claude-desktop",
    "claude-code",
    "codex",
    "cursor",
    "vscode",
    "windsurf",
    "gemini-cli",
    "antigravity",
    "opencode",
    "lmstudio",
    "zed",
    "goose",
    "generic",
)


def _home_dir(env: Mapping[str, str], platform: str) -> Path:
    if platform == "win32":
        raw = env.get("USERPROFILE") or env.get("HOME")
        if raw:
            return Path(raw)
    else:
        raw = env.get("HOME")
        if raw:
            return Path(raw)
    return Path.home()


def _appdata_dir(env: Mapping[str, str], home: Path) -> Path:
    raw = env.get("APPDATA")
    return Path(raw) if raw else home / "AppData" / "Roaming"


def _xdg_config_dir(env: Mapping[str, str], home: Path) -> Path:
    raw = env.get("XDG_CONFIG_HOME")
    return Path(raw) if raw else home / ".config"


def _quote_cli_parts(parts: list[str]) -> str:
    return " ".join(json.dumps(part) for part in parts)


def _render_yaml_goose(command: str, args: list[str]) -> str:
    lines = [
        "extensions:",
        "  classeviva:",
        "    name: ClasseViva",
        "    type: stdio",
        f"    cmd: {json.dumps(command)}",
    ]
    if args:
        lines.append("    args:")
        for arg in args:
            lines.append(f"      - {json.dumps(arg)}")
    else:
        lines.append("    args: []")
    lines.extend(["    enabled: true", "    timeout: 300"])
    return "\n".join(lines)


@dataclass(frozen=True)
class ClientSpec:
    id: str
    display_name: str
    format_label: FormatLabel
    legacy_note: str = ""
    cli_binary: str | None = None
    json_root_key: str | None = None
    json_nested_key: str | None = None
    extra_instructions: str = ""

    def config_path(
        self,
        *,
        platform: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Path | None:
        plat = platform or sys.platform
        environ = os.environ if env is None else env
        home = _home_dir(environ, plat)
        appdata = _appdata_dir(environ, home)
        xdg = _xdg_config_dir(environ, home)

        if self.id == "claude-desktop":
            if plat == "win32":
                # Virtualized MSIX reads prefer an existing private copy. Other
                # package families may belong to unrelated apps or publishers.
                local = Path(environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
                relative = Path("Claude") / "claude_desktop_config.json"
                private = local / "Packages" / "Claude_pzs8sxrjxfjjc" / "LocalCache" / "Roaming" / relative
                return private if private.is_file() else appdata / relative
            if plat == "darwin":
                return home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
            return xdg / "Claude" / "claude_desktop_config.json"
        if self.id == "claude-code":
            return home / ".claude.json"
        if self.id == "codex":
            return home / ".codex" / "config.toml"
        if self.id == "cursor":
            return home / ".cursor" / "mcp.json"
        if self.id == "vscode":
            if plat == "win32":
                return appdata / "Code" / "User" / "mcp.json"
            if plat == "darwin":
                return home / "Library" / "Application Support" / "Code" / "User" / "mcp.json"
            return xdg / "Code" / "User" / "mcp.json"
        if self.id == "windsurf":
            if plat == "win32":
                return appdata / "devin" / "mcp_config.json"
            return xdg / "devin" / "mcp_config.json"
        if self.id == "gemini-cli":
            return home / ".gemini" / "settings.json"
        if self.id == "antigravity":
            return home / ".gemini" / "config" / "mcp_config.json"
        if self.id == "opencode":
            if plat == "win32":
                return home / ".config" / "opencode" / "opencode.json"
            return xdg / "opencode" / "opencode.json"
        if self.id == "lmstudio":
            return home / ".lmstudio" / "mcp.json"
        if self.id == "zed":
            if plat == "win32":
                return appdata / "Zed" / "settings.json"
            return xdg / "zed" / "settings.json"
        if self.id == "goose":
            if plat == "win32":
                return appdata / "Block" / "goose" / "config" / "config.yaml"
            return xdg / "goose" / "config.yaml"
        return None

    def legacy_config_path(
        self,
        *,
        platform: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Path | None:
        plat = platform or sys.platform
        environ = os.environ if env is None else env
        home = _home_dir(environ, plat)
        if self.id == "windsurf":
            return home / ".codeium" / "windsurf" / "mcp_config.json"
        return None

    def render_snippet(self, command: str, args: list[str]) -> str:
        if self.id == "opencode":
            return json.dumps(
                {
                    "$schema": "https://opencode.ai/config.json",
                    "mcp": {
                        "servers": {
                            "classeviva": {
                                "type": "local",
                                "command": [command, *args],
                                "enabled": True,
                            }
                        }
                    },
                },
                indent=2,
            )
        if self.id == "vscode":
            return json.dumps(
                {"servers": {"classeviva": {"type": "stdio", "command": command, "args": args}}},
                indent=2,
            )
        if self.id == "cursor":
            return json.dumps(
                {"mcpServers": {"classeviva": {"type": "stdio", "command": command, "args": args}}},
                indent=2,
            )
        if self.id == "codex":
            toml_args = ", ".join(json.dumps(a) for a in args)
            return f"[mcp_servers.classeviva]\ncommand = {json.dumps(command)}\nargs = [{toml_args}]"
        if self.id == "claude-code":
            quoted = _quote_cli_parts([command, *args])
            return f"claude mcp add --scope user classeviva -- {quoted}"
        if self.id == "gemini-cli":
            quoted = _quote_cli_parts([command, *args])
            return f"gemini mcp add --scope user classeviva {quoted}"
        if self.id == "antigravity":
            quoted = _quote_cli_parts([command, *args])
            return f"agy mcp add classeviva {quoted}"
        if self.id == "zed":
            return json.dumps(
                {"context_servers": {"classeviva": {"command": command, "args": args, "env": {}}}},
                indent=2,
            )
        if self.id == "goose":
            return _render_yaml_goose(command, args)
        # claude-desktop, windsurf, lmstudio, generic
        return json.dumps({"mcpServers": {"classeviva": {"command": command, "args": args}}}, indent=2)

    def entry_payload(self, command: str, args: list[str]) -> dict[str, object]:
        """Single server entry written under the client's config section."""
        if self.id == "opencode":
            return {"type": "local", "command": [command, *args], "enabled": True}
        if self.id in ("vscode", "cursor", "claude-code"):
            return {"type": "stdio", "command": command, "args": args}
        if self.id == "zed":
            return {"command": command, "args": args, "env": {}}
        if self.id == "goose":
            return {
                "name": "ClasseViva",
                "type": "stdio",
                "cmd": command,
                "args": args,
                "enabled": True,
                "timeout": 300,
            }
        return {"command": command, "args": args}

    def cli_add_argv(self, command: str, args: list[str]) -> list[str] | None:
        if self.id == "claude-code":
            return ["claude", "mcp", "add", "--scope", "user", "classeviva", "--", command, *args]
        if self.id == "codex":
            return ["codex", "mcp", "add", "classeviva", "--", command, *args]
        if self.id == "vscode":
            payload = json.dumps(
                {"name": "classeviva", "type": "stdio", "command": command, "args": args},
                separators=(",", ":"),
            )
            return ["code", "--add-mcp", payload]
        if self.id == "gemini-cli":
            return ["gemini", "mcp", "add", "--scope", "user", "classeviva", command, *args]
        if self.id == "antigravity":
            return ["agy", "mcp", "add", "classeviva", command, *args]
        return None

    def cli_remove_argv(self) -> list[str] | None:
        if self.id == "claude-code":
            return ["claude", "mcp", "remove", "--scope", "user", "classeviva"]
        if self.id == "codex":
            return ["codex", "mcp", "remove", "classeviva"]
        if self.id == "gemini-cli":
            return ["gemini", "mcp", "remove", "--scope", "user", "classeviva"]
        if self.id == "antigravity":
            return ["agy", "mcp", "remove", "classeviva"]
        return None

    def where_to_paste(
        self,
        *,
        platform: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> str:
        path = self.config_path(platform=platform, env=env)
        if self.format_label == "comando":
            if path is not None:
                return f"Esegui il comando nel terminale (aggiorna {path})."
            return "Esegui il comando nel terminale."
        if path is not None:
            return f"Incolla questo {self.format_label} in: {path}"
        return "Incolla questo JSON nel file di configurazione MCP del tuo client (sezione `mcpServers`)."

    def is_installed(
        self,
        *,
        platform: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> bool:
        if self.id == "generic":
            return False
        if self.cli_binary and shutil.which(self.cli_binary):
            return True
        path = self.config_path(platform=platform, env=env)
        if path is not None and (path.exists() or (self.id != "claude-code" and path.parent.exists())):
            return True
        legacy = self.legacy_config_path(platform=platform, env=env)
        if legacy is not None and (legacy.exists() or legacy.parent.exists()):
            return True
        return False


CLIENT_SPECS: dict[str, ClientSpec] = {
    "claude-desktop": ClientSpec(
        id="claude-desktop",
        display_name="Claude Desktop",
        format_label="JSON",
        json_root_key="mcpServers",
        extra_instructions=(
            "Su Claude Desktop puoi anche installare il pacchetto `.mcpb` senza toccare il JSON."
        ),
    ),
    "claude-code": ClientSpec(
        id="claude-code",
        display_name="Claude Code",
        format_label="comando",
        cli_binary="claude",
        json_root_key="mcpServers",
        extra_instructions=(
            "Per configurazione manuale (JSON): aggiungi la voce sotto `mcpServers` in `~/.claude.json` "
            "(oppure `.mcp.json` nella cartella del progetto)."
        ),
    ),
    "codex": ClientSpec(
        id="codex",
        display_name="Codex",
        format_label="TOML",
        cli_binary="codex",
        extra_instructions="In alternativa, da terminale: `codex mcp add classeviva -- uvx classeviva-mcp`.",
    ),
    "cursor": ClientSpec(
        id="cursor",
        display_name="Cursor",
        format_label="JSON",
        json_root_key="mcpServers",
        extra_instructions="Per un solo progetto puoi usare `.cursor/mcp.json` nella radice della cartella.",
    ),
    "vscode": ClientSpec(
        id="vscode",
        display_name="VS Code",
        format_label="JSON",
        cli_binary="code",
        json_root_key="servers",
        legacy_note=(
            "Per Copilot CLI / formato portabile usa `~/.copilot/mcp-config.json` con chiave `mcpServers`; "
            "per il singolo workspace usa `.vscode/mcp.json` con chiave `servers`."
        ),
        extra_instructions=(
            'In alternativa, da terminale: `code --add-mcp \'{"name":"classeviva","type":"stdio","command":"uvx","args":["classeviva-mcp"]}\'`.'
        ),
    ),
    "windsurf": ClientSpec(
        id="windsurf",
        display_name="Windsurf",
        format_label="JSON",
        json_root_key="mcpServers",
        legacy_note=(
            "Versioni precedenti di Windsurf (pre-Devin) leggono `~/.codeium/windsurf/mcp_config.json` "
            "con lo stesso formato JSON."
        ),
    ),
    "gemini-cli": ClientSpec(
        id="gemini-cli",
        display_name="Gemini CLI",
        format_label="comando",
        cli_binary="gemini",
        json_root_key="mcpServers",
        extra_instructions=(
            "Per configurazione manuale (JSON): aggiungi la voce sotto `mcpServers` in `~/.gemini/settings.json`."
        ),
    ),
    "antigravity": ClientSpec(
        id="antigravity",
        display_name="Antigravity",
        format_label="comando",
        cli_binary="agy",
        json_root_key="mcpServers",
        extra_instructions=(
            "Per configurazione manuale (JSON): aggiungi la voce sotto `mcpServers` in "
            "`~/.gemini/config/mcp_config.json` (oppure `.agents/mcp_config.json` nel workspace)."
        ),
    ),
    "opencode": ClientSpec(
        id="opencode",
        display_name="opencode",
        format_label="JSON",
        json_root_key="mcp",
        json_nested_key="servers",
        legacy_note=(
            "Questo JSON è per opencode v2 (`mcp.servers.classeviva`). "
            'Su opencode v1 metti la voce direttamente sotto `"mcp": {"classeviva": {...}}` senza `"servers"`.'
        ),
    ),
    "lmstudio": ClientSpec(
        id="lmstudio",
        display_name="LM Studio",
        format_label="JSON",
        json_root_key="mcpServers",
        extra_instructions="In LM Studio puoi aprirlo anche da Program -> Install -> Edit mcp.json.",
    ),
    "zed": ClientSpec(
        id="zed",
        display_name="Zed",
        format_label="JSON",
        json_root_key="context_servers",
        extra_instructions="In Zed puoi aprire il file dal comando `zed: open settings file`.",
    ),
    "goose": ClientSpec(
        id="goose",
        display_name="Goose",
        format_label="YAML",
        extra_instructions="In alternativa puoi aggiungerlo in modo interattivo con `goose configure`.",
    ),
    "generic": ClientSpec(
        id="generic",
        display_name="Generico (mcpServers)",
        format_label="JSON",
        json_root_key="mcpServers",
    ),
}


def get_client_spec(name: str) -> ClientSpec:
    key = name.strip().lower()
    if key not in CLIENT_SPECS:
        valid = ", ".join(CLIENT_FORMATS)
        raise ValueError(f"Client '{name}' non supportato. Valori ammessi: {valid}.")
    return CLIENT_SPECS[key]


def format_client_guidance(
    spec: ClientSpec,
    *,
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
) -> list[str]:
    """Returns human-readable guidance lines (format name, OS path, legacy notes)."""
    lines = [
        f"Client: {spec.display_name} ({spec.format_label})",
        spec.where_to_paste(platform=platform, env=env),
    ]
    if spec.legacy_note:
        lines.append(f"Nota compatibilità: {spec.legacy_note}")
    if spec.extra_instructions:
        lines.append(spec.extra_instructions)
    return lines
