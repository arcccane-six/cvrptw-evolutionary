"""baseline.py — nearest-neighbour (TW-aware) construction, DESIGN.md sections 3 and 8.3.

Reference point for the EA: a deterministic greedy heuristic, no evolution, no seed.
Routes are built one at a time by repeatedly appending the closest customer that keeps the
current route feasible (time windows and capacity); when nothing fits, the route closes and a
new one starts. To avoid a straw-man baseline, construction is restarted from every possible
first customer and the best result is kept.
"""
import argparse
import sys

from model import fitness, fleet_bounds, load_instance, route_eval


def build_routes(inst, T, first=None):
    """Greedy TW/capacity-aware construction -> routes, or None if it gets stuck."""
    remaining = [c["id"] for c in inst["customers"]]
    routes, current = [], []
    while remaining:
        if not current and first is not None and first in remaining:
            nxt = first
        else:
            feasible = [cid for cid in remaining if route_eval(inst, T, current + [cid]) is not None]
            if not feasible:
                if not current:
                    return None                        # no customer fits even on its own
                routes.append(current)
                current = []
                continue
            previous = current[-1] if current else 0
            nxt = min(feasible, key=lambda cid: (T[previous][cid], cid))
        current.append(nxt)
        remaining.remove(nxt)
    if current:
        routes.append(current)
    return routes


def baseline(inst, T=None):
    """Best multi-start NN solution -> {tour, routes, fitness} | None if none is feasible.

    `fitness` is model.fitness, so the baseline is scored by exactly the same objective as
    the EA; the only difference is how the ordering is produced.

    When every construction violates the balance cap, returns None. Use `best_effort` for
    the closest (still infeasible) attempt — useful to report *why* the baseline failed.
    """
    if T is None:
        T = inst["travel_min"]
    best = None
    starts = [None] + [c["id"] for c in inst["customers"]]
    for first in starts:
        routes = build_routes(inst, T, first)
        if routes is None:
            continue
        tour = [cid for route in routes for cid in route]
        value = fitness(inst, T, tour)
        if value is None:
            continue
        if best is None or value < best["fitness"]:
            best = {"tour": tour, "routes": routes, "fitness": value}
    return best


def best_effort(inst, T=None):
    """Closest NN attempt even when infeasible -> {tour, routes, spread, k_min, k_max} | None.

    Balance is checked on the routes NN actually builds (not on a re-split), so this reports
    the heuristic's own output.
    """
    if T is None:
        T = inst["travel_min"]
    kmin, kmax = fleet_bounds(inst)
    best = None
    starts = [None] + [c["id"] for c in inst["customers"]]
    for first in starts:
        routes = build_routes(inst, T, first)
        if routes is None:
            continue
        durations = [route_eval(inst, T, route)[0] for route in routes]
        if any(d is None for d in durations):
            continue
        spread = max(durations) - min(durations)
        if best is None or spread < best["spread"]:
            best = {
                "tour": [cid for route in routes for cid in route],
                "routes": routes,
                "spread": spread,
                "durations": durations,
                "k_min": kmin,
                "k_max": kmax,
            }
    return best


def _self_check():
    inst = {
        "capacity": 100, "fixed_cost_per_truck": 50, "balance_max_min": 30,
        "depot": {"id": 0, "x": 0, "y": 0, "tw": [[480, 720]]},
        "customers": [
            {"id": 1, "x": 0, "y": 0, "demand": 40, "service": 5, "tw": [[480, 600]]},
            {"id": 2, "x": 0, "y": 0, "demand": 40, "service": 5, "tw": [[600, 720]]},
            {"id": 3, "x": 0, "y": 0, "demand": 20, "service": 5,
             "tw": [[480, 500], [660, 720]]},
        ],
        "travel_min": [[0, 10, 10, 10],
                       [10, 0, 30, 20],
                       [10, 30, 0, 20],
                       [10, 20, 20, 0]],
    }
    T = inst["travel_min"]
    result = baseline(inst, T)
    assert result is not None
    # A heuristic can never beat the exact optimum, which is 110 on this mini-instance.
    assert result["fitness"] >= 110, result["fitness"]
    # Every customer served exactly once.
    assert sorted(result["tour"]) == [1, 2, 3], result["tour"]

    # Deterministic: no RNG anywhere, so two calls must agree exactly.
    assert baseline(inst, T) == baseline(inst, T)
    print("baseline.py self-check: PASS")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Nearest-neighbour baseline for CVRPTW")
    parser.add_argument("--instance", required=True)
    args = parser.parse_args(argv)
    inst = load_instance(args.instance)
    result = baseline(inst)
    if result is not None:
        print(f"{inst['name']}: NN best={result['fitness']:.4f} "
              f"routes={len(result['routes'])} tour={result['tour']}")
        return
    effort = best_effort(inst)
    if effort is None:
        print(f"{inst['name']}: NN found no TW/capacity-feasible construction")
        raise SystemExit(1)
    print(f"{inst['name']}: NN has NO balance-feasible solution "
          f"(closest spread={effort['spread']} > balance_max={inst['balance_max_min']}, "
          f"K={len(effort['routes'])} in {effort['k_min']}..{effort['k_max']}, "
          f"durations={effort['durations']})")
    raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main()
    else:
        _self_check()
