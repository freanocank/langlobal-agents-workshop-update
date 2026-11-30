#!/usr/bin/env python3
"""Update a Workshop installation, or migrate an older one to a new folder."""

import argparse
from contextlib import closing
from http.client import HTTPException
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import time
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile


REPOSITORY = "freanocank/langlobal-agents-workshop-update"
UPDATER_URL = f"https://raw.githubusercontent.com/{REPOSITORY}/main/workshop_update_runtime.py"
BASE_RELEASE = "workshop-2026.11.27.1"
MIGRATION = ".workshop-migrated.json"
ROLES = {"art", "pm", "resource", "sales"}
SKIP_DATA = {
    "audio_cache", "cache", "cron", "gateway-connections.json", "gateway_state.json", "hooks",
    "image_cache", "logs", "models_dev_cache.json", "node_modules", "pairing", "plugins", "state",
    "user_secrets.bat", "user_secrets.env", "auth.json", "config.yaml", ".skills_prompt_snapshot.json",
    ".update_check", "SOUL.md", "__pycache__",
}


def load_updater(directory):
    module_path = directory / "workshop_update.py"
    request = Request(UPDATER_URL, headers={"User-Agent": "Langlobal-Workshop-Upgrader"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=60) as response:
                module_path.write_bytes(response.read(256 * 1024))
            break
        except (URLError, TimeoutError, HTTPException):
            if attempt == 2:
                raise
            time.sleep(attempt + 1)
    spec = spec_from_file_location("workshop_update", module_path)
    updater = module_from_spec(spec)
    spec.loader.exec_module(updater)
    return updater


def identify_agent(updater, root, target, specified):
    launchers = ("start_hermes.bat", "Start Agent.exe") if target == "win32-x64" else ("setup.command",)
    if not any((root / launcher).is_file() for launcher in launchers):
        raise ValueError("Pass the folder that contains the original Langlobal Agent launcher.")
    try:
        role = updater.installed_agent(root, target)
    except (FileNotFoundError, ValueError):
        matches = {name for name in ROLES if any(
            (root / folder / f"{name}-agent/SKILL.md").is_file() for folder in ("skills", "data/skills")
        )}
        role = matches.pop() if len(matches) == 1 else specified
    if role not in ROLES:
        raise ValueError("Could not confirm the department. Pass --agent art, pm, resource, or sales.")
    if specified and specified != role:
        raise ValueError(f"The installation identifies itself as {role}, not {specified}.")
    return role


def download_base(updater, name, destination, *, release=BASE_RELEASE):
    if not updater.TAG.fullmatch(release):
        raise ValueError("Invalid GitHub full base release tag.")
    origin = f"https://github.com/{REPOSITORY}/releases/download/{release}"
    sums = updater.receive(f"{origin}/SHA256SUMS", lambda stream: stream.read(32_768).decode("ascii"))
    checksums = dict((filename, digest) for digest, filename in
                     re.findall(r"^([a-f0-9]{64})[ \t]+\*?([^\s]+)$", sums, re.M))
    if name not in checksums:
        raise ValueError(f"The published base checksum is missing for {name}.")

    def save(stream):
        size = int(stream.headers.get("Content-Length", 0))
        if size and shutil.disk_usage(destination.parent).free < size:
            raise OSError("The installation disk has insufficient space for the base download.")
        downloaded = 0
        milestone = 100 * 1024 * 1024
        with destination.open("wb") as file:
            while chunk := stream.read(1024 * 1024):
                file.write(chunk)
                downloaded += len(chunk)
                if downloaded >= milestone:
                    print(f"Base downloaded: {downloaded // (1024 * 1024)} MiB", flush=True)
                    milestone += 100 * 1024 * 1024

    print(f"Downloading the published full base {name}...", flush=True)
    updater.receive(f"{origin}/{name}", save)
    if updater.file_hash(destination) != checksums[name]:
        raise ValueError(f"The full base checksum does not match for {name}.")


def extract_base(updater, archive, destination, folder, *, windows):
    seen = set()
    links = []
    with ZipFile(archive) as bundle:
        if shutil.disk_usage(destination).free < sum(entry.file_size for entry in bundle.infolist()):
            raise OSError("The installation disk has insufficient space to unpack the base.")
        for entry in bundle.infolist():
            name = entry.filename.rstrip("/")
            if (name != folder and not name.startswith(folder + "/")) or name.casefold() in seen:
                raise ValueError(f"Unexpected base member {name!r}.")
            seen.add(name.casefold())
            if name == folder and entry.is_dir():
                continue
            path = updater.safe_target(destination, name[len(folder) + 1:])
            mode = entry.external_attr >> 16
            if entry.is_dir():
                path.mkdir(parents=True, exist_ok=True)
            elif stat.S_ISLNK(mode) and not windows:
                link = bundle.read(entry).decode("utf-8")
                if not link or Path(link).name != link or link in {".", ".."} or "\\" in link:
                    raise ValueError(f"Unexpected base link {name!r}.")
                links.append((path, link))
            elif stat.S_IFMT(mode) in (0, stat.S_IFREG):
                path.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(entry) as source, path.open("xb") as output:
                    shutil.copyfileobj(source, output)
                path.chmod(mode & 0o755 or 0o644)
            else:
                raise ValueError(f"Unsupported base member {name!r}.")
    for path, link in links:
        if not (path.parent / link).is_file():
            raise ValueError(f"Missing target of base link {path.name!r}.")
        path.symlink_to(link)


def backup_database(source, destination):
    last_progress = time.monotonic()

    def progress(status, _remaining, _total):
        nonlocal last_progress
        if status not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            last_progress = time.monotonic()
        elif time.monotonic() - last_progress > 30:
            raise TimeoutError(f"The SQLite database is still busy: {source.name}.")

    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
        with closing(sqlite3.connect(destination)) as copy:
            original.backup(copy, pages=128, progress=progress, sleep=0.05)
            # Let the new runtime choose its journal mode from its own SQLite version.
            copy.execute("PRAGMA journal_mode=DELETE")


def copy_saved_item(source, destination):
    info = source.lstat()
    if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or source.name in {"__pycache__", ".DS_Store"}
            or source.name.endswith((".pyc", ".lock", "-shm", "-wal", "-journal"))):
        return
    if stat.S_ISDIR(info.st_mode):
        destination.mkdir(exist_ok=True)
        for child in source.iterdir():
            copy_saved_item(child, destination / child.name)
    elif stat.S_ISREG(info.st_mode) and not destination.exists():
        descriptor, name = tempfile.mkstemp(prefix=".workshop-copy-", dir=destination.parent)
        os.close(descriptor)
        temporary = Path(name)
        try:
            if source.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                with source.open("rb") as stream:
                    sqlite = stream.read(16) == b"SQLite format 3\x00"
            else:
                sqlite = False
            if sqlite:
                backup_database(source, temporary)
            else:
                shutil.copy2(source, temporary)
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)


