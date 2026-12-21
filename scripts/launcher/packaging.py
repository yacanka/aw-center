"""Deterministic, secret-conscious ZIP packaging workflows."""

from __future__ import annotations

import os
import stat
import zipfile
from datetime import datetime
from pathlib import Path

from .dependencies import require_files
from .model import LauncherError, Project, Scope
from .offline_manifest import MANIFEST_NAME, verify_offline_manifest
from .process import check_cancelled, controlled_run

EXCLUDED_NAMES = {
    ".env", ".env.local", ".DS_Store", "db.sqlite3",
    ".npmrc", ".pypirc", ".netrc", "_netrc",
}
EXCLUDED_NAMES_FOLDED = {name.casefold() for name in EXCLUDED_NAMES}
EXCLUDED_PARTS = {
    ".git",
    ".aws",
    ".venv",
    ".runtime",
    "backup",
    "backups",
    "node_modules",
    "_cacache",
    "offline",
    "wheels",
    "npm-cache",
    "dist",
    "media",
    "private_media",
    "staticfiles",
    "__pycache__",
    "_certificates",
    "_custom_templates",
    "_models",
    "_private_media",
    "_media",
}
EXCLUDED_SUFFIXES = {
    ".7z",
    ".bak",
    ".cer",
    ".crt",
    ".db",
    ".dump",
    ".der",
    ".egg",
    ".gz",
    ".key",
    ".log",
    ".p12",
    ".pem",
    ".pfx",
    ".pgdump",
    ".pyc",
    ".rar",
    ".sql",
    ".sqlite",
    ".sqlite3",
    ".tar",
    ".tgz",
    ".whl",
    ".zip",
}
EXCLUDED_SOURCE_PATHS = tuple(Path(name) for name in (
    "tools/demo-video", "artifacts/aw-center-video",
    "backend/static", "frontend/test-results", "frontend/playwright-report",
    "frontend/.cache/mermaid", "frontend/dist-viewer", ".playwright-cli", "output",
))
TEST_ROOTS = tuple(Path(layer, "tests") for layer in ("backend", "frontend", "scripts"))
SQLITE_SIDECARS = tuple(extension + suffix for extension in ('.sqlite', '.sqlite3', '.db')
                        for suffix in ('-wal', '-shm', '-journal'))


def package_offline(
    project: Project,
    scope: Scope,
    offline_dir: Path,
    output: Path,
    *,
    include_packages: bool,
) -> None:
    """Package tracked source and prepared dependencies for offline transfer."""
    scope.require_any()
    source_files = tracked_source_files(project, scope, offline_dir=offline_dir)
    if include_packages:
        verify_offline_manifest(project, scope, offline_dir)
    dependencies = offline_dependency_entries(scope, offline_dir, include_packages)
    entries = [(path, path.relative_to(project.root)) for path in source_files]
    if include_packages:
        entries = [(source, name) for source, name in entries if not is_test_source(name)]
    write_zip(output, entries + dependencies, allowed_roots=(project.root, offline_dir))
    print(f"[ok] offline package created: {output}")
    print(f"[ok] packaged {len(source_files)} source files and {len(dependencies)} dependency files")


def offline_dependency_entries(
    scope: Scope, offline_dir: Path, include_packages: bool
) -> list[tuple[Path, Path]]:
    """Return prepared dependency files selected for an offline ZIP."""
    dependencies: list[tuple[Path, Path]] = []
    if not include_packages:
        return dependencies
    dependencies.append((offline_dir / MANIFEST_NAME, Path("offline") / MANIFEST_NAME))
    if include_packages and scope.backend:
        wheels = offline_dir / "wheels"
        require_files(wheels, "offline Python wheels")
        dependencies.extend(mapped_tree(wheels, Path("offline/wheels")))
    if include_packages and scope.frontend:
        cache = offline_dir / "npm-cache"
        require_files(cache, "offline npm cache")
        dependencies.extend(mapped_tree(cache, Path("offline/npm-cache")))
    return dependencies


def package_changes(project: Project, output: Path | None) -> Path | None:
    """Package non-deleted tracked and untracked Git changes."""
    changed = git_paths(project, ["diff", "--name-only", "--diff-filter=ACMRTUXB", "HEAD"])
    untracked = git_paths(project, ["ls-files", "--others", "--exclude-standard"])
    paths = sorted(set(changed + untracked))
    files = [project.root / path for path in paths if packageable(project.root / path, root=project.root)]
    if not files:
        print("[ok] no packageable Git changes found")
        return None
    target = output or default_changes_zip(project.root)
    write_zip(
        target,
        [(path, path.relative_to(project.root)) for path in files],
        allowed_roots=(project.root,),
    )
    print(f"[ok] change package created: {target}")
    return target


