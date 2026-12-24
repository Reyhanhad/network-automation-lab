#!/usr/bin/env python3
"""Verify the selected route and reachability for one destination in the lab."""

from __future__ import annotations

import argparse
import ipaddress
import re
import subprocess
import sys

from detect_drift import ROUTERS, run


INTERFACES = ("eth1", "eth2", "lo")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--router", required=True, choices=ROUTERS, help="Router tempat pemeriksaan dijalankan")
    parser.add_argument("--destination", required=True, help="Alamat IPv4 tujuan, biasanya loopback router lain")
    parser.add_argument("--next-hop", required=True, help="Next hop yang diharapkan")
    parser.add_argument("--interface", required=True, choices=INTERFACES, help="Interface keluar yang diharapkan")
    args = parser.parse_args()

    try:
        destination = str(ipaddress.IPv4Address(args.destination))
        next_hop = str(ipaddress.IPv4Address(args.next_hop))
        route = run(
            "docker", "exec", f"clab-netdrift-{args.router}", "vtysh",
            "-c", f"show ip route {destination}",
        )
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"Gagal membaca route: {exc}", file=sys.stderr)
        return 2

    expected = re.compile(rf"^\s*\*\s+{re.escape(next_hop)}, via {re.escape(args.interface)}(?:,|\s|$)", re.MULTILINE)
    if not expected.search(route):
        print(f"FAIL {args.router}: rute ke {destination} tidak memakai {next_hop} via {args.interface}")
        print(route.rstrip())
        return 1

    print(f"OK   {args.router}: rute ke {destination} memakai {next_hop} via {args.interface}")
    try:
        ping = subprocess.run(
            ("docker", "exec", f"clab-netdrift-{args.router}", "ping", "-c", "1", "-W", "2", destination),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"ERROR {args.router}: gagal menjalankan ping: {exc}", file=sys.stderr)
        return 2

    if ping.returncode != 0:
        print(f"FAIL {args.router}: rute cocok, tetapi ping ke {destination} gagal")
        if ping.stderr.strip():
            print(ping.stderr.strip())
        return 1

    print(f"OK   {args.router}: ping ke {destination} berhasil")
    return 0


if __name__ == "__main__":
    sys.exit(main())
