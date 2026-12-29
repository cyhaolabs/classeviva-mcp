"""Point 3 tests: offline demo CLI and serve --demo / CLASSEVIVA_DEMO=1 across all 22 MCP tools."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import keyring
import pytest
from mcp.types import CallToolResult, ResourceLink, TextContent

from classeviva_mcp import __main__ as cli
from classeviva_mcp import classroom_ical, server
from classeviva_mcp.models import now_rome

ALL_22_DEMO_CALLS: list[tuple[str, dict[str, Any]]] = [
    ("get_today_context", {}),
    ("update_student_context", {"custom_notes": "Appunto di prova"}),
    (
        "save_class_timetable",
        {
            "school_class": "5BI",
            "schedule": {
                "Lunedi": [
                    {
                        "hour": 1,
                        "start_time": "08:00",
                        "end_time": "09:00",
                        "subject": "Matematica",
                        "room": "Aula 12",
                        "teacher": "Conti",
                    }
                ]
            },
        },
    ),
    ("get_homework", {"days_ahead": 7}),
    ("get_agenda", {}),
    ("get_lessons", {}),
    ("get_grades", {}),
    ("calculate_grade_target", {"subject": "Matematica", "target_average": 6.0}),
    ("get_absences", {}),
    ("get_snapshot", {"days_ahead": 7}),
    ("list_didactics", {}),
    ("search_materials", {"query": "reti"}),
    ("get_classroom_announcements", {}),
    ("download_didactics_item", {"file_id": "101"}),
    ("read_didactics_item", {"file_id": "101"}),
    ("prepare_attachment", {"file_id": "101"}),
    ("list_notices", {}),
    ("read_notice_pdf", {"notice_id": "901"}),
    ("get_calendar", {"days_ahead": 30}),
    ("get_notes", {}),
    ("get_documents", {}),
    ("get_schoolbooks", {}),
]


@pytest.fixture()
def restore_server_after_demo() -> Any:
    orig_demo = server._DEMO_MODE
    orig_store = server._store
    orig_client = server._client
    orig_tokens = server._classroom_tokens
    orig_builder = classroom_ical.build_async_client
    yield
    server._DEMO_MODE = orig_demo
    server._store = orig_store
    server._client = orig_client
    server._classroom_tokens = orig_tokens
    classroom_ical.build_async_client = orig_builder


@pytest.mark.asyncio
async def test_demo_cli_renders_italian_day_with_no_network_or_keyring(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    restore_server_after_demo: Any,
) -> None:
    def _forbid(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Keyring must never be touched in demo mode")

    monkeypatch.setattr(keyring, "get_password", _forbid)
    monkeypatch.setattr(keyring, "set_password", _forbid)

    args = cli.build_parser().parse_args(["demo"])
    rc = await cli._cmd_demo(args)
    assert rc == 0
    out = capsys.readouterr().out
    today = now_rome().date()
    tomorrow = today + timedelta(days=1)

    assert "Prova senza account" in out
    assert "5BI" in out
    assert today.isoformat() in out
    assert tomorrow.isoformat() in out
    assert "LEZIONI DI OGGI" in out
    assert "COMPITI DI DOMANI" in out
    assert "MEDIA DI MATEMATICA" in out
    assert "5.25" in out
    assert "7.5" in out


@pytest.mark.asyncio
async def test_demo_cli_json_output(
    capsys: pytest.CaptureFixture[str],
    restore_server_after_demo: Any,
) -> None:
    rc = await cli._cmd_demo(cli.build_parser().parse_args(["demo", "--json"]))
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["demo_mode"] is True
    assert "MODALITÀ PROVA" in payload["demo_notice"]
    assert payload["school_class"] == "5BI"
    assert len(payload["lessons_today"]) >= 2
    assert len(payload["homework_tomorrow"]) >= 2
    assert payload["math_target"]["required_next_grade"] == 7.5


@pytest.mark.asyncio
async def test_all_22_mcp_tools_respond_coherently_in_demo_mode(
    monkeypatch: pytest.MonkeyPatch,
    restore_server_after_demo: Any,
) -> None:
    def _forbid(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Keyring must never be touched in demo mode")

    monkeypatch.setattr(keyring, "get_password", _forbid)
    monkeypatch.setattr(keyring, "set_password", _forbid)

    server.enable_demo_mode()
    registered = [tool.name for tool in server.mcp._tool_manager.list_tools()]
    assert len(registered) == 22
    assert set(registered) == {name for name, _ in ALL_22_DEMO_CALLS}

    today_str = now_rome().date().isoformat()
    tomorrow_str = (now_rome().date() + timedelta(days=1)).isoformat()

    for name, arguments in ALL_22_DEMO_CALLS:
        result = await server.mcp.call_tool(name, arguments)
        assert isinstance(result, CallToolResult), f"{name} did not return CallToolResult"
        assert not result.is_error, f"{name} failed in demo mode: {result.content}"
        if name == "prepare_attachment":
            texts = [c.text for c in result.content if isinstance(c, TextContent)]
            links = [c for c in result.content if isinstance(c, ResourceLink)]
            assert any("MODALITÀ PROVA" in t for t in texts)
            assert len(links) == 1
        else:
            assert result.structured_content is not None
            data = result.structured_content
            assert data.get("demo_mode") is True, f"{name} missing demo_mode=True"
            assert "MODALITÀ PROVA" in str(data.get("demo_notice", "")), f"{name} missing demo_notice"
            if name == "get_today_context":
                assert data["today"] == today_str
                assert data["profile"]["school_class"] == "5BI"
            elif name == "get_homework":
                assert any(item["date"] == tomorrow_str for item in data["items"])
                sources = {item["source"] for item in data["items"]}
                assert "classeviva" in sources
                assert any(str(src).startswith("classroom") for src in sources)
            elif name == "calculate_grade_target":
                assert data["current_average"] == 5.25
                assert data["required_next_grade"] == 7.5
            elif name == "get_classroom_announcements":
                assert len(data["items"]) >= 1
            elif name == "read_notice_pdf":
                assert "5BI" in data["text"]
            elif name == "read_didactics_item":
                assert "VLAN" in data["text"]


def test_serve_demo_flag_and_env_var_activate_demo_mode(
    monkeypatch: pytest.MonkeyPatch,
    restore_server_after_demo: Any,
) -> None:
    called = {"demo": False}

    def fake_run() -> None:
        called["demo"] = server.is_demo_mode()

    monkeypatch.setattr(cli.mcp, "run", fake_run)
    args = cli.build_parser().parse_args(["serve", "--demo"])
    assert cli._cmd_serve(args) == 0
    assert called["demo"] is True


def test_env_var_classeviva_demo_enables_demo_on_import(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["CLASSEVIVA_DEMO"] = "1"
    env["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"
    env["HOME"] = str(tmp_path / "home")
    env["USERPROFILE"] = str(tmp_path / "home")
    env["LOCALAPPDATA"] = str(tmp_path / "local")
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import asyncio, json; from classeviva_mcp import server; "
                "assert server.is_demo_mode(); "
                "res = asyncio.run(server.mcp.call_tool('get_grades', {})); "
                "print(json.dumps(res.structured_content))"
            ),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["demo_mode"] is True
    assert "MODALITÀ PROVA" in data["demo_notice"]
    assert data["today"] == date.today().isoformat() or len(data["today"]) == 10


@pytest.mark.asyncio
async def test_demo_labels_resources_errors_and_cli_data(
    capsys: pytest.CaptureFixture[str], restore_server_after_demo: Any
) -> None:
    server.enable_demo_mode()
    result = await server.mcp.call_tool("prepare_attachment", {})
    assert result.is_error and "MODALITÀ PROVA" in str(result.content)
    for endpoint in ("profile", "subjects", "notices", "grades", "absences", "homework/7"):
        resources = await server.mcp.read_resource(f"classeviva://{endpoint}")
        assert "demo_mode" in str(list(resources)), endpoint
    assert await cli._cmd_cli_tool(cli.build_parser().parse_args(["grades"])) == 0
    assert json.loads(capsys.readouterr().out)["demo_mode"] is True


@pytest.mark.parametrize("args", [["demo"], ["demo", "--json"], ["--help"]], ids=["text", "json", "help"])
def test_piped_output_is_utf8(args: list[str]) -> None:
    """Agents read the CLI through a pipe, where Windows would use a legacy code page."""
    env = {k: v for k, v in os.environ.items() if k not in {"PYTHONUTF8", "PYTHONIOENCODING"}}
    run = subprocess.run([sys.executable, "-m", "classeviva_mcp", *args], capture_output=True, env=env, timeout=60)
    assert run.returncode == 0
    text = run.stdout.decode("utf-8")
    assert "\ufffd" not in text
    assert any(ord(char) > 127 for char in text)
