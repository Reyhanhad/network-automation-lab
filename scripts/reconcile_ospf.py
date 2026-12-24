#!/usr/bin/env python3
"""Preview or restore missing OSPF network statements in the local lab."""

from __future__ import annotations

import argparse
import subprocess
import sys

from detect_drift import ROOT, ROUTERS, relevant, run


def network_statements(config: dict[str, set[str]]) -> set[str]:
    return {line for line in config.get("router ospf", set()) if line.startswith("network ")}


def other_statements(config: dict[str, set[str]]) -> dict[str, set[str]]:
    return {
        section: {line for line in lines if not line.startswith("network ")}
        for section, lines in config.items()
    }


def read_running(router: str) -> dict[str, set[str]]:
    return relevant(run("docker", "exec", f"clab-netdrift-{router}", "vtysh", "-c", "show running-config"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--router", choices=ROUTERS, help="Batasi ke satu router lab")
    parser.add_argument("--apply", action="store_true", help="Terapkan network OSPF yang hilang")
    args = parser.parse_args()

    selected = (args.router,) if args.router else ROUTERS
    plans: dict[str, list[str]] = {}
    unsafe = False

    try:
        for router in selected:
            desired = relevant((ROOT / "configs" / f"{router}.conf").read_text())
            running = read_running(router)
            if "router ospf" not in desired or "router ospf" not in running:
                print(f"{router}: bagian 'router ospf' tidak ada; periksa secara manual")
                unsafe = True
                continue

            missing = sorted(network_statements(desired) - network_statements(running))
            extra = sorted(network_statements(running) - network_statements(desired))
            plans[router] = missing
            print(f"{router}: {len(missing)} network OSPF perlu dipulihkan")
            for line in missing:
                print(f"  + {line}")
            for line in extra:
                print(f"  ! network tambahan: {line}")
            expected_other = other_statements(desired)
            actual_other = other_statements({section: running.get(section, set()) for section in desired})
            if expected_other != actual_other:
                print("  ! konfigurasi lain berbeda dari file sumber")
                unsafe = True
            if extra:
                unsafe = True
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Gagal membaca lab: {exc}", file=sys.stderr)
        return 2

    if unsafe:
        print("Ada selisih di luar cakupan pemulihan aman; tidak ada perubahan yang diterapkan.", file=sys.stderr)
        return 1
    if not args.apply:
        print("Pratinjau saja. Tambahkan --apply untuk menerapkan rencana di atas.")
        return 0

    try:
        for router, missing in plans.items():
            for line in missing:
                run(
                    "docker", "exec", f"clab-netdrift-{router}", "vtysh",
                    "-c", "configure terminal", "-c", "router ospf", "-c", line,
                )
            if missing and network_statements(read_running(router)) != network_statements(
                relevant((ROOT / "configs" / f"{router}.conf").read_text())
            ):
                raise RuntimeError(f"{router}: konfigurasi aktif belum sesuai setelah penerapan")
            print(f"{router}: {'network OSPF dipulihkan' if missing else 'tidak ada perubahan'}")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Pemulihan gagal: {exc}", file=sys.stderr)
        return 2

    print("Periksa konvergensi OSPF dengan: python3 scripts/detect_drift.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
