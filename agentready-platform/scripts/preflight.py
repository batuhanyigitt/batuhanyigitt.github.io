"""Before Docker starts: is Docker open, and are all project files on this computer? Standard library only."""

from __future__ import annotations

import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def docker_problem() -> str | None:
    if shutil.which("docker") is None:
        return ("Docker is not installed, or it was never opened.\n"
                "Install Docker Desktop from https://www.docker.com/products/docker-desktop and open it once.")
    try:
        works = subprocess.run(["docker", "info"], capture_output=True, timeout=60, check=False).returncode == 0
    except subprocess.TimeoutExpired:
        works = False
    if works:
        return None
    return ("Docker Desktop is not running.\n"
            "Open the Docker app, wait until it says that the engine is running, then type the same command again.")


def readable(path: Path) -> bool:
    """Reading a file also brings it back when iCloud keeps it only online."""
    try:
        with path.open("rb") as handle:
            handle.read(1)
        return True
    except OSError:
        return not path.exists() and not path.is_symlink()


def missing_files() -> list[str]:
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=False).stdout.decode()
    names = [name for name in listed.split("\0") if name]
    with ThreadPoolExecutor(8) as pool:
        return [name for name, fine in zip(names, pool.map(lambda name: readable(ROOT / name), names), strict=True)
                if not fine]


def main() -> int:
    problem = docker_problem()
    if problem is None and (missing := missing_files()):
        problem = (f"{len(missing)} project files are not on this computer, for example {missing[0]}.\n"
                   "iCloud keeps them online only. In Finder, right-click the project folder and choose\n"
                   "Keep Downloaded, wait until it finishes, then type the same command again.")
    if problem:
        print(f"\nNOT STARTED\n{problem}\n", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
