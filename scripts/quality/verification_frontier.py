"""Git-native input identities for reusable CI command results."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

from .verification_ledger import fingerprint
from .verification_environment import installed_identity
from .verification_projection import READINESS_PROFILE, validate_projection
from .native_verification.owner_scopes import OWNER_PROFILES


def _git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=root)


def frontier_digest(root: Path, check: str) -> str:
    # Broad commands use the complete committed tree until a narrower input
    # boundary has been independently qualified.
    return fingerprint(check, _git(root, "rev-parse", "HEAD^{tree}").decode().strip())


def hosted_runner() -> bool:
    return (os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted")


def trusted_producer() -> bool:
    return (hosted_runner() and os.environ.get("GITHUB_REF") == "refs/heads/main"
            and os.environ.get("GITHUB_EVENT_NAME") in ("push", "schedule"))


def clean_tracked_tree(root: Path, *, command: list[str], on_refusal=None) -> bool:
    def refuse(reason):
        if on_refusal is not None:
            on_refusal(reason)
        return False

    if subprocess.run(["git", "--no-replace-objects", "diff", "--quiet", "HEAD", "--"],
                      cwd=root).returncode:
        return refuse("tracked-source-changed")
    # A sparse or assume-unchanged index is not a clean source checkout.
    index = _git(root, "ls-files", "-v", "-z")
    if any(not entry.startswith(b"H ") for entry in index.split(b"\0") if entry):
        return refuse("noncanonical-source-index")
    untracked = _git(root, "ls-files", "--others", "--exclude-standard", "--directory", "-z")
    if any(not os.fsdecode(path).startswith("bilqis_mlx_private.egg-info/")
           for path in untracked.split(b"\0") if path):
        return refuse("untracked-source")
    ignored = _git(root, "ls-files", "--others", "--ignored", "--exclude-standard",
                   "--directory", "-z")
    if any(path for path in ignored.split(b"\0")):
        return refuse("ignored-source")
    return True


def _configuration() -> dict[str, str]:
    # Runner correlation/temporary file identities do not alter these commands.
    # Bind all other environment, including npm, shell, loader and import config.
    volatile = {
        "PWD", "OLDPWD", "SHLVL", "_", "GITHUB_ACTION", "GITHUB_ACTION_PATH",
        "GITHUB_EVENT_PATH", "GITHUB_ENV", "GITHUB_OUTPUT", "GITHUB_PATH",
        "GITHUB_STEP_SUMMARY", "GITHUB_STATE", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT",
        "GITHUB_RUN_NUMBER", "GITHUB_REF", "GITHUB_REF_NAME", "GITHUB_REF_TYPE",
        "GITHUB_HEAD_REF", "GITHUB_BASE_REF", "GITHUB_SHA", "GITHUB_WORKFLOW_SHA",
        "GITHUB_EVENT_NAME", "GITHUB_WORKFLOW_REF", "GITHUB_REF_PROTECTED",
        "GITHUB_ACTOR", "GITHUB_ACTOR_ID", "GITHUB_TRIGGERING_ACTOR",
        "RUNNER_TEMP", "RUNNER_TRACKING_ID", "RUNNER_NAME", "RUNNER_PERFLOG",
        "ACTIONS_RUNTIME_TOKEN", "ACTIONS_RUNTIME_URL", "ACTIONS_RESULTS_URL",
        "ACTIONS_CACHE_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_URL",
        "BILQIS_VERIFICATION_LEDGER", "BILQIS_VERIFICATION_FULL",
        "BILQIS_VERIFICATION_TRUSTED_LEDGER", "BILQIS_VERIFICATION_TRUSTED_SHA256",
        "BILQIS_VERIFICATION_TRUSTED_DESTINATION",
    }
    return {key: value for key, value in os.environ.items() if key not in volatile}


def _editable_metadata(root: Path) -> tuple[tuple[str, str], ...]:
    directory = root / "bilqis_mlx_private.egg-info"
    if not directory.exists():
        return ()
    return tuple(
        (str(path.relative_to(root)), hashlib.sha256(path.read_bytes()).hexdigest())
        for path in sorted(directory.rglob("*")) if path.is_file()
    )


def report_identity_unavailable(check: str, reason: str) -> None:
    # Fixed reason codes only; do not disclose environment or credential values.
    print(f"VERIFICATION_IDENTITY_UNAVAILABLE check={check} reason={reason}", flush=True)


def execution_identity(root: Path, check: str, command: list[str], *,
                       execution_root: Path | None = None, projected_digest: str | None = None,
                       components=None, source_profile=READINESS_PROFILE
                       ) -> tuple[str, str] | None:
    source = execution_root or root
    frontier = frontier_digest(root, check) if source == root else (
        projected_digest or validate_projection(root, source, profile=source_profile))
    if frontier is None:
        return report_identity_unavailable(check, "source-frontier-unavailable")
    if not hosted_runner() or not os.environ.get("ImageVersion") or not os.environ.get("ImageOS"):
        return report_identity_unavailable(check, "hosted-image-unavailable")
    if not clean_tracked_tree(
            root, command=command,
            on_refusal=lambda reason: report_identity_unavailable(check, reason)):
        return None
    if command[0] == "npm" or os.environ.get("PYTHONPATH") or os.environ.get("PYTHONHOME"):
        return report_identity_unavailable(check, "unsupported-import-configuration")
    executable = shutil.which(command[0])
    git = shutil.which("git")
    if executable is None or git is None:
        return report_identity_unavailable(check, "tool-unavailable")
    installed_components = {}
    tools = (Path(executable), Path(sys.executable), Path(git))
    if source_profile in OWNER_PROFILES:
        ps = shutil.which("ps")
        if ps != "/bin/ps" or not Path("/usr/bin/hdiutil").is_file():
            return report_identity_unavailable(check, "owner-resource-tool-unavailable")
        tools = (*tools, Path(ps), Path("/usr/bin/hdiutil"))
    packages = installed_identity(
        tools,
        on_refusal=lambda reason: report_identity_unavailable(check, reason),
        components=installed_components)
    if packages is None:
        return report_identity_unavailable(check, "installed-environment-unavailable")
    head = _git(root, "rev-parse", "HEAD").decode().strip()
    if os.environ.get("GITHUB_SHA") != head:
        return report_identity_unavailable(check, "head-mismatch")
    platform_values = (
        sys.implementation.name, sys.version, platform.platform(), platform.machine(),
        os.environ["ImageOS"], os.environ["ImageVersion"],
        os.environ.get("RUNNER_OS"), os.environ.get("RUNNER_ARCH"),
    )
    editable = _editable_metadata(source)
    configuration = _configuration()
    environment = fingerprint(*platform_values, packages, configuration, editable)
    if components is not None and installed_components:
        components.update(source_mode="full" if source == root else source_profile,
                          source=frontier, command=fingerprint(command),
                          platform_image=fingerprint(*platform_values),
                          editable_metadata=fingerprint(editable), environment=environment,
                          included_configuration=fingerprint(configuration),
                          **installed_components)
    print(f"VERIFICATION_IDENTITY check={check} source={frontier} "
          f"environment={environment}", flush=True)
    return head, fingerprint("ci-command/v2", check, command, frontier, environment)
