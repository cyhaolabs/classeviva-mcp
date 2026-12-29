"""Tests for Point 1: readable MCP errors, TTY guard, uvx-aware hints, grouped help, doctor --json."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import httpx
import keyring
import pytest
from mcp.types import CallToolResult, TextContent

from classeviva_mcp import __main__ as cli
from classeviva_mcp import credentials, server
from classeviva_mcp.client import SpaggiariClient
from classeviva_mcp.credentials import CredentialStore

# All 20 data-reading tools (the other 2 are local-only context/timetable writers).
DATA_READING_TOOLS: list[tuple[str, dict[str, Any]]] = [
    ("get_today_context", {}),
    ("get_homework", {}),
    ("get_agenda", {}),
    ("get_lessons", {}),
    ("get_grades", {}),
    ("calculate_grade_target", {"subject": "Matematica"}),
    ("get_absences", {}),
    ("get_snapshot", {}),
    ("list_didactics", {}),
    ("search_materials", {"query": "reti"}),
    ("get_classroom_announcements", {}),
    ("download_didactics_item", {"file_id": "101"}),
    ("read_didactics_item", {"file_id": "101"}),
    ("prepare_attachment", {"file_id": "101"}),
    ("list_notices", {}),
    ("read_notice_pdf", {"notice_id": "245"}),
    ("get_calendar", {}),
    ("get_notes", {}),
    ("get_documents", {}),
    ("get_schoolbooks", {}),
]


def _isolate_no_credentials(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> CredentialStore:
    for var in (
        "CLASSEVIVA_USER",
        "CLASSEVIVA_PASSWORD",
        "CLASSROOM_ICAL_URL",
        "GOOGLE_ACCESS_TOKEN",
        "CLASSEVIVA_PROFILE",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(keyring, "get_password", lambda service, key: None)
    store = CredentialStore(fallback_dir=tmp_path / "empty_store")
    client = SpaggiariClient(store=store)
    server.set_client_for_testing(client, store)
    return store


@pytest.mark.asyncio
@pytest.mark.parametrize(("tool_name", "tool_args"), DATA_READING_TOOLS)
async def test_unauthenticated_tools_return_readable_tool_error(
    tool_name: str,
    tool_args: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _isolate_no_credentials(monkeypatch, tmp_path)
    result = await server.mcp.call_tool(tool_name, tool_args)
    assert isinstance(result, CallToolResult)
    assert result.is_error is True
    assert result.content and isinstance(result.content[0], TextContent)
    msg = result.content[0].text
    assert "Error executing tool" not in msg
    assert "non scrivere la password in chat" in msg.lower()
    if tool_name == "get_classroom_announcements":
        assert "classroom login" in msg
    else:
        assert "login" in msg
        assert "Credenziali ClasseViva non configurate" in msg


@pytest.mark.asyncio
async def test_unauthenticated_tool_error_uses_uvx_when_ephemeral(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _isolate_no_credentials(monkeypatch, tmp_path)
    fake_prefix = tmp_path / "uv" / "cache" / "archive-v0" / "abc123"
    monkeypatch.setattr(credentials.sys, "prefix", str(fake_prefix))
    result = await server.mcp.call_tool("get_grades", {})
    assert isinstance(result, CallToolResult)
    assert result.is_error is True
    assert result.content and isinstance(result.content[0], TextContent)
    msg = result.content[0].text
    assert "Error executing tool" not in msg
    assert "uvx classeviva-mcp login" in msg
    assert "Non scrivere la password in chat" in msg


class _FakeStdin:
    def __init__(self, tty: bool) -> None:
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


def test_no_args_in_tty_prints_two_lines_and_exits(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    called = {"run": False}
    monkeypatch.setattr(cli.sys, "stdin", _FakeStdin(True))
    monkeypatch.setattr(cli.mcp, "run", lambda: called.__setitem__("run", True))
    monkeypatch.setattr(cli, "_running_from_ephemeral_env", lambda: False)

    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 0
    assert not called["run"]
    lines = [line for line in capsys.readouterr().out.strip().splitlines() if line.strip()]
    assert len(lines) == 2
    assert "client AI" in lines[0]
    assert "classeviva-mcp setup" in lines[1]


def test_no_args_in_tty_uses_uvx_prefix(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli.sys, "stdin", _FakeStdin(True))
    monkeypatch.setattr(cli, "_running_from_ephemeral_env", lambda: True)

    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "uvx classeviva-mcp setup" in out


def test_no_args_non_tty_starts_mcp_server(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"run": False}
    monkeypatch.setattr(cli.sys, "stdin", _FakeStdin(False))
    monkeypatch.setattr(cli.mcp, "run", lambda: called.__setitem__("run", True))
    cli.main([])
    assert called["run"]


def test_serve_starts_even_in_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"run": False}
    monkeypatch.setattr(cli.sys, "stdin", _FakeStdin(True))
    monkeypatch.setattr(cli.mcp, "run", lambda: called.__setitem__("run", True))
    with pytest.raises(SystemExit) as exc:
        cli.main(["serve"])
    assert exc.value.code == 0
    assert called["run"]


def test_help_starts_with_three_steps_and_groups_commands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "_running_from_ephemeral_env", lambda: True)
    help_text = cli.build_parser().format_help()
    assert "Per partire in 3 passi:" in help_text
    assert "1. Provalo senza account : uvx classeviva-mcp demo" in help_text
    assert "2. Configura account e AI: uvx classeviva-mcp setup" in help_text
    assert "3. Controlla che funzioni: uvx classeviva-mcp doctor" in help_text
    assert "Avvio e configurazione:" in help_text
    assert "Dati dal terminale (JSON):" in help_text
    assert "Google Classroom:" in help_text
    assert "Server e accesso remoto:" in help_text
    assert help_text.index("Per partire in 3 passi:") < help_text.index("Avvio e configurazione:")


def test_redact_home_path_replaces_home_with_tilde() -> None:
    home = Path.home()
    sample = home / "AppData" / "Local" / "classeviva-mcp"
    redacted = cli._redact_home_path(sample)
    assert redacted.startswith("~")
    assert home.name not in redacted


@pytest.mark.asyncio
async def test_doctor_redacts_home_and_supports_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_home = tmp_path / "utente_privato_xyz"
    data_dir = fake_home / "AppData" / "Local" / "classeviva-mcp"
    data_dir.mkdir(parents=True)

    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    monkeypatch.setattr(
        cli,
        "_resolve_launch_command",
        lambda: (str(fake_home / ".local" / "bin" / "classeviva-mcp"), [], "installed"),
    )
    monkeypatch.setattr(cli, "_running_from_ephemeral_env", lambda: True)
    monkeypatch.setattr(
        cli,
        "CredentialStore",
        lambda allow_insecure_plaintext=False: CredentialStore(
            fallback_dir=data_dir, allow_insecure_plaintext=allow_insecure_plaintext
        ),
    )
    for var in ("CLASSEVIVA_USER", "CLASSEVIVA_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(keyring, "get_password", lambda service, key: None)

    args = cli.build_parser().parse_args(["doctor", "--json"])
    code = await cli._cmd_doctor(args)
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["credentials"]["available"] is False
    assert payload["credentials"]["data_dir"].startswith("~")
    assert "utente_privato_xyz" not in json.dumps(payload)
    assert payload["next_step"] == "uvx classeviva-mcp login"

    # Now simulate a working Spaggiari login & subjects response.
    monkeypatch.setenv("CLASSEVIVA_USER", "S1234567X")
    monkeypatch.setenv("CLASSEVIVA_PASSWORD", "SecretPass123")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/auth/login"):
            return httpx.Response(200, json={"token": "t", "ident": "S1234567X"})
        if request.url.path.endswith("/cards"):
            return httpx.Response(200, json={"cards": [{"usrId": 1234567, "classDesc": "5BI"}]})
        if request.url.path.endswith("/subjects"):
            return httpx.Response(200, json={"subjects": [{"id": 1, "description": "Matematica", "teachers": []}]})
        return httpx.Response(200, json={})

    orig_client = cli.SpaggiariClient
    monkeypatch.setattr(
        cli,
        "SpaggiariClient",
        lambda store: orig_client(store=store, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))),
    )

    code_ok = await cli._cmd_doctor(cli.build_parser().parse_args(["doctor", "--json"]))
    assert code_ok == 0
    ok_payload = json.loads(capsys.readouterr().out)
    assert ok_payload["ok"] is True
    assert ok_payload["spaggiari"]["login_ok"] is True
    assert ok_payload["spaggiari"]["subjects_ok"] is True
    assert "utente_privato_xyz" not in json.dumps(ok_payload)

    # Text output also redacts home path and works on any console encoding.
    code_txt = await cli._cmd_doctor(cli.build_parser().parse_args(["doctor"]))
    assert code_txt == 0
    txt = capsys.readouterr().out
    assert "utente_privato_xyz" not in txt
    assert "~" in txt
    assert sys.platform in txt
