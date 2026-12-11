"""ea.py — evolutionary algorithm for CVRPTW with multi time windows and balance.

Chromosome: permutation of 1..N (giant tour). Decoding and scoring live in model.py;
this module only drives selection, variation, and the stopping rule.

DESIGN.md section 7. Everything is seeded, so a run is reproducible.
"""
import argparse
import math
import random
import sys

from model import decode, fitness, fleet_bounds, load_instance

POP_SIZE = 40
TOURNAMENT_SIZE = 3
MUTATION_RATE = 0.15
ELITE = 2
STAGNATION_GENS = 30
IMPROVEMENT_EPS = 0.005
MAX_GEN = 500
OFFSPRING_ATTEMPT_FACTOR = 20
RANDOM_INIT_ATTEMPTS = 2000


# ---------------------------------------------------------------- construction
def _angular_order(inst):
    """Customers sorted by angle around the depot (the generator's partitioning key)."""
    return [c["id"] for c in sorted(inst["customers"],
                                    key=lambda c: (math.atan2(c["y"], c["x"]), c["id"]))]


def _partition_by_demand(inst, order, k):
    """Split an ordered id list into k contiguous blocks of roughly equal demand."""
    demand = {c["id"]: c["demand"] for c in inst["customers"]}
    target = sum(demand.values()) / k
    blocks, cur, load = [], [], 0
    for index, cid in enumerate(order):
        cur.append(cid)
        load += demand[cid]
        remaining_blocks = k - len(blocks) - 1
        remaining_items = len(order) - index - 1
        if remaining_blocks > 0 and (load >= target or remaining_items == remaining_blocks):
            blocks.append(cur)
            cur, load = [], 0
    if cur:
        blocks.append(cur)
    return blocks


def _nearest_neighbour_block(block, T):
    remaining = list(block)
    order, prev = [], 0
    while remaining:
        nxt = min(remaining, key=lambda cid: (T[prev][cid], cid))
        order.append(nxt)
        remaining.remove(nxt)
        prev = nxt
    return order


def _nn_from_start(inst, T, start):
    deadline = {c["id"]: min(l for _, l in c["tw"]) for c in inst["customers"]}
    remaining = {c["id"] for c in inst["customers"]}
    remaining.discard(start)
    tour, prev = [start], start
    while remaining:
        nxt = min(remaining, key=lambda cid: (deadline[cid], T[prev][cid], cid))
        tour.append(nxt)
        remaining.remove(nxt)
        prev = nxt
    return tour


def _constructive_candidates(inst, T):
    """Deterministic seeds: angular blocks x rotation, plus TW-aware NN from every start."""
    order = _angular_order(inst)
    n = len(order)
    kmin, kmax = fleet_bounds(inst)
    for k in range(kmin, kmax + 1):
        for shift in range(n):
            rotated = order[shift:] + order[:shift]
            blocks = _partition_by_demand(inst, rotated, k)
            if len(blocks) != k or any(not block for block in blocks):
                continue
            yield [cid for block in blocks for cid in _nearest_neighbour_block(block, T)]
    for start in range(1, n + 1):
        yield _nn_from_start(inst, T, start)


def initial_population(inst, T, rng, size, score, verbose=False):
    """Feasible, distinct individuals: constructed first, then random sampling with a cap."""
    population, seen = [], set()

    def add(tour):
        key = tuple(tour)
        if key in seen:
            return False
        if score(tour) is None:
            return False
        seen.add(key)
        population.append(tour)
        return True

    for tour in _constructive_candidates(inst, T):
        if len(population) >= size:
            break
        add(tour)

    if len(population) < size:
        n = len(inst["customers"])
        base = list(range(1, n + 1))
        for _ in range(RANDOM_INIT_ATTEMPTS):
            if len(population) >= size:
                break
            tour = rng.sample(base, n)
            add(tour)

    if verbose:
        print(f"initial population: {len(population)}/{size} feasible")
    return population, seen


# ---------------------------------------------------------------- operators
def tournament(scored, rng, size=TOURNAMENT_SIZE):
    """Pick the best of min(size, len(pop)) random individuals."""
    k = min(size, len(scored))
    return min(rng.sample(scored, k), key=lambda pair: pair[0])


def order_crossover(parent_a, parent_b, rng):
    """OX: copy a slice from A, fill the rest in B's order."""
    n = len(parent_a)
    left, right = sorted(rng.sample(range(n), 2))
    child = [None] * n
    child[left:right + 1] = parent_a[left:right + 1]
    filled = set(parent_a[left:right + 1])
    rest = [gene for gene in parent_b if gene not in filled]
    positions = list(range(right + 1, n)) + list(range(0, left))
    for position, gene in zip(positions, rest):
        child[position] = gene
    return child


