"""Find the front end's sources and keep its build current.

The front end lives in `web/` at the top of the repository and is built with Node. A build
is redone whenever a source file is newer than it.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

SOURCES = ("src", "public", "index.html", "package.json", "vite.config.ts", "tsconfig.json")


class FrontendError(Exception):
    pass


def web_dir() -> Path:
    """`web/` beside `src/`. Present in a checkout, which is how this tool is installed."""
    folder = Path(__file__).resolve().parents[3] / "web"
    if not (folder / "package.json").is_file():
        raise FrontendError(f"the front end's sources are not at {folder}")
    return folder


def _newest(path: Path) -> float:
    if path.is_file():
        return path.stat().st_mtime
    return max((f.stat().st_mtime for f in path.rglob("*") if f.is_file()), default=0.0)


def needs_build(web: Path) -> bool:
    built = web / "dist" / "index.html"
    if not built.is_file():
        return True
    return max(_newest(web / name) for name in SOURCES) > built.stat().st_mtime


def needs_install(web: Path) -> bool:
    installed = web / "node_modules" / ".package-lock.json"
    lock = web / "package-lock.json"
    return not installed.is_file() or lock.stat().st_mtime > installed.stat().st_mtime


def build(web: Path) -> None:
    npm = shutil.which("npm")
    if npm is None:
        raise FrontendError(
            "Node is needed to build the app's front end. Install it with: brew install node"
        )
    steps = ([[npm, "ci"]] if needs_install(web) else []) + [[npm, "run", "build"]]
    for step in steps:
        done = subprocess.run(step, cwd=web, capture_output=True, text=True)
        if done.returncode != 0:
            tail = "\n".join((done.stdout + done.stderr).strip().splitlines()[-15:])
            raise FrontendError(f"`npm {' '.join(step[1:])}` failed in {web}:\n{tail}")


def ready(build_if_stale: bool = True) -> Path:
    """The folder of built files, rebuilt first when the sources have changed."""
    web = web_dir()
    if build_if_stale and needs_build(web):
        build(web)
    if not (web / "dist" / "index.html").is_file():
        raise FrontendError(f"the front end is not built; run `npm run build` in {web}")
    return web / "dist"
