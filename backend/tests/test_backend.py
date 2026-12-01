"""Unit and cloud-resilience tests for Net.ai backend."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest
from fastapi import HTTPException

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from agent import select_gemini_model
from config import settings
from ingest import chunk_text
from services.quota import (
    GeminiBusyError,
    call_with_backoff,
    enforce_rate_limit,
    get_cached_response,
    set_cached_response,
)
from tools.calculator import (
    compute_bellman_ford,
    compute_cidr,
    compute_crc,
    compute_delays,
    compute_dijkstra,
    compute_internet_checksum,
    compute_throughput_bdp,
    compute_vlsm,
)
from tools.diagram import render_diagram_asset
from tools.video import VideoScene, VideoScript, render_video_from_script


def test_cidr_subnetting() -> None:
    res = compute_cidr("192.168.10.0/26")
    assert res["network_address"] == "192.168.10.0"
    assert res["broadcast_address"] == "192.168.10.63"
    assert res["subnet_mask"] == "255.255.255.192"
    assert res["usable_hosts"] == 62


def test_vlsm_allocation() -> None:
    res = compute_vlsm("192.168.1.0/24", [60, 25, 10, 2])
    allocs = res["allocations_largest_first"]
    assert [a["prefix_length"] for a in allocs] == [26, 27, 28, 30]


def test_delays_calculation() -> None:
    res = compute_delays(12000, 10_000_000, 200_000, 2.0e8)
    assert res["transmission_delay_ms"] == 1.2
    assert res["propagation_delay_ms"] == 1.0
    assert res["total_end_to_end_delay_ms"] == 2.2


def test_crc_and_internet_checksum() -> None:
    res = compute_crc("101110", "1001", received_bits="101110011")
    assert res["crc_remainder"] == "011"
    assert res["error_detected"] is False
    ck = compute_internet_checksum(["4500", "003c", "1c46", "4000", "4006"])
    assert ck["verification_sum_hex"] == "0xFFFF"


def test_dijkstra_and_bellman_ford() -> None:
    edges = [["u", "v", 2], ["u", "w", 5], ["v", "w", 1], ["v", "x", 3], ["w", "x", 2]]
    d_res = compute_dijkstra(edges, source="u")
    bf_res = compute_bellman_ford(edges, source="u")
    assert d_res["shortest_paths"]["x"]["cost"] == 5.0
    assert bf_res["shortest_paths"]["x"]["cost"] == 5.0


def test_throughput_bdp() -> None:
    res = compute_throughput_bdp(100_000_000, 20.0, 12000.0, 1)
    assert res["bandwidth_delay_product_bits"] == 2_000_000.0
    assert res["min_window_packets_for_100_percent"] == 168


def test_ephemeral_diagram_renderers() -> None:
    for dtype, spec, raw in [
        ("topology", {"nodes": ["u", "v"], "edges": [["u", "v", 2]]}, None),
        ("tcp_handshake", None, None),
        ("packet_header", {"protocol": "IPv4"}, None),
        ("routing_table", None, None),
        ("mermaid", None, "graph LR\nA[Host] -->|SYN| B[Server]\n"),
    ]:
        res = render_diagram_asset(dtype, title="Test", spec=spec, dot_or_mermaid=raw, upload_to_cloud=False)
        p = Path(res["image_url"])
        assert p.exists()
        p.unlink(missing_ok=True)


def test_ephemeral_video_pipeline() -> None:
    script = VideoScript(
        topic="TCP Sliding Window",
        video_title="TCP Sliding Window Demo",
        language="en",
        scenes=[
            VideoScene(
                scene_index=1,
                title="Sliding Window",
                narration="A sliding window allows multiple unacknowledged packets in flight.",
                visual_type="sliding_window",
                visual_caption="U = W*(L/R)/(RTT + L/R)",
                bullet_points=["High utilization"],
            )
        ],
    )
    with tempfile.TemporaryDirectory() as tmpdir:
        out_mp4 = Path(tmpdir) / "test.mp4"
        dur, timeline = render_video_from_script(script, out_mp4)
        assert out_mp4.exists()
        assert dur > 0
        assert len(timeline) == 1


def test_per_user_rate_limit() -> None:
    uid = "test-user-rate-limit-1"
    enforce_rate_limit(uid, endpoint="chat", limit_per_minute=2)
    enforce_rate_limit(uid, endpoint="chat", limit_per_minute=2)
    with pytest.raises(HTTPException) as exc_info:
        enforce_rate_limit(uid, endpoint="chat", limit_per_minute=2)
    assert exc_info.value.status_code == 429


def test_response_cache_hit() -> None:
    set_cached_response(
        query="What is a TCP 3-way handshake?",
        language="en",
        model_used="gemini-2.5-flash-lite",
        answer="SYN, SYN-ACK, ACK.",
        sources=[{"source": "Kurose_Ross.pdf", "page": 252}],
        image_urls=[],
    )
    hit = get_cached_response("  what is a tcp 3-way handshake? ", "en")
    assert hit is not None
    assert hit["cached"] is True
    assert "SYN" in hit["answer"]


def test_exponential_backoff_on_429() -> None:
    attempts = {"count": 0}

    def flaky_call() -> str:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise RuntimeError("HTTP 429 ResourceExhausted")
        return "recovered"

    assert call_with_backoff(flaky_call, max_retries=3, base_delay=0.01) == "recovered"
    assert attempts["count"] == 3

    def always_429() -> str:
        raise RuntimeError("503 Service Unavailable")

    with pytest.raises(GeminiBusyError):
        call_with_backoff(always_429, max_retries=1, base_delay=0.01)


def test_dual_model_routing() -> None:
    assert select_gemini_model("What is DNS?") == settings.gemini_fast_model
    assert select_gemini_model("Run Dijkstra step by step on this graph") == settings.gemini_strong_model


def test_chunk_text_overlap() -> None:
    sample = " ".join(f"word{i}" for i in range(400))
    chunks = chunk_text(sample, chunk_size=300, overlap=60)
    assert len(chunks) > 2
    assert all(len(c) <= 300 for c in chunks)
