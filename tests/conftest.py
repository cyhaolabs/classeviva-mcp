"""Guard rails for every test: nobody's real vault, files or accounts are ever touched."""

from __future__ import annotations

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError


class MemoryKeyring(KeyringBackend):
    """A password vault that lives in memory, for one test only."""

    priority = 1  # type: ignore[assignment]

    def __init__(self) -> None:
        super().__init__()
        self._vault: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self._vault.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._vault[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if self._vault.pop((service, username), None) is None:
            raise PasswordDeleteError(username)


@pytest.fixture(autouse=True)
def private_vault(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    """Swap in an empty vault and an empty data folder before each test.

    `keyring` picks its backend once per process, so a test that only sets
    PYTHON_KEYRING_BACKEND still reads the real vault if another test used it first.
    The variable is set as well because child processes do start from scratch.
    """
    keyring.set_keyring(MemoryKeyring())
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    data = tmp_path_factory.mktemp("data")
    monkeypatch.setattr("classeviva_mcp.credentials._user_data_dir", lambda: data)
