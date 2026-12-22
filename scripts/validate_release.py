"""Validate that a release tag matches the package version and commit.

Usage:
    python scripts/validate_release.py v0.9.0

The check runs in the release workflow before any artifacts are built. It
verifies that:

- the tag has the form ``vMAJOR.MINOR.PATCH``;
- the tag version matches ``swarna.__version__``;
- the checked-out commit is the commit the tag points to; and
- the tag commit is an ancestor of ``origin/main``.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

TAG_PATTERN = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
VERSION_PATTERN = re.compile(
    r'(?m)^__version__\s*=\s*["\']([^"\']+)["\']'
)


class ReleaseValidationError(ValueError):
    """Raised when the release tag, version, or commit is inconsistent."""


@dataclass(frozen=True)
class ReleaseInfo:
    tag: str
    version: str
    commit: str


def parse_tag(tag: str) -> str:
    match = TAG_PATTERN.fullmatch(tag)
    if match is None:
        raise ReleaseValidationError(
            f"tag {tag!r} must have the form vMAJOR.MINOR.PATCH"
        )
    return ".".join(match.groups())


def read_package_version(root: Path) -> str:
    init_file = root / "swarna" / "__init__.py"
    if not init_file.is_file():
        raise ReleaseValidationError(f"package version file not found: {init_file}")
    matches = VERSION_PATTERN.findall(init_file.read_text(encoding="utf-8"))
    if len(matches) != 1:
        raise ReleaseValidationError(
            f"could not determine a single __version__ from {init_file}"
        )
    return matches[0]


def _git(
    root: Path,
    *args: str,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
    )
    if check and result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        if not detail:
            detail = f"exit status {result.returncode}"
        raise ReleaseValidationError(f"git {' '.join(args)} failed: {detail}")
    return result


def validate_release(
    tag: str,
    root: Path | None = None,
    main_ref: str = "origin/main",
) -> ReleaseInfo:
    repo_root = Path(root) if root is not None else Path.cwd()
    tag_version = parse_tag(tag)
    package_version = read_package_version(repo_root)
    if tag_version != package_version:
        raise ReleaseValidationError(
            f"tag {tag!r} does not match package version {package_version!r}"
        )

    head = _git(repo_root, "rev-parse", "--verify", "HEAD^{commit}").stdout.strip()
    tag_result = _git(
        repo_root,
        "rev-parse",
        "--verify",
        f"refs/tags/{tag}^{{commit}}",
        check=False,
    )
    if tag_result.returncode != 0:
        detail = tag_result.stderr.strip() or tag_result.stdout.strip()
        message = f"tag {tag!r} was not found locally"
        if detail:
            message += f": {detail}"
        raise ReleaseValidationError(message)
    tag_commit = tag_result.stdout.strip()
    if head != tag_commit:
        raise ReleaseValidationError(
            f"checked-out commit {head} does not match tag {tag!r} "
            f"commit {tag_commit}"
        )

    main_result = _git(
        repo_root,
        "rev-parse",
        "--verify",
        f"{main_ref}^{{commit}}",
        check=False,
    )
    if main_result.returncode != 0:
        raise ReleaseValidationError(
            f"main branch ref {main_ref!r} was not found; fetch it before validating"
        )
    ancestry = _git(
        repo_root,
        "merge-base",
        "--is-ancestor",
        tag_commit,
        main_ref,
        check=False,
    )
    if ancestry.returncode == 1:
        raise ReleaseValidationError(
            f"tag {tag!r} commit {tag_commit} is not an ancestor of {main_ref}"
        )
    if ancestry.returncode != 0:
        detail = ancestry.stderr.strip() or ancestry.stdout.strip()
        if not detail:
            detail = f"exit status {ancestry.returncode}"
        raise ReleaseValidationError(
            f"could not verify that {tag!r} is on {main_ref}: {detail}"
        )
    return ReleaseInfo(tag=tag, version=package_version, commit=tag_commit)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", help="release tag, for example v0.9.0")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="repository root (defaults to the current directory)",
    )
    parser.add_argument(
        "--main-ref",
        default="origin/main",
        help="branch ref that must contain the tag commit (default: origin/main)",
    )
    args = parser.parse_args(argv)

    try:
        info = validate_release(args.tag, root=args.root, main_ref=args.main_ref)
    except ReleaseValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(
        f"validated release {info.tag}: version {info.version}, commit {info.commit}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
