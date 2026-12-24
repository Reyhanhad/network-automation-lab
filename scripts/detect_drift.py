#!/usr/bin/env python3
"""Compare intended FRR config with live routers and check OSPF reachability."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ROUTERS = ("r1", "r2", "r3")
LOOPBACKS = {"r1": "10.255.0.1", "r2": "10.255.0.2", "r3": "10.255.0.3"}


def run(*args: str) -> str:
    result = subprocess.run(args, capture_output=True, text=True, timeout=15, check=False)
    if result.returncode:
        raise RuntimeError(f"{' '.join(args)}: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def sections(config: str) -> dict[str, list[str]]:
    parsed: dict[str, list[str]] = {}
    current = "global"
    for raw_line in config.splitlines():
        line = raw_line.strip()
        if not line or line == "!" or line.startswith("Building configuration"):
            continue
        if raw_line and not raw_line[0].isspace():
            current = line
            parsed.setdefault(current, [])
        else:
            parsed.setdefault(current, []).append(line)
    return parsed


def relevant(config: str) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    for section, commands in sections(config).items():
        if section.startswith("interface "):
            selected = {
                line for line in commands
                if line.startswith("ip address ") or line == "ip ospf passive"
            }
            if selected:
                result[section] = selected
        elif section == "router ospf":
            selected = set()
            for line in commands:
                if line.startswith("network "):
                    selected.add(re.sub(r" area 0$", " area 0.0.0.0", line))
                elif line.startswith("ospf router-id "):
                    selected.add(line)
            result[section] = selected
    return result


def inspect(router: str) -> list[str]:
    container = f"clab-netdrift-{router}"
    expected = relevant((ROOT / "configs" / f"{router}.conf").read_text())
    running = relevant(run("docker", "exec", container, "vtysh", "-c", "show running-config"))
    problems = []
    for section, expected_commands in expected.items():
        actual_commands = running.get(section, set())
        for missing in sorted(expected_commands - actual_commands):
            problems.append(f"{section}: hilang '{missing}'")
        for extra in sorted(actual_commands - expected_commands):
            problems.append(f"{section}: tambahan '{extra}'")

    neighbors = run("docker", "exec", container, "vtysh", "-c", "show ip ospf neighbor")
    full_count = len(re.findall(r"\bFull/", neighbors))
    if full_count != 2:
        problems.append(f"tetangga OSPF Full: {full_count}, seharusnya 2")

    for peer, address in LOOPBACKS.items():
        if peer == router:
            continue
        try:
            run("docker", "exec", container, "ping", "-c", "1", "-W", "2", address)
        except RuntimeError:
            problems.append(f"loopback {peer} ({address}) tidak terjangkau")
    return problems


def main() -> int:
    failed = False
    for router in ROUTERS:
        try:
            problems = inspect(router)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            problems = [f"gagal membaca router: {exc}"]
        if problems:
            failed = True
            print(f"FAIL {router}")
            for problem in problems:
                print(f"  - {problem}")
        else:
            print(f"OK   {router}: konfigurasi sesuai, 2 tetangga Full, loopback terjangkau")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
