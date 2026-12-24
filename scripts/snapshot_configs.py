#!/usr/bin/env python3
"""Save a timestamped copy of each lab router's running configuration."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from detect_drift import ROOT, ROUTERS, run


def main() -> int:
    configs: dict[str, str] = {}
    try:
        for router in ROUTERS:
            container = f"clab-netdrift-{router}"
            config = run("docker", "exec", container, "vtysh", "-c", "show running-config")
            if not config.strip():
                raise RuntimeError(f"{router}: running-config kosong")
            configs[router] = config
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Gagal membaca semua router; snapshot tidak dibuat: {exc}", file=sys.stderr)
        return 2

    snapshot_root = ROOT / ".snapshots"
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    destination = snapshot_root / timestamp
    temporary: Path | None = None
    old_umask = os.umask(0o077)
    try:
        snapshot_root.mkdir(mode=0o700, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix=".pending-", dir=snapshot_root))
        for router, config in configs.items():
            (temporary / f"{router}.conf").write_text(config)
        temporary.rename(destination)
        temporary = None
    except OSError as exc:
        print(f"Gagal menyimpan snapshot: {exc}", file=sys.stderr)
        return 2
    finally:
        os.umask(old_umask)
        if temporary is not None:
            shutil.rmtree(temporary, ignore_errors=True)

    print(f"Snapshot konfigurasi aktif disimpan di {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
