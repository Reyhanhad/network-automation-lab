#!/usr/bin/env python3
"""Compare two saved running-config snapshots for all lab routers."""

from __future__ import annotations

import argparse
import difflib
import re
import sys

from detect_drift import ROOT, ROUTERS


SNAPSHOT_NAME = re.compile(r"\d{8}T\d{6}\.\d{6}Z\Z")


def read_snapshot(name: str) -> dict[str, str]:
    if not SNAPSHOT_NAME.fullmatch(name):
        raise ValueError(f"nama snapshot tidak valid: {name}")

    directory = ROOT / ".snapshots" / name
    if not directory.is_dir():
        raise ValueError(f"snapshot tidak ditemukan: {directory}")

    configs: dict[str, str] = {}
    for router in ROUTERS:
        path = directory / f"{router}.conf"
        configs[router] = path.read_text()
    return configs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", help="Nama direktori snapshot pertama")
    parser.add_argument("after", help="Nama direktori snapshot kedua")
    args = parser.parse_args()

    try:
        before = read_snapshot(args.before)
        after = read_snapshot(args.after)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"Gagal membaca snapshot: {exc}", file=sys.stderr)
        return 2

    changed = False
    for router in ROUTERS:
        if before[router] == after[router]:
            print(f"UNCHANGED {router}")
            continue

        changed = True
        print(f"CHANGED   {router}")
        difference = difflib.unified_diff(
            before[router].splitlines(keepends=True),
            after[router].splitlines(keepends=True),
            fromfile=f"{args.before}/{router}.conf",
            tofile=f"{args.after}/{router}.conf",
        )
        sys.stdout.writelines(difference)

    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
