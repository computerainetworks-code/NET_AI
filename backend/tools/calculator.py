"""Exact Python networking calculators for NES 312 (no LLM guessing).

Provides deterministic calculations and step-by-step traces for:
- IPv4 CIDR subnetting and VLSM allocation
- Transmission, propagation, queuing, processing, and total end-to-end delay
- CRC remainder & verification + 16-bit Internet checksum
- Dijkstra shortest-path and Bellman-Ford distance-vector routing
- Throughput, bandwidth-delay product (BDP), and sliding-window utilization
"""

from __future__ import annotations

import heapq
import ipaddress
import json
import math
from typing import Any, Optional

from langchain_core.tools import tool
from pydantic import BaseModel, Field


def _format_bps(bps: float) -> str:
    if bps >= 1e9:
        return f"{bps / 1e9:.4g} Gbps"
    if bps >= 1e6:
        return f"{bps / 1e6:.4g} Mbps"
    if bps >= 1e3:
        return f"{bps / 1e3:.4g} kbps"
    return f"{bps:.4g} bps"


def compute_cidr(cidr: str) -> dict[str, Any]:
    """Compute exact IPv4 CIDR subnet properties."""
    net = ipaddress.IPv4Network(cidr.strip(), strict=False)
    prefix = net.prefixlen
    total_addrs = net.num_addresses
    if prefix == 32:
        usable_hosts = 1
        first_host = str(net.network_address)
        last_host = str(net.network_address)
    elif prefix == 31:
        usable_hosts = 2  # RFC 3021 point-to-point
        first_host = str(net.network_address)
        last_host = str(net.broadcast_address)
    else:
        usable_hosts = total_addrs - 2
        first_host = str(ipaddress.IPv4Address(int(net.network_address) + 1))
        last_host = str(ipaddress.IPv4Address(int(net.broadcast_address) - 1))

    mask_int = int(net.netmask)
    binary_mask = ".".join(f"{(mask_int >> (8 * i)) & 0xFF:08b}" for i in (3, 2, 1, 0))

    return {
        "input_cidr": cidr.strip(),
        "normalized_cidr": str(net),
        "network_address": str(net.network_address),
        "broadcast_address": str(net.broadcast_address),
        "subnet_mask": str(net.netmask),
        "wildcard_mask": str(net.hostmask),
        "binary_subnet_mask": binary_mask,
        "prefix_length": prefix,
        "host_bits": 32 - prefix,
        "total_addresses": total_addrs,
        "usable_hosts": usable_hosts,
        "first_usable_host": first_host,
        "last_usable_host": last_host,
        "host_range": f"{first_host} - {last_host}",
    }


