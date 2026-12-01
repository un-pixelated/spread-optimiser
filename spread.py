#!/usr/bin/env python3
"""Pokémon Champions SP optimiser.

Edit config/defend.py (or config/build.py), then run one of the commands below.
"""

import argparse
import shutil
import sys
import traceback

try:
    from optimiser import ROOT, build, config, defend, report
except ModuleNotFoundError as e:
    if e.name != "rich":
        raise
    sys.exit(
        "error: the rich package (for coloured output) isn't installed\n"
        "hint:  run `pip install -r requirements.txt`"
    )
from optimiser.errors import ConfigError, UserError

# command -> (config file, what it does)
COMMANDS = {
    "optimise": ("defend", "the spread within BUDGET that takes the least damage"),
    "survive": ("defend", "the fewest SP that survive the attacks"),
    "frontier": ("defend", "the best spread at every SP total"),
    "build": ("build", "the cheapest spread and nature that meet every goal"),
}
CONFIG_DIR = ROOT / "config"
ERROR_LOG = ROOT / "outputs" / "error.log"


def run(command, cfg: dict):
    """Run `command` on a loaded config (a dict of its settings) and print
    the result."""
    if command == "build":
        report.build(build.run(cfg))
        return
    job = config.defend_job(cfg)
    if command == "optimise":
        report.optimise(job, defend.optimise_runs(job))
    elif command == "survive":
        report.survive(job, defend.survive_runs(job))
    else:
        report.frontier(job, defend.frontier_run(job))


def main(argv=None, config_dir=CONFIG_DIR) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 spread.py",
        description="Pokémon Champions SP optimiser. Settings live in config/.",
    )
    commands = parser.add_subparsers(dest="command", metavar="command")
    for name, (kind, summary) in COMMANDS.items():
        commands.add_parser(name, help=f"{summary}  (config/{kind}.py)")
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0

    kind = COMMANDS[args.command][0]
    path = config_dir / f"{kind}.py"
    shown = _shown(path)
    try:
        if not path.exists():
            shutil.copy(config_dir / f"{kind}.example.py", path)
            report.created(shown)
            return 0
        try:
            cfg = config.load(path)
            run(args.command, cfg)
        except ConfigError as e:
            raise ConfigError(f"{shown}: {e}", e.hint) from None
    except UserError as e:
        report.error(str(e), e.hint)
        return 1
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        ERROR_LOG.parent.mkdir(parents=True, exist_ok=True)
        ERROR_LOG.write_text(traceback.format_exc())
        report.error(
            f"unexpected {type(e).__name__}: {e}",
            f"this is a bug -- the details are in {_shown(ERROR_LOG)}; "
            "please report it with that file",
        )
        return 1
    return 0


def _shown(path) -> str:
    """`path` relative to the repo, for messages."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


if __name__ == "__main__":
    sys.exit(main())
