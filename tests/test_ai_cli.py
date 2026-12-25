from __future__ import annotations

import argparse

from bg3loc.cli import build_parser


def _subparsers(parser: argparse.ArgumentParser):
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action.choices
    return {}


def test_every_ai_command_prints_json_and_returns_an_exit_code():
    # A handler without @_guard returns a dict, and cli.main crashes on int(dict).
    ai = _subparsers(build_parser())["ai"]
    commands = _subparsers(ai)
    assert "revise" in commands and "export-start" in commands
    leaves = {}
    for name, sub in commands.items():
        nested = _subparsers(sub)  # e.g. "ai terms export"
        leaves.update({f"{name} {k}": v for k, v in nested.items()} if nested else {name: sub})
    for name, sub in leaves.items():
        handler = sub.get_default("handler")
        assert handler is not None, name
        assert handler.__name__ == "run", f"ai {name} is missing @_guard"
