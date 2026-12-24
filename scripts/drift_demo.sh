#!/usr/bin/env bash
set -euo pipefail

# Only change the running OSPF configuration of the local lab's r3 router.
container=clab-netdrift-r3
route='network 10.255.0.3/32 area 0'

case "${1:-}" in
  inject)
    command="no $route"
    message='Loopback r3 tidak lagi diumumkan oleh OSPF. File configs/r3.conf tetap sama.'
    ;;
  restore)
    command="$route"
    message='Pengumuman loopback r3 dipulihkan di konfigurasi aktif.'
    ;;
  *)
    echo 'Pakai: bash scripts/drift_demo.sh {inject|restore}' >&2
    exit 2
    ;;
esac

docker exec "$container" vtysh \
  -c 'configure terminal' \
  -c 'router ospf' \
  -c "$command"

echo "$message"
echo 'Periksa dengan: python3 scripts/detect_drift.py'

