"""Standard-library project fixture shared by launcher and Manager tests."""
import json
import os
from pathlib import Path
import socket
import subprocess

from scripts.launcher.model import Project


def set_user_owned_inherited_acl(path: Path) -> None:
    """Give a Windows fixture the user's ownership and its parent's inherited DACL."""
    from scripts.launcher.installation_permissions import secure_path

    # Elevated runners can default new objects to the Administrators group.
    secure_path(path)
    icacls = Path(os.environ['SystemRoot']) / 'System32/icacls.exe'
    subprocess.run([icacls, path, '/reset'], capture_output=True, check=True, timeout=30)


def unused_loopback_port() -> int:
    """Let the OS choose a free port for a test that validates a manual port setting."""
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def create_project(root: Path) -> Project:
    """Create the minimum discoverable Django and Vue layout for a test."""
    backend = root / "backend"
    frontend = root / "frontend"
    backend.mkdir()
    frontend.mkdir()
    manage_py = backend / "manage.py"
    manage_py.write_text("os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'demo.settings')\n", encoding="utf-8")
    package_json = frontend / "package.json"
    manifest = {"scripts": {"dev": "vite"}, "dependencies": {"vue": "3"}}
    package_json.write_text(json.dumps(manifest), encoding="utf-8")
    requirements = root / "requirements.txt"
    requirements.write_text("Django==5.2\n", encoding="utf-8")
    return Project(root, manage_py, package_json, requirements)



def directory_link(link: Path, target: Path) -> None:
    """Exercise linked directories on Windows accounts without symlink privileges."""
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
