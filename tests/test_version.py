from __future__ import annotations

import tomllib
import unittest
from pathlib import Path

import bg3loc


class VersionConsistencyTests(unittest.TestCase):
    def test_project_and_runtime_versions_match(self) -> None:
        repository_root = Path(__file__).resolve().parents[1]
        with (repository_root / "pyproject.toml").open("rb") as stream:
            project_version = tomllib.load(stream)["project"]["version"]

        self.assertEqual(project_version, bg3loc.__version__)


if __name__ == "__main__":
    unittest.main()


def test_cli_help_is_ascii_so_it_prints_on_any_windows_console():
    import argparse
    from bg3loc.cli import build_parser

    def walk(parser):
        yield parser.format_help()
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for sub in action.choices.values():
                    yield from walk(sub)

    bad = [h for h in walk(build_parser()) if not h.isascii()]
    assert not bad, bad[0][:300]