def migrate_data(updater, root, installed, *, windows, role):
    source = updater.safe_target(root, "data")
    data = installed / "data"
    data.mkdir(exist_ok=True)
    if not source.is_dir():
        return
    print("Copying saved conversations, knowledge bases and local files...", flush=True)
    for item in source.iterdir():
        if item.name not in SKIP_DATA and item.name != "skills" and not item.name.startswith("gateway."):
            if item.name in {"state.db", "knowledge.db", ".env"} and not item.is_symlink():
                updater.safe_target(root, f"data/{item.name}")
                (data / item.name).unlink(missing_ok=True)
            copy_saved_item(item, data / item.name)

    skills = updater.safe_target(root, "data/skills")
    if skills.is_dir():
        directory = data / "skills"
        directory.mkdir(exist_ok=True)
        for item in skills.iterdir():
            if not (directory / item.name).exists() and not (installed / "skills" / item.name).exists():
                copy_saved_item(item, directory / item.name)

    for name in ("config.yaml", "user_secrets.bat" if windows else "user_secrets.env"):
        updater.safe_target(root, f"data/{name}")
    python = installed / ("python/python.exe" if windows else "hermes-runtime/python/bin/python3.14")
    env = {key: value for key, value in os.environ.items() if key not in {"PYTHONHOME", "PYTHONPATH", "HERMES_HOME"}}
    # Use the new package's YAML reader and credential writer instead of sourcing an old shell file.
    completed = subprocess.run([str(python), "-B", "-X", "utf8", "-c", '''
from pathlib import Path
import io
import sys
source, package = map(Path, sys.argv[1:3])
embedding_enabled = sys.argv[3] in {'art', 'sales'}
sys.path.insert(0, str(package))
import setup_config as setup
config = None
old = source / 'config.yaml'
if old.is_file():
    try:
        config = setup.yaml.safe_load(old.read_text(encoding='utf-8-sig'))
    except (UnicodeError, setup.yaml.YAMLError):
        config = None
    if isinstance(config, dict):
        for name in ('gateway', 'cron', 'hooks'):
            config.pop(name, None)
    else:
        config = None
        print('The legacy settings file was retained in the original installation.')
setup.SECRETS_PATH = str(source / setup.SECRETS_FILENAME)
saved = setup.read_secret_file()
keys = {setup.LLM_API_KEY_ENV, 'OPENAI_API_KEY', 'DEEPSEEK_API_KEY', 'EMBED_API_KEY', 'EMBED_BASE_URL'}
data = package / 'data'
dotenv_path = data / '.env'
snapshot = setup.snapshot_file(dotenv_path)
dotenv_text, _ = setup.decode_dotenv(snapshot or b'')
dotenv = setup.dotenv_values(stream=io.StringIO(dotenv_text), interpolate=False)
credentials = {k: v for k, v in saved.items() if k in keys and v and not dotenv.get(k)}
if embedding_enabled and (dotenv.get('EMBED_API_KEY') or credentials.get('EMBED_API_KEY')):
    if config is None:
        template = data / 'config.yaml'
        config = setup.yaml.safe_load((template if template.exists() else package / 'content/config.yaml').read_text())
    setup._enable_embedding_passthrough(config)
setup.CONFIG_PATH = str(data / 'config.yaml')
setup.SECRETS_PATH = str(data / setup.SECRETS_FILENAME)
setup.save_setup(config, credentials, dotenv_path, snapshot)
''', str(source), str(installed), role], env=env, cwd=installed)
    if completed.returncode:
        raise ValueError("The new installation could not read the saved settings. The original folder is intact.")


