"""Point 2 tests: one dedicated test per supported MCP client (13 clients)."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from classeviva_mcp import __main__ as cli
from classeviva_mcp.clients import CLIENT_FORMATS, format_client_guidance, get_client_spec


def _run_config(
    client: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> tuple[str, str]:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(cli, "_resolve_launch_command", lambda: ("uvx", ["classeviva-mcp"], "uvx"))
    args = cli.build_parser().parse_args(["config", "--client", client])
    rc = cli._cmd_config(args)
    assert rc == 0
    captured = capsys.readouterr()
    return captured.out, captured.err


def test_all_13_clients_registered() -> None:
    assert set(CLIENT_FORMATS) == {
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
    }


def test_config_claude_desktop(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("claude-desktop", monkeypatch, capsys, tmp_path)
    data = json.loads(out)
    assert data == {"mcpServers": {"classeviva": {"command": "uvx", "args": ["classeviva-mcp"]}}}
    assert "JSON" in err
    assert "claude_desktop_config.json" in err


def test_config_claude_code(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("claude-code", monkeypatch, capsys, tmp_path)
    assert out.strip() == 'claude mcp add --scope user classeviva -- "uvx" "classeviva-mcp"'
    assert "comando" in err
    assert ".claude.json" in err
    assert "questo JSON" not in err


def test_config_codex(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("codex", monkeypatch, capsys, tmp_path)
    parsed = tomllib.loads(out)
    assert parsed == {"mcp_servers": {"classeviva": {"command": "uvx", "args": ["classeviva-mcp"]}}}
    assert "TOML" in err
    assert "config.toml" in err
    assert "questo JSON" not in err


def test_config_cursor(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("cursor", monkeypatch, capsys, tmp_path)
    data = json.loads(out)
    assert data == {"mcpServers": {"classeviva": {"type": "stdio", "command": "uvx", "args": ["classeviva-mcp"]}}}
    assert "JSON" in err
    assert "mcp.json" in err


def test_config_vscode(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("vscode", monkeypatch, capsys, tmp_path)
    data = json.loads(out)
    assert data == {"servers": {"classeviva": {"type": "stdio", "command": "uvx", "args": ["classeviva-mcp"]}}}
    assert "JSON" in err
    assert "mcp.json" in err
    assert "mcp-config.json" in err
    assert "code --add-mcp" in err


def test_config_windsurf(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("windsurf", monkeypatch, capsys, tmp_path)
    data = json.loads(out)
    assert data == {"mcpServers": {"classeviva": {"command": "uvx", "args": ["classeviva-mcp"]}}}
    assert "JSON" in err
    assert "devin" in err and "mcp_config.json" in err
    assert ".codeium" in err  # legacy path explicitly noted


def test_config_gemini_cli(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("gemini-cli", monkeypatch, capsys, tmp_path)
    assert out.strip() == 'gemini mcp add --scope user classeviva "uvx" "classeviva-mcp"'
    assert "comando" in err
    assert "settings.json" in err
    assert "questo JSON" not in err


def test_config_antigravity(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("antigravity", monkeypatch, capsys, tmp_path)
    assert out.strip() == 'agy mcp add classeviva "uvx" "classeviva-mcp"'
    assert "comando" in err
    assert "mcp_config.json" in err
    assert "questo JSON" not in err


def test_config_opencode_v2_and_v1_note(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    out, err = _run_config("opencode", monkeypatch, capsys, tmp_path)
    data = json.loads(out)
    assert data == {
        "$schema": "https://opencode.ai/config.json",
        "mcp": {
            "servers": {
                "classeviva": {
                    "type": "local",
                    "command": ["uvx", "classeviva-mcp"],
                    "enabled": True,
                }
            }
        },
    }
    assert "JSON" in err
    assert "opencode.json" in err
    assert "v1" in err


def test_config_lmstudio(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("lmstudio", monkeypatch, capsys, tmp_path)
    data = json.loads(out)
    assert data == {"mcpServers": {"classeviva": {"command": "uvx", "args": ["classeviva-mcp"]}}}
    assert "JSON" in err
    assert ".lmstudio" in err


def test_config_zed(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("zed", monkeypatch, capsys, tmp_path)
    data = json.loads(out)
    assert data == {"context_servers": {"classeviva": {"command": "uvx", "args": ["classeviva-mcp"], "env": {}}}}
    assert "JSON" in err
    assert "settings.json" in err


def test_config_goose(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("goose", monkeypatch, capsys, tmp_path)
    assert "extensions:" in out
    assert "classeviva:" in out
    assert 'cmd: "uvx"' in out
    assert '- "classeviva-mcp"' in out
    assert "YAML" in err
    assert "config.yaml" in err
    assert "questo JSON" not in err


def test_config_generic(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out, err = _run_config("generic", monkeypatch, capsys, tmp_path)
    data = json.loads(out)
    assert data == {"mcpServers": {"classeviva": {"command": "uvx", "args": ["classeviva-mcp"]}}}
    assert "JSON" in err
    assert "mcpServers" in err


def test_cross_platform_paths_resolved_for_each_os() -> None:
    env = {"HOME": "/home/studente", "USERPROFILE": "C:\\Users\\studente", "APPDATA": "C:\\Users\\studente\\AppData\\Roaming", "XDG_CONFIG_HOME": "/home/studente/.config"}
    assert "AppData" in str(get_client_spec("claude-desktop").config_path(platform="win32", env=env))
    assert "Library" in str(get_client_spec("claude-desktop").config_path(platform="darwin", env=env))
    assert ".config" in str(get_client_spec("claude-desktop").config_path(platform="linux", env=env))
    assert "devin" in str(get_client_spec("windsurf").config_path(platform="win32", env=env))
    assert "devin" in str(get_client_spec("windsurf").config_path(platform="darwin", env=env))
    assert "Block" in str(get_client_spec("goose").config_path(platform="win32", env=env))
    assert ".config" in str(get_client_spec("goose").config_path(platform="linux", env=env))
    guidance = "\n".join(format_client_guidance(get_client_spec("opencode"), platform="linux", env=env))
    assert "opencode.json" in guidance
