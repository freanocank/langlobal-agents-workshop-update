#!/usr/bin/env python3
"""Download the GitHub release for the installed Workshop role and platform."""

import argparse
from base64 import b64decode
from contextlib import contextmanager
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import subprocess
import tempfile
import time
from urllib.error import HTTPError, URLError
import urllib.request
import zipfile


REPOSITORY = "freanocank/langlobal-agents-workshop-update"
MANIFEST = "workshop-update.json"
STATE = ".workshop-release.json"
RUNTIME_SOURCE = "hermes-runtime/source/"
SOURCE_RECEIPT = f"{RUNTIME_SOURCE}.workshop-source.json"
SOURCE_STAMP = f"{RUNTIME_SOURCE}install-stamp.json"
RUNTIME_PLAN = ".workshop-runtime-delta.json"
WEBAPP = f"{RUNTIME_SOURCE}apps/desktop/dist-webapp/"
USAGE_GUIDE = "使用说明.html"
WINDOWS_STARTER = "Start Agent.exe"
UPDATER_SCRIPT = "scripts/workshop_update.py"
# The release builder stores these payloads inside the existing launcher member.
GUIDE_DATA_PREFIX = b"\n# WORKSHOP_GUIDE_DATA:"
STARTER_DATA_PREFIX = b"\n# WORKSHOP_STARTER_DATA:"
RUNTIME_DATA_PREFIX = b"\n# WORKSHOP_RUNTIME_DATA:"
# WORKSHOP_GUIDE_DATA:
# WORKSHOP_STARTER_DATA:
# WORKSHOP_RUNTIME_DATA:
COMMON_FILES = (
    "setup_config.py", "scripts/startup_setup.html", "scripts/workshop_setup_browser.py",
    "scripts/workshop_hermes_webapp.py", UPDATER_SCRIPT,
)
LAUNCH_FILES = {
    "win32-x64": COMMON_FILES + ("start_hermes.bat", "scripts/launch_hermes.ps1", "scripts/check_bundle.py"),
    "darwin-arm64": COMMON_FILES + ("setup.command", "README.md"),
    "darwin-x64": COMMON_FILES + ("setup.command", "README.md"),
}
ID = re.compile(r"[a-z][a-z0-9-]*")
TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,79}")
ASSET = re.compile(r"[a-z0-9][a-z0-9.-]*\.zip")


def installed_agent(root, target):
    if target == "win32-x64":
        portable = (root / "scripts/portable_env.bat").read_text(encoding="utf-8-sig")
        match = re.search(r'^set "?HERMES_PROFILE=([a-z][a-z0-9-]*)-agent"?\s*$', portable, re.I | re.M)
    else:
        readme = (root / "README.md").read_text(encoding="utf-8-sig")
        match = re.search(r"^# ([a-z][a-z0-9-]*) agent\b", readme, re.M)
    if not match or not ID.fullmatch(match[1]):
        raise ValueError("Cannot identify this Workshop installation from its bundled profile.")
    return match[1]


def platform_target():
    system, machine = platform.system().lower(), platform.machine().lower()
    if system == "windows" and machine in {"amd64", "x86_64", "arm64", "aarch64"}:
        return "win32-x64"
    if system == "darwin" and machine in {"arm64", "x86_64"}:
        return "darwin-arm64" if machine == "arm64" else "darwin-x64"
    raise ValueError(f"Unsupported Workshop platform {system}/{machine}.")


