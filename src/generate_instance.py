"""Seeded synthetic instance generator for the CVRPTW + EA repo.

Deterministic: the same seed and arguments always produce the same instance.

Time windows are anchored to a reference schedule (angular-demand partition ->
nearest neighbour -> shift so every route lasts the same) so each generated
instance is guaranteed to contain at least one feasible solution. Windows drawn
uniformly at random produce unsolvable 30-customer instances: waiting time
spreads route durations far beyond the 30-minute balance cap, and nothing is
feasible.

The generator writes JSON to --out and re-loads it through model.load_instance
as a self-check.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

from model import fleet_bounds, load_instance, route_eval

TIME_STEP = 5
SPEED = 40
BOX = 50
DEMAND_CHOICES = (5, 10, 15, 20)
SERVICE = 5
WINDOW_WIDTHS = (60, 75, 90, 105, 120)
WINDOW_COUNT_WEIGHTS = ((1, 0.50), (2, 0.35), (3, 0.15))
CLUSTER_COUNT = 3
CLUSTER_SPREAD = 12
CLUSTER_PROBABILITY = 0.6
DEPOT_CLOSE_RESERVE = 60
MAX_SEED_ATTEMPTS = 200


def build_instance(seed, n, capacity, opens, closes, name=None):
    """Return (instance, reference_routes); raise ValueError if this seed fails."""
    rng = random.Random(seed)
    depot = {"id": 0, "x": 0, "y": 0, "tw": [[opens, closes]]}
    centers = [
        (rng.uniform(-BOX / 2, BOX / 2), rng.uniform(-BOX / 2, BOX / 2))
        for _ in range(CLUSTER_COUNT)
    ]

    customers = []
    for cid in range(1, n + 1):
        x, y = _position(rng, centers)
        customers.append(
            {
                "id": cid,
                "x": x,
                "y": y,
                "demand": rng.choice(DEMAND_CHOICES),
                "service": SERVICE,
            }
        )

    instance = {
        "name": name or f"syn{n}_seed{seed}",
        "capacity": capacity,
        "fixed_cost_per_truck": 50,
        "balance_max_min": 30,
        "seed": seed,
        "depot": depot,
        "customers": customers,
        "travel_min": _travel_matrix([depot] + customers, SPEED),
    }

    k_min, k_max = fleet_bounds(instance)
    if not 2 <= k_min <= 6:
        raise ValueError(f"seed {seed} gives K_min={k_min}, need 2..6")

    deadline = closes - DEPOT_CLOSE_RESERVE
    for k in range(k_min, k_max + 1):
        built = _anchored_windows(rng, instance, k, opens, deadline)
        if built is None:
            continue
        windows, routes = built
        for customer in customers:
            customer["tw"] = windows[customer["id"]]
        if _routes_are_feasible(instance, routes):
            return instance, routes
    raise ValueError(f"seed {seed}: no feasible construction within K={k_min}..{k_max}")


def _position(rng, centers):
    if rng.random() < CLUSTER_PROBABILITY:
        cx, cy = rng.choice(centers)
        return (
            _snap(cx + rng.uniform(-CLUSTER_SPREAD, CLUSTER_SPREAD)),
            _snap(cy + rng.uniform(-CLUSTER_SPREAD, CLUSTER_SPREAD)),
        )
    return _snap(rng.uniform(-BOX, BOX)), _snap(rng.uniform(-BOX, BOX))


def _snap(value):
    return round(value, 2)


def _travel_matrix(nodes, speed):
    size = len(nodes)
    matrix = [[0] * size for _ in range(size)]
    for i in range(size):
        for j in range(i + 1, size):
            minutes = _travel(nodes[i], nodes[j], speed)
            matrix[i][j] = minutes
            matrix[j][i] = minutes
    return matrix


def _travel(a, b, speed):
    distance = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
    minutes = TIME_STEP * math.ceil(distance / speed * 60 / TIME_STEP)
    return max(2 * TIME_STEP, minutes)


def _anchored_windows(rng, instance, k, opens, deadline):
    blocks = _angular_partition(instance["customers"], instance["capacity"], k)
    if blocks is None:
        return None

    travel = instance["travel_min"]
    orders = [_nearest_neighbour(block, travel) for block in blocks]

    durations = []
    for order in orders:
        _, back = _simulate(order, travel, opens, 0)
        if back > deadline:
            return None
        durations.append(back - opens)

    longest = max(durations)
    if longest > deadline - opens:
        return None

    windows = {}
    for order, duration in zip(orders, durations):
        schedule, back = _simulate(order, travel, opens, longest - duration)
        if back > deadline:
            return None
        for cid, arrival in schedule:
            windows[cid] = _windows_for(rng, arrival, opens, deadline + DEPOT_CLOSE_RESERVE)
    return windows, orders


def _angular_partition(customers, capacity, k):
    ordered = sorted(customers, key=lambda c: (math.atan2(c["y"], c["x"]), c["id"]))
    n = len(ordered)
    if k > n:
        return None

    inf = float("inf")
    best = [[inf] * (k + 1) for _ in range(n + 1)]
    cut = [[0] * (k + 1) for _ in range(n + 1)]
    best[0][0] = 0
    for parts in range(1, k + 1):
        for end in range(1, n + 1):
            load = 0
            for start in range(end - 1, -1, -1):
                load += ordered[start]["demand"]
                if load > capacity or best[start][parts - 1] == inf:
                    continue
                value = max(best[start][parts - 1], load)
                if value < best[end][parts]:
                    best[end][parts] = value
                    cut[end][parts] = start
    if best[n][k] == inf:
        return None

    blocks = []
    end = n
    for parts in range(k, 0, -1):
        start = cut[end][parts]
        blocks.append(ordered[start:end])
        end = start
    return blocks[::-1]


def _nearest_neighbour(block, travel):
    remaining = [c["id"] for c in block]
    order = []
    previous = 0
    while remaining:
        nxt = min(remaining, key=lambda cid: (travel[previous][cid], cid))
        order.append(nxt)
        remaining.remove(nxt)
        previous = nxt
    return order


def _simulate(order, travel, opens, delay):
    clock = opens + delay
    previous = 0
    schedule = []
    for cid in order:
        arrival = clock + travel[previous][cid]
        schedule.append((cid, arrival))
        clock = arrival + SERVICE
        previous = cid
    return schedule, clock + travel[previous][0]


def _windows_for(rng, arrival, opens, closes):
    opens -= opens % TIME_STEP  # ponytail: keep the 5-minute grid even if --h is off-grid
    base = arrival - arrival % TIME_STEP
    widths = [w for w in WINDOW_WIDTHS if base + w <= closes]
    if not widths:
        return []
    windows = [[base, base + rng.choice(widths)]]

    count = rng.choices(
        [n for n, _ in WINDOW_COUNT_WEIGHTS],
        weights=[w for _, w in WINDOW_COUNT_WEIGHTS],
    )[0]
    for _ in range(count - 1):
        for _ in range(40):
            width = rng.choice(WINDOW_WIDTHS)
            if opens + width > closes:
                break
            begin = rng.randrange(opens, closes - width + 1, TIME_STEP)
            candidate = [begin, begin + width]
            if any(_overlaps(candidate, other) for other in windows):
                continue
            windows.append(candidate)
            break
    windows.sort()
    return windows


def _overlaps(a, b):
    return not (a[1] + TIME_STEP <= b[0] or b[1] + TIME_STEP <= a[0])


def _routes_are_feasible(instance, routes):
    if any(not customer["tw"] for customer in instance["customers"]):
        return False
    k_min, k_max = fleet_bounds(instance)
    if not k_min <= len(routes) <= k_max:
        return False
    evaluations = [route_eval(instance, instance["travel_min"], route) for route in routes]
    if any(evaluation is None for evaluation in evaluations):
        return False
    durations = [evaluation[0] for evaluation in evaluations]
    return max(durations) - min(durations) <= instance["balance_max_min"]


def _dump(instance):
    head = ["name", "capacity", "fixed_cost_per_truck", "balance_max_min", "seed"]
    lines = ["{"]
    for key in head:
        lines.append(f'  "{key}": {json.dumps(instance[key])},')
    lines.append(f'  "depot": {json.dumps(instance["depot"])},')
    lines.append('  "customers": [')
    lines.append(",\n".join(f"    {json.dumps(c)}" for c in instance["customers"]))
    lines.append("  ],")
    lines.append('  "travel_min": [')
    lines.append(",\n".join(f"    {json.dumps(row)}" for row in instance["travel_min"]))
    lines.append("  ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def generate(seed, n, out, capacity, opens, closes, name=None):
    for offset in range(MAX_SEED_ATTEMPTS):
        candidate = seed + offset
        try:
            instance, routes = build_instance(candidate, n, capacity, opens, closes, name=name)
        except ValueError:
            continue
        path = Path(out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_dump(instance), encoding="utf-8")
        loaded = load_instance(path)
        k_min, k_max = fleet_bounds(loaded)
        durations = [route_eval(loaded, loaded["travel_min"], route)[0] for route in routes]
        distance = sum(route_eval(loaded, loaded["travel_min"], route)[1] for route in routes)
        fitness = distance + loaded["fixed_cost_per_truck"] * len(routes)
        print(
            f"wrote {path} (seed={candidate}, n={n}, K={k_min}..{k_max}, "
            f"reference K={len(routes)} fitness={fitness:.4f}, "
            f"spread={max(durations) - min(durations)})"
        )
        return loaded
    raise SystemExit(f"no usable seed within {MAX_SEED_ATTEMPTS} attempts from {seed}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate a seeded CVRPTW instance")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--n", type=int, required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--name", default=None)
    parser.add_argument("--capacity", type=int, default=100)
    parser.add_argument("--h", type=str, default="480,960", help="operating hours: open,close")
    args = parser.parse_args(argv)

    opens, closes = (int(part) for part in args.h.split(","))
    if opens % TIME_STEP or closes % TIME_STEP:
        parser.error(
            f"--h must be a multiple of {TIME_STEP} minutes "
            f"(5-minute grid convention, DESIGN.md section 2); got {opens},{closes}"
        )
    generate(args.seed, args.n, args.out, args.capacity, opens, closes, args.name)


if __name__ == "__main__":
    main()
