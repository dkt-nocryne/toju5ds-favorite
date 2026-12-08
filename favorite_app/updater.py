"""Self-update from GitHub Releases, using only the standard library.

Flow: fetch the latest release, pick the asset named 5ds_FAV_<version>.exe, download it
next to the running exe, verify size and the SHA-256 digest GitHub publishes for the
asset, start the new exe with --replace-old, and exit. The new exe deletes the old one.
Nothing is replaced unless the digest matches. Unrelated to the read-only game connection.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from . import __version__

REPOSITORY = "dkt-nocryne/toju5ds-favorite"  # GitHub owner/name of the public releases.
ASSET_NAME = re.compile(r"^5ds_FAV_(\d+(?:\.\d+)*)\.exe$")
REPLACE_FLAG = "--replace-old"
USER_AGENT = "5ds-FAV-updater"
MAX_ASSET_SIZE = 200 * 1024 * 1024

class UpdateError(RuntimeError):
    pass

@dataclass(frozen=True)
class Release:
    version: str
    asset_name: str
    url: str
    size: int
    sha256: str
    notes: str
    page: str

def parse_version(text: str) -> tuple[int, ...]:
    match = re.fullmatch(r"[vV]?(\d+(?:\.\d+)*)", text.strip())
    if not match:
        raise UpdateError(f"バージョン表記を確認できません: {text}")
    parts = [int(part) for part in match.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()  # 1.2 == 1.2.0
    return tuple(parts)

def configured() -> bool:
    return re.fullmatch(r"[\w.-]+/[\w.-]+", REPOSITORY) is not None and not REPOSITORY.startswith("OWNER/")

def parse_release(data: dict, current: str = __version__) -> Release | None:
    """Return the release when it is newer than `current` and has a verifiable exe."""
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name", ""))
    version = parse_version(tag)
    if version <= parse_version(current):
        return None
    label = ".".join(map(str, version))
    expected = f"5ds_FAV_{label}.exe"
    assets = [a for a in data.get("assets", ()) if a.get("name") == expected]
    if len(assets) != 1:
        raise UpdateError(f"リリース {tag} に {expected} がありません")
    asset = assets[0]
    digest = str(asset.get("digest") or "")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise UpdateError("更新ファイルのSHA-256を確認できません")
    url = str(asset.get("browser_download_url", ""))
    if not url.startswith(f"https://github.com/{REPOSITORY}/releases/download/"):
        raise UpdateError("更新ファイルの取得先を確認できません")
    size = int(asset.get("size", 0))
    if not 0 < size <= MAX_ASSET_SIZE:
        raise UpdateError("更新ファイルのサイズを確認できません")
    return Release(label, expected, url, size, digest.split(":", 1)[1],
                   str(data.get("body") or "").strip(), str(data.get("html_url", "")))

def fetch_latest(opener: Callable = urllib.request.urlopen, timeout: float = 5) -> Release | None:
    if not configured():
        return None
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPOSITORY}/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT})
    try:
        with opener(request, timeout=timeout) as response:
            data = json.loads(response.read(1024 * 1024).decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise UpdateError("更新情報を取得できません") from exc
    if not isinstance(data, dict):
        raise UpdateError("更新情報の形式を確認できません")
    return parse_release(data)

def download(release: Release, folder: Path, progress: Callable[[int, int], None] | None = None,
             opener: Callable = urllib.request.urlopen, timeout: float = 30) -> Path:
    """Download to <name>.download, verify, then move to <name>. Never leaves a bad exe."""
    folder = Path(folder)
    target = folder / release.asset_name
    partial = folder / (release.asset_name + ".download")
    request = urllib.request.Request(release.url, headers={"User-Agent": USER_AGENT})
    digest, received = hashlib.sha256(), 0
    try:
        with opener(request, timeout=timeout) as response, open(partial, "wb") as out:
            while chunk := response.read(64 * 1024):
                received += len(chunk)
                if received > release.size:
                    raise UpdateError("更新ファイルのサイズが一致しません")
                digest.update(chunk)
                out.write(chunk)
                if progress is not None:
                    progress(received, release.size)
        if received != release.size:
            raise UpdateError("更新ファイルのサイズが一致しません")
        if digest.hexdigest() != release.sha256:
            raise UpdateError("更新ファイルのSHA-256が一致しません")
        os.replace(partial, target)
    except OSError as exc:
        partial.unlink(missing_ok=True)
        raise UpdateError("更新ファイルを保存できません。フォルダーの書き込み権限を確認してください") from exc
    except UpdateError:
        partial.unlink(missing_ok=True)
        raise
    return target

def running_exe() -> Path | None:
    """The running one-file exe, or None when started from source."""
    return Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None

def launch_replacement(new_exe: Path, old_exe: Path, popen: Callable = subprocess.Popen) -> None:
    # A fresh PyInstaller environment: the new exe must not reuse this process's _MEI folder.
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    popen([str(new_exe), REPLACE_FLAG, str(old_exe)], cwd=str(new_exe.parent), env=env,
          close_fds=True, creationflags=flags)

def old_exe_from_args(argv: list[str], current: Path | None) -> Path | None:
    """Only an older 5ds_FAV_*.exe in the running exe's own folder may be deleted."""
    if current is None or REPLACE_FLAG not in argv:
        return None
    index = argv.index(REPLACE_FLAG)
    if index + 1 >= len(argv):
        return None
    old = Path(argv[index + 1]).resolve()
    if old == current or old.parent != current.parent:
        return None
    old_match, new_match = ASSET_NAME.match(old.name), ASSET_NAME.match(current.name)
    if not old_match or not new_match:
        return None
    if parse_version(old_match.group(1)) >= parse_version(new_match.group(1)):
        return None
    return old

def remove_old_exe(old: Path, attempts: int = 40, delay: float = 0.25) -> bool:
    """The old process may still be exiting; retry briefly in the background."""
    for _ in range(attempts):
        try:
            old.unlink(missing_ok=True)
            return True
        except OSError:
            time.sleep(delay)
    return False

def cleanup_after_update(argv: list[str]) -> None:
    old = old_exe_from_args(argv, running_exe())
    if old is not None:
        threading.Thread(target=remove_old_exe, args=(old,), daemon=True,
                         name="Favorite update cleanup").start()
