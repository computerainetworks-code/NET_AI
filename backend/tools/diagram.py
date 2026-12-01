"""Stateless diagram generator tool for Net.ai.

Renders Graphviz DOT, Mermaid, topology, TCP handshake, packet header, and routing table
diagrams to transient /tmp PNGs and uploads them to Supabase Storage (`netai-media`).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont
from langchain_core.tools import tool

from config import settings
from services.supabase_client import upload_file_to_storage


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _render_dot_to_png(dot_source: str, output_png: Path) -> None:
    dot_bin = shutil.which("dot")
    if not dot_bin:
        raise RuntimeError("Graphviz 'dot' binary not found on PATH.")
    output_png.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [dot_bin, "-Tpng", "-Gdpi=180", "-o", str(output_png)],
        input=dot_source,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0 or not output_png.exists():
        raise RuntimeError(f"Graphviz rendering failed: {proc.stderr.strip()}")


def _mermaid_to_dot(mermaid_source: str) -> str:
    lines = [ln.strip() for ln in mermaid_source.splitlines() if ln.strip() and not ln.strip().startswith("%%")]
    rankdir = "TB"
    is_directed = True
    body_lines: list[str] = []

    for ln in lines:
        low = ln.lower()
        if low.startswith("graph ") or low.startswith("flowchart "):
            parts = ln.split()
            if len(parts) >= 2:
                d = parts[1].upper()
                if d in ("LR", "RL", "TB", "TD", "BT"):
                    rankdir = "TB" if d == "TD" else d
            continue
        if low.startswith("sequencediagram"):
            continue

        edge_match = re.match(
            r'^([A-Za-z0-9_]+)(?:\[(.*?)\]|\((.*?)\))?\s*(-->|---|-\.->|==>)\s*(?:\|(.*?)\|)?\s*([A-Za-z0-9_]+)(?:\[(.*?)\]|\((.*?)\))?;?$',
            ln,
        )
        if edge_match:
            u, u_lbl1, u_lbl2, arrow, elabel, v, v_lbl1, v_lbl2 = edge_match.groups()
            u_lbl = u_lbl1 or u_lbl2
            v_lbl = v_lbl1 or v_lbl2
            if u_lbl:
                body_lines.append(f'  "{u}" [label="{u_lbl}"];')
            if v_lbl:
                body_lines.append(f'  "{v}" [label="{v_lbl}"];')
            if arrow == "---":
                is_directed = False
            style = ' style=dashed,' if "-." in arrow else ""
            lbl_attr = f' label="{elabel}",' if elabel else ""
            op = "->" if is_directed else "--"
            attrs = f" [{style}{lbl_attr}".rstrip(",") + "]" if (style or lbl_attr) else ""
            body_lines.append(f'  "{u}" {op} "{v}"{attrs};')
            continue

        node_match = re.match(r'^([A-Za-z0-9_]+)\[(.*?)\];?$', ln)
        if node_match:
            nid, nlbl = node_match.groups()
            body_lines.append(f'  "{nid}" [label="{nlbl}"];')

    graph_kw = "digraph" if is_directed else "graph"
    return (
        f"{graph_kw} NetDiagram {{\n"
        f"  rankdir={rankdir};\n"
        f'  bgcolor="#FFFFFF";\n'
        f'  node [shape=box, style="rounded,filled", fillcolor="#E8F0FE", color="#1A73E8", fontname="DejaVu Sans", fontsize=12];\n'
        f'  edge [color="#3C4043", fontname="DejaVu Sans", fontsize=10];\n'
        + "\n".join(body_lines)
        + "\n}\n"
    )


def _render_sequence_png(title: str, actors: list[str], messages: list[dict[str, str]], output_png: Path) -> None:
    if len(actors) < 2:
        actors = ["Client", "Server"]
    width = max(900, 260 * len(actors))
    row_h = 82
    top_margin = 120
    bottom_margin = 60
    height = top_margin + max(3, len(messages)) * row_h + bottom_margin

    img = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(img)
    font_title = _load_font(24, bold=True)
    font_actor = _load_font(18, bold=True)
    font_msg = _load_font(16, bold=False)

    draw.text((40, 24), title, fill="#1F2937", font=font_title)

    x_positions: dict[str, int] = {}
    spacing = (width - 240) // max(1, len(actors) - 1)
    for idx, actor in enumerate(actors):
        cx = 120 + idx * spacing
        x_positions[actor] = cx
        box_w, box_h = 160, 44
        draw.rounded_rectangle(
            [cx - box_w // 2, 68, cx + box_w // 2, 68 + box_h],
            radius=8,
            fill="#E8F0FE",
            outline="#1A73E8",
            width=2,
        )
        bbox = draw.textbbox((0, 0), actor, font=font_actor)
        tw = bbox[2] - bbox[0]
        draw.text((cx - tw // 2, 79), actor, fill="#1E3A8A", font=font_actor)
        for y in range(118, height - 30, 14):
            draw.line([(cx, y), (cx, min(y + 8, height - 30))], fill="#9CA3AF", width=2)

    for i, msg in enumerate(messages):
        src = msg.get("from", actors[0])
        dst = msg.get("to", actors[-1])
        label = msg.get("label", "")
        note = msg.get("note", "")
        x1 = x_positions.get(src, 120)
        x2 = x_positions.get(dst, width - 120)
        y1 = top_margin + i * row_h + 24
        y2 = y1 + 28

        color = "#0F766E" if x1 < x2 else "#B45309"
        draw.line([(x1, y1), (x2, y2)], fill=color, width=3)
        dir_sign = -1 if x2 > x1 else 1
        draw.polygon([(x2, y2), (x2 + dir_sign * 14, y2 - 7), (x2 + dir_sign * 14, y2 + 7)], fill=color)
        mid_x = (x1 + x2) // 2
        mid_y = (y1 + y2) // 2 - 24
        full_label = f"{label} ({note})" if note else label
        bbox = draw.textbbox((0, 0), full_label, font=font_msg)
        tw = bbox[2] - bbox[0]
        draw.rectangle([mid_x - tw // 2 - 6, mid_y - 2, mid_x + tw // 2 + 6, mid_y + 22], fill="#FFFFFF")
        draw.text((mid_x - tw // 2, mid_y), full_label, fill="#111827", font=font_msg)

    output_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_png)


def _render_packet_header_png(title: str, rows: list[list[dict[str, Any]]], output_png: Path) -> None:
    width = 1040
    left_pad = 60
    grid_w = width - 120
    row_h = 68
    top_pad = 100
    height = top_pad + len(rows) * row_h + 50

    img = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(img)
    font_title = _load_font(22, bold=True)
    font_bit = _load_font(12, bold=True)
    font_field = _load_font(15, bold=True)

    draw.text((left_pad, 22), title, fill="#111827", font=font_title)
    for b in range(0, 33, 4):
        bx = left_pad + int((b / 32.0) * grid_w)
        draw.text((bx - 6, 68), str(b), fill="#4B5563", font=font_bit)

    palette = ["#DBEAFE", "#D1FAE5", "#FEF3C7", "#FCE7F3", "#EDE9FE", "#E0F2FE"]
    for r_idx, row in enumerate(rows):
        y0 = top_pad + r_idx * row_h
        y1 = y0 + row_h
        bit_cursor = 0
        for f_idx, field in enumerate(row):
            bits = int(field.get("bits", 8))
            name = str(field.get("name", ""))
            x0 = left_pad + int((bit_cursor / 32.0) * grid_w)
            x1 = left_pad + int(((bit_cursor + bits) / 32.0) * grid_w)
            fill = palette[(r_idx + f_idx) % len(palette)]
            draw.rectangle([x0, y0, x1, y1], fill=fill, outline="#1F2937", width=2)
            bbox = draw.textbbox((0, 0), name, font=font_field)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
            draw.text((x0 + (x1 - x0 - tw) // 2, y0 + (row_h - th) // 2), name, fill="#111827", font=font_field)
            bit_cursor += bits

    output_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_png)


def _render_routing_table_png(title: str, headers: list[str], rows: list[list[str]], output_png: Path) -> None:
    col_w = 210
    width = max(720, 60 + col_w * len(headers))
    row_h = 46
    top_pad = 85
    height = top_pad + (len(rows) + 1) * row_h + 40

    img = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(img)
    font_title = _load_font(22, bold=True)
    font_hdr = _load_font(15, bold=True)
    font_cell = _load_font(15, bold=False)

    draw.text((30, 24), title, fill="#111827", font=font_title)
    for c_idx, hdr in enumerate(headers):
        x0 = 30 + c_idx * col_w
        x1 = x0 + col_w
        draw.rectangle([x0, top_pad, x1, top_pad + row_h], fill="#1E3A8A", outline="#1F2937", width=1)
        draw.text((x0 + 12, top_pad + 13), str(hdr), fill="#FFFFFF", font=font_hdr)

    for r_idx, r in enumerate(rows):
        y0 = top_pad + (r_idx + 1) * row_h
        bg = "#F8FAFC" if r_idx % 2 == 0 else "#FFFFFF"
        for c_idx in range(len(headers)):
            x0 = 30 + c_idx * col_w
            x1 = x0 + col_w
            val = str(r[c_idx]) if c_idx < len(r) else ""
            draw.rectangle([x0, y0, x1, y0 + row_h], fill=bg, outline="#CBD5E1", width=1)
            draw.text((x0 + 12, y0 + 13), val, fill="#0F172A", font=font_cell)

    output_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_png)


def render_diagram_asset(
    diagram_type: str,
    title: str = "Network Diagram",
    spec: Optional[dict[str, Any]] = None,
    dot_or_mermaid: Optional[str] = None,
    upload_to_cloud: bool = True,
) -> dict[str, Any]:
    """Render a diagram PNG to ephemeral /tmp and upload to Supabase Storage."""
    spec = spec or {}
    diagram_id = uuid.uuid4().hex[:12]
    filename = f"diagram_{diagram_id}.png"
    dtype = diagram_type.strip().lower()

    with tempfile.TemporaryDirectory(prefix="netai_diag_") as tmpdir:
        output_png = Path(tmpdir) / filename

        if dtype == "graphviz":
            if not dot_or_mermaid:
                raise ValueError("dot_or_mermaid DOT source is required for diagram_type='graphviz'.")
            _render_dot_to_png(dot_or_mermaid, output_png)
            source_used = dot_or_mermaid

        elif dtype == "mermaid":
            if not dot_or_mermaid:
                raise ValueError("dot_or_mermaid Mermaid source is required for diagram_type='mermaid'.")
            dot_src = _mermaid_to_dot(dot_or_mermaid)
            _render_dot_to_png(dot_src, output_png)
            source_used = dot_src

        elif dtype == "topology":
            nodes = spec.get("nodes", ["R1", "R2", "R3", "R4"])
            edges = spec.get("edges", [["R1", "R2", "2"], ["R2", "R3", "3"], ["R1", "R4", "5"], ["R4", "R3", "1"]])
            directed = bool(spec.get("directed", False))
            kw = "digraph" if directed else "graph"
            op = "->" if directed else "--"
            lines = [
                f"{kw} Topology {{",
                "  rankdir=LR;",
                '  bgcolor="#FFFFFF";',
                f'  labelloc="t"; label="{title}"; fontsize=16; fontname="DejaVu Sans";',
                '  node [shape=circle, style=filled, fillcolor="#DBEAFE", color="#1D4ED8", fontname="DejaVu Sans", fontsize=12, width=0.7];',
                '  edge [color="#334155", fontname="DejaVu Sans", fontsize=11];',
            ]
            for n in nodes:
                lines.append(f'  "{n}";')
            for e in edges:
                u, v = str(e[0]), str(e[1])
                lbl = str(e[2]) if len(e) > 2 else ""
                attr = f' [label=" {lbl} "]' if lbl else ""
                lines.append(f'  "{u}" {op} "{v}"{attr};')
            lines.append("}")
            source_used = "\n".join(lines)
            _render_dot_to_png(source_used, output_png)

        elif dtype in ("tcp_handshake", "sequence"):
            actors = spec.get("actors", ["Client", "Server"])
            messages = spec.get(
                "messages",
                [
                    {"from": "Client", "to": "Server", "label": "SYN", "note": "seq=x"},
                    {"from": "Server", "to": "Client", "label": "SYN-ACK", "note": "seq=y, ack=x+1"},
                    {"from": "Client", "to": "Server", "label": "ACK", "note": "seq=x+1, ack=y+1"},
                ],
            )
            _render_sequence_png(title, actors, messages, output_png)
            source_used = json.dumps({"actors": actors, "messages": messages})

        elif dtype == "packet_header":
            protocol = str(spec.get("protocol", "TCP")).upper()
            if "rows" in spec:
                rows = spec["rows"]
            elif protocol == "UDP":
                rows = [
                    [{"name": "Source Port", "bits": 16}, {"name": "Destination Port", "bits": 16}],
                    [{"name": "Length", "bits": 16}, {"name": "Checksum", "bits": 16}],
                    [{"name": "Application Payload (Variable)", "bits": 32}],
                ]
            elif protocol == "IPV4":
                rows = [
                    [
                        {"name": "Ver", "bits": 4},
                        {"name": "IHL", "bits": 4},
                        {"name": "TOS", "bits": 8},
                        {"name": "Total Length", "bits": 16},
                    ],
                    [
                        {"name": "Identification", "bits": 16},
                        {"name": "Flags", "bits": 3},
                        {"name": "Fragment Offset", "bits": 13},
                    ],
                    [
                        {"name": "TTL", "bits": 8},
                        {"name": "Protocol", "bits": 8},
                        {"name": "Header Checksum", "bits": 16},
                    ],
                    [{"name": "Source IP Address", "bits": 32}],
                    [{"name": "Destination IP Address", "bits": 32}],
                ]
            else:
                rows = [
                    [{"name": "Source Port", "bits": 16}, {"name": "Destination Port", "bits": 16}],
                    [{"name": "Sequence Number", "bits": 32}],
                    [{"name": "Acknowledgment Number", "bits": 32}],
                    [
                        {"name": "Offset", "bits": 4},
                        {"name": "Res", "bits": 4},
                        {"name": "Flags (SYN/ACK/FIN)", "bits": 8},
                        {"name": "Receive Window", "bits": 16},
                    ],
                    [{"name": "Checksum", "bits": 16}, {"name": "Urgent Pointer", "bits": 16}],
                ]
            _render_packet_header_png(title, rows, output_png)
            source_used = json.dumps({"protocol": protocol, "rows": rows})

        elif dtype == "routing_table":
            headers = spec.get("headers", ["Destination Prefix", "Next Hop", "Interface", "Metric"])
            rows = spec.get(
                "rows",
                [
                    ["192.168.1.0/24", "Direct", "eth0", "0"],
                    ["10.0.0.0/8", "192.168.1.1", "eth0", "10"],
                    ["0.0.0.0/0", "192.168.1.254", "eth1", "1"],
                ],
            )
            _render_routing_table_png(title, headers, rows, output_png)
            source_used = json.dumps({"headers": headers, "rows": rows})

        else:
            raise ValueError(
                f"Unsupported diagram_type '{diagram_type}'. Use topology, tcp_handshake, packet_header, routing_table, graphviz, or mermaid."
            )

        png_bytes = output_png.read_bytes()
        if upload_to_cloud and settings.supabase_configured:
            image_url = upload_file_to_storage(
                local_path=output_png,
                storage_path=f"diagrams/{filename}",
                content_type="image/png",
            )
        else:
            # Local test fallback inside system temp dir (never relies on persistent app disk)
            tmp_out = Path(tempfile.gettempdir()) / filename
            tmp_out.write_bytes(png_bytes)
            image_url = str(tmp_out)

    return {
        "diagram_type": dtype,
        "title": title,
        "filename": filename,
        "image_url": image_url,
        "byte_size": len(png_bytes),
        "spec_used": source_used,
    }


@tool
def generate_diagram(
    diagram_type: str,
    title: str = "Network Diagram",
    spec_json: str = "{}",
    dot_or_mermaid: str = "",
) -> str:
    """Generate and render a Computer Networks diagram as a PNG image URL stored in cloud storage.

    diagram_type options:
    - 'topology': spec_json like '{"nodes":["u","v","w"],"edges":[["u","v",2],["v","w",5]]}'
    - 'tcp_handshake': spec_json like '{"actors":["Client","Server"],"messages":[{"from":"Client","to":"Server","label":"SYN","note":"seq=100"}]}'
    - 'packet_header': spec_json like '{"protocol":"TCP"}' or '{"protocol":"IPv4"}' or '{"protocol":"UDP"}'
    - 'routing_table': spec_json like '{"headers":["Prefix","Next Hop","Metric"],"rows":[["10.0.0.0/24","R2","2"]]}'
    - 'graphviz': supply DOT code in dot_or_mermaid
    - 'mermaid': supply Mermaid code in dot_or_mermaid
    """
    try:
        spec = json.loads(spec_json) if spec_json.strip() else {}
        result = render_diagram_asset(
            diagram_type=diagram_type,
            title=title,
            spec=spec,
            dot_or_mermaid=dot_or_mermaid or None,
        )
        return json.dumps(result, indent=2)
    except Exception as exc:
        return json.dumps({"error": str(exc)})


DIAGRAM_TOOLS = [generate_diagram]
