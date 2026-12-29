"""Hardened localhost-only browser login for agent-launched `classeviva-mcp login --browser`."""

from __future__ import annotations

import asyncio
import html
import secrets
import time
import webbrowser
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

from classeviva_mcp.client import ClasseVivaAuthError, ClasseVivaError, SpaggiariClient
from classeviva_mcp.credentials import CredentialStore, StoredCredentials
from classeviva_mcp.server import _normalize_class_code

DEFAULT_TIMEOUT_SECONDS = 300.0
MAX_ATTEMPTS = 5
MAX_BODY_BYTES = 4096

SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'"
    ),
    "Cache-Control": "no-store, max-age=0",
    "Pragma": "no-cache",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
}

CredentialVerifier = Callable[[CredentialStore, StoredCredentials], Coroutine[Any, Any, str]]


@dataclass(frozen=True)
class BrowserLoginOutcome:
    ok: bool
    status: str  # connected, expired, too_many_attempts, storage_error, failed
    backend: str = ""
    account_type: str = ""


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _stored_username(store: CredentialStore) -> str:
    try:
        creds = store.load()
    except Exception:  # noqa: BLE001
        return ""
    return creds.username if creds.source != "env" else ""


async def _default_verify_credentials(store: CredentialStore, candidate: StoredCredentials) -> str:
    client = SpaggiariClient(store=store, credentials=candidate, persist_session=False)
    try:
        profile = await client.get_profile()
        return profile.account_type
    finally:
        await client.aclose()


def _render_page(
    *,
    csrf_token: str,
    backend_label: str,
    error_message: str = "",
    attempts_left: int = MAX_ATTEMPTS,
    done: bool = False,
    locked: bool = False,
) -> bytes:
    if done:
        body = (
            "<h1>Collegamento riuscito</h1>"
            "<p>Le credenziali sono state verificate e salvate in modo sicuro sul tuo computer "
            f"(<b>{html.escape(backend_label)}</b>).</p>"
            "<p>Puoi chiudere questa scheda e tornare al terminale o al tuo assistente AI.</p>"
        )
    elif locked:
        body = (
            "<h1>Accesso bloccato</h1>"
            "<p>Hai raggiunto il limite massimo di tentativi. Questa pagina è stata chiusa.</p>"
            "<p>Avvia un nuovo comando <code>classeviva-mcp login --browser</code> se vuoi riprovare.</p>"
        )
    else:
        error_html = (
            f"<div class='err' role='alert'>{html.escape(error_message)} "
            f"(tentativi rimasti: {attempts_left})</div>"
            if error_message
            else ""
        )
        body = (
            "<h1>ClasseViva MCP — Login locale</h1>"
            "<div class='notice'>"
            "<strong>Che cos'è questa pagina:</strong> è un modulo aperto localmente sul tuo computer "
            "(<code>127.0.0.1</code>) da <code>classeviva-mcp</code>, così la tua password non passa mai "
            "dalla chat dell'assistente AI.<br>"
            "<strong>Non è un sito di Spaggiari:</strong> progetto open source indipendente, non affiliato "
            "né approvato da Gruppo Spaggiari Parma S.p.A.<br>"
            f"<strong>Dove finisce la password:</strong> viene verificata direttamente con Spaggiari e salvata "
            f"solo nel tuo archivio locale (<b>{html.escape(backend_label)}</b>). Non viene inviata all'AI né scritta nei log."
            "</div>"
            f"{error_html}"
            "<form method='post' autocomplete='off'>"
            f"<input type='hidden' name='csrf_token' value='{html.escape(csrf_token)}'>"
            "<label>Email o codice utente ClasseViva (es. S1234567X)"
            "<input type='text' name='username' autocomplete='username' required autofocus></label>"
            "<label>Password ClasseViva"
            "<input type='password' name='password' autocomplete='current-password' required></label>"
            "<label>Classe e sezione (opzionale, es. 5BI)"
            "<input type='text' name='school_class' placeholder='5BI'></label>"
            "<label>Indirizzo di studio (opzionale, es. Informatica)"
            "<input type='text' name='course_name' placeholder='Informatica'></label>"
            "<button type='submit'>Verifica e collega</button>"
            "</form>"
        )

    doc = (
        "<!doctype html><html lang='it'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>ClasseViva MCP — Login locale</title><style>"
        "body{font-family:system-ui,-apple-system,sans-serif;max-width:32rem;margin:2rem auto;padding:0 1rem;"
        "line-height:1.45;color:#111;background:#fafafa}"
        "h1{font-size:1.35rem;margin-bottom:.75rem}"
        ".notice{background:#eef3f8;border:1px solid #c9d8e8;border-radius:8px;padding:.85rem;font-size:.9rem;margin-bottom:1rem}"
        ".err{background:#fdecec;border:1px solid #e5a5a5;color:#8a1c1c;border-radius:8px;padding:.75rem;margin-bottom:1rem;font-size:.92rem}"
        "label{display:block;font-size:.92rem;font-weight:600;margin-top:.75rem}"
        "input,button{font-size:1rem;padding:.55rem .65rem;width:100%;box-sizing:border-box;margin-top:.25rem;border-radius:6px}"
        "input{border:1px solid #bbb;background:#fff;color:#111}"
        "button{margin-top:1.1rem;border:0;background:#1d4ed8;color:#fff;font-weight:600;cursor:pointer}"
        "@media(prefers-color-scheme:dark){body{color:#eee;background:#121212}"
        ".notice{background:#1c2530;border-color:#2f4258}"
        ".err{background:#3a1818;border-color:#7a2e2e;color:#ffd2d2}"
        "input{background:#1e1e1e;color:#eee;border-color:#444}}"
        "</style></head><body>"
        f"{body}</body></html>"
    )
    return doc.encode("utf-8")


