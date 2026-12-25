"""Install release-pinned scanner builds independently of the definition feeds."""
from __future__ import annotations

import hashlib
import importlib.metadata
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

from hermes_constants import get_default_hermes_root
from terminal_backends.local import utility_subprocess_env

from .watch_state import _file_lock

CLAM_VERSION = '1.5.5'
CLAM_DIR = f'clamav-{CLAM_VERSION}.win.x64'
CLAM_SHA256 = '90169f5e551010bfbd0208b50d9b2fa8988ef396cccbd46b0cc8cae03e22a4a4'
YARA_VERSION = '4.5.4'
COMMANDS = ('clamscan', 'sigtool', 'freshclam')


def scanner_command(name: str) -> str | None:
    if sys.platform == 'win32':
        exe = get_default_hermes_root() / 'tools' / CLAM_DIR / (name + '.exe')
        if exe.is_file():
            return str(exe)
    return shutil.which(name)


def _install_clamav(tools: Path) -> None:
    target = tools / CLAM_DIR
    if not target.exists():
        url = f'https://github.com/Cisco-Talos/clamav/releases/download/clamav-{CLAM_VERSION}/{CLAM_DIR}.zip'
        with tempfile.TemporaryDirectory(dir=tools) as stage:
            archive = Path(stage) / 'clam.zip'
            with urllib.request.urlopen(url, timeout=60) as source, archive.open('wb') as dest:
                while chunk := source.read(1024 * 1024):
                    dest.write(chunk)
                    if dest.tell() > 512 * 1024**2:
                        raise ValueError('ClamAV download exceeds size limit')
            with archive.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != CLAM_SHA256:
                    raise ValueError('ClamAV archive checksum mismatch')
            with zipfile.ZipFile(archive) as package:
                package.extractall(stage)
            build = Path(stage) / CLAM_DIR
            (build / 'freshclam.conf').write_text('DatabaseMirror database.clamav.net\n', encoding='ascii')
            try:
                build.rename(target)
            except FileExistsError:
                pass  # Another profile published the same verified release.
    for name in COMMANDS:
        exe = target / (name + '.exe')
        result = subprocess.run([str(exe), '--version'], timeout=30, capture_output=True,
                                env=utility_subprocess_env(), check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        if CLAM_VERSION.encode() not in result.stdout:
            raise ValueError(f'Unexpected {name} version')


def update_tools(*, automatic: bool = False) -> dict[str, object]:
    if sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64'):
        raise ValueError('Windows x64 required')
    tools = get_default_hermes_root() / 'tools'
    tools.mkdir(parents=True, exist_ok=True)
    # Desktop, the detached watcher and manual updates share one installation.
    with _file_lock(tools, 'scanner-update.lock', blocking=False) as acquired:
        if not acquired:
            if automatic:
                return {'skipped': 'locked'}
            raise ValueError('Scanner update already running')
        stamp = tools / f'.scanner-check-{CLAM_VERSION}-{YARA_VERSION}'
        if automatic and stamp.exists() and 0 <= time.time() - stamp.stat().st_mtime < 3600:
            return {'skipped': 'recent'}
        stamp.touch()
        return _install_tools(tools)


def _install_tools(tools: Path) -> dict[str, object]:
    _install_clamav(tools)
    try:
        installed = importlib.metadata.version('yara-python')
    except importlib.metadata.PackageNotFoundError:
        installed = None
    if installed != YARA_VERSION:
        import tomllib
        from packaging.version import Version

        if installed and Version(installed) > Version(YARA_VERSION):
            return {'ok': True, 'clamav': CLAM_VERSION, 'yara': installed}
        if sys.prefix == sys.base_prefix:
            raise ValueError('Install YARA in the Hermes virtual environment')
        lock = Path(__file__).resolve().parents[2] / 'uv.lock'
        packages = tomllib.loads(lock.read_text(encoding='utf-8'))['package']
        package = next((p for p in packages if p['name'] == 'yara-python' and p['version'] == YARA_VERSION), None)
        if not package:
            raise ValueError('No locked YARA release')
        # CPython 3.14 needs the locked source archive and MSVC on Windows.
        hashes = [wheel['hash'] for wheel in package.get('wheels', []) if 'win_amd64' in wheel['url']]
        if 'sdist' in package:
            hashes.append(package['sdist']['hash'])
        if not hashes:
            raise ValueError('No locked Windows YARA artifacts')
        uv = Path.home() / '.local' / 'bin' / 'uv.exe'
        requirement = f'yara-python=={YARA_VERSION} ' + ' '.join('--hash=' + digest for digest in hashes)
        subprocess.run([str(uv), '--no-config', 'pip', 'install', '--python', sys.executable,
                        '--no-deps', '--require-hashes', '-r', '-'],
                       input=requirement.encode(), capture_output=True, timeout=420, check=True,
                       env=utility_subprocess_env(), creationflags=subprocess.CREATE_NO_WINDOW)
    return {'ok': True, 'clamav': CLAM_VERSION, 'yara': importlib.metadata.version('yara-python')}
