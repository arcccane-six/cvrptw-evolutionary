"""brute.py — exact optimum: all giant-tour permutations (DESIGN.md section 3, 8.2).

Verification reference: the EA must match this number on small instances.
O(n!) — practical up to ~10 customers; beyond that another solver is needed.
"""
import argparse
import itertools
import math
import sys

from model import fitness, load_instance


def brute_force(inst):
    """Iterate all permutations -> (best_fitness | None, n_feasible, n_total)."""
    n = len(inst["customers"])
    best, feasible = None, 0
    for tour in itertools.permutations(range(1, n + 1)):
        f = fitness(inst, inst["travel_min"], list(tour))
        if f is not None:
            feasible += 1
            if best is None or f < best:
                best = f
    return best, feasible, math.factorial(n)


def main():
    parser = argparse.ArgumentParser(description="Brute-force optimum CVRPTW")
    parser.add_argument("--instance", required=True)
    args = parser.parse_args()
    inst = load_instance(args.instance)
    best, n_feasible, n_total = brute_force(inst)
    print(f"{inst['name']}: optimum={best}, feasible={n_feasible}/{n_total}")


def _self_check():
    # Same mini-instance as model.py's self-check (3 customers, computed by hand).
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
    # 6 permutations; feasible: [1,2,3]=120, [1,3,2]=110, [3,1,2]=120.
    # [2,1,3], [2,3,1], [3,2,1] fail balance (spread 60/170/110 > 30).
    best, n_feasible, n_total = brute_force(inst)
    assert n_total == 6, n_total
    assert n_feasible == 3, n_feasible
    assert best == 110, best
    print("brute.py self-check: PASS")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main()
    else:
        _self_check()
