#!/usr/bin/env bash
set -euo pipefail

# Only change the running OSPF configuration of the local lab's r3 router.
container=clab-netdrift-r3
route='network 10.255.0.3/32 area 0'
extra_route='network 198.51.100.0/24 area 0'

case "${1:-}" in
  inject)
    command="no $route"
    message='Loopback r3 tidak lagi diumumkan oleh OSPF. File configs/r3.conf tetap sama.'
    ;;
  restore)
    command="$route"
    message='Pengumuman loopback r3 dipulihkan di konfigurasi aktif.'
    ;;
  extra-inject)
    command="$extra_route"
    message='Network OSPF tambahan yang tidak cocok dengan interface lab dimasukkan ke running-config r3.'
    ;;
  extra-restore)
    command="no $extra_route"
    message='Network OSPF tambahan dihapus dari running-config r3.'
    ;;
  *)
    echo 'Pakai: bash scripts/drift_demo.sh {inject|restore|extra-inject|extra-restore}' >&2
    exit 2
    ;;
esac

docker exec "$container" vtysh \
  -c 'configure terminal' \
  -c 'router ospf' \
  -c "$command"

echo "$message"
echo 'Periksa dengan: python3 scripts/detect_drift.py'
