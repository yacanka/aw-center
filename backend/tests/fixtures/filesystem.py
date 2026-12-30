"""Filesystem fixtures that exercise the actual host capabilities."""

from pathlib import Path
from unittest import SkipTest


def create_symlink(link: Path, target: Path, *, directory=False):
    """Windows may require SeCreateSymbolicLinkPrivilege when Developer Mode is off."""
    try:
        link.symlink_to(target, target_is_directory=directory)
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            raise SkipTest("Windows did not grant symbolic-link creation privileges.") from error
        raise
