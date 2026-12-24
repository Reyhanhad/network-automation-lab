#!/usr/bin/env python3
"""Preview or apply the desired OSPF cost on r1:eth2 in the local lab."""

from __future__ import annotations

import argparse
import subprocess
import sys

from detect_drift import ROOT, relevant, run
from snapshot_configs import main as save_snapshot


ROUTER = "r1"
INTERFACE = "eth2"
SECTION = f"interface {INTERFACE}"
CONTAINER = f"clab-netdrift-{ROUTER}"


def read_running() -> dict[str, set[str]]:
    return relevant(run("docker", "exec", CONTAINER, "vtysh", "-c", "show running-config"))


def cost_line(config: dict[str, set[str]]) -> str | None:
    costs = sorted(line for line in config.get(SECTION, set()) if line.startswith("ip ospf cost "))
    if len(costs) > 1:
        raise ValueError(f"{ROUTER}:{INTERFACE}: ada lebih dari satu biaya OSPF")
    return costs[0] if costs else None


def without_target_cost(config: dict[str, set[str]]) -> dict[str, set[str]]:
    return {
        section: {line for line in lines if section != SECTION or not line.startswith("ip ospf cost ")}
        for section, lines in config.items()
    }


def configure(command: str) -> None:
    run(
        "docker", "exec", CONTAINER, "vtysh",
        "-c", "configure terminal", "-c", SECTION, "-c", command,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Terapkan biaya OSPF ke running-config")
    args = parser.parse_args()

    try:
        desired = relevant((ROOT / "configs" / f"{ROUTER}.conf").read_text())
        running = read_running()
        target_cost = cost_line(desired)
        current_cost = cost_line(running)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"Gagal membaca konfigurasi: {exc}", file=sys.stderr)
        return 2

    if without_target_cost(desired) != without_target_cost(running):
        print("Konfigurasi aktif memiliki selisih lain; periksa drift sebelum menerapkan biaya OSPF.", file=sys.stderr)
        return 1

    print(f"{ROUTER}:{INTERFACE}: {current_cost or 'biaya otomatis'} -> {target_cost or 'biaya otomatis'}")
    if current_cost == target_cost:
        print("Konfigurasi aktif sudah sesuai; tidak ada perubahan.")
        return 0
    if not args.apply:
        print("Pratinjau saja. Tambahkan --apply untuk menyimpan snapshot dan menerapkan biaya.")
        return 0

    if save_snapshot() != 0:
        print("Perubahan dibatalkan karena snapshot awal gagal.", file=sys.stderr)
        return 2

    try:
        configure(target_cost or "no ip ospf cost")
        if read_running() != desired:
            raise RuntimeError("running-config belum sesuai dengan file sumber")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Penerapan gagal: {exc}", file=sys.stderr)
        try:
            configure(current_cost or "no ip ospf cost")
            print("Biaya sebelumnya dikembalikan; periksa kondisi jaringan.", file=sys.stderr)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as rollback_exc:
            print(f"Rollback juga gagal: {rollback_exc}", file=sys.stderr)
        return 2

    print("Biaya OSPF diterapkan ke running-config tanpa write memory.")
    print("Tunggu konvergensi, lalu periksa rute dan jalankan: python3 scripts/detect_drift.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