def tracked_source_files(
    project: Project, scope: Scope, *, offline_dir: Path | None = None
) -> list[Path]:
    """Return all safe tracked working-tree files, never dependency caches.

    Source selection must not depend on the caller's parent directory names or
    add untracked files from any special-cased application directory.
    """
    relative_paths = git_paths(project, ["ls-files"])
    files = [project.root / relative for relative in relative_paths]
    dependency_root = (offline_dir or project.root / "offline").absolute()
    return sorted(set(
        path for path in files
        if not path.absolute().is_relative_to(dependency_root)
        and packageable(path, root=project.root)
        and in_scope(project, scope, path)
    ))


def in_scope(project: Project, scope: Scope, path: Path) -> bool:
    """Exclude a skipped application side while retaining shared root files."""
    resolved = path.resolve()
    if resolved.is_relative_to(project.backend.resolve()):
        return scope.backend
    if resolved.is_relative_to(project.frontend.resolve()):
        return scope.frontend
    return True


def git_paths(project: Project, arguments: list[str]) -> list[Path]:
    """Read repository-relative paths from one non-mutating Git command."""
    completed = controlled_run(
        ["git", "-C", str(project.root), *arguments, "-z"],
        check=False,
        capture_output=True,
    )
    if completed.returncode:
        raise LauncherError("Git repository metadata is required for safe packaging")
    # NUL records avoid Git quoting and preserve newlines inside file names.
    return [Path(os.fsdecode(name)) for name in completed.stdout.split(b"\0") if name]


def packageable(path: Path, *, root: Path | None = None) -> bool:
    """Reject generated artifacts and common secret-bearing file types."""
    return path.is_file() and source_path_allowed(path.relative_to(root) if root is not None else path,
                                                  check_project_paths=root is not None)


def is_test_source(relative: Path) -> bool:
    """Installation packages omit test trees. Source and Git exports retain them."""
    return any(relative.is_relative_to(root) for root in TEST_ROOTS)


def source_path_allowed(path: Path, *, check_project_paths: bool = True) -> bool:
    """Apply the source policy without opening working-tree files or Git blobs."""
    path = Path(path.as_posix().casefold())
    name = path.name
    unsafe_env = name.startswith(".env") and not name.endswith((".example", ".sample"))
    if (unsafe_env or name.endswith(SQLITE_SIDECARS) or name in EXCLUDED_NAMES_FOLDED
            or path.suffix in EXCLUDED_SUFFIXES):
        return False
    if set(path.parts).intersection(EXCLUDED_PARTS):
        return False
    return not check_project_paths or not any(path.is_relative_to(part) for part in EXCLUDED_SOURCE_PATHS)


def mapped_tree(source: Path, destination: Path) -> list[tuple[Path, Path]]:
    """Map files below a dependency directory into a stable archive path."""
    return [
        (path, destination / path.relative_to(source))
        for path in source.rglob("*")
        if path.is_file()
    ]


def write_zip(
    output: Path,
    entries: list[tuple[Path, Path]],
    *,
    allowed_roots: tuple[Path, ...],
) -> None:
    """Write unique files to a ZIP using deterministic path ordering."""
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    roots = tuple(root.expanduser().absolute() for root in allowed_roots)
    unique = {}
    for source, archive_path in entries:
        check_cancelled()
        archive_name = safe_archive_name(archive_path)
        resolved_source = safe_source_file(source, roots)
        if resolved_source == output:
            continue
        if archive_name in unique and unique[archive_name] != resolved_source:
            raise LauncherError(f"duplicate archive path: {archive_name}")
        unique[archive_name] = resolved_source
    if not unique:
        raise LauncherError("no files were selected for packaging")
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for archive_name, source in sorted(unique.items()):
            info = zipfile.ZipInfo(archive_name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            needs_zip64 = source.stat().st_size > zipfile.ZIP64_LIMIT / 1.05
            with source.open("rb") as input_file, archive.open(info, "w", force_zip64=needs_zip64) as output_file:
                for chunk in iter(lambda: input_file.read(1024 * 1024), b""):
                    check_cancelled()
                    output_file.write(chunk)


def safe_archive_name(path: Path) -> str:
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise LauncherError("archive entries must use safe relative paths")
    return path.as_posix()


def safe_source_file(path: Path, roots: tuple[Path, ...]) -> Path:
    """Reject links, junctions and files resolving outside their declared roots."""

    lexical = path.expanduser().absolute()
    matching_root = next((root for root in roots if lexical.is_relative_to(root)), None)
    if matching_root is None:
        raise LauncherError("archive source is outside the allowed roots")
    current = matching_root
    try:
        for part in lexical.relative_to(matching_root).parts:
            current = current / part
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise LauncherError("symbolic links and junctions are not allowed in packages")
        resolved = lexical.resolve(strict=True)
    except OSError as error:
        raise LauncherError("archive source is unavailable") from error
    if not resolved.is_relative_to(matching_root.resolve()) or not resolved.is_file():
        raise LauncherError("archive source escaped its allowed root")
    return resolved


def default_changes_zip(root: Path) -> Path:
    """Return a timestamped change-package path below the project root."""
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return root / f"git-changes-{timestamp}.zip"
