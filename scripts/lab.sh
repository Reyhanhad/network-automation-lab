#!/usr/bin/env bash
set -euo pipefail

root_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
topology="$root_dir/topology.clab.yml"
binary="$root_dir/.tools/containerlab"
runner_image=python:3.11-slim

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker tidak ditemukan." >&2
  exit 1
fi
if [[ ! -x "$binary" ]]; then
  echo "Containerlab belum ada di .tools/containerlab; lihat README untuk unduhan rilis." >&2
  exit 1
fi

case "${1:-}" in
  up|down|inspect)
    action=$1
    ;;
  *)
    echo "Pakai: bash scripts/lab.sh {up|inspect|down}" >&2
    exit 2
    ;;
esac

case "$action" in
  up) clab_action=deploy ;;
  down) clab_action=destroy ;;
  inspect) clab_action=inspect ;;
esac

docker run --rm --privileged --network host --pid host \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v /var/run/netns:/var/run/netns \
  -v /etc/hosts:/etc/hosts \
  -v /var/lib/docker/containers:/var/lib/docker/containers \
  -v "$root_dir:$root_dir" -w "$root_dir" \
  "$runner_image" "$binary" "$clab_action" -t "$topology"
