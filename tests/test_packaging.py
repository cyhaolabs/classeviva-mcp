"""Point 6 tests: packaging metadata, server.json, manifest.json (.mcpb), glama.json, workflows."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import yaml

from classeviva_mcp import __version__

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_version_and_pyproject_metadata_consistent() -> None:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    assert project["version"] == "1.8.0"
    assert __version__ == "1.8.0"
    urls = project["urls"]
    assert urls["Homepage"] == "https://cyhao.dev/classeviva-mcp"
    for key in ("Repository", "Issues", "Changelog", "Security", "Source Code", "Bug Tracker"):
        assert urls[key].startswith("https://github.com/cyhaolabs/classeviva-mcp")
    assert "mcp" in project["keywords"]
    assert "classeviva" in project["keywords"]
    assert "## [1.8.0]" in (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_server_json_structure_and_readme_mcp_name() -> None:
    server_json = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
    assert server_json["name"] == "io.github.cyhaolabs/classeviva-mcp"
    assert server_json["version"] == __version__
    assert server_json["websiteUrl"] == "https://cyhao.dev/classeviva-mcp"
    assert server_json["repository"]["url"] == "https://github.com/cyhaolabs/classeviva-mcp"
    assert len(server_json["description"]) <= 100
    pkg = server_json["packages"][0]
    assert pkg["registryType"] == "pypi"
    assert pkg["identifier"] == "classeviva-mcp"
    assert pkg["version"] == __version__
    assert pkg["runtimeHint"] == "uvx"
    assert pkg["transport"] == {"type": "stdio"}

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "mcp-name: io.github.cyhaolabs/classeviva-mcp" in readme


def test_mcpb_manifest_and_icon_valid() -> None:
    manifest = json.loads((REPO_ROOT / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == "0.4"
    assert manifest["version"] == __version__
    assert manifest["server"]["type"] == "uv"
    assert (REPO_ROOT / manifest["server"]["entry_point"]).is_file()
    assert (REPO_ROOT / manifest["icon"]).is_file()
    # Both username and password must be protected fields.
    user_cfg = manifest["user_config"]
    assert user_cfg["classeviva_user"]["sensitive"] is True
    assert user_cfg["classeviva_password"]["sensitive"] is True
    assert (REPO_ROOT / ".mcpbignore").is_file()


def test_glama_json_present_and_valid() -> None:
    glama = json.loads((REPO_ROOT / "glama.json").read_text(encoding="utf-8"))
    assert glama["$schema"] == "https://glama.ai/mcp/schemas/server.json"
    assert glama["maintainers"]


def test_release_workflow_triggers_only_on_release_runs_after_pypi_and_pins_actions() -> None:
    wf_text = (REPO_ROOT / ".github" / "workflows" / "publish-pypi.yml").read_text(encoding="utf-8")
    wf = yaml.safe_load(wf_text)
    triggers = wf.get("on") or wf.get(True)
    assert list(triggers.keys()) == ["release"]
    assert triggers["release"]["types"] == ["published"]

    jobs = wf["jobs"]
    assert "publish-pypi" in jobs
    assert jobs["build-mcpb"]["needs"] == "publish-pypi"
    assert jobs["publish-mcp-registry"]["needs"] == "publish-pypi"
    assert jobs["publish-mcp-registry"]["permissions"]["id-token"] == "write"
    assert "sha256sum" in wf_text
    assert "mcp-publisher login github-oidc" in wf_text
    assert "secrets." not in wf_text

    # Every third-party action must be pinned to an exact version or commit SHA (no floating major/branch refs).
    uses_refs = re.findall(r"uses:\s*([^\s#]+)", wf_text)
    assert uses_refs
    for ref in uses_refs:
        assert "@" in ref
        pin = ref.split("@", 1)[1]
        is_exact_semver = bool(re.fullmatch(r"v\d+\.\d+\.\d+", pin))
        is_full_sha = bool(re.fullmatch(r"[0-9a-f]{40}", pin))
        assert is_exact_semver or is_full_sha, f"Action not pinned to exact version/SHA: {ref}"


def test_mcpb_excludes_untracked_local_files_by_default() -> None:
    patterns = (REPO_ROOT / ".mcpbignore").read_text(encoding="utf-8").splitlines()
    assert patterns[0] == "*"
    assert "!src/classeviva_mcp/*.py" in patterns
    assert "!assets/icon.png" in patterns
    assert "!*.py" not in patterns
