#!/usr/bin/env python3
"""Assess configuration drift, reachability, and OSPF redundancy."""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ROUTERS = ("r1", "r2", "r3")
LOOPBACKS = {"r1": "10.255.0.1", "r2": "10.255.0.2", "r3": "10.255.0.3"}
EXPECTED_FULL_NEIGHBORS = 2


@dataclass
class Assessment:
    config_issues: list[str]
    full_neighbors: int
    unreachable: list[str]

    @property
    def status(self) -> str:
        # A configuration mismatch and an outage may coexist. Report the
        # outage first, then retain all contributing details below.
        if self.unreachable:
            return "OUTAGE"
        if self.config_issues:
            return "DRIFT"
        if self.full_neighbors != EXPECTED_FULL_NEIGHBORS:
            return "DEGRADED"
        return "HEALTHY"


def run(*args: str) -> str:
    result = subprocess.run(args, capture_output=True, text=True, timeout=15, check=False)
    if result.returncode:
        raise RuntimeError(f"{' '.join(args)}: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def ping(container: str, address: str) -> bool:
    command = ("docker", "exec", container, "ping", "-c", "1", "-W", "2", address)
    result = subprocess.run(command, capture_output=True, text=True, timeout=15, check=False)
    if result.returncode == 0:
        return True
    if result.returncode == 1:
        return False
    raise RuntimeError(f"{' '.join(command)}: {result.stderr.strip() or result.stdout.strip()}")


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
                if line.startswith("ip address ") or line == "ip ospf passive" or line.startswith("ip ospf cost ")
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


def inspect(router: str) -> Assessment:
    container = f"clab-netdrift-{router}"
    expected = relevant((ROOT / "configs" / f"{router}.conf").read_text())
    running = relevant(run("docker", "exec", container, "vtysh", "-c", "show running-config"))
    config_issues = []
    for section, expected_commands in expected.items():
        actual_commands = running.get(section, set())
        for missing in sorted(expected_commands - actual_commands):
            config_issues.append(f"{section}: hilang '{missing}'")
        for extra in sorted(actual_commands - expected_commands):
            config_issues.append(f"{section}: tambahan '{extra}'")

    neighbors = run("docker", "exec", container, "vtysh", "-c", "show ip ospf neighbor")
    full_count = len(re.findall(r"\bFull/", neighbors))

    unreachable = []
    for peer, address in LOOPBACKS.items():
        if peer == router:
            continue
        if not ping(container, address):
            unreachable.append(f"loopback {peer} ({address}) tidak terjangkau")
    return Assessment(config_issues, full_count, unreachable)


def main() -> int:
    exit_code = 0
    for router in ROUTERS:
        try:
            assessment = inspect(router)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            exit_code = 2
            print(f"ERROR    {router}: gagal membaca router: {exc}")
            continue

        status = assessment.status
        print(
            f"{status:<8} {router}: "
            f"konfigurasi={'drift' if assessment.config_issues else 'sesuai'}, "
            f"tetangga Full={assessment.full_neighbors}/{EXPECTED_FULL_NEIGHBORS}, "
            f"loopback terjangkau={len(LOOPBACKS) - 1 - len(assessment.unreachable)}/{len(LOOPBACKS) - 1}"
        )
        for issue in assessment.config_issues + assessment.unreachable:
            print(f"  - {issue}")
        if status != "HEALTHY" and exit_code == 0:
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
