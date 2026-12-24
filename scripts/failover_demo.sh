#!/usr/bin/env bash
set -euo pipefail

# r1:eth2 connects directly to r3:eth2 in topology.clab.yml.
container=clab-netdrift-r1
interface=eth2

case "${1:-}" in
  down)
    state=down
    message='Link langsung r1-r3 dimatikan pada r1:eth2.'
    ;;
  restore)
    state=up
    message='Link langsung r1-r3 dinyalakan lagi pada r1:eth2.'
    ;;
  *)
    echo 'Pakai: bash scripts/failover_demo.sh {down|restore}' >&2
    exit 2
    ;;
esac

docker exec "$container" ip link set dev "$interface" "$state"
echo "$message"
echo "Lihat rute dari r1: docker exec $container vtysh -c 'show ip route 10.255.0.3/32'"
if [[ "$state" == up ]]; then
  echo 'Tunggu sekitar 40 detik agar tetangga OSPF kembali Full dan jalur langsung dipilih.'
fi
