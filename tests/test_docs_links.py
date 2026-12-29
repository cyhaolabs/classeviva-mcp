"""Point 7 tests: verify every local markdown link exists and documentation invariants hold."""

from __future__ import annotations

import re
from pathlib import Path

from classeviva_mcp.clients import CLIENT_FORMATS

REPO_ROOT = Path(__file__).resolve().parent.parent

DOC_FILES = [
    REPO_ROOT / "README.md",
    REPO_ROOT / "README.en.md",
    REPO_ROOT / "llms.txt",
    REPO_ROOT / "llms-install.md",
    REPO_ROOT / "PRIVACY.md",
    REPO_ROOT / "SECURITY.md",
    REPO_ROOT / "CONTRIBUTING.md",
    REPO_ROOT / "docs" / "clients.md",
    REPO_ROOT / "docs" / "classroom.md",
]

_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
# The Italian README is also the PyPI page, where relative links do not work.
_OWN_FILE_RE = re.compile(
    r"^https://(?:github\.com/cyhaolabs/classeviva-mcp/blob"
    r"|raw\.githubusercontent\.com/cyhaolabs/classeviva-mcp)/main/"
)


def test_all_local_markdown_links_resolve() -> None:
    broken: list[str] = []
    for doc in DOC_FILES:
        assert doc.is_file(), f"Missing doc file: {doc}"
        text = doc.read_text(encoding="utf-8")
        for match in _LINK_RE.finditer(text):
            raw_target = match.group(1).strip().split()[0]
            raw_target = _OWN_FILE_RE.sub("/", raw_target)
            if raw_target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            path_part = raw_target.split("#", 1)[0]
            if not path_part:
                continue
            base = REPO_ROOT if path_part.startswith("/") else doc.parent
            resolved = (base / path_part.lstrip("/")).resolve()
            if not resolved.exists():
                broken.append(f"{doc.relative_to(REPO_ROOT)} -> {raw_target}")
    assert broken == [], f"Broken local links: {broken}"


def test_pypi_readme_has_no_relative_links() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    targets = [m.group(1) for m in _LINK_RE.finditer(readme)] + re.findall(r'src="([^"]+)"', readme)
    relative = [t for t in targets if not t.startswith(("http://", "https://", "mailto:", "#"))]
    assert relative == [], f"Relative links break on PyPI: {relative}"


def test_readme_order_and_required_elements() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "mcp-name: io.github.cyhaolabs/classeviva-mcp" in readme
    assert "assets/demo-output.png" in readme
    assert "src/classeviva_mcp/spaggiari.py" not in readme
    assert "src/classeviva_mcp/client.py" in readme
    assert "OGNI traccia" not in readme

    ordered_markers = [
        "# Chiedi alla tua AI che compiti hai domani.",
        "assets/demo-output.png",
        "## Provalo subito, senza account",
        "## Installalo",
        "## Che cosa puoi chiedere",
        "## I tuoi dati",
        "## Se sei un agente",
        "## Domande frequenti",
    ]
    positions = [readme.index(m) for m in ordered_markers]
    assert positions == sorted(positions), "README sections out of required order"


def test_english_readme_and_llms_files_complete() -> None:
    readme_en = (REPO_ROOT / "README.en.md").read_text(encoding="utf-8")
    assert "mcp-name: io.github.cyhaolabs/classeviva-mcp" in readme_en
    assert "assets/demo-output.png" in readme_en
    assert "src/classeviva_mcp/client.py" in readme_en

    llms_txt = (REPO_ROOT / "llms.txt").read_text(encoding="utf-8")
    assert "allow_mark_as_read=True" in llms_txt
    assert "llms-install.md" in llms_txt

    llms_install = (REPO_ROOT / "llms-install.md").read_text(encoding="utf-8")
    assert "login --browser" in llms_install
    assert "setup --dry-run --json" in llms_install


def test_clients_doc_covers_all_13_clients() -> None:
    clients_md = (REPO_ROOT / "docs" / "clients.md").read_text(encoding="utf-8")
    for slug in CLIENT_FORMATS:
        assert f"(`{slug}`)" in clients_md, f"Client `{slug}` missing from docs/clients.md"