@contextmanager
def update_lock(root):
    with (root / ".workshop-update.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("An update is already running for this installation.") from exc
        yield


def receive(url, read):
    request = urllib.request.Request(url, headers={"User-Agent": "Langlobal-Workshop-Updater"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=75) as response:
                return read(response)
        except HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504} or attempt == 2:
                raise
        except (URLError, TimeoutError, HTTPException, ConnectionError):
            if attempt == 2:
                raise
        time.sleep(attempt + 1)


def release_manifest(release):
    if release and not TAG.fullmatch(release):
        raise ValueError("Invalid GitHub release tag.")
    route = f"download/{release}" if release else "latest/download"
    origin = f"https://github.com/{REPOSITORY}/releases/{route}"
    manifest = receive(f"{origin}/{MANIFEST}", lambda remote: json.loads(remote.read(2_000_000)))
    tag = manifest["release"]
    if manifest["schema"] != 1 or not TAG.fullmatch(tag) or (release and tag != release):
        raise ValueError("Unexpected Workshop release manifest.")
    return manifest, f"https://github.com/{REPOSITORY}/releases/download/{tag}"


def safe_target(root, name):
    relative = PurePosixPath(name)
    if (not relative.parts or relative.is_absolute() or relative.as_posix() != name
            or any(part == ".." or part.endswith((".", " ")) for part in relative.parts)
            or any(char in name for char in '\\:<>"|?*') or any(ord(char) < 32 for char in name)):
        raise ValueError(f"Invalid update path {name!r}.")
    path = root
    for part in relative.parts:
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Update path traverses a link: {name!r}.")
    return path


def packaged_replacements(root, updater, *, windows):
    try:
        program = updater.read_bytes()
    except FileNotFoundError:
        return {}
    files = [(USAGE_GUIDE, GUIDE_DATA_PREFIX)]
    if windows:
        files.append((WINDOWS_STARTER, STARTER_DATA_PREFIX))
    replacements = {}
    for name, marker in files:
        encoded = program.partition(marker)[2].partition(b"\n")[0].strip()
        if not encoded:
            continue
        content = b64decode(encoded, validate=True)
        target = safe_target(root, name)
        if not target.is_file() or target.stat().st_size != len(content) or target.read_bytes() != content:
            replacements[name] = content
    return replacements


def _write_installed_files(root, *, windows):
    replacements = packaged_replacements(root, safe_target(root, UPDATER_SCRIPT), windows=windows)
    if replacements:
        with tempfile.TemporaryDirectory(prefix=".workshop-files-", dir=root) as directory:
            for name, content in replacements.items():
                staged = Path(directory) / name
                staged.write_bytes(content)
                os.replace(staged, safe_target(root, name))
        print("Packaged launcher files updated.")


def sync_installed_guide(root):
    """Complete the first update made by an updater with the original ZIP allowlist."""
    with update_lock(root):
        _write_installed_files(root, windows=os.name == "nt")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def download_asset(origin, name, receipt, destination):
    if not ASSET.fullmatch(name):
        raise ValueError("Invalid Workshop release asset name.")
    def write(remote):
        with destination.open("wb") as output:
            shutil.copyfileobj(remote, output)
    receive(f"{origin}/{name}", write)
    if destination.stat().st_size != receipt["size"] or file_hash(destination) != receipt["sha256"]:
        raise ValueError(f"Checksum mismatch for {name}.")


def file_hash(path):
    if not path.is_file():
        return None
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def is_skill_file(path, target):
    prefix = "data/skills/" if target == "win32-x64" else "skills/"
    return path.startswith(prefix) and Path(path).suffix.lower() in {".py", ".md", ".txt", ".yaml", ".yml", ".json", ".ps1", ".sh"}


def is_runtime_file(path):
    return path.startswith(RUNTIME_SOURCE) and not path.startswith(WEBAPP)


def stage_archive(archive, stage, allowed, seen):
    with zipfile.ZipFile(archive) as package:
        for entry in package.infolist():
            name = entry.filename
            if not allowed(name) or name.casefold() in seen or entry.is_dir():
                raise ValueError(f"Unexpected update member {name!r}.")
            mode = entry.external_attr >> 16
            if stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                raise ValueError(f"Non-regular update member {name!r}.")
            path = safe_target(stage, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with package.open(entry) as source, path.open("xb") as output:
                shutil.copyfileobj(source, output)
            path.chmod(mode & 0o755 or 0o644)
            seen.add(name.casefold())


def replace_files(root, staged, backup, *, remove=()):
    changes = []
    try:
        for name in sorted(remove):
            target = safe_target(root, name)
            if target.exists():
                previous = backup / name
                previous.parent.mkdir(parents=True, exist_ok=True)
                os.replace(target, previous)
                changes.append((target, previous))
        # Mark the new runtime only after it and its Web App are in place.
        markers = (SOURCE_RECEIPT, STATE)
        files = sorted(path.relative_to(staged).as_posix() for path in staged.rglob("*") if path.is_file())
        ordered = [name for name in files if name not in markers] + [name for name in markers if name in files]
        for name in ordered:
            target = safe_target(root, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            previous = backup / name
            if target.exists():
                previous.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, previous)
            os.replace(staged / name, target)
            changes.append((target, previous))
    except BaseException:
        for target, previous in reversed(changes):
            if previous.exists():
                os.replace(previous, target)
            else:
                target.unlink(missing_ok=True)
        raise


def stop_installed_gateway(root):
    home = root / "data"
    if not (home / "gateway.lock").exists():
        return
    relative_python = "python.exe" if os.name == "nt" else "bin/python3.14"
    python = root / "hermes-runtime/python" / relative_python
    env = os.environ.copy()
    for name in ("PYTHONHOME", "PYTHONPATH"):
        env.pop(name, None)
    env.update(HERMES_HOME=str(home), PYTHONNOUSERSITE="1")
    # Ask the old runtime about the gateway for this exact installation only.
    result = subprocess.run([str(python), "-B", "-X", "utf8", "-c", '''
import sys
from pathlib import Path
from gateway.status import get_running_pid, is_gateway_runtime_lock_active
from hermes_cli.gateway_lifecycle_guards import live_work
from hermes_cli.gateway import stop_profile_gateway

home = Path(sys.argv[1])
lock = home / "gateway.lock"
if is_gateway_runtime_lock_active(lock):
    if get_running_pid(home / "gateway.pid", cleanup_stale=False) is None:
        sys.exit("Could not identify this installation's running gateway.")
    work = live_work(home)
    if work is None or work.get("active_work") or int(work.get("active_agents") or 0):
        sys.exit("Wait for this Agent's running work to finish before restarting.")
    stop_profile_gateway()
    if is_gateway_runtime_lock_active(lock):
        sys.exit("This installation's old gateway is still running.")
''', str(home)], cwd=root, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, encoding="utf-8", errors="replace", timeout=90)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip().splitlines()
        raise ValueError(detail[-1] if detail else "Could not stop this installation's old gateway.")


def validate_runtime_delta(root, stage, new_commit):
    index = stage / RUNTIME_PLAN
    plan = read_json(index)
    index.unlink()
    previous, removed = plan["previous"], plan["removed"]
    packaged = {path.relative_to(stage).as_posix() for path in stage.rglob("*") if path.is_file()}
    if (set(previous) != packaged or packaged.intersection(removed)
            or any(not is_runtime_file(name) for name in removed)
            or not {SOURCE_RECEIPT, SOURCE_STAMP} <= packaged
            or read_json(stage / SOURCE_RECEIPT).get("commit") != new_commit
            or read_json(stage / SOURCE_STAMP).get("commit") != new_commit):
        raise ValueError("Invalid Workshop runtime delta.")
    for name, before in previous.items():
        if name in {SOURCE_RECEIPT, SOURCE_STAMP}:
            continue
        path = safe_target(root, name)
        if ((path.exists() and not path.is_file())
                or file_hash(path) not in {before, file_hash(stage / name)}):
            raise ValueError(f"Local changes in {name}; runtime update stopped before writing.")
    for name, before in removed.items():
        path = safe_target(root, name)
        if path.exists() and file_hash(path) != before:
            raise ValueError(f"Local changes in {name}; runtime update stopped before writing.")
    return removed


def finish_runtime_upgrade(root):
    """Complete a runtime update after the old Agent has reported the launcher update."""
    updater = safe_target(root, UPDATER_SCRIPT)
    program = updater.read_bytes()
    encoded = program.partition(RUNTIME_DATA_PREFIX)[2].partition(b"\n")[0].strip()
    if not encoded:
        return
    pending = json.loads(b64decode(encoded, validate=True))
    with update_lock(root):
        if read_json(safe_target(root, SOURCE_RECEIPT)).get("commit") != pending["from"]:
            return
        state = read_json(safe_target(root, STATE))
        if state.get("release") != pending["release"]:
            return
        target = platform_target()
        key = f"{installed_agent(root, target)}/{target}"
        manifest, origin = release_manifest(pending["release"])
        transition = manifest["runtime_upgrade"]
        if state.get("target") != key or transition["from"] != pending["from"] or key not in manifest["targets"]:
            raise ValueError("Runtime upgrade does not match this installation.")

        print(f"Completing the Workshop runtime upgrade for {key}...", flush=True)
        with tempfile.TemporaryDirectory(prefix=".workshop-runtime-", dir=root) as directory:
            scratch = Path(directory)
            stage = scratch / "payload"
            stage.mkdir()
            seen = set()
            runtime = transition["payloads"][target]
            archive = scratch / "runtime.zip"
            download_asset(origin, runtime, manifest["assets"][runtime], archive)
            stage_archive(archive, stage, lambda name: name == RUNTIME_PLAN or is_runtime_file(name), seen)
            removed = validate_runtime_delta(root, stage, transition["to"])

            webapp = transition["webapp"]
            archive = scratch / "webapp.zip"
            receipt = manifest["assets"][webapp]
            download_asset(origin, webapp, receipt, archive)
            stage_archive(archive, stage, lambda name: name.startswith(WEBAPP), seen)
            if not (stage / WEBAPP / "index.html").is_file():
                raise ValueError("The runtime upgrade is missing the new Web App.")
            state["assets"]["webapp"] = receipt["sha256"]
            (stage / STATE).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
            stop_installed_gateway(root)
            replace_files(root, stage, scratch / "backup", remove=removed)
        print(f"Workshop runtime upgrade complete for {key}.", flush=True)


def update(root, release=None, *, check=False):
    target = platform_target()
    agent = installed_agent(root, target)
    manifest, origin = release_manifest(release)
    key = f"{agent}/{target}"
    if key not in manifest["targets"]:
        raise ValueError(f"There is no release asset for {key}.")
    assets = manifest["targets"][key]
    if not isinstance(assets, dict) or set(assets) - {"launcher", "webapp", "skills"} or not {"launcher", "webapp"} <= assets.keys():
        raise ValueError("Invalid update target.")

    with update_lock(root):
        installed = read_json(safe_target(root, SOURCE_RECEIPT))
        if installed.get("commit") not in manifest["compatible_hermes_commits"]:
            raise ValueError(f"Installed Hermes {installed.get('version', 'unknown')} needs a compatible runtime package.")
        transition = manifest.get("runtime_upgrade")
        runtime_pending = bool(transition and installed.get("commit") == transition["from"])
        if transition and installed.get("commit") == transition["to"]:
            assets = {**assets, "webapp": transition["webapp"]}
        previous = read_json(safe_target(root, STATE))
        tag = manifest["release"]
        receipts = {part: manifest["assets"][name] for part, name in assets.items()}
        digests = {part: receipt["sha256"] for part, receipt in receipts.items()}
        previous_assets = previous.get("assets", {})
        changed = [part for part in assets if digests[part] != previous_assets.get(part)]
        if previous.get("release") == tag and previous.get("target") == key and not changed:
            if not check:
                _write_installed_files(root, windows=target == "win32-x64")
            if runtime_pending:
                print(f"Update ready: {key} {tag}. Reopen the launcher to finish the runtime upgrade.")
            else:
                print(f"Up to date: {key} {tag}.")
            return
        total = sum(receipts[part]["size"] for part in changed)
        if runtime_pending:
            total += sum(manifest["assets"][name]["size"]
                         for name in (transition["payloads"][target], transition["webapp"]))
        print(f"Update available: {key} -> {tag} ({total:,} bytes).", flush=True)
        if check:
            return
        with tempfile.TemporaryDirectory(prefix=".workshop-stage-", dir=root) as directory:
            scratch = Path(directory)
            stage = scratch / "payload"
            stage.mkdir()
            seen = set()
            permitted = {
                "launcher": LAUNCH_FILES[target].__contains__,
                "webapp": lambda path: path.startswith(WEBAPP),
                "skills": lambda path: is_skill_file(path, target) and path in receipts["skills"]["previous"],
            }
            for part in changed:
                name = assets[part]
                print(f"Downloading {name}", flush=True)
                archive = scratch / f"{part}.zip"
                download_asset(origin, name, receipts[part], archive)
                stage_archive(archive, stage, permitted[part], seen)
            if "skills" in changed:
                for name, before in receipts["skills"]["previous"].items():
                    source = safe_target(stage, name)
                    if not source.is_file():
                        raise ValueError(f"The release is missing {name}.")
                    if file_hash(safe_target(root, name)) not in {before, file_hash(source)}:
                        raise ValueError(f"Local changes in {name}; update stopped before writing.")
            required = {"launcher": LAUNCH_FILES[target], "webapp": (f"{WEBAPP}index.html",)}
            if any(not ((stage if part in changed else root) / path).is_file()
                   for part, paths in required.items() for path in paths):
                raise ValueError("The release is missing launcher or Webapp files.")
            updater = safe_target(stage if "launcher" in changed else root, UPDATER_SCRIPT)
            replacements = packaged_replacements(root, updater, windows=target == "win32-x64")
            for name, content in replacements.items():
                (stage / name).write_bytes(content)
            next_state = {"release": tag, "target": key, "assets": digests}
            revision = manifest.get("model_revision") or previous.get("model_revision")
            if revision:
                next_state["model_revision"] = revision
            (stage / STATE).write_text(json.dumps(next_state, indent=2) + "\n", encoding="utf-8")
            replace_files(root, stage, scratch / "backup")
        if USAGE_GUIDE in replacements:
            print("Usage guide updated.")
        status = "Update ready for" if runtime_pending else "Updated"
        print(f"{status} {key} to {tag}. User data stays in {root / 'data'}.")
        if target == "win32-x64":
            launcher = WINDOWS_STARTER if (root / WINDOWS_STARTER).is_file() else "start_hermes.bat"
        else:
            launcher = "setup.command"
        print(f"Reopen {root / launcher} to confirm the model and start the Webapp.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=os.environ.get("HERMES_PORTABLE_ROOT"), type=Path)
    parser.add_argument("--release", help="approved GitHub release tag; default: latest stable release")
    parser.add_argument("--check", action="store_true", help="show the matching release without installing it")
    args = parser.parse_args()
    if not args.root:
        parser.error("Provide the Workshop install directory as --root.")
    try:
        update(args.root.resolve(strict=True), args.release, check=args.check)
    except (OSError, HTTPException, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"Workshop update failed: {exc}\n")


if __name__ == "__main__":
    main()
