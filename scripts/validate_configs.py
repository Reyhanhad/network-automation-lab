#!/usr/bin/env python3
"""Validate the three-router lab's desired topology and FRR configuration."""

from __future__ import annotations

import ipaddress
import re
import sys
from pathlib import Path

import yaml

from detect_drift import sections


ROOT = Path(__file__).resolve().parents[1]
ROUTERS = {"r1", "r2", "r3"}
INTERFACES = {"eth1", "eth2", "lo"}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def one(lines: list[str], prefix: str, context: str) -> str:
    matches = [line.removeprefix(prefix) for line in lines if line.startswith(prefix)]
    require(len(matches) == 1, f"{context}: perlu tepat satu '{prefix.strip()}'")
    return matches[0]


def read_router(router: str) -> tuple[dict[str, ipaddress.IPv4Interface], ipaddress.IPv4Address]:
    config = sections((ROOT / "configs" / f"{router}.conf").read_text())
    interfaces = {section.removeprefix("interface ") for section in config if section.startswith("interface ")}
    require(interfaces == INTERFACES, f"{router}: interface harus {sorted(INTERFACES)}, ditemukan {sorted(interfaces)}")

    addresses: dict[str, ipaddress.IPv4Interface] = {}
    for interface in sorted(INTERFACES):
        context = f"{router}:{interface}"
        commands = config[f"interface {interface}"]
        addresses[interface] = ipaddress.IPv4Interface(one(commands, "ip address ", context))
        require(("ip ospf passive" in commands) == (interface == "lo"), f"{context}: pengaturan OSPF passive salah")
        costs = [line for line in commands if line.startswith("ip ospf cost ")]
        require(len(costs) <= 1, f"{context}: hanya boleh ada satu biaya OSPF")
        if costs:
            require(interface != "lo", f"{context}: biaya OSPF eksplisit hanya untuk link antarrouter")
            match = re.fullmatch(r"ip ospf cost ([0-9]+)", costs[0])
            require(match is not None and 1 <= int(match.group(1)) <= 65535,
                    f"{context}: biaya OSPF harus bilangan bulat 1-65535")

    require(addresses["lo"].network.prefixlen == 32, f"{router}: loopback harus /32")
    ospf = config.get("router ospf", [])
    router_id = ipaddress.IPv4Address(one(ospf, "ospf router-id ", router))

    actual_networks = []
    for line in ospf:
        if not line.startswith("network "):
            continue
        match = re.fullmatch(r"network (\S+) area (\S+)", line)
        require(match is not None, f"{router}: perintah OSPF tidak valid: {line}")
        network, area = match.groups()
        require(area in {"0", "0.0.0.0"}, f"{router}: {network} harus berada di area 0")
        actual_networks.append(ipaddress.IPv4Network(network))

    expected_networks = {address.network for address in addresses.values()}
    require(
        len(actual_networks) == len(expected_networks) and set(actual_networks) == expected_networks,
        f"{router}: network OSPF {sorted(map(str, actual_networks))} tidak sama dengan subnet interface {sorted(map(str, expected_networks))}",
    )
    print(f"OK   {router}: interface, loopback, dan OSPF sesuai")
    return addresses, router_id


def validate() -> None:
    topology = yaml.safe_load((ROOT / "topology.clab.yml").read_text())
    require(isinstance(topology, dict), "topology.clab.yml: YAML harus berisi mapping")
    body = topology.get("topology")
    require(isinstance(body, dict), "topology.clab.yml: bagian topology tidak ada")
    nodes = body.get("nodes")
    require(isinstance(nodes, dict) and set(nodes) == ROUTERS, "topologi harus berisi tepat r1, r2, dan r3")
    kinds = body.get("kinds")
    require(isinstance(kinds, dict) and isinstance(kinds.get("frr"), dict), "topologi perlu kind frr")
    daemons = kinds["frr"].get("daemons")
    require(isinstance(daemons, list) and "ospfd" in daemons, "topologi harus mengaktifkan ospfd")

    for router in sorted(ROUTERS):
        node = nodes[router]
        require(isinstance(node, dict) and node.get("kind") == "frr", f"{router}: kind harus frr")
        require(node.get("startup-config") == f"configs/{router}.conf", f"{router}: startup-config salah")
        require(node.get("enforce-startup-config") is True, f"{router}: enforce-startup-config harus true")

    configs = {router: read_router(router) for router in sorted(ROUTERS)}
    router_ids = [router_id for _, router_id in configs.values()]
    require(len(set(router_ids)) == len(ROUTERS), "OSPF router ID harus unik")
    loopbacks = [addresses["lo"].ip for addresses, _ in configs.values()]
    require(len(set(loopbacks)) == len(ROUTERS), "alamat loopback harus unik")
    physical_addresses = [addresses[interface].ip for addresses, _ in configs.values() for interface in ("eth1", "eth2")]
    require(len(set(physical_addresses)) == len(physical_addresses), "alamat IP link harus unik")

    links = body.get("links")
    require(isinstance(links, list) and len(links) == 3, "topologi harus memiliki tiga link")
    seen: set[str] = set()
    link_networks: set[ipaddress.IPv4Network] = set()
    for link in links:
        require(isinstance(link, dict), "setiap link harus berupa mapping")
        endpoints = link.get("endpoints")
        require(isinstance(endpoints, list) and len(endpoints) == 2, "setiap link perlu dua endpoint")
        parsed = []
        for endpoint in endpoints:
            require(isinstance(endpoint, str) and re.fullmatch(r"r[123]:eth[12]", endpoint) is not None,
                    f"endpoint tidak dikenal: {endpoint}")
            require(endpoint not in seen, f"endpoint dipakai lebih dari sekali: {endpoint}")
            seen.add(endpoint)
            parsed.append(endpoint.split(":"))

        (left_router, left_interface), (right_router, right_interface) = parsed
        require(left_router != right_router, f"link menghubungkan router ke dirinya sendiri: {endpoints}")
        left = configs[left_router][0][left_interface]
        right = configs[right_router][0][right_interface]
        require(left.network == right.network and left.network.prefixlen == 30,
                f"{endpoints}: kedua ujung harus berada di subnet /30 yang sama")
        require(left.ip != right.ip, f"{endpoints}: alamat kedua ujung harus berbeda")
        require(left.ip in left.network.hosts() and right.ip in right.network.hosts(),
                f"{endpoints}: gunakan alamat host, bukan alamat network atau broadcast")
        require(left.network not in link_networks, f"subnet link dipakai lebih dari sekali: {left.network}")
        link_networks.add(left.network)
        print(f"OK   {left_router}:{left_interface} <-> {right_router}:{right_interface}: {left.network}")

    expected_endpoints = {f"{router}:{interface}" for router in ROUTERS for interface in ("eth1", "eth2")}
    require(seen == expected_endpoints, f"endpoint link tidak lengkap: {sorted(expected_endpoints - seen)}")
    print("OK   topologi dan semua konfigurasi konsisten")


if __name__ == "__main__":
    try:
        validate()
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        sys.exit(1)
