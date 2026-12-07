"""Command-line entry point: ``thermostat-simulator``."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TextIO

from thermostat_simulator import __version__
from thermostat_simulator.config import PREFIX, Settings, load_settings
from thermostat_simulator.readings import DEFAULT_SETPOINT, RUNS, reading

Runner = Callable[..., Any]


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with one sub-command per operation."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--env-file", type=Path, help="read settings from this .env file as well"
    )
    parser = argparse.ArgumentParser(
        prog="thermostat-simulator",
        description="A thermostat simulator serving the Thermostat bench API.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser(
        "serve",
        parents=[common],
        help="run the REST service until Ctrl+C",
        description="Run the REST service in this terminal. Ctrl+C stops it.",
    )
    defaults = Settings()
    serve.add_argument(
        "--host", help=f"bind address (default {defaults.host}, or {PREFIX}HOST)"
    )
    serve.add_argument(
        "--port",
        type=int,
        help=f"bind port (default {defaults.port}, or {PREFIX}PORT)",
    )
    serve.add_argument(
        "--log-level",
        help=f"log level (default {defaults.log_level}, or {PREFIX}LOG_LEVEL)",
    )

    readings = commands.add_parser("readings", help="print the reading for every run")
    readings.add_argument(
        "--setpoint",
        type=float,
        action="append",
        help=f"a setpoint to list (repeatable; default {DEFAULT_SETPOINT:g})",
    )
    readings.add_argument(
        "--read",
        type=int,
        default=1,
        help="which read at the setpoint, from 1 (default 1)",
    )

    commands.add_parser("version", help="print the package version")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    run_server: Runner | None = None,
    out: TextIO | None = None,
) -> int:
    """Run the CLI and return a process exit code."""
    args = build_parser().parse_args(argv)
    out = out or sys.stdout
    if args.command == "version":
        print(__version__, file=out)
        return 0
    if args.command == "readings":
        return _readings(args, out)
    try:
        settings = load_settings(args.env_file)
    except (FileNotFoundError, ValueError) as exc:
        print(f"thermostat-simulator: {exc}", file=sys.stderr)
        return 2
    return _serve(args, settings, run_server)


def _serve(
    args: argparse.Namespace, settings: Settings, run_server: Runner | None
) -> int:
    from thermostat_simulator.api import create_app

    overrides: dict[str, Any] = {
        key: getattr(args, key)
        for key in ("host", "port", "log_level")
        if getattr(args, key) is not None
    }
    settings = Settings.model_validate({**settings.model_dump(), **overrides})
    logging.basicConfig(
        level=settings.log_level.upper(), format="%(message)s", force=True
    )
    app = create_app()
    if run_server is None:  # pragma: no cover - exercised by running the service
        import uvicorn

        run_server = uvicorn.run
    run_server(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        workers=1,  # the run counter must be a singleton
    )
    return 0


def _readings(args: argparse.Namespace, out: TextIO) -> int:
    setpoints: list[float] = args.setpoint or [DEFAULT_SETPOINT]
    print("run\t" + "\t".join(f"{s:g}" for s in setpoints), file=out)
    for run in range(1, RUNS + 1):
        cells = (f"{reading(run, s, args.read):.1f}" for s in setpoints)
        print(f"{run}\t" + "\t".join(cells), file=out)
    return 0