def compute_vlsm(base_cidr: str, host_requirements: list[int]) -> dict[str, Any]:
    """Allocate Variable Length Subnet Mask (VLSM) blocks from a base CIDR."""
    if not host_requirements:
        raise ValueError("host_requirements must contain at least one positive integer.")
    if any(h <= 0 for h in host_requirements):
        raise ValueError("All host requirements must be positive integers.")

    base_net = ipaddress.IPv4Network(base_cidr.strip(), strict=False)
    indexed = sorted(enumerate(host_requirements), key=lambda x: x[1], reverse=True)

    current_ip = int(base_net.network_address)
    end_ip = int(base_net.broadcast_address)
    allocations: list[dict[str, Any]] = []

    for orig_idx, req_hosts in indexed:
        # Need req_hosts + 2 addresses (network + broadcast)
        needed_total = req_hosts + 2
        host_bits = math.ceil(math.log2(needed_total))
        prefix = 32 - host_bits
        if prefix < base_net.prefixlen:
            raise ValueError(
                f"Requirement of {req_hosts} hosts (needs /{prefix}) exceeds base network {base_net}."
            )
        block_size = 1 << host_bits
        # Align current_ip to block_size boundary
        if current_ip % block_size != 0:
            current_ip = ((current_ip // block_size) + 1) * block_size
        if current_ip + block_size - 1 > end_ip:
            raise ValueError(
                f"Insufficient address space in {base_net} to allocate {req_hosts} hosts."
            )

        subnet = ipaddress.IPv4Network((current_ip, prefix))
        details = compute_cidr(str(subnet))
        details["request_index"] = orig_idx
        details["requested_hosts"] = req_hosts
        details["unused_usable_hosts"] = details["usable_hosts"] - req_hosts
        allocations.append(details)
        current_ip += block_size

    remaining = end_ip - current_ip + 1
    return {
        "base_network": str(base_net),
        "total_base_addresses": base_net.num_addresses,
        "allocations_largest_first": allocations,
        "remaining_unallocated_addresses": max(0, remaining),
    }


def compute_delays(
    packet_size_bits: float,
    bandwidth_bps: float,
    distance_m: float,
    propagation_speed_mps: float = 2.0e8,
    processing_delay_ms: float = 0.0,
    queuing_delay_ms: float = 0.0,
    hops: int = 1,
) -> dict[str, Any]:
    """Calculate exact transmission, propagation, nodal, and end-to-end delays."""
    if packet_size_bits <= 0 or bandwidth_bps <= 0 or propagation_speed_mps <= 0:
        raise ValueError("packet_size_bits, bandwidth_bps, and propagation_speed_mps must be > 0.")
    if distance_m < 0 or processing_delay_ms < 0 or queuing_delay_ms < 0 or hops < 1:
        raise ValueError("Distances/delays must be >= 0 and hops >= 1.")

    d_trans_sec = packet_size_bits / bandwidth_bps
    d_prop_sec = distance_m / propagation_speed_mps
    d_trans_ms = d_trans_sec * 1000.0
    d_prop_ms = d_prop_sec * 1000.0
    single_hop_nodal_ms = processing_delay_ms + queuing_delay_ms + d_trans_ms + d_prop_ms
    # Store-and-forward over N hops (assuming symmetric links per hop)
    total_end_to_end_ms = hops * single_hop_nodal_ms

    return {
        "inputs": {
            "packet_size_bits": packet_size_bits,
            "packet_size_bytes": packet_size_bits / 8.0,
            "bandwidth": _format_bps(bandwidth_bps),
            "distance_m": distance_m,
            "propagation_speed_mps": propagation_speed_mps,
            "processing_delay_ms_per_hop": processing_delay_ms,
            "queuing_delay_ms_per_hop": queuing_delay_ms,
            "hops": hops,
        },
        "transmission_delay_ms": round(d_trans_ms, 6),
        "transmission_delay_s": d_trans_sec,
        "propagation_delay_ms": round(d_prop_ms, 6),
        "propagation_delay_s": d_prop_sec,
        "single_hop_nodal_delay_ms": round(single_hop_nodal_ms, 6),
        "total_end_to_end_delay_ms": round(total_end_to_end_ms, 6),
        "formulas": {
            "d_trans": "L / R",
            "d_prop": "d / s",
            "d_nodal": "d_proc + d_queue + d_trans + d_prop",
            "d_e2e_store_and_forward": "N * (d_proc + d_queue + d_trans + d_prop)",
        },
    }


def _xor_strings(a: str, b: str) -> str:
    return "".join("0" if x == y else "1" for x, y in zip(a, b))


def _mod2_div(dividend: str, divisor: str) -> tuple[str, str, list[dict[str, str]]]:
    """Perform binary modulo-2 division and return (quotient, remainder, steps)."""
    k = len(divisor)
    curr = dividend[:k]
    idx = k
    quotient_bits: list[str] = []
    steps: list[dict[str, str]] = []

    while True:
        if curr[0] == "1":
            quotient_bits.append("1")
            xored = _xor_strings(curr, divisor)
            used_divisor = divisor
        else:
            quotient_bits.append("0")
            xored = _xor_strings(curr, "0" * k)
            used_divisor = "0" * k

        steps.append(
            {
                "window": curr,
                "divisor_used": used_divisor,
                "xor_result": xored[1:],
            }
        )

        if idx >= len(dividend):
            remainder = xored[1:]
            break
        curr = xored[1:] + dividend[idx]
        idx += 1

    return "".join(quotient_bits), remainder, steps


def compute_crc(
    data_bits: str,
    generator_bits: str,
    received_bits: Optional[str] = None,
) -> dict[str, Any]:
    """Compute CRC remainder, codeword, and optional receiver verification."""
    data = data_bits.strip()
    gen = generator_bits.strip()
    if not data or any(c not in "01" for c in data):
        raise ValueError("data_bits must be a non-empty binary string (0s and 1s).")
    if len(gen) < 2 or any(c not in "01" for c in gen) or gen[0] != "1":
        raise ValueError("generator_bits must be a binary string of length >= 2 starting with '1'.")

    r = len(gen) - 1
    padded = data + ("0" * r)
    quotient, remainder, steps = _mod2_div(padded, gen)
    transmitted = data + remainder

    result: dict[str, Any] = {
        "data_bits": data,
        "generator_bits": gen,
        "crc_degree_r": r,
        "padded_dividend": padded,
        "quotient": quotient,
        "crc_remainder": remainder,
        "transmitted_frame": transmitted,
        "division_steps": steps,
    }

    if received_bits is not None and received_bits.strip():
        rx = received_bits.strip()
        if any(c not in "01" for c in rx) or len(rx) < len(gen):
            raise ValueError("received_bits must be a valid binary frame at least as long as generator_bits.")
        _, rx_rem, _ = _mod2_div(rx, gen)
        result["received_frame"] = rx
        result["verification_remainder"] = rx_rem
        result["error_detected"] = any(b == "1" for b in rx_rem)

    return result


def compute_internet_checksum(hex_words: list[str]) -> dict[str, Any]:
    """Compute 16-bit one's complement Internet checksum (UDP/TCP/IP)."""
    if not hex_words:
        raise ValueError("Provide at least one 16-bit hex word (e.g., ['4500', '003c']).")

    running = 0
    steps: list[dict[str, str]] = []
    for raw in hex_words:
        cleaned = raw.strip().lower().removeprefix("0x")
        val = int(cleaned, 16)
        if not (0 <= val <= 0xFFFF):
            raise ValueError(f"Word '{raw}' is out of 16-bit range (0x0000 - 0xFFFF).")
        raw_sum = running + val
        carry = raw_sum >> 16
        wrapped = (raw_sum & 0xFFFF) + carry
        # Handle second carry if wrapped overflowed
        if wrapped > 0xFFFF:
            wrapped = (wrapped & 0xFFFF) + (wrapped >> 16)
        steps.append(
            {
                "word_hex": f"0x{val:04X}",
                "word_bin": f"{val:016b}",
                "sum_before_wrap": f"0x{raw_sum:05X}",
                "carry": str(carry),
                "sum_after_wrap": f"0x{wrapped:04X}",
            }
        )
        running = wrapped

    checksum = (~running) & 0xFFFF
    verify_sum = (running + checksum) & 0xFFFF
    return {
        "input_words": [f"0x{int(w.strip().lower().removeprefix('0x'), 16):04X}" for w in hex_words],
        "addition_steps": steps,
        "ones_complement_sum_hex": f"0x{running:04X}",
        "ones_complement_sum_bin": f"{running:016b}",
        "checksum_hex": f"0x{checksum:04X}",
        "checksum_bin": f"{checksum:016b}",
        "verification_sum_hex": f"0x{verify_sum:04X}",
    }


def _unpack_edge(edge: Any) -> tuple[str, str, float]:
    if isinstance(edge, dict):
        return str(edge["u"]), str(edge["v"]), float(edge["weight"])
    if hasattr(edge, "u") and hasattr(edge, "v") and hasattr(edge, "weight"):
        return str(edge.u), str(edge.v), float(edge.weight)
    if isinstance(edge, (list, tuple)) and len(edge) == 3:
        return str(edge[0]), str(edge[1]), float(edge[2])
    raise ValueError(f"Each edge must be [u, v, weight] or {{u, v, weight}}; got {edge}")


def compute_dijkstra(
    edges: list[Any],
    source: str,
    directed: bool = False,
) -> dict[str, Any]:
    """Run Dijkstra's link-state shortest-path algorithm step by step.

    edges format: [["u", "v", weight], ...] or [{"u": "u", "v": "v", "weight": 2}, ...]
    """
    if not edges:
        raise ValueError("edges cannot be empty.")

    nodes_set: set[str] = {source}
    adj: dict[str, list[tuple[str, float]]] = {}
    for edge in edges:
        u, v, w = _unpack_edge(edge)
        if w < 0:
            raise ValueError("Dijkstra requires non-negative edge weights.")
        nodes_set.update([u, v])
        adj.setdefault(u, []).append((v, w))
        if not directed:
            adj.setdefault(v, []).append((u, w))

    nodes = sorted(nodes_set)
    dist: dict[str, float] = {n: math.inf for n in nodes}
    prev: dict[str, Optional[str]] = {n: None for n in nodes}
    dist[source] = 0.0

    visited: list[str] = []
    visited_set: set[str] = set()
    steps: list[dict[str, Any]] = []

    while len(visited_set) < len(nodes):
        # Pick unvisited node with minimum distance
        candidates = [(dist[n], n) for n in nodes if n not in visited_set]
        candidates.sort()
        min_d, u = candidates[0]
        if math.isinf(min_d):
            break

        visited.append(u)
        visited_set.add(u)

        for v, w in adj.get(u, []):
            if v not in visited_set and dist[u] + w < dist[v]:
                dist[v] = dist[u] + w
                prev[v] = u

        table_row = {
            n: (
                "∞"
                if math.isinf(dist[n])
                else f"{dist[n]:g},{prev[n] if prev[n] is not None else source}"
            )
            for n in nodes
        }
        steps.append(
            {
                "step": len(visited) - 1,
                "N_prime": ",".join(visited),
                "selected_node": u,
                "distances": table_row,
            }
        )

    shortest_paths: dict[str, dict[str, Any]] = {}
    for n in nodes:
        if math.isinf(dist[n]):
            shortest_paths[n] = {"cost": None, "path": []}
            continue
        path = []
        curr: Optional[str] = n
        while curr is not None:
            path.append(curr)
            curr = prev[curr]
        path.reverse()
        shortest_paths[n] = {
            "cost": dist[n],
            "path": path,
            "next_hop": path[1] if len(path) > 1 else n,
        }

    return {
        "algorithm": "Dijkstra (Link-State)",
        "source": source,
        "directed": directed,
        "nodes": nodes,
        "steps": steps,
        "shortest_paths": shortest_paths,
    }


def compute_bellman_ford(
    edges: list[Any],
    source: str,
    directed: bool = False,
) -> dict[str, Any]:
    """Run Bellman-Ford distance-vector routing algorithm step by step."""
    if not edges:
        raise ValueError("edges cannot be empty.")

    nodes_set: set[str] = {source}
    dir_edges: list[tuple[str, str, float]] = []
    for edge in edges:
        u, v, w = _unpack_edge(edge)
        nodes_set.update([u, v])
        dir_edges.append((u, v, w))
        if not directed:
            dir_edges.append((v, u, w))

    nodes = sorted(nodes_set)
    dist: dict[str, float] = {n: math.inf for n in nodes}
    prev: dict[str, Optional[str]] = {n: None for n in nodes}
    dist[source] = 0.0

    iterations: list[dict[str, Any]] = [
        {
            "iteration": 0,
            "updates": [],
            "distances": {n: ("∞" if math.isinf(dist[n]) else dist[n]) for n in nodes},
        }
    ]

    for i in range(1, len(nodes)):
        updates: list[str] = []
        for u, v, w in dir_edges:
            if not math.isinf(dist[u]) and dist[u] + w < dist[v]:
                old = "∞" if math.isinf(dist[v]) else f"{dist[v]:g}"
                dist[v] = dist[u] + w
                prev[v] = u
                updates.append(f"{u}->{v}: D({v}) {old} -> {dist[v]:g}")
        iterations.append(
            {
                "iteration": i,
                "updates": updates,
                "distances": {n: ("∞" if math.isinf(dist[n]) else dist[n]) for n in nodes},
            }
        )
        if not updates:
            break

    # Negative cycle check
    has_negative_cycle = False
    for u, v, w in dir_edges:
        if not math.isinf(dist[u]) and dist[u] + w < dist[v]:
            has_negative_cycle = True
            break

    shortest_paths: dict[str, dict[str, Any]] = {}
    if not has_negative_cycle:
        for n in nodes:
            if math.isinf(dist[n]):
                shortest_paths[n] = {"cost": None, "path": []}
                continue
            path = []
            curr: Optional[str] = n
            seen: set[str] = set()
            while curr is not None and curr not in seen:
                seen.add(curr)
                path.append(curr)
                curr = prev[curr]
            path.reverse()
            shortest_paths[n] = {"cost": dist[n], "path": path}

    return {
        "algorithm": "Bellman-Ford (Distance Vector)",
        "source": source,
        "directed": directed,
        "nodes": nodes,
        "negative_cycle_detected": has_negative_cycle,
        "iterations": iterations,
        "shortest_paths": shortest_paths,
    }


def compute_throughput_bdp(
    bandwidth_bps: float,
    rtt_ms: float,
    packet_size_bits: float = 12000.0,
    window_size_packets: int = 1,
) -> dict[str, Any]:
    """Compute Bandwidth-Delay Product, sliding-window utilization, and effective throughput."""
    if bandwidth_bps <= 0 or rtt_ms < 0 or packet_size_bits <= 0 or window_size_packets < 1:
        raise ValueError("Invalid parameters: bandwidth > 0, rtt >= 0, packet_size > 0, window >= 1.")

    rtt_sec = rtt_ms / 1000.0
    bdp_bits = bandwidth_bps * rtt_sec
    bdp_bytes = bdp_bits / 8.0
    d_trans_sec = packet_size_bits / bandwidth_bps
    d_trans_ms = d_trans_sec * 1000.0

    denom = rtt_sec + d_trans_sec
    utilization = min(1.0, (window_size_packets * d_trans_sec) / denom) if denom > 0 else 1.0
    effective_bps = utilization * bandwidth_bps
    min_window_for_full_util = math.ceil(denom / d_trans_sec) if d_trans_sec > 0 else 1

    return {
        "inputs": {
            "bandwidth": _format_bps(bandwidth_bps),
            "rtt_ms": rtt_ms,
            "packet_size_bits": packet_size_bits,
            "window_size_packets": window_size_packets,
        },
        "bandwidth_delay_product_bits": bdp_bits,
        "bandwidth_delay_product_bytes": bdp_bytes,
        "transmission_delay_ms": round(d_trans_ms, 6),
        "utilization": round(utilization, 6),
        "utilization_percent": round(utilization * 100.0, 2),
        "effective_throughput_bps": effective_bps,
        "effective_throughput_formatted": _format_bps(effective_bps),
        "min_window_packets_for_100_percent": min_window_for_full_util,
    }


# ---------------------------------------------------------------------------
# LangChain Tool Wrappers
# ---------------------------------------------------------------------------

@tool
def calculate_cidr(cidr: str) -> str:
    """Calculate exact IPv4 CIDR subnetting details (network, broadcast, mask, host range, usable hosts).
    Use this whenever a student asks about IPv4 subnetting or CIDR notation like '192.168.10.0/26'.
    """
    try:
        return json.dumps(compute_cidr(cidr), indent=2)
    except Exception as exc:
        return json.dumps({"error": str(exc)})


@tool
def calculate_vlsm(base_cidr: str, host_requirements: list[int]) -> str:
    """Allocate VLSM subnets from a base CIDR network given a list of required hosts per subnet.
    Example: base_cidr='192.168.1.0/24', host_requirements=[60, 25, 10, 2].
    """
    try:
        return json.dumps(compute_vlsm(base_cidr, host_requirements), indent=2)
    except Exception as exc:
        return json.dumps({"error": str(exc)})


@tool
def calculate_delays(
    packet_size_bits: float,
    bandwidth_bps: float,
    distance_m: float,
    propagation_speed_mps: float = 2.0e8,
    processing_delay_ms: float = 0.0,
    queuing_delay_ms: float = 0.0,
    hops: int = 1,
) -> str:
    """Calculate exact transmission delay, propagation delay, nodal delay, and end-to-end delay.
    Convert MB/KB/bytes to bits and Mbps/Gbps to bps before calling.
    """
    try:
        return json.dumps(
            compute_delays(
                packet_size_bits=packet_size_bits,
                bandwidth_bps=bandwidth_bps,
                distance_m=distance_m,
                propagation_speed_mps=propagation_speed_mps,
                processing_delay_ms=processing_delay_ms,
                queuing_delay_ms=queuing_delay_ms,
                hops=hops,
            ),
            indent=2,
        )
    except Exception as exc:
        return json.dumps({"error": str(exc)})


@tool
def calculate_crc(data_bits: str, generator_bits: str, received_bits: Optional[str] = None) -> str:
    """Compute exact CRC remainder, transmitted frame, and optional verification on received_bits."""
    try:
        return json.dumps(compute_crc(data_bits, generator_bits, received_bits), indent=2)
    except Exception as exc:
        return json.dumps({"error": str(exc)})


@tool
def calculate_internet_checksum(hex_words: list[str]) -> str:
    """Compute the 16-bit one's complement Internet checksum over a list of 16-bit hex words (e.g. ['4500', '003c'])."""
    try:
        return json.dumps(compute_internet_checksum(hex_words), indent=2)
    except Exception as exc:
        return json.dumps({"error": str(exc)})


class WeightedEdge(BaseModel):
    u: str = Field(..., description="Source node label, e.g. 'u'")
    v: str = Field(..., description="Target node label, e.g. 'v'")
    weight: float = Field(..., description="Link cost / weight")


@tool
def run_dijkstra(edges: list[WeightedEdge], source: str, directed: bool = False) -> str:
    """Run Dijkstra's link-state shortest path algorithm step by step.
    Provide edges as a list of {u, v, weight} objects, e.g. [{"u": "u", "v": "v", "weight": 2}].
    """
    try:
        return json.dumps(compute_dijkstra(edges, source, directed), indent=2)
    except Exception as exc:
        return json.dumps({"error": str(exc)})


@tool
def run_bellman_ford(edges: list[WeightedEdge], source: str, directed: bool = False) -> str:
    """Run Bellman-Ford distance-vector routing algorithm step by step.
    Provide edges as a list of {u, v, weight} objects, e.g. [{"u": "x", "v": "y", "weight": 2}].
    """
    try:
        return json.dumps(compute_bellman_ford(edges, source, directed), indent=2)
    except Exception as exc:
        return json.dumps({"error": str(exc)})


@tool
def calculate_throughput_bdp(
    bandwidth_bps: float,
    rtt_ms: float,
    packet_size_bits: float = 12000.0,
    window_size_packets: int = 1,
) -> str:
    """Compute Bandwidth-Delay Product (BDP), Stop-and-Wait / Sliding-Window utilization, and effective throughput."""
    try:
        return json.dumps(
            compute_throughput_bdp(bandwidth_bps, rtt_ms, packet_size_bits, window_size_packets),
            indent=2,
        )
    except Exception as exc:
        return json.dumps({"error": str(exc)})


CALCULATOR_TOOLS = [
    calculate_cidr,
    calculate_vlsm,
    calculate_delays,
    calculate_crc,
    calculate_internet_checksum,
    run_dijkstra,
    run_bellman_ford,
    calculate_throughput_bdp,
]
