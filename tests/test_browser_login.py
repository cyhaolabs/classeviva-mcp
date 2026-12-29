"""Point 5 security tests: hardened localhost `classeviva-mcp login --browser`."""

from __future__ import annotations

import http.client
import logging
import re
import socket
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import keyring
import pytest

from classeviva_mcp import __main__ as cli
from classeviva_mcp.browser_login import (
    MAX_ATTEMPTS,
    MAX_BODY_BYTES,
    create_browser_login_server,
    run_browser_login,
)
from classeviva_mcp.client import ClasseVivaAuthError
from classeviva_mcp.credentials import CredentialStore, StoredCredentials


def _make_memory_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[CredentialStore, dict[tuple[str, str], str]]:
    vault: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(keyring, "get_password", lambda service, key: vault.get((service, key)))
    monkeypatch.setattr(keyring, "set_password", lambda service, key, val: vault.__setitem__((service, key), val))
    monkeypatch.setattr(keyring, "delete_password", lambda service, key: vault.pop((service, key), None))
    for var in ("CLASSEVIVA_USER", "CLASSEVIVA_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    store = CredentialStore(fallback_dir=tmp_path / "store")
    store._dpapi = False
    return store, vault


def _raw_http_request(
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.putrequest(method, path, skip_host=True)
        for k, v in (headers or {}).items():
            conn.putheader(k, v)
        if body is not None and not any(k.lower() == "content-length" for k in (headers or {})):
            conn.putheader("Content-Length", str(len(body)))
        try:
            conn.endheaders(body)
        except OSError:
            pass
        resp = conn.getresponse()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, resp.read()
    finally:
        conn.close()


def _extract_csrf(html_bytes: bytes) -> str:
    match = re.search(r"name='csrf_token' value='([^']+)'", html_bytes.decode("utf-8"))
    assert match is not None
    return match.group(1)


def test_browser_login_binds_loopback_random_port_and_security_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _vault = _make_memory_store(tmp_path, monkeypatch)

    async def ok_verifier(s: CredentialStore, c: StoredCredentials) -> str:
        return "student"

    with create_browser_login_server(store, backend_label="Keyring di sistema", verifier=ok_verifier) as srv:
        assert srv.server_address[0] == "127.0.0.1"
        assert srv.server_port > 0
        assert srv.expected_path.startswith("/login/")
        assert len(srv.path_secret) >= 24

        t = threading.Thread(target=srv.handle_request, daemon=True)
        t.start()
        status, headers, body = _raw_http_request(
            srv.server_port,
            "GET",
            srv.expected_path,
            headers={"Host": srv.expected_host},
        )
        t.join(timeout=3)

        assert status == 200
        csp = headers["content-security-policy"]
        assert "default-src 'none'" in csp
        assert "form-action 'self'" in csp
        assert "frame-ancestors 'none'" in csp
        assert "no-store" in headers["cache-control"]
        assert headers["referrer-policy"] == "same-origin"
        assert headers["x-frame-options"] == "DENY"
        assert headers["x-content-type-options"] == "nosniff"

        text = body.decode("utf-8")
        # Transparency copy: what it is, not Spaggiari, where password goes.
        assert "127.0.0.1" in text
        assert "Non è un sito di Spaggiari" in text
        assert "Dove finisce la password" in text
        # No external resources or scripts.
        assert "<script" not in text.lower()
        assert "http://" not in text.lower()
        assert "https://" not in text.lower()


def test_browser_login_defenses_host_origin_path_csrf_size_method_and_query(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _vault = _make_memory_store(tmp_path, monkeypatch)

    async def ok_verifier(s: CredentialStore, c: StoredCredentials) -> str:
        return "student"

    with create_browser_login_server(store, backend_label="Keyring di sistema", verifier=ok_verifier) as srv:
        def call(method: str, path: str, headers: dict[str, str], body: bytes | None = None) -> int:
            t = threading.Thread(target=srv.handle_request, daemon=True)
            t.start()
            st, _h, _b = _raw_http_request(srv.server_port, method, path, headers=headers, body=body)
            t.join(timeout=3)
            return st

        base_post_headers = {
            "Host": srv.expected_host,
            "Origin": srv.expected_origin,
            "Content-Type": "application/x-www-form-urlencoded",
        }

        # 1. Wrong path / missing secret -> 404
        assert call("GET", "/", {"Host": srv.expected_host}) == 404
        assert call("GET", "/login/wrong-secret", {"Host": srv.expected_host}) == 404

        # 2. Query parameters rejected on GET -> 400
        assert call("GET", f"{srv.expected_path}?password=leak", {"Host": srv.expected_host}) == 400

        # 3. Wrong Host header (DNS rebinding) -> 403
        assert call("GET", srv.expected_path, {"Host": f"evil.example:{srv.server_port}"}) == 403
        assert call("GET", srv.expected_path, {"Host": f"localhost:{srv.server_port}"}) == 403

        # 4. Missing or foreign Origin on POST -> 403
        # Expect rejection on headers alone. Sending a body after the server
        # closes races the response on Windows and can reset the connection.
        base_post_headers["Content-Length"] = "64"
        assert call("POST", srv.expected_path, {"Host": srv.expected_host, "Content-Type": "application/x-www-form-urlencoded", "Content-Length": "64"}) == 403
        assert call("POST", srv.expected_path, {**base_post_headers, "Origin": "https://evil.example"}) == 403
        assert call("POST", srv.expected_path, {**base_post_headers, "Origin": "null"}) == 403

        # 5. Cross-site Sec-Fetch-Site rejected -> 403
        assert call("POST", srv.expected_path, {**base_post_headers, "Sec-Fetch-Site": "cross-site"}) == 403

        # 6. Wrong Content-Type rejected -> 415
        assert call("POST", srv.expected_path, {**base_post_headers, "Content-Type": "text/plain"}) == 415

        # 7. Oversized body rejected before reading -> 413
        oversized = {**base_post_headers, "Content-Length": str(MAX_BODY_BYTES + 100)}
        assert call("POST", srv.expected_path, oversized) == 413

        del base_post_headers["Content-Length"]
        # 8. Missing or wrong CSRF token rejected -> 403
        bad_csrf = urlencode({"csrf_token": "forged", "username": "S1", "password": "pw"}).encode()
        assert call("POST", srv.expected_path, base_post_headers, bad_csrf) == 403

        # 9. Non-GET/POST methods rejected -> 405
        assert call("PUT", srv.expected_path, {"Host": srv.expected_host}, b"") == 405
        assert call("DELETE", srv.expected_path, {"Host": srv.expected_host}) == 405

        assert srv.attempts == 0
        assert not srv.done


@pytest.mark.asyncio
async def test_browser_login_verifies_saves_closes_and_never_leaks_password(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    store, vault = _make_memory_store(tmp_path, monkeypatch)
    canary_password = "CanarySecretPassword#98765!"
    seen_creds: list[tuple[str, str]] = []

    async def verifying_mock(s: CredentialStore, candidate: StoredCredentials) -> str:
        seen_creds.append((candidate.username, candidate.password))
        if candidate.password != canary_password:
            raise ClasseVivaAuthError("Credenziali rifiutate")
        return "student"

    ready_url: list[str] = []

    def submit_sequence(url: str) -> None:
        ready_url.append(url)
        port = int(url.split(":")[2].split("/")[0])
        path = "/" + url.split("/", 3)[3]
        host = f"127.0.0.1:{port}"
        origin = f"http://{host}"

        def worker() -> None:
            # GET form and grab CSRF token
            st, _h, html_bytes = _raw_http_request(port, "GET", path, headers={"Host": host})
            assert st == 200
            csrf = _extract_csrf(html_bytes)

            # First POST: wrong password -> rejected, NOT saved!
            wrong_body = urlencode({"csrf_token": csrf, "username": "S0005012D", "password": "WrongPassword123"}).encode()
            st_wrong, _h, body_wrong = _raw_http_request(
                port,
                "POST",
                path,
                headers={"Host": host, "Origin": origin, "Content-Type": "application/x-www-form-urlencoded"},
                body=wrong_body,
            )
            assert st_wrong == 401
            assert "WrongPassword123" not in body_wrong.decode("utf-8")
            assert not vault

            # Second POST: correct password -> verified, saved, server closes!
            good_body = urlencode(
                {
                    "csrf_token": csrf,
                    "username": "S0005012D",
                    "password": canary_password,
                    "school_class": "5BI",
                    "course_name": "Informatica",
                }
            ).encode()
            st_ok, _h, body_ok = _raw_http_request(
                port,
                "POST",
                path,
                headers={"Host": host, "Origin": origin, "Content-Type": "application/x-www-form-urlencoded"},
                body=good_body,
            )
            assert st_ok == 200
            assert canary_password not in body_ok.decode("utf-8")

        threading.Thread(target=worker, daemon=True).start()

    with caplog.at_level(logging.DEBUG):
        outcome = await run_browser_login(
            store,
            backend_label="Keyring di sistema",
            open_browser=False,
            timeout_seconds=10.0,
            verifier=verifying_mock,
            on_ready=submit_sequence,
        )

    assert outcome.ok is True
    assert outcome.status == "connected"
    assert seen_creds == [("S0005012D", "WrongPassword123"), ("S0005012D", canary_password)]

    # Credentials were saved via the exact same CredentialStore.save() path.
    loaded = store.load()
    assert loaded.username == "S0005012D"
    assert loaded.password == canary_password
    assert store.load_student_context().school_class == "5BI"

    # Zero leakage of the canary password in stdout, stderr, or logs!
    captured = capsys.readouterr()
    all_output = captured.out + captured.err + caplog.text + repr(outcome)
    assert canary_password not in all_output
    assert "WrongPassword123" not in all_output


@pytest.mark.asyncio
async def test_browser_login_locks_after_5_attempts_and_expires_on_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, vault = _make_memory_store(tmp_path, monkeypatch)

    async def always_reject(s: CredentialStore, candidate: StoredCredentials) -> str:
        raise ClasseVivaAuthError("Nope")

    def hammer(url: str) -> None:
        port = int(url.split(":")[2].split("/")[0])
        path = "/" + url.split("/", 3)[3]
        host = f"127.0.0.1:{port}"
        origin = f"http://{host}"

        def worker() -> None:
            st, _h, html_bytes = _raw_http_request(port, "GET", path, headers={"Host": host})
            assert st == 200
            csrf = _extract_csrf(html_bytes)
            for idx in range(MAX_ATTEMPTS):
                body = urlencode({"csrf_token": csrf, "username": "S0005012D", "password": f"bad-{idx}"}).encode()
                resp_st, _h, _b = _raw_http_request(
                    port,
                    "POST",
                    path,
                    headers={"Host": host, "Origin": origin, "Content-Type": "application/x-www-form-urlencoded"},
                    body=body,
                )
                assert resp_st == (429 if idx == MAX_ATTEMPTS - 1 else 401)

        threading.Thread(target=worker, daemon=True).start()

    outcome = await run_browser_login(
        store,
        backend_label="Keyring di sistema",
        open_browser=False,
        timeout_seconds=10.0,
        verifier=always_reject,
        on_ready=hammer,
    )
    assert outcome.ok is False
    assert outcome.status == "too_many_attempts"
    assert not vault

    # Timeout expiry test (fast timeout so test finishes quickly).
    expired = await run_browser_login(
        store,
        backend_label="Keyring di sistema",
        open_browser=False,
        timeout_seconds=0.2,
        verifier=always_reject,
    )
    assert expired.ok is False
    assert expired.status == "expired"


@pytest.mark.asyncio
async def test_setup_uses_browser_login_when_stdin_is_non_interactive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store, _vault = _make_memory_store(tmp_path, monkeypatch)
    monkeypatch.setattr(cli, "CredentialStore", lambda allow_insecure_plaintext=False: store)

    class _NonTty:
        def isatty(self) -> bool:
            return False

    monkeypatch.setattr(cli.sys, "stdin", _NonTty())
    called: dict[str, Any] = {"browser": False}

    async def fake_browser_login(args: Any, st: CredentialStore) -> int:
        called["browser"] = True
        assert getattr(args, "browser", False) is True
        return 0

    monkeypatch.setattr(cli, "_cmd_login_browser", fake_browser_login)
    monkeypatch.setattr(cli, "_resolve_launch_command", lambda: ("uvx", ["classeviva-mcp"], "uvx"))
    monkeypatch.setattr(
        "classeviva_mcp.setup_cmd.verify_mcp_stdio_server",
        lambda cmd, args: {"ran": True, "ok": True, "tools_count": 22, "error": None},
    )
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))

    rc = await cli._cmd_setup(
        cli.build_parser().parse_args(["setup", "--client", "cursor", "--yes"])
    )
    assert rc == 0
    assert called["browser"] is True
    out = capsys.readouterr().out
    assert "che compiti ho domani?" in out


@pytest.mark.asyncio
async def test_cmd_login_browser_outputs_only_status_no_secrets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store, _vault = _make_memory_store(tmp_path, monkeypatch)
    monkeypatch.setattr(cli, "CredentialStore", lambda allow_insecure_plaintext=False: store)

    from classeviva_mcp import browser_login as bl

    async def fake_run(st: CredentialStore, **kwargs: Any) -> bl.BrowserLoginOutcome:
        return bl.BrowserLoginOutcome(ok=True, status="connected", backend="keyring", account_type="student")

    monkeypatch.setattr(bl, "run_browser_login", fake_run)
    rc = await cli._cmd_login(cli.build_parser().parse_args(["login", "--browser", "--no-open"]))
    assert rc == 0
    assert capsys.readouterr().out.strip() == "collegato"



def test_browser_login_rejects_truncated_body_before_verifying(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, vault = _make_memory_store(tmp_path, monkeypatch)

    async def ok_verifier(s: CredentialStore, c: StoredCredentials) -> str:
        return "student"

    with create_browser_login_server(store, backend_label="test", verifier=ok_verifier) as srv:
        worker = threading.Thread(target=srv.handle_request, daemon=True)
        worker.start()
        partial = urlencode({"csrf_token": srv.csrf_token, "username": "S1", "password": "partial"}).encode()
        conn = http.client.HTTPConnection(*srv.server_address, timeout=5)
        try:
            conn.request("POST", srv.expected_path, partial, {
                "Origin": srv.expected_origin,
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": str(len(partial) + 1),
            })
            assert conn.sock is not None
            conn.sock.shutdown(socket.SHUT_WR)
            assert conn.getresponse().status == 400
        finally:
            conn.close()
        worker.join(timeout=3)
        assert not srv.done and not vault and srv.attempts == 0