class _BrowserLoginServer(HTTPServer):
    allow_reuse_address = False
    timeout = 0.5

    def __init__(
        self,
        *,
        store: CredentialStore,
        backend_label: str,
        keep_local_data: bool,
        verifier: CredentialVerifier,
        max_attempts: int = MAX_ATTEMPTS,
    ) -> None:
        self.store = store
        self.backend_label = backend_label
        self.keep_local_data = keep_local_data
        self.verifier = verifier
        self.max_attempts = max_attempts
        self.path_secret = secrets.token_urlsafe(24)
        self.csrf_token = secrets.token_urlsafe(32)
        self.attempts = 0
        self.done = False
        self.outcome: BrowserLoginOutcome | None = None
        super().__init__(("127.0.0.1", 0), _BrowserLoginHandler)

    @property
    def expected_host(self) -> str:
        return f"127.0.0.1:{self.server_port}"

    @property
    def expected_origin(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"

    @property
    def expected_path(self) -> str:
        return f"/login/{self.path_secret}"

    @property
    def login_url(self) -> str:
        return f"{self.expected_origin}{self.expected_path}"

    def get_request(self) -> tuple[Any, Any]:
        sock, address = super().get_request()
        sock.settimeout(2.0)
        return sock, address

    def handle_error(self, request: Any, client_address: Any) -> None:
        # Never print tracebacks or request lines (they could expose form fields or secrets).
        pass


class _BrowserLoginHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Strict no-request-logging policy.
        return None

    def version_string(self) -> str:
        return "classeviva-local"

    def _send_html(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_plain_error(self, status: int, text: str) -> None:
        raw = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _check_host_and_path(self) -> tuple[bool, int, str]:
        srv = cast(_BrowserLoginServer, self.server)
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or not secrets.compare_digest(hosts[0], srv.expected_host):
            return False, 403, "Forbidden: invalid Host"
        parsed = urlsplit(self.path)
        if parsed.scheme or parsed.netloc:
            return False, 400, "Bad Request"
        if not secrets.compare_digest(parsed.path, srv.expected_path):
            return False, 404, "Not Found"
        if parsed.query:
            return False, 400, "Bad Request: query parameters not allowed"
        return True, 200, ""

    def do_GET(self) -> None:
        ok, status, msg = self._check_host_and_path()
        if not ok:
            self._send_plain_error(status, msg)
            return
        srv = cast(_BrowserLoginServer, self.server)
        if srv.done:
            self._send_plain_error(410, "Session closed")
            return
        body = _render_page(
            csrf_token=srv.csrf_token,
            backend_label=srv.backend_label,
            attempts_left=max(0, srv.max_attempts - srv.attempts),
        )
        self._send_html(200, body)

    def do_POST(self) -> None:
        ok, status, msg = self._check_host_and_path()
        if not ok:
            self._send_plain_error(status, msg)
            return
        srv = cast(_BrowserLoginServer, self.server)
        if srv.done:
            self._send_plain_error(410, "Session closed")
            return

        # Strict Origin check (CSRF / cross-site defense).
        origins = self.headers.get_all("Origin") or []
        if len(origins) != 1 or not secrets.compare_digest(origins[0], srv.expected_origin):
            self._send_plain_error(403, "Forbidden: invalid Origin")
            return

        fetch_site = self.headers.get("Sec-Fetch-Site")
        if fetch_site is not None and fetch_site != "same-origin":
            self._send_plain_error(403, "Forbidden: cross-site request rejected")
            return

        # Require standard form submission media type.
        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype != "application/x-www-form-urlencoded":
            self._send_plain_error(415, "Unsupported Media Type")
            return

        # Strict body size check before reading.
        if self.headers.get("Transfer-Encoding"):
            self._send_plain_error(400, "Bad Request: chunked encoding not allowed")
            return
        raw_len = self.headers.get("Content-Length")
        if raw_len is None or not raw_len.isdigit():
            self._send_plain_error(411, "Length Required")
            return
        length = int(raw_len)
        if length > MAX_BODY_BYTES:
            self._send_plain_error(413, "Payload Too Large")
            return

        raw_body = self.rfile.read(length)
        if len(raw_body) != length:
            self._send_plain_error(400, "Bad Request: incomplete body")
            return
        try:
            decoded = raw_body.decode("utf-8")
            form = parse_qs(decoded, keep_blank_values=True, max_num_fields=12)
        except (UnicodeDecodeError, ValueError):
            self._send_plain_error(400, "Bad Request")
            return

        csrf_vals = form.get("csrf_token") or []
        if len(csrf_vals) != 1 or not secrets.compare_digest(csrf_vals[0], srv.csrf_token):
            self._send_plain_error(403, "Forbidden: invalid CSRF token")
            return

        username = (form.get("username") or [""])[0].strip()
        password = (form.get("password") or [""])[0].rstrip("\r\n")
        school_class = (form.get("school_class") or [""])[0].strip()
        course_name = (form.get("course_name") or [""])[0].strip()

        def fail_attempt(reason_text: str, http_code: int = 400) -> None:
            srv.attempts += 1
            left = max(0, srv.max_attempts - srv.attempts)
            if srv.attempts >= srv.max_attempts:
                srv.done = True
                srv.outcome = BrowserLoginOutcome(ok=False, status="too_many_attempts")
                self._send_html(429, _render_page(csrf_token="", backend_label=srv.backend_label, locked=True))
                return
            self._send_html(
                http_code,
                _render_page(
                    csrf_token=srv.csrf_token,
                    backend_label=srv.backend_label,
                    error_message=reason_text,
                    attempts_left=left,
                ),
            )

        if not username or any(ch.isspace() for ch in username) or _has_control_chars(username):
            fail_attempt("Utente non valido: inserisci email o codice senza spazi.")
            return
        if not password or _has_control_chars(password):
            fail_attempt("Password vuota o con caratteri non validi.")
            return

        previous = _stored_username(srv.store)
        if previous and previous.casefold() != username.casefold():
            fail_attempt("Per cambiare account esegui prima `classeviva-mcp logout --purge`.")
            return
        retained = any(
            path.exists() for path in (srv.store.context_file, srv.store.attachments_dir, srv.store.didactics_dir)
        )
        if not previous and retained and not srv.keep_local_data:
            fail_attempt("Esistono dati locali di un login precedente: usa `logout --purge` o `--keep-local-data`.")
            return

        normalized_class = ""
        if school_class:
            try:
                normalized_class = _normalize_class_code(school_class)
            except ValueError:
                fail_attempt("Formato classe non valido: usa una sigla compatta come 5BI.")
                return

        candidate = StoredCredentials(username=username, password=password, source="login")
        try:
            account_type = asyncio.run(srv.verifier(srv.store, candidate))
        except ClasseVivaAuthError:
            fail_attempt("Credenziali rifiutate da ClasseViva. Controlla utente e password e riprova.", http_code=401)
            return
        except ClasseVivaError:
            fail_attempt("Impossibile raggiungere Spaggiari in questo momento. Riprova tra poco.", http_code=502)
            return
        except Exception:  # noqa: BLE001
            fail_attempt("Verifica delle credenziali non riuscita.", http_code=500)
            return

        try:
            saved_backend = srv.store.save(username=username, password=password)
        except (RuntimeError, OSError):
            srv.done = True
            srv.outcome = BrowserLoginOutcome(ok=False, status="storage_error")
            self._send_html(
                500,
                _render_page(
                    csrf_token="",
                    backend_label=srv.backend_label,
                    error_message="Errore durante il salvataggio locale delle credenziali.",
                    attempts_left=0,
                ),
            )
            return

        if normalized_class or course_name:
            ctx = srv.store.load_student_context()
            if normalized_class:
                ctx.school_class = normalized_class
            if course_name:
                ctx.course_name = course_name[:80]
            srv.store.save_student_context(ctx)

        srv.done = True
        srv.outcome = BrowserLoginOutcome(
            ok=True,
            status="connected",
            backend=saved_backend,
            account_type=account_type,
        )
        self._send_html(200, _render_page(csrf_token="", backend_label=srv.backend_label, done=True))

    def do_PUT(self) -> None:
        self._send_plain_error(405, "Method Not Allowed")

    def do_DELETE(self) -> None:
        self._send_plain_error(405, "Method Not Allowed")

    def do_PATCH(self) -> None:
        self._send_plain_error(405, "Method Not Allowed")

    def do_HEAD(self) -> None:
        self._send_plain_error(405, "Method Not Allowed")


def create_browser_login_server(
    store: CredentialStore,
    *,
    backend_label: str,
    keep_local_data: bool = False,
    verifier: CredentialVerifier = _default_verify_credentials,
    max_attempts: int = MAX_ATTEMPTS,
) -> _BrowserLoginServer:
    """Creates the localhost-only HTTP server ready to handle requests (also used by unit tests)."""
    return _BrowserLoginServer(
        store=store,
        backend_label=backend_label,
        keep_local_data=keep_local_data,
        verifier=verifier,
        max_attempts=max_attempts,
    )


async def run_browser_login(
    store: CredentialStore,
    *,
    backend_label: str,
    keep_local_data: bool = False,
    open_browser: bool = True,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_attempts: int = MAX_ATTEMPTS,
    verifier: CredentialVerifier = _default_verify_credentials,
    on_ready: Callable[[str], None] | None = None,
) -> BrowserLoginOutcome:
    """Runs the ephemeral localhost browser login flow until success, attempt cap, or timeout."""
    with create_browser_login_server(
        store,
        backend_label=backend_label,
        keep_local_data=keep_local_data,
        verifier=verifier,
        max_attempts=max_attempts,
    ) as srv:
        url = srv.login_url
        if on_ready is not None:
            on_ready(url)
        if open_browser:
            try:
                webbrowser.open(url)
            except Exception:  # noqa: BLE001
                pass

        deadline = time.monotonic() + timeout_seconds
        while not srv.done and time.monotonic() < deadline:
            await asyncio.to_thread(srv.handle_request)

        if srv.outcome is not None:
            return srv.outcome
        return BrowserLoginOutcome(ok=False, status="expired")
