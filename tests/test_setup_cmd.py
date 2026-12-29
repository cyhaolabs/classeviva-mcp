"""Point 4 tests: idempotent `classeviva-mcp setup` for humans and AI agents."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

from classeviva_mcp import __main__ as cli
from classeviva_mcp.clients import get_client_spec
from classeviva_mcp.setup_cmd import apply_client_change, verify_mcp_stdio_server


def _isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    home = tmp_path / "home"
    appdata = tmp_path / "appdata"
    localappdata = tmp_path / "localappdata"
    xdg = tmp_path / "xdg"
    for d in (home, appdata, localappdata, xdg):
        d.mkdir(parents=True, exist_ok=True)
    env = {
        "HOME": str(home),
        "USERPROFILE": str(home),
        "APPDATA": str(appdata),
        "LOCALAPPDATA": str(localappdata),
        "XDG_CONFIG_HOME": str(xdg),
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
    }
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return env


def test_setup_preserves_existing_servers_and_creates_dated_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    spec = get_client_spec("claude-desktop")
    cfg = spec.config_path(env=env)
    assert cfg is not None
    cfg.parent.mkdir(parents=True, exist_ok=True)
    original = {
        "theme": "dark",
        "mcpServers": {
            "other-server": {"command": "npx", "args": ["-y", "other-mcp"]},
        },
    }
    cfg.write_text(json.dumps(original, indent=2), encoding="utf-8")

    # Dry-run leaves file untouched and creates no backup.
    dry = apply_client_change(spec, "uvx", ["classeviva-mcp"], dry_run=True, env=env, which=lambda _: None)
    assert dry.status == "would_configure"
    assert json.loads(cfg.read_text(encoding="utf-8")) == original
    assert not list(cfg.parent.glob("*.bak-*"))

    # Real run writes classeviva, preserves other-server + theme, and makes a dated backup.
    res = apply_client_change(spec, "uvx", ["classeviva-mcp"], dry_run=False, env=env, which=lambda _: None)
    assert res.status == "configured"
    assert res.backup_path is not None
    backup = Path(res.backup_path)
    assert backup.exists()
    assert ".bak-" in backup.name
    assert json.loads(backup.read_text(encoding="utf-8")) == original

    updated = json.loads(cfg.read_text(encoding="utf-8"))
    assert updated["theme"] == "dark"
    assert updated["mcpServers"]["other-server"] == original["mcpServers"]["other-server"]
    assert updated["mcpServers"]["classeviva"] == {"command": "uvx", "args": ["classeviva-mcp"]}

    # Idempotent second run does nothing harmful.
    again = apply_client_change(spec, "uvx", ["classeviva-mcp"], dry_run=False, env=env, which=lambda _: None)
    assert again.status == "already_configured"

    # Remove deletes only classeviva and keeps other-server intact.
    removed = apply_client_change(spec, "uvx", ["classeviva-mcp"], remove=True, env=env, which=lambda _: None)
    assert removed.status == "removed"
    after_remove = json.loads(cfg.read_text(encoding="utf-8"))
    assert "classeviva" not in after_remove["mcpServers"]
    assert after_remove["mcpServers"]["other-server"] == original["mcpServers"]["other-server"]


def test_setup_never_touches_jsonc_with_comments_or_invalid_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    spec = get_client_spec("opencode")
    cfg = spec.config_path(env=env)
    assert cfg is not None
    cfg.parent.mkdir(parents=True, exist_ok=True)
    commented = '// user comment\n{\n  "mcp": {\n    "servers": {}\n  }\n}\n'
    cfg.write_text(commented, encoding="utf-8")

    res = apply_client_change(spec, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert res.status == "manual_required"
    assert res.snippet is not None and '"servers"' in res.snippet
    assert res.path == str(cfg)
    assert cfg.read_text(encoding="utf-8") == commented
    assert not list(cfg.parent.glob("*.bak-*"))

    # Broken JSON is also left untouched.
    broken = "{ not valid json"
    cfg.write_text(broken, encoding="utf-8")
    res_broken = apply_client_change(spec, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert res_broken.status == "manual_required"
    assert cfg.read_text(encoding="utf-8") == broken


def test_setup_toml_and_yaml_preserve_other_entries_and_respect_comments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _isolated_env(tmp_path, monkeypatch)

    # Codex TOML (without official codex CLI on PATH -> file fallback)
    codex = get_client_spec("codex")
    toml_path = codex.config_path(env=env)
    assert toml_path is not None
    toml_path.parent.mkdir(parents=True, exist_ok=True)
    toml_path.write_text('model = "gpt-5"\n\n[mcp_servers.other]\ncommand = "npx"\nargs = ["-y", "x"]\n', encoding="utf-8")

    res_toml = apply_client_change(codex, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert res_toml.status == "configured"
    parsed_toml = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    assert parsed_toml["model"] == "gpt-5"
    assert parsed_toml["mcp_servers"]["other"] == {"command": "npx", "args": ["-y", "x"]}
    assert parsed_toml["mcp_servers"]["classeviva"] == {"command": "uvx", "args": ["classeviva-mcp"]}

    # Commented TOML is not modified.
    commented_toml = '# keep me\nmodel = "gpt-5"\n'
    toml_path.write_text(commented_toml, encoding="utf-8")
    res_commented = apply_client_change(codex, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert res_commented.status == "manual_required"
    assert toml_path.read_text(encoding="utf-8") == commented_toml

    # Goose YAML
    goose = get_client_spec("goose")
    yaml_path = goose.config_path(env=env)
    assert yaml_path is not None
    res_yaml = apply_client_change(goose, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert res_yaml.status == "configured"
    assert "classeviva:" in yaml_path.read_text(encoding="utf-8")


def test_setup_prefers_official_cli_when_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    spec = get_client_spec("claude-code")
    invoked: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        invoked.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout="ok", stderr="")

    res = apply_client_change(
        spec,
        "uvx",
        ["classeviva-mcp"],
        env=env,
        which=lambda name: "/usr/bin/claude" if name == "claude" else None,
        run_proc=fake_run,
    )
    assert res.status == "configured"
    assert res.method == "cli"
    assert invoked == [["claude", "mcp", "add", "--scope", "user", "classeviva", "--", "uvx", "classeviva-mcp"]]


def test_verify_mcp_stdio_server_runs_real_initialize_and_tools_list(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"
    env["HOME"] = str(tmp_path / "home")
    env["USERPROFILE"] = str(tmp_path / "home")
    env["LOCALAPPDATA"] = str(tmp_path / "local")
    res = verify_mcp_stdio_server(sys.executable, ["-m", "classeviva_mcp", "serve"], timeout=20.0, env=env)
    assert res["ran"] is True
    assert res["ok"] is True
    assert res["server_name"] == "classeviva-mcp"
    assert res["tools_count"] == 22


@pytest.mark.asyncio
async def test_cmd_setup_agent_json_dry_run_apply_and_remove(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    monkeypatch.setattr(
        cli,
        "_resolve_launch_command",
        lambda: (sys.executable, ["-m", "classeviva_mcp", "serve"], "dev"),
    )

    # Dry-run JSON
    rc_dry = await cli._cmd_setup(
        cli.build_parser().parse_args(
            ["setup", "--client", "cursor", "--client", "lmstudio", "--no-login", "--dry-run", "--json"]
        )
    )
    assert rc_dry == 0
    dry_data = json.loads(capsys.readouterr().out)
    assert dry_data["dry_run"] is True
    assert len(dry_data["changes"]) == 2
    assert all(c["status"] == "would_configure" for c in dry_data["changes"])
    assert dry_data["next_step"]

    # Apply with --yes --no-login --json (runs real stdio server smoke test too!)
    rc_apply = await cli._cmd_setup(
        cli.build_parser().parse_args(
            ["setup", "--client", "cursor", "--client", "lmstudio", "--no-login", "--yes", "--json"]
        )
    )
    assert rc_apply == 0
    apply_data = json.loads(capsys.readouterr().out)
    assert apply_data["ok"] is True
    assert apply_data["server_check"]["ok"] is True
    assert apply_data["server_check"]["tools_count"] == 22
    assert "che compiti ho domani?" in apply_data["next_step"]
    assert "Cursor" in apply_data["next_step"]

    cursor_cfg = get_client_spec("cursor").config_path(env=env)
    assert cursor_cfg is not None and cursor_cfg.exists()
    assert "classeviva" in json.loads(cursor_cfg.read_text(encoding="utf-8"))["mcpServers"]

    # Remove with --remove --yes --json
    rc_rm = await cli._cmd_setup(
        cli.build_parser().parse_args(
            ["setup", "--client", "cursor", "--remove", "--yes", "--json"]
        )
    )
    assert rc_rm == 0
    rm_data = json.loads(capsys.readouterr().out)
    assert rm_data["action"] == "remove"
    assert rm_data["changes"][0]["status"] == "removed"
    assert "classeviva" not in json.loads(cursor_cfg.read_text(encoding="utf-8"))["mcpServers"]


@pytest.mark.parametrize("client", ["cursor", "codex", "goose"])
def test_unsupported_encoding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: str) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    spec = get_client_spec(client)
    cfg = spec.config_path(env=env)
    assert cfg is not None
    cfg.parent.mkdir(parents=True)
    original = "{}".encode("utf-16")
    cfg.write_bytes(original)
    result = apply_client_change(spec, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert result.status == "manual_required"
    assert cfg.read_bytes() == original
    assert not list(cfg.parent.glob("*.bak-*"))


def test_preserves_symlink(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    spec = get_client_spec("cursor")
    cfg = spec.config_path(env=env)
    assert cfg is not None
    cfg.parent.mkdir(parents=True)
    target = tmp_path / "original.json"
    target.write_bytes(b"{}")
    try:
        cfg.symlink_to(target)
    except OSError:
        pytest.skip("Symlink creation unavailable")

    result = apply_client_change(spec, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert result.status == "manual_required"
    assert not list(cfg.parent.glob("*.bak-*"))
    assert cfg.is_symlink() and target.read_bytes() == b"{}"


def test_read_only_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    spec = get_client_spec("cursor")
    cfg = spec.config_path(env=env)
    assert cfg is not None
    cfg.parent.mkdir(parents=True)
    cfg.write_bytes(b"{}")
    cfg.chmod(0o400)

    result = apply_client_change(spec, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert result.status == "manual_required"
    assert not list(cfg.parent.glob("*.bak-*"))
    assert cfg.read_bytes() == b"{}"


def test_duplicate_json_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    spec = get_client_spec("cursor")
    cfg = spec.config_path(env=env)
    assert cfg is not None
    cfg.parent.mkdir(parents=True)
    original = b'{"other":{"key":"before","key":"after"}}'
    cfg.write_bytes(original)
    result = apply_client_change(spec, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert result.status == "manual_required"
    assert cfg.read_bytes() == original
    assert not list(cfg.parent.glob("*.bak-*"))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DACL")
def test_setup_preserves_dacl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    spec = get_client_spec("cursor")
    cfg = spec.config_path(env=env)
    assert cfg is not None
    cfg.parent.mkdir(parents=True)
    import win32security as security

    cfg.write_bytes(b'{"token": "fake-secret"}')
    info = security.DACL_SECURITY_INFORMATION
    sd = security.GetFileSecurity(str(cfg), info | security.OWNER_SECURITY_INFORMATION)
    acl = security.ACL()
    acl.AddAccessAllowedAce(security.ACL_REVISION, 0x1F01FF, sd.GetSecurityDescriptorOwner())
    sd.SetSecurityDescriptorDacl(True, acl, False)
    security.SetFileSecurity(str(cfg), info | security.PROTECTED_DACL_SECURITY_INFORMATION, sd)

    def descriptor(path: Path) -> str:
        value = security.GetFileSecurity(str(path), info)
        return security.ConvertSecurityDescriptorToStringSecurityDescriptor(value, 1, info)

    before = descriptor(cfg)
    result = apply_client_change(spec, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert result.status == "configured" and result.backup_path
    assert descriptor(Path(result.backup_path)) == before
    assert descriptor(cfg) == before


def test_preserves_crlf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    spec = get_client_spec("cursor")
    cfg = spec.config_path(env=env)
    assert cfg is not None
    cfg.parent.mkdir(parents=True)
    original = b'{\r\n  "theme": "dark",\r\n  "mcpServers": {}\r\n}\r\n'
    cfg.write_bytes(original)
    apply_client_change(spec, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert b"\r\n" in cfg.read_bytes()
    apply_client_change(spec, "uvx", ["classeviva-mcp"], remove=True, env=env, which=lambda _: None)
    assert cfg.read_bytes() == original


def test_duplicate_yaml_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    spec = get_client_spec("goose")
    cfg = spec.config_path(env=env)
    assert cfg is not None
    cfg.parent.mkdir(parents=True)
    original = b"other:\n  key: first\n  key: second\n"
    cfg.write_bytes(original)
    result = apply_client_change(spec, "uvx", ["classeviva-mcp"], env=env, which=lambda _: None)
    assert result.status == "manual_required"
    assert cfg.read_bytes() == original
    assert not list(cfg.parent.glob("*.bak-*"))


def test_empty_home_is_not_claude_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    monkeypatch.setattr("shutil.which", lambda _: None)
    spec = get_client_spec("claude-code")
    assert not spec.is_installed(env=env)
    cfg = spec.config_path(env=env)
    assert cfg is not None
    cfg.write_text("{}", encoding="utf-8")
    assert spec.is_installed(env=env)


@pytest.mark.asyncio
async def test_one_setup_document_after_browser_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _isolated_env(tmp_path, monkeypatch)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)

    async def failed_login(args: Any) -> int:
        print('{"ok": false, "status": "expired"}')
        return 1

    monkeypatch.setattr(cli, "_setup_non_interactive_login", failed_login)
    args = cli.build_parser().parse_args(["setup", "--yes", "--json"])
    assert await cli._cmd_setup(args) == 1
    assert json.loads(capsys.readouterr().out)["login"]["status"] == "failed"


@pytest.mark.asyncio
@pytest.mark.parametrize("as_json", [False, True])
async def test_remove_explains_which_backup_to_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], as_json: bool
) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    cfg = get_client_spec("cursor").config_path(env=env)
    assert cfg is not None
    cfg.parent.mkdir(parents=True)
    before_remove = b'{"mcpServers":{"classeviva":{"command":"uvx"}}}'
    cfg.write_bytes(before_remove)
    args = ["setup", "--remove", "--client", "cursor", "--yes"]
    if as_json:
        args.append("--json")

    assert await cli._cmd_setup(cli.build_parser().parse_args([*args, "--dry-run"])) == 0
    assert "Rimozione completata" not in capsys.readouterr().out
    assert cfg.read_bytes() == before_remove
    assert await cli._cmd_setup(cli.build_parser().parse_args(args)) == 0
    out = capsys.readouterr().out
    [backup] = cfg.parent.glob("*.bak-*")
    assert backup.read_bytes() == before_remove
    if as_json:
        payload = json.loads(out)
        assert payload["changes"][0]["backup_path"] == str(backup)
        out = payload["next_step"]
    else:
        assert str(backup) in out
    assert "prima della rimozione" in out
    assert "prima del collegamento" in out


@pytest.mark.parametrize(
    ("normal_exists", "private_exists", "other_packages"),
    [(True, False, False), (False, True, False), (True, True, False), (True, True, True), (False, False, True)],
    ids=["ordinary", "private", "both", "multiple-packages", "no-matching-file"],
)
def test_claude_desktop_windows_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, normal_exists: bool, private_exists: bool, other_packages: bool
) -> None:
    env = _isolated_env(tmp_path, monkeypatch)
    spec = get_client_spec("claude-desktop")
    relative = Path("Claude/claude_desktop_config.json")
    normal = Path(env["APPDATA"]) / relative
    packages = Path(env["LOCALAPPDATA"]) / "Packages"
    private = packages / "Claude_pzs8sxrjxfjjc/LocalCache/Roaming" / relative
    existing = []
    if normal_exists:
        existing.append(normal)
    if private_exists:
        existing.append(private)
    if other_packages:
        existing.extend(packages / name / "LocalCache/Roaming" / relative for name in ("Claude_aaa", "Claude_zzz"))
    for path in existing:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'{"theme":"dark"}')

    target = private if private_exists else normal
    if normal_exists or private_exists:
        assert spec.is_installed(platform="win32", env=env)
    for dry_run, remove in ((True, False), (False, False), (False, True)):
        change = apply_client_change(
            spec, "uvx", ["classeviva-mcp"], platform="win32", env=env, dry_run=dry_run, remove=remove
        )
        assert change.path == str(target)
        assert str(target) in change.message
        if dry_run:
            assert change.status == "would_configure"
            assert target.exists() == (target in existing)
        else:
            assert change.status == ("removed" if remove else "configured")
            assert ("classeviva" in json.loads(target.read_text())["mcpServers"]) == (not remove)
        for path in existing:
            if path != target:
                assert path.read_bytes() == b'{"theme":"dark"}'
                assert not list(path.parent.glob("*.bak-*"))
    if private_exists and not normal_exists:
        assert not normal.exists()
    if not private_exists:
        assert not private.exists()
