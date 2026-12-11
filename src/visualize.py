"""visualize.py — render a CVRPTW-TW solution as a standalone SVG (stdlib only).

Three panels per figure, in the spirit of the classic CVRPTW illustrations:

  1. route map      — depot, customers, one poly-line per vehicle
  2. timeline       — per-vehicle Gantt row with every time window, arrivals, waiting
  3. node-arc graph — circular layout with the chosen arcs highlighted

Two things the reference illustrations do not show are included because they are the point
of this repo: every customer may have 1-3 windows (all of them are drawn, the used one is
outlined), and the route-duration balance spread is displayed against its hard cap.

No third-party libraries: the SVG is assembled as text and validated by parsing it.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from baseline import baseline
from ea import ea
from model import fleet_bounds, load_instance, route_eval, schedule

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = ROOT / "visualisation"

PALETTE = ("#2A7F6F", "#D98B3A", "#5B6FB5", "#A6543F",
           "#7A6BA8", "#4C8C2B", "#B0457A", "#3C7A9E")
INK = "#1F2B33"
MUTED = "#64727B"
BORDER = "#D8DFE3"
PANEL = "#FFFFFF"
BACKDROP = "#F4F6F7"

WIDTH, HEIGHT = 1600, 1080


# ---------------------------------------------------------------- primitives
def _esc(value):
    return escape(str(value), {'"': "&quot;"})


def _clock(minutes):
    total = int(round(minutes))
    return f"{total // 60:02d}:{total % 60:02d}"


def _text(x, y, value, size=12, fill=INK, weight="400", anchor="start", opacity=None):
    extra = f' opacity="{opacity}"' if opacity is not None else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}" text-anchor="{anchor}"{extra}>{_esc(value)}</text>')


def _rect(x, y, w, h, fill="none", stroke="none", width=1.0, opacity=None, radius=0):
    extra = f' opacity="{opacity}"' if opacity is not None else ""
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{max(h, 0):.1f}" '
            f'rx="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"{extra}/>')


def _line(x1, y1, x2, y2, stroke=INK, width=1.0, opacity=None, dash=None):
    extra = f' opacity="{opacity}"' if opacity is not None else ""
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{stroke}" stroke-width="{width}"{dash_attr}{extra}/>')


def _circle(x, y, r, fill=PANEL, stroke=INK, width=1.4, classes=None, opacity=None):
    extra = f' class="{classes}"' if classes else ""
    extra += f' opacity="{opacity}"' if opacity is not None else ""
    return (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{width}"{extra}/>')


def _polyline(points, stroke=INK, width=2.0, opacity=None, classes=None):
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    extra = f' class="{classes}"' if classes else ""
    extra += f' opacity="{opacity}"' if opacity is not None else ""
    return (f'<polyline points="{path}" fill="none" stroke="{stroke}" '
            f'stroke-width="{width}" stroke-linejoin="round"{extra}/>')


def _arrowhead(tail, head, color, size=6.0):
    """Small triangle at the midpoint of a segment, pointing from tail to head."""
    (x1, y1), (x2, y2) = tail, head
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    angle = math.atan2(y2 - y1, x2 - x1)
    back = math.pi - math.radians(28)
    p1 = (mx + size * math.cos(angle + back), my + size * math.sin(angle + back))
    p2 = (mx + size * math.cos(angle - back), my + size * math.sin(angle - back))
    return (f'<path d="M {mx:.1f} {my:.1f} L {p1[0]:.1f} {p1[1]:.1f} '
            f'L {p2[0]:.1f} {p2[1]:.1f} Z" fill="{color}"/>')


# ---------------------------------------------------------------- geometry
def _coords(inst):
    coords = {0: (inst["depot"]["x"], inst["depot"]["y"])}
    for customer in inst["customers"]:
        coords[customer["id"]] = (customer["x"], customer["y"])
    return coords


def _linear(domain_min, domain_max, out_min, out_max):
    span = domain_max - domain_min if domain_max > domain_min else 1.0

    def project(value):
        return out_min + (value - domain_min) / span * (out_max - out_min)

    return project


# ---------------------------------------------------------------- panel 1
def _panel_map(inst, routes, box, compact):
    x, y, w, h = box
    out = [_rect(x, y, w, h, fill=PANEL, stroke=BORDER, radius=10),
           _text(x + 18, y + 28, "1. Route map", size=17, weight="600")]

    coords = _coords(inst)
    nodes = [coords[0]] + [coords[c["id"]] for c in inst["customers"]]
    xs = [p[0] for p in nodes]
    ys = [p[1] for p in nodes]
    pad = 30
    bottom_pad = 38 + 18 * len(routes)                   # keep clear of the legend
    px = _linear(min(xs), max(xs), x + pad, x + w - pad)
    py = _linear(min(ys), max(ys), y + h - bottom_pad, y + 54)   # flip y: north is up

    def project(node_id):
        cx, cy = coords[node_id]
        return px(cx), py(cy)

    route_of = {cid: index for index, route in enumerate(routes) for cid in route}
    node_r = 7.5 if compact else 11.0

    for index, route in enumerate(routes):
        color = PALETTE[index % len(PALETTE)]
        points = [project(0)] + [project(cid) for cid in route] + [project(0)]
        out.append(_polyline(points, stroke=color, width=2.0, opacity=0.9,
                             classes="route-line-map"))
        for tail, head in zip(points, points[1:]):
            out.append(_arrowhead(tail, head, color, size=5.5 if compact else 6.5))

    for customer in inst["customers"]:
        cid = customer["id"]
        cx, cy = project(cid)
        color = PALETTE[route_of.get(cid, 0) % len(PALETTE)] if cid in route_of else MUTED
        out.append(_circle(cx, cy, node_r, fill=PANEL, stroke=color, width=2.0,
                           classes="node-map"))
        out.append(_text(cx, cy + (2.6 if compact else 3.6), cid,
                         size=7.5 if compact else 10, weight="600", fill=INK, anchor="middle"))

    dx, dy = project(0)
    out.append(_rect(dx - 8, dy - 8, 16, 16, fill=INK, stroke=INK, radius=2))
    out.append(_text(dx, dy - 13, "depot", size=10, fill=MUTED, anchor="middle"))

    # legend
    legend_y = y + h - 16 - 18 * len(routes)
    for index, route in enumerate(routes):
        color = PALETTE[index % len(PALETTE)]
        ly = legend_y + index * 18
        out.append(_line(x + 20, ly - 4, x + 46, ly - 4, stroke=color, width=2.6))
        out.append(_text(x + 54, ly, f"Vehicle {index + 1} — {len(route)} stops",
                         size=11.5, fill=INK))
    return "".join(out)


# ---------------------------------------------------------------- panel 2
def _panel_timeline(inst, routes, schedules, box, compact):
    x, y, w, h = box
    out = [_rect(x, y, w, h, fill=PANEL, stroke=BORDER, radius=10),
           _text(x + 18, y + 28, "2. Timeline per vehicle (multi time windows)",
                 size=17, weight="600")]

    depot_open, depot_close = inst["depot"]["tw"][0]
    label_w = 78
    right_w = 92 if not compact else 76
    plot_x = x + label_w
    plot_w = w - label_w - right_w
    project = _linear(depot_open, depot_close, plot_x, plot_x + plot_w)

    plot_top = y + 48
    plot_bottom = y + h - 78
    rows = len(routes)
    row_h = min((plot_bottom - plot_top) / rows, 86)
    used = row_h * rows
    start = plot_top + ((plot_bottom - plot_top) - used) / 2

    # hour grid
    tick = math.ceil(depot_open / 60) * 60
    while tick <= depot_close:
        tx = project(tick)
        out.append(_line(tx, plot_top, tx, plot_bottom, stroke=BORDER, width=0.8, opacity=0.9))
        out.append(_text(tx, plot_bottom + 15, _clock(tick), size=10.5, fill=MUTED,
                         anchor="middle"))
        tick += 60

    font = 9.5 if compact else 11

    for index, (route, sched) in enumerate(zip(routes, schedules)):
        color = PALETTE[index % len(PALETTE)]
        top = start + index * row_h
        mid = top + row_h / 2
        band_top = top + row_h * 0.16
        band_h = row_h * 0.46

        out.append(_line(plot_x, mid, plot_x + plot_w, mid, stroke=BORDER, width=0.8))
        out.append(_text(x + 16, mid + 4, f"Vehicle {index + 1}", size=font, weight="600"))
        out.append(_text(x + w - 14, mid + 4, f"{sched['duration']} min",
                         size=font, fill=MUTED, anchor="end"))

        previous_end = sched["depart"]
        for stop in sched["stops"]:
            time = project(stop["arrival"])
            # every window of this customer, the used one outlined
            for window_index, (opening, latest) in enumerate(_customer_windows(inst, stop["id"])):
                wx1, wx2 = project(opening), project(latest)
                used_window = window_index == stop["window_index"]
                out.append(_rect(wx1, band_top, wx2 - wx1, band_h,
                                 fill=color, stroke=color if used_window else "none",
                                 width=1.1 if used_window else 0,
                                 opacity=0.20 if used_window else 0.10, radius=2))
            if stop["wait"] > 0:
                out.append(_line(project(stop["arrival"]), mid,
                                 project(stop["service_start"]), mid,
                                 stroke=color, width=1.4, dash="3 2", opacity=0.9))
            start_x = project(stop["service_start"])
            end_x = project(stop["service_end"])
            out.append(_rect(start_x, mid - row_h * 0.11, max(end_x - start_x, 2.0),
                             row_h * 0.22, fill=color, stroke="none", radius=1.5))
            out.append(_line(time, band_top, time, band_top + band_h,
                             stroke=INK, width=1.6, opacity=0.85))
            if not compact:
                out.append(_text(time, band_top + band_h + 11, stop["id"], size=9,
                                 fill=INK, anchor="middle"))
                if stop["leg"]:
                    previous_x = project(previous_end)
                    if abs(time - previous_x) > 30:
                        out.append(_text((previous_x + time) / 2, band_top - 5,
                                         f"travel {stop['leg']}", size=8,
                                         fill=MUTED, anchor="middle"))
            previous_end = stop["service_end"]

        return_x = project(sched["return_time"])
        previous_x = previous_end_x(inst, project, sched)
        out.append(_line(previous_x, mid, return_x, mid,
                         stroke=color, width=1.4, dash="4 2", opacity=0.85))
        if not compact and return_x - previous_x > 30:
            out.append(_text((previous_x + return_x) / 2, band_top - 5,
                             f"return {sched['return_leg']}",
                             size=8, fill=MUTED, anchor="middle"))

    _balance_strip(inst, schedules, out, plot_x, plot_w, y + h - 46, compact)
    return "".join(out)


def _customer_windows(inst, cid):
    return inst["customers"][cid - 1]["tw"]


def previous_end_x(inst, project, sched):
    if not sched["stops"]:
        return project(sched["depart"])
    return project(sched["stops"][-1]["service_end"])


def _balance_strip(inst, schedules, out, x, w, y, compact):
    """Durations against the hard cap: all routes must fall inside [min, min + cap]."""
    durations = [s["duration"] for s in schedules]
    low, high = min(durations), max(durations)
    cap = inst["balance_max_min"]
    spread = high - low
    project = _linear(low - cap * 0.35, high + cap * 0.35, x, x + w)
    height = 20

    out.append(_rect(project(low), y, max(project(low + cap) - project(low), 3), height,
                     fill="#2A7F6F", stroke="#2A7F6F", width=1.0, opacity=0.12, radius=3))
    out.append(_line(project(low + cap), y - 3, project(low + cap), y + height + 3,
                     stroke="#2A7F6F", width=1.2, dash="3 2"))
    for index, duration in enumerate(durations):
        color = PALETTE[index % len(PALETTE)]
        dx = project(duration)
        out.append(_line(dx, y - 2, dx, y + height + 2, stroke=color, width=2.6))
    verdict = "within cap" if spread <= cap else "VIOLATES cap"
    out.append(_text(x, y - 6, f"balance: spread {spread} min {verdict} (cap {cap})",
                     size=10.5, fill="#2A7F6F" if spread <= cap else "#A6543F", weight="600"))


# ---------------------------------------------------------------- panel 3
def _panel_graph(inst, routes, box, compact):
    x, y, w, h = box
    out = [_rect(x, y, w, h, fill=PANEL, stroke=BORDER, radius=10),
           _text(x + 18, y + 28, "3. Node-arc graph", size=17, weight="600")]

    cx = x + w / 2
    cy = y + h / 2 + 6
    radius = min(w, h) * 0.33
    coords = _coords(inst)

    ordered = [(index, cid) for index, route in enumerate(routes) for cid in route]
    positions = {}
    for slot, (route_index, cid) in enumerate(ordered):
        angle = -math.pi / 2 + 2 * math.pi * slot / max(len(ordered), 1)
        positions[cid] = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))

    def project(node_id):
        return positions[node_id] if node_id else (cx, cy)

    # possible arcs only when they stay readable
    if not compact and len(ordered) <= 12:
        ids = [cid for _, cid in ordered]
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                p, q = project(ids[i]), project(ids[j])
                out.append(_line(p[0], p[1], q[0], q[1], stroke="#C9D3D9",
                                 width=0.7, opacity=0.7))

    for index, route in enumerate(routes):
        color = PALETTE[index % len(PALETTE)]
        points = [project(0)] + [project(cid) for cid in route] + [project(0)]
        out.append(_polyline(points, stroke=color, width=2.2, opacity=0.95,
                             classes="route-line-graph"))
        for tail, head in zip(points, points[1:]):
            out.append(_arrowhead(tail, head, color, size=6.0))

    node_r = 8.0 if compact else 12.0
    show_windows = not compact and len(ordered) <= 8
    for customer in inst["customers"]:
        cid = customer["id"]
        px, py = project(cid)
        out.append(_circle(px, py, node_r, fill=PANEL, stroke="#3C7A9E", width=2.0,
                           classes="node-graph"))
        out.append(_text(px, py + 3.2, cid, size=8 if compact else 10.5,
                         weight="600", anchor="middle"))
        if not compact:
            out.append(_text(px, py + node_r + 11, f"d={customer['demand']}",
                             size=8, fill=MUTED, anchor="middle"))
        if show_windows:
            windows = " ".join(f"[{o},{l}]" for o, l in customer["tw"])
            out.append(_text(px, py + node_r + 21, windows, size=7, fill=MUTED,
                             anchor="middle"))

    out.append(_circle(cx, cy, 13 if not compact else 10, fill="#D98B3A",
                       stroke="#A5692B", width=1.6))
    out.append(_text(cx, cy + 3.6, "0", size=10 if compact else 11.5,
                     weight="700", fill=PANEL, anchor="middle"))

    kmin, kmax = fleet_bounds(inst)
    out.append(_text(x + 20, y + h - 16,
                     f"K = {len(routes)} vehicles (allowed {kmin}..{kmax}) · "
                     f"capacity {inst['capacity']} · balance {inst['balance_max_min']} min",
                     size=10.5, fill=MUTED))
    return "".join(out)


# ---------------------------------------------------------------- figure
def render_svg(inst, routes, title=None):
    T = inst["travel_min"]
    schedules = [schedule(inst, T, route) for route in routes]
    if any(s is None for s in schedules):
        raise ValueError("cannot visualize an infeasible route")
    compact = len(inst["customers"]) > 12

    name = title or inst.get("name", "instance")
    total = sum(route_eval(inst, T, route)[1] for route in routes)
    cost = total + inst["fixed_cost_per_truck"] * len(routes)
    spread = max(s["duration"] for s in schedules) - min(s["duration"] for s in schedules)

    body = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="Helvetica, Arial, sans-serif">',
        _rect(0, 0, WIDTH, HEIGHT, fill=BACKDROP),
        _text(28, 36, f"CVRPTW solution — {name}", size=25, weight="600"),
        _text(28, 58,
              f"{len(inst['customers'])} customers · {len(routes)} vehicles · "
              f"cost {cost:.0f} · distance {total:.0f} · spread {spread} min",
              size=12.5, fill=MUTED),
        _panel_map(inst, routes, (24, 74, 740, 982), compact),
        _panel_timeline(inst, routes, schedules, (788, 74, 788, 560), compact),
        _panel_graph(inst, routes, (788, 654, 788, 402), compact),
        "</svg>",
    ]
    return "".join(body)


def _self_check():
    inst = {
        "name": "mini",
        "capacity": 100, "fixed_cost_per_truck": 50, "balance_max_min": 30,
        "depot": {"id": 0, "x": 0, "y": 0, "tw": [[480, 720]]},
        "customers": [
            {"id": 1, "x": 0, "y": 0, "demand": 40, "service": 5, "tw": [[480, 600]]},
            {"id": 2, "x": 10, "y": 0, "demand": 40, "service": 5, "tw": [[600, 720]]},
            {"id": 3, "x": 0, "y": 12, "demand": 20, "service": 5,
             "tw": [[480, 500], [660, 720]]},
        ],
        "travel_min": [[0, 10, 10, 10],
                       [10, 0, 30, 20],
                       [10, 30, 0, 20],
                       [10, 20, 20, 0]],
    }
    T = inst["travel_min"]
    routes = [[1, 2, 3]]
    sched = schedule(inst, T, routes[0])
    assert sched is not None
    duration, distance = route_eval(inst, T, routes[0])
    assert sched["duration"] == duration, (sched["duration"], duration)
    assert sched["distance"] == distance, (sched["distance"], distance)
    assert sched["return_time"] == sched["depart"] + sched["duration"]
    for stop in sched["stops"]:
        assert stop["wait"] >= 0, stop
        assert stop["service_start"] >= stop["arrival"], stop

    svg = render_svg(inst, routes)
    import xml.etree.ElementTree as ET
    ET.fromstring(svg)                                  # raises if malformed
    assert svg.count('class="node-map"') == len(inst["customers"]), svg.count('class="node-map"')
    assert svg.count('class="node-graph"') == len(inst["customers"])
    assert svg.count('class="route-line-map"') == len(routes)
    assert svg.count('class="route-line-graph"') == len(routes)
    for customer in inst["customers"]:
        assert f">{customer['id']}<" in svg
    print("visualize.py self-check: PASS")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render a CVRPTW solution as SVG")
    parser.add_argument("--instance", required=True)
    parser.add_argument("--routes-from", choices=["ea", "baseline"], default="ea")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    inst = load_instance(args.instance)
    if args.routes_from == "ea":
        routes = ea(inst, args.seed)["best_routes"]
    else:
        result = baseline(inst)
        if result is None:
            raise SystemExit(f"{inst['name']}: baseline has no feasible solution")
        routes = result["routes"]

    svg = render_svg(inst, routes)
    out = Path(args.out) if args.out else DEFAULT_OUT_DIR / f"routes_{inst['name']}.svg"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    print(f"wrote {out} ({len(svg) / 1024:.0f} KB, {len(routes)} routes)")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main()
    else:
        _self_check()
