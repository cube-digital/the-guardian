#!/usr/bin/env python3
"""Regression tests for conformance/run.py. Plain asserts. Run: python3 conformance/test_run.py"""
import os
import sys
import tempfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run  # noqa: E402

SUBS = {"test", "clippy", "fmt", "generate-lockfile", "deny"}


def resolve(cmd, subs=SUBS, tools=("cargo",)):
    """Call missing_tool with a fake PATH and a fake `cargo --list`. Host independent."""
    which = lambda name: "/fake/" + name if name in tools else None
    with mock.patch.object(run.shutil, "which", which), \
            mock.patch.object(run, "cargo_subcommands", lambda: subs):
        return run.missing_tool(cmd)


def test_builtin_cargo_subcommand_runs():
    assert resolve("cargo test") is None
    assert resolve("cargo generate-lockfile") is None
    assert resolve("cargo +nightly fmt") is None


def test_unavailable_cargo_list_means_run():
    assert resolve("cargo not-a-real-subcommand", subs=None) is None
    # The probe itself: a cargo that fails must yield None, not an empty set.
    run._CARGO_PROBED = False
    bad = mock.Mock(returncode=1, stdout="Installed Commands:\n    test\n")
    with mock.patch.object(run.subprocess, "run", return_value=bad):
        assert run.cargo_subcommands() is None
    run._CARGO_PROBED = False


def test_option_value_is_not_the_subcommand():
    assert resolve("cargo --manifest-path x/Cargo.toml clippy") is None
    assert resolve("cargo -Z foo fmt") is None


def test_shell_syntax_means_run():
    for cmd in ["cargo clippy;", "cargo clippy&&x", "cargo nope|cat", "cargo;",
                "(cargo fmt)", "cd x && cargo test", "! cargo clippy",
                "{ cargo fmt; }", "export A=1; cargo fmt", "FOO=1 cargo clippy",
                "./script.sh", "nope-tool;", "cargo 'nope'"]:
        assert resolve(cmd, tools=()) is None, cmd
        assert resolve(cmd) is None, cmd
    # Plain shell builtins and reserved words run even when no such binary exists.
    for cmd in ["cd x", "source ./x.sh", "set -e", "exit 0", "eval true"]:
        assert resolve(cmd, tools=()) is None, cmd


def test_absent_subcommand_skips():
    reason = resolve("cargo not-a-real-subcommand")
    assert reason and "not-a-real-subcommand" in reason, reason
    assert resolve("cargo test", tools=()) == "cargo not found on PATH"


def test_absent_binary_skips():
    reason = resolve("nope-tool x")
    assert reason == "nope-tool not found on PATH", reason


def test_empty_cmd_fails_without_running():
    case = {"id": "t", "_dir": tempfile.gettempdir()}
    with mock.patch.object(run.subprocess, "run", side_effect=AssertionError("ran")):
        for cmd in ["", "   ", "\t"]:
            assert run.run_check(case, {"cmd": cmd}) == ("FAIL", "empty cmd")


def test_case_without_checks_fails():
    result = run.run_case({"id": "nochk", "_dir": tempfile.gettempdir()})
    assert len(result) == 1 and result[0][0] == "FAIL" and "nochk" in result[0][1], result


def outcome(check, rc, out, case=None):
    """Run run_check with subprocess.run mocked to return (rc, out)."""
    case = case or {"id": "t", "_dir": tempfile.gettempdir()}
    proc = mock.Mock(returncode=rc, stdout=out)
    with mock.patch.object(run, "missing_tool", lambda cmd: None), \
            mock.patch.object(run.subprocess, "run", return_value=proc):
        return run.run_check(case, check)[0]


def test_outcome_resolution():
    assert outcome({"cmd": "x", "expect": "fail", "expect_output": "boom"}, 0, "boom") == "FAIL"
    assert outcome({"cmd": "x", "expect": "pass"}, 1, "") == "FAIL"
    assert outcome({"cmd": "x", "expect": "fail", "expect_output": "boom"}, 1, "other") == "FAIL"
    assert outcome({"cmd": "x", "expect": "fail", "expect_output": "boom"}, 1, "a boom b") == "PASS"
    assert outcome({"cmd": "x"}, 0, "") == "PASS"


def test_strict_schema_rules():
    case = {"id": "t", "_dir": tempfile.gettempdir()}
    # A failure assertion without expect_output is never accepted, even on non-zero exit.
    assert outcome({"cmd": "x", "expect": "fail"}, 1, "crash") == "FAIL"
    assert outcome({"cmd": "x", "expect": "fail", "expect_output": ""}, 1, "crash") == "FAIL"
    # A misspelled key must fail, not degrade the check.
    assert outcome({"cmd": "x", "expect": "fail", "expect_ouput": "a"}, 1, "a") == "FAIL"
    assert run.run_case(dict(case, bogus=1, check=[{"cmd": "x"}]))[0][0] == "FAIL"
    assert run.run_case(dict(case, tier="B", check=[{"cmd": "x"}]))[0][0] == "FAIL"


def test_discovery_covers_every_language_dir():
    assert "/*/cases/" in run.CASES_GLOB.replace(os.sep, "/")
    for c in run.load_cases():
        assert c["id"] == "%s/%s" % (c["_lang"], c["_bare_id"]), c["id"]


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("ok   " + name)
        except AssertionError as e:
            failed += 1
            print("FAIL %s: %s" % (name, e))
    sys.exit(1 if failed else 0)
