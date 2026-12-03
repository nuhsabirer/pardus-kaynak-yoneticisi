"""cli.py ayrıştırma testleri (systemd gerektirmez)."""

import argparse

import pytest

from kaynak_yoneticisi.cli import build_parser, parse_cpu, parse_size, _limits_from_args
from kaynak_yoneticisi.limits import INFINITY, mib


@pytest.mark.parametrize(
    "text, expected",
    [("512M", mib(512)), ("512MiB", mib(512)), ("1G", 1024**3), ("1.5G", int(1.5 * 1024**3)),
     ("1048576", 1048576), ("64k", 64 * 1024), ("infinity", INFINITY)],
)
def test_parse_size(text, expected):
    assert parse_size(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "-5M", "5X"])
def test_parse_size_rejects_garbage(text):
    with pytest.raises(argparse.ArgumentTypeError):
        parse_size(text)


@pytest.mark.parametrize("text, expected", [("30", 30), ("30%", 30), ("33.5", 33.5), ("infinity", INFINITY)])
def test_parse_cpu(text, expected):
    assert parse_cpu(text) == expected


def test_set_command_builds_simple_limits():
    args = build_parser().parse_args(["set", "foo.service", "--cpu", "30", "--mem", "512M"])
    lim = _limits_from_args(args)
    assert lim.cpu_percent == 30 and lim.memory_max == mib(512)
    assert lim.memory_high == int(mib(512) * 0.9) and lim.memory_swap_max == 0


def test_explicit_mem_high_overrides_default():
    args = build_parser().parse_args(["set", "foo.service", "--mem", "512M", "--mem-high", "400M"])
    assert _limits_from_args(args).memory_high == mib(400)


def test_run_keeps_program_arguments():
    args = build_parser().parse_args(["run", "--cpu", "30", "--", "stress-ng", "--cpu", "2"])
    cmd = args.argv[1:] if args.argv[:1] == ["--"] else args.argv
    assert cmd == ["stress-ng", "--cpu", "2"]
