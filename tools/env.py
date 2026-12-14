"""Central ``.env`` bootstrap for the sandbox.

One loader, called lazily by every entry point (MCP server, CLI, scripts),
that copies the repo-root ``.env`` into ``os.environ``. Mirrors the insignia
convention (``insignia/cli/core.py::setup_django``): a single idempotent
bootstrap reads ``.env``; application code reads ``os.environ``; nothing here
ever logs or prints a value.

This module is the only sanctioned reader of ``.env`` in the repo. Agents and
ad-hoc shell commands still must not read or display ``.env`` directly
(AGENTS.md); they call this loader instead.

CLI:
    python -m tools.env show            # key NAMES defined in .env + set/unset
    python -m tools.env run --allow-secrets -- <cmd>   # load .env, then exec <cmd>

The ``run`` subcommand injects the full ``.env`` secret set into the child
process environment, so it is gated behind the explicit ``--allow-secrets``
flag to prevent accidental disclosure.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

try:  # python-dotenv is optional; a missing install must not break MCP startup
    from dotenv import dotenv_values as _dotenv_values, load_dotenv as _load_dotenv
except ImportError:  # pragma: no cover - only when python-dotenv is absent
    _dotenv_values = None
    _load_dotenv = None

REPO_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = REPO_ROOT / ".env"

_loaded_paths: set[Path] = set()


def _parse_env_file(target: Path) -> dict[str, str]:
    """Minimal ``KEY=VALUE`` parser used only when python-dotenv is absent.

    Handles blank lines, ``#`` comments, an optional ``export `` prefix, and
    single- or double-quoted values. Never raises on unreadable files.
    """
    values: dict[str, str] = {}
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, sep, value = line.partition("=")
        if not sep:
            continue
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def _read_values(target: Path) -> dict[str, str]:
    """Return the file's key/values via python-dotenv, or the fallback parser."""
    if _dotenv_values is not None:
        return _dotenv_values(target)
    return _parse_env_file(target)


def load_env(path: Path | None = None, *, override: bool = False) -> bool:
    """Copy ``.env`` into ``os.environ``; load every key it defines.

    Idempotent per file: each distinct resolved path is loaded at most once,
    so a repeat call for the same path is a no-op but a different path still
    loads. ``override=False`` (default) keeps a real environment variable
    ahead of the file so per-run overrides win. Returns True when the file
    exists.
    """
    target = (ENV_PATH if path is None else Path(path)).resolve()
    if target in _loaded_paths:
        return target.exists()
    if target.exists():
        if _load_dotenv is not None:
            _load_dotenv(dotenv_path=target, override=override)
        else:
            for key, value in _parse_env_file(target).items():
                if value is not None and (override or key not in os.environ):
                    os.environ[key] = value
    _loaded_paths.add(target)
    return target.exists()


def env_keys(path: Path | None = None) -> list[str]:
    """Return the key NAMES defined in ``.env`` (never the values)."""
    target = ENV_PATH if path is None else Path(path)
    if not target.exists():
        return []
    return sorted(_read_values(target).keys())


def _cmd_show(path: Path) -> int:
    load_env(path)
    if not path.exists():
        print(f"No env file at {path}")
        return 1
    keys = env_keys(path)
    print(f"{path}: {len(keys)} keys")
    for key in keys:
        mark = "set" if os.environ.get(key) else "unset"
        print(f"  {key} [{mark}]")
    return 0


def _cmd_run(path: Path, command: Sequence[str], *, allow_secrets: bool) -> int:
    if not allow_secrets:
        print(
            "error: refusing to inject .env secrets into a child process; "
            "pass --allow-secrets to confirm",
            file=sys.stderr,
        )
        return 2
    load_env(path)
    argv = list(command)
    if argv and argv[0] == "--":
        argv = argv[1:]
    if not argv:
        print(
            "usage: python -m tools.env run --allow-secrets -- <command> [args...]",
            file=sys.stderr,
        )
        return 2
    try:
        os.execvpe(argv[0], argv, os.environ)
    except FileNotFoundError:
        print(f"error: command not found: {argv[0]}", file=sys.stderr)
        return 127


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tools.env",
        description="Bootstrap the repo .env into the environment.",
    )
    parser.add_argument("--file", default=str(ENV_PATH), help="path to the env file")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("show", help="list .env key NAMES and whether each is set")

    run = sub.add_parser("run", help="load .env, then exec a command (injects secrets)")
    run.add_argument(
        "--allow-secrets",
        action="store_true",
        help="required: confirm injecting .env secrets into the child process",
    )
    run.add_argument("command", nargs=argparse.REMAINDER)

    args = parser.parse_args(argv)
    path = Path(args.file)
    if args.command == "show":
        return _cmd_show(path)
    return _cmd_run(path, args.command, allow_secrets=args.allow_secrets)


if __name__ == "__main__":
    raise SystemExit(main())