def upgrade(updater, root, *, agent=None, release=None, check=False, launch=False):
    target = updater.platform_target()
    role = identify_agent(updater, root, target, agent)
    key = f"{role}/{target}"
    manifest, _ = updater.release_manifest(release)
    release = manifest["release"]
    if key not in manifest["targets"]:
        raise ValueError(f"No published package for {key}.")
    identity = updater.read_json(updater.safe_target(root, updater.SOURCE_RECEIPT))
    if identity.get("commit") in manifest["compatible_hermes_commits"]:
        updater.update(root, release, check=check)
        return

    destination = updater.safe_target(root.parent, root.name + "-updated")
    stamp = {"source": str(root), "target": key}
    marker = destination / MIGRATION
    if check:
        print(f"{key} can be migrated from the published full base to {release} in {destination}.")
        return
    windows = target == "win32-x64"
    with updater.update_lock(root):
        ready = False
        if destination.exists():
            existing = updater.read_json(updater.safe_target(root.parent, f"{destination.name}/{MIGRATION}"))
            if any(existing.get(name) != value for name, value in stamp.items()):
                raise FileExistsError(f"A different install already occupies {destination}.")
            ready = existing.get("ready", True)
            print(f"Resuming the installation at {destination}.")
        else:
            with tempfile.TemporaryDirectory(prefix=".workshop-", dir=root.parent) as name:
                work = Path(name)
                archive = work / "base.zip"
                base_release = manifest.get("full_base_releases", {}).get(key, BASE_RELEASE)
                download_base(updater, f"workshop-{role}-{target}-full.zip", archive, release=base_release)
                destination.mkdir()
                try:
                    extract_base(updater, archive, destination, role if windows else f"{role}-mac", windows=windows)
                    if updater.installed_agent(destination, target) != role:
                        raise ValueError("The downloaded base identifies a different department.")
                    marker.write_text(json.dumps({**stamp, "ready": False}, ensure_ascii=False) + "\n", encoding="utf-8")
                except BaseException:
                    shutil.rmtree(destination)
                    raise

        updater.update(destination, release)
        if not ready:
            updater.finish_runtime_upgrade(destination)
            migrate_data(updater, root, destination, windows=windows, role=role)
            pending = marker.with_suffix(".tmp")
            pending.write_text(json.dumps({**stamp, "ready": True}, ensure_ascii=False) + "\n", encoding="utf-8")
            pending.replace(marker)
    starter = destination / ("Start Agent.exe" if windows else "setup.command")
    print(f"{key} is ready at {destination}. Original data remains at {root}.")
    print(f"Open {starter} to confirm the model and start the Agent.", flush=True)
    if launch:
        try:
            if windows:
                os.startfile(starter)
            else:
                subprocess.Popen(["/usr/bin/open", str(starter)], stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            print(f"The automatic launch could not open. Start the new Agent using {starter}.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="folder containing the old launcher")
    parser.add_argument("--agent", choices=sorted(ROLES), help="department if the old installer has no role marker")
    parser.add_argument("--release", help="approved release tag; default: latest stable release")
    parser.add_argument("--check", action="store_true", help="identify the upgrade without installing files")
    parser.add_argument("--open", action="store_true", help="open the launcher in a newly migrated installation")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="workshop-upgrade-") as directory:
            upgrade(load_updater(Path(directory)), args.root.resolve(strict=True),
                    agent=args.agent, release=args.release, check=args.check, launch=args.open)
    except (OSError, HTTPException, ValueError, KeyError, BadZipFile, sqlite3.Error, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Workshop upgrade failed: {exc}\n")


if __name__ == "__main__":
    main()
