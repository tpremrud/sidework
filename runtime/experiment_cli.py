"""Experiment commands are independent of the registered project and feed queues."""
import argparse

from experiment_plan import plan


def command(argv, home):
    parser = argparse.ArgumentParser(prog="sidework.py experiment")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("preview").add_argument("path")
    args = parser.parse_args(argv)
    if args.action == "preview":
        return plan(args.path)[0]
