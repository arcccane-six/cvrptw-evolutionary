# README.md — CVRPTW Evolutionary Algorithm
# Copy isi bagian antara garis putus-putus di bawah ke file README.md di root repo.

---
# CVRPTW with Multi Time Windows — Evolutionary Algorithm, From Spreadsheet to Code

An evolutionary algorithm for the **Capacitated Vehicle Routing Problem with Time Windows**
extended with **multiple time windows**, a **route-duration balance constraint**, and
**flexible fleet sizing**. The algorithm was first designed cell-by-cell in Excel,
mirrored in Python, verified against exhaustive enumeration, then scaled up.

**The finding that started this repo:** on the benchmark instance, the shortest-distance
solution is **infeasible** — it violates the 30-minute inter-truck duration balance.
Adding one more truck satisfies every constraint at a small cost. In CVRPTW, "shortest"
is not the same as "valid".

## Results (summary)

| Experiment | Result |
|---|---|
| Correctness (6 customers) | EA = exact optimum 404.256 (brute-force: 4/720 feasible), 3/3 seeds — ✅ measured |
| Constraint realism | Only 0.4% (13/3000) of random solutions feasible — balance is the binding constraint — ✅ measured |
| Scale (30 customers) | TODO: fill with measured EA-vs-NN gap, generations-to-stop, M1 timing after experiments run — ⚠ PLACEHOLDER |

*Rows marked PLACEHOLDER must be replaced with measured results before publishing.
Full tables in [`reports/tables/`](reports/tables/). Timing benchmarked on a MacBook Air M1 (8 GB).*

## Why this repo is different

1. **Spreadsheet-first design.** The mechanism (schedule evaluation, multi-TW handling,
   duration balance) is fully auditable in [`workbook/`](workbook/) — 6 customers, every
   formula visible.
2. **Verified, not just claimed.** A Python mirror reproduces every Excel cell (0 diff);
   brute-force enumeration proves the EA hits the exact optimum on small instances.
3. **Realistic fleet.** Truck count is not hard-coded: K_min = ceil(demand/capacity),
   up to K_min+2, with a fixed cost per truck in the objective — the solver can decide
   that an extra truck is worth it.
4. **Zero dependencies.** Python stdlib only. Clone and run.

## Problem definition

- One depot, N customers; each customer has demand, service time, and **1–3 hard time
  windows** (arriving early = wait; late for every window = infeasible).
- Vehicles: homogeneous capacity; depot has opening hours (late return = infeasible).
- **Balance constraint:** max(route duration) − min(route duration) ≤ 30 min across
  used trucks.
- Objective (minimize): total distance + fixed_cost × trucks_used.

## Method

Chromosome = giant-tour permutation → greedy split (capacity & TW-aware) → K routes.
Population is **constructed** (TW-aware nearest-neighbor seeds), not random: on the
6-customer benchmark only 0.4% of random solutions are feasible, and the rate drops
further with scale. Operators: tournament(3), order crossover, swap mutation, elitism 2. Stopping: no ≥0.5% relative improvement for 30
generations (max 500 as safety cap).

Design decisions and their reasons: [`docs/design.md`](docs/design.md).

## Quick start

```bash
python src/generate_instance.py --seed 42 --n 30 --out data/instances/syn30_seed42.json
python scripts/run_experiments.py            # verification + convergence + sensitivity
```

## Use it with your own data

The solver reads one JSON file — bring your own case by matching this format:

```json
{
  "capacity": 100,
  "fixed_cost_per_truck": 50,
  "balance_max_min": 30,
  "depot": {"id": 0, "x": 0, "y": 0, "tw": [[480, 720]]},
  "customers": [
    {"id": 1, "x": 12, "y": 40, "demand": 12, "service": 5,
     "tw": [[480, 600], [660, 720]]}
  ],
  "travel_min": [[0, 10], [10, 0]]
}
```

Rules: times are minutes from 00:00 (480 = 08:00); travel times are multiples of 5;
customers 1..N, depot 0. Validation runs automatically on load.

## Repository layout

```
workbook/          Excel teaching artifact (6 customers, auditable formulas)
src/               model.py, ea.py, baseline.py, brute.py, generate_instance.py
data/instances/    benchmark JSON instances (seeded, reproducible)
notebooks/         Excel-vs-Python mirror verification
reports/tables/    experiment results (CSV)
docs/design.md     design decisions & rationale
```

## Limitations & roadmap

- Instances are **synthetic** (seeded, reproducible) — this is controlled experimentation,
  not industrial validation.
- Pure EA, no local-search hybrid yet; on 100+ customer instances expect a gap to
  state-of-the-art metaheuristics.
- Roadmap: Solomon / ML4VRP (GECCO) benchmark suite, balance-aware split, local search.

## License & data

Code: MIT. Instances are synthetic and generated from published seeds.
---

# requirements.txt — isi satu baris ini saja (stdlib only)
# (kosong — no external dependencies)

# docs/design.md — lihat file yang sudah ada di server: ~/projects/cvrptw-evolutionary/DESIGN.md
# (pindahkan ke docs/design.md saat repo dibuat)
