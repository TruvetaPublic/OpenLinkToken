import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import tomllib
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/dependabot-requirements-workflow.yml"
PACKAGES = ("openlinktoken", "openlinktoken-cli", "openlinktoken-pyspark", "openlinktoken-core-ai")
SHARED_PINS = {"cryptography", "jwcrypto", "pycryptodome", "notebook", "pytest"}


def workflow_step(name: str) -> dict:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return next(step for job in workflow["jobs"].values() for step in job["steps"] if step.get("name") == name)


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    shutil.copyfile(ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    for package in PACKAGES:
        relative = Path("lib/python") / package / "pyproject.toml"
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True)
        source = (ROOT / relative).read_text(encoding="utf-8")
        for name in SHARED_PINS:
            source = re.sub(rf'("{name}==)[^"]+', r"\g<1>0.0.0", source)
        destination.write_text(source, encoding="utf-8")
    return tmp_path


def run_shell_step(name: str, checkout: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", "-e", "-c", workflow_step(name)["run"]],
        cwd=checkout,
        env={**os.environ, "GITHUB_OUTPUT": str(checkout / "outputs")},
        capture_output=True,
        text=True,
    )


def test_shared_pins_follow_workspace_dev_versions_and_are_idempotent(checkout: Path):
    result = run_shell_step("Synchronize shared dependency pins", checkout)
    assert result.returncode == 0, result.stderr
    workspace = tomllib.loads((checkout / "pyproject.toml").read_text(encoding="utf-8"))
    versions = dict(item.split("==", 1) for item in workspace["dependency-groups"]["dev"])
    snapshots = {}
    for package in PACKAGES:
        path = checkout / "lib/python" / package / "pyproject.toml"
        snapshots[path] = path.read_text(encoding="utf-8")
        project = tomllib.loads(snapshots[path])["project"]
        requirements = project["dependencies"] + [
            item for extra in project.get("optional-dependencies", {}).values() for item in extra
        ]
        for requirement in requirements:
            name, version = requirement.split("==", 1)
            if name in SHARED_PINS:
                assert version == versions[name], f"{package}: {requirement}"
    result = run_shell_step("Synchronize shared dependency pins", checkout)
    assert result.returncode == 0, result.stderr
    assert all(path.read_text(encoding="utf-8") == source for path, source in snapshots.items())


def test_missing_canonical_pin_fails_explicitly(checkout: Path):
    path = checkout / "pyproject.toml"
    path.write_text(re.sub(r'^.*"pytest==.*\n', "", path.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
    result = run_shell_step("Synchronize shared dependency pins", checkout)
    assert result.returncode != 0
    assert "pytest" in result.stderr


def test_artifact_collection_includes_synchronized_manifests_only(checkout: Path):
    subprocess.run(["git", "init", "--quiet"], cwd=checkout, check=True)
    subprocess.run(["git", "add", "."], cwd=checkout, check=True)
    result = run_shell_step("Collect changed allowlisted files", checkout)
    assert result.returncode == 0, result.stderr
    files = {
        path.relative_to(checkout / "regenerated").as_posix()
        for path in (checkout / "regenerated").rglob("*")
        if path.is_file()
    }
    assert files == {f"lib/python/{package}/pyproject.toml" for package in PACKAGES}
    assert (checkout / "outputs").read_text(encoding="utf-8").strip() == "changed=true"


@pytest.mark.parametrize(
    "step_name",
    ["Validate artifact and current pull request", "Push allowlisted files with release-bot token"],
)
def test_artifact_validators_accept_only_allowlisted_manifests(step_name: str):
    script = workflow_step(step_name)["with"]["script"]
    predicate = script.split("const allowed = file =>", 1)[1].split("const files =", 1)[0]
    allowed = [f"lib/python/{package}/pyproject.toml" for package in PACKAGES]
    denied = [
        "pyproject.toml",
        ".github/workflows/ci.yml",
        "lib/python/untrusted/pyproject.toml",
        "lib/python/openlinktoken/setup.py",
    ]
    subprocess.run(
        [
            "node",
            "-e",
            "const assert = require('node:assert/strict');"
            f"const allowed = file => {predicate}"
            f"for (const file of {json.dumps(allowed)}) assert.equal(allowed(file), true, file);"
            f"for (const file of {json.dumps(denied)}) assert.equal(allowed(file), false, file);",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
