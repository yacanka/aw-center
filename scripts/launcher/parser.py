"""Focused argument parser definitions for launcher subcommands."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Protocol


class Subparsers(Protocol):
    """Minimal argparse subparser collection used by command builders."""

    def add_parser(self, name: str, **kwargs: str) -> argparse.ArgumentParser:
        """Add and return one command parser."""
        ...


def build_parser() -> argparse.ArgumentParser:
    """Build the public command parser without legacy aliases."""
    parser = argparse.ArgumentParser(
        description="Conservative launcher for a repository containing Django and Vue."
    )
    parser.add_argument("--root", type=Path, help="Project root; normally discovered automatically.")
    commands = parser.add_subparsers(dest="command", required=True)
    add_setup(commands)
    add_check_and_test(commands)
    add_development(commands)
    add_production(commands)
    add_offline_commands(commands)
    add_installation_commands(commands)
    return parser


def add_setup(commands: Subparsers) -> None:
    """Register dependency setup arguments."""
    setup = commands.add_parser("setup", help="Install backend and frontend dependencies.")
    add_scope(setup)
    setup.add_argument("--mode", choices=("online", "offline"), default="online")
    add_offline_dir(setup)


def add_check_and_test(commands: Subparsers) -> None:
    """Register read-only check and test commands."""
    project_check = commands.add_parser("check", help="Run read-only project checks.")
    project_test = commands.add_parser("test", help="Run repository-owned tests.")
    add_scope(project_check)
    add_scope(project_test)


def add_development(commands: Subparsers) -> None:
    """Register development server arguments."""
    development = commands.add_parser("dev", help="Run Django and Vue development servers.")
    add_scope(development)
    add_server_options(development, frontend=True)
    development.add_argument("--no-backend-reload", action="store_true")
    development.add_argument(
        "--exclude-doors",
        action="store_true",
        help="Keep the development worker from consuming the DOORS queue.",
    )
    development.add_argument("--migrate", action="store_true", help="Apply migrations before startup.")


def add_production(commands: Subparsers) -> None:
    """Register the Windows-native production runtime."""

    production = commands.add_parser(
        "prod",
        help="Run the Windows-native HTTPS production lifecycle.",
    )
    production.add_argument(
        "--env-file",
        type=Path,
        required=True,
        help="Untracked production environment file outside the repository.",
    )
    production.add_argument("--host", required=True, help="Static production IPv4 address.")
    production.add_argument("--port", type=int, default=443)
    production.add_argument("--tls-cert-file", type=Path, required=True)
    production.add_argument("--tls-key-file", type=Path, required=True)
    production.add_argument(
        "--build-frontend",
        action="store_true",
        help="Run npm run build before collecting static files; requires installed frontend dependencies.",
    )
    production.add_argument(
        "--exclude-doors",
        action="store_true",
        help="Keep the production worker from consuming the DOORS queue.",
    )
    production.add_argument(
        "--migrate",
        action="store_true",
        help="Apply migrations before startup; omitted during normal restarts.",
    )


def add_offline_commands(commands: Subparsers) -> None:
    """Register offline preparation and packaging commands."""
    prepare = commands.add_parser("prepare-offline", help="Download dependencies for offline use.")
    add_scope(prepare)
    add_offline_dir(prepare)
    package = commands.add_parser("package-offline", help="Create an offline project ZIP.")
    add_scope(package)
    add_offline_dir(package)
    package.add_argument("--offline-zip", default="project-offline.zip")
    package.add_argument(
        "--ignore-packages", action="store_true",
        help="ZIP all safe Git-tracked source files without dependency caches or their manifest; no downloads.",
    )
    changes = commands.add_parser("package-changes", help="ZIP current Git changes.")
    changes.add_argument("--changes-zip")


def add_installation_commands(commands) -> None:
    """Register managed installation arguments for both CLI and wizard use."""
    for name, help_text in (
        ("wizard", "Windows kurulum ve çalıştırma menüsü."),
        ("provision", "Ortamı kur veya eksik kurulum adımlarını tamamla."),
        ("rehearse-restore", "Migration yedeğini izole bir kopyada sınayın veya son başarılı provayı gösterin."),
        ("doctor", "Ortamı değiştirmeden kurulum durumunu denetle."),
        ("start", "Kayıtlı dev/prod profilini foreground çalıştır."),
        ("prepare-install-bundle", "Tam Windows offline kurulum paketi hazırla."),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--profile", choices=("dev", "prod"), default="dev")
        if name == "rehearse-restore":
            source = command.add_mutually_exclusive_group(required=True)
            source.add_argument("--snapshot-id", help="Profil yedeğinin 32 haneli klasör kimliği.")
            source.add_argument("--last-success", action="store_true", help="Son başarılı prova zamanını ve süresini göster.")
        if name in {"wizard", "provision", "prepare-install-bundle"}:
            _sources(command)
            command.add_argument("--assets", type=Path, help="Onaylı asset-manifest.json içeren dizin.")
            command.add_argument("--feature-catalog", type=Path, help="Açıkça onaylanan yerel native araç kataloğu.")
        if name == "provision":
            command.add_argument("--host")
            command.add_argument("--backend-port", type=int)
            command.add_argument("--frontend-port", type=int)
            command.add_argument("--tls-cert-file", type=Path)
            command.add_argument("--tls-key-file", type=Path)
            command.add_argument("--asset-set")
            command.add_argument("--exclude-doors", action="store_true")
            command.add_argument("--migrate", action="store_true", help="Mevcut DB için migration'ı açıkça uygula.")
            command.add_argument("--no-admin", action="store_true", help="İlk yönetici oluşturmayı sonraya bırak.")
        if name == "prepare-install-bundle":
            command.add_argument("--output", type=Path, required=True)


def _sources(command: argparse.ArgumentParser) -> None:
    command.add_argument("--source-mode", choices=("online", "restricted", "corporate", "offline"), default="online",
                         help="Online: genel/kurumsal/offline; corporate: seçili kaynaklar; offline: yalnız yerel paketler.")
    command.add_argument("--repository", help="HTTPS artifact deposu veya yerel/UNC paket dizini.")
    command.add_argument("--offline-dir", type=Path)
    command.add_argument("--python-index-url", help="Alternatif HTTPS Python Simple API adresi.")
    command.add_argument("--npm-registry-url", help="Alternatif HTTPS npm registry adresi.")
    command.add_argument("--ca-file", type=Path, help="Kurumsal PEM CA bundle.")


def add_scope(parser: argparse.ArgumentParser) -> None:
    """Add consistent backend/frontend selection flags."""
    parser.add_argument("--skip-backend", action="store_true")
    parser.add_argument("--skip-frontend", action="store_true")


def add_offline_dir(parser: argparse.ArgumentParser) -> None:
    """Add the common offline dependency directory option."""
    parser.add_argument("--offline-dir", default="offline")


def add_server_options(parser: argparse.ArgumentParser, *, frontend: bool) -> None:
    """Add explicit server bind options for a runtime command."""
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--backend-port", type=int, default=8000)
    if frontend:
        parser.add_argument("--frontend-port", type=int, default=5173)