def swap_mutation(tour, rng, rate=MUTATION_RATE):
    child = list(tour)
    if rng.random() < rate:
        i, j = rng.sample(range(len(child)), 2)
        child[i], child[j] = child[j], child[i]
    return child


# ---------------------------------------------------------------- main loop
def ea(inst, seed, pop_size=POP_SIZE, max_gen=MAX_GEN, verbose=False):
    T = inst["travel_min"]
    rng = random.Random(seed)
    cache = {}

    def score(tour):
        key = tuple(tour)
        if key not in cache:
            cache[key] = fitness(inst, T, tour)
        return cache[key]

    population, seen = initial_population(inst, T, rng, pop_size, score, verbose)
    if len(population) < 2:
        raise SystemExit(f"seed {seed}: only {len(population)} feasible individual(s) found")

    scored = sorted(((score(tour), tour) for tour in population), key=lambda pair: pair[0])
    best_fitness, best_tour = scored[0]
    history = [best_fitness]
    stagnant = 0
    generation = 0

    while generation < max_gen and stagnant < STAGNATION_GENS:
        generation += 1
        next_scored = list(scored[:ELITE])                 # elitism
        attempts = 0
        limit = OFFSPRING_ATTEMPT_FACTOR * pop_size
        while len(next_scored) < pop_size and attempts < limit:
            attempts += 1
            parent_a = tournament(scored, rng)
            parent_b = tournament(scored, rng)
            child = order_crossover(parent_a[1], parent_b[1], rng)
            child = swap_mutation(child, rng)
            value = score(child)
            if value is not None:
                key = tuple(child)
                if key not in seen:
                    seen.add(key)
                    next_scored.append((value, child))
        if len(next_scored) < pop_size:                    # not enough new feasible offspring
            for pair in scored:
                if len(next_scored) >= pop_size:
                    break
                if pair not in next_scored:
                    next_scored.append(pair)

        next_scored.sort(key=lambda pair: pair[0])
        previous_best = best_fitness
        best_fitness, best_tour = next_scored[0]
        history.append(best_fitness)
        improved = (previous_best - best_fitness) / previous_best if previous_best else 0.0
        stagnant = 0 if improved >= IMPROVEMENT_EPS else stagnant + 1
        scored = next_scored
        if verbose:
            print(f"gen {generation:3d} best={best_fitness:.4f} stagnant={stagnant}")

    return {
        "best_fitness": best_fitness,
        "best_tour": best_tour,
        "best_routes": decode(inst, T, best_tour),
        "generations": generation,
        "history": history,
        "evaluations": len(cache),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Evolutionary algorithm for CVRPTW")
    parser.add_argument("--instance", required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--pop", type=int, default=POP_SIZE)
    parser.add_argument("--max-gen", type=int, default=MAX_GEN)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    inst = load_instance(args.instance)
    result = ea(inst, args.seed, args.pop, args.max_gen, args.verbose)
    print(f"{inst['name']} seed={args.seed}: best={result['best_fitness']:.4f} "
          f"routes={len(result['best_routes'])} gens={result['generations']} "
          f"evals={result['evaluations']}")
    print(f"  tour={result['best_tour']}")


def _self_check():
    # Same 3-customer mini-instance as model.py/brute.py; brute-force optimum is 110.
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
    result = ea(inst, seed=0, pop_size=10, max_gen=50)
    assert result["best_fitness"] == 110, result["best_fitness"]

    # Stopping rule: with no room to improve, the loop must stop at STAGNATION_GENS,
    # not at max_gen. max_gen=500 here only serves as the safety cap.
    stalled = ea(inst, seed=0, pop_size=4, max_gen=MAX_GEN)
    assert stalled["generations"] < MAX_GEN, stalled["generations"]
    assert stalled["generations"] <= STAGNATION_GENS + 1, stalled["generations"]

    # OX must produce a permutation; swap mutation must only exchange two genes.
    rng = random.Random(1)
    parent = [1, 2, 3, 4, 5, 6]
    child = order_crossover(parent, [6, 5, 4, 3, 2, 1], rng)
    assert sorted(child) == parent, child
    mutated = swap_mutation([1, 2, 3, 4, 5, 6], random.Random(0), rate=1.0)
    assert sorted(mutated) == [1, 2, 3, 4, 5, 6], mutated
    assert sum(a != b for a, b in zip(mutated, [1, 2, 3, 4, 5, 6])) == 2, mutated

    print("ea.py self-check: PASS")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main()
    else:
        _self_check()
