"""run_experiments.py — one command: verification + convergence + sensitivity.

DESIGN.md section 9. Writes CSV tables to reports/tables/ and a short markdown summary.
Everything is seeded; re-running produces the same numbers (timings will differ).

Usage:
    python3 scripts/run_experiments.py            # full run (5 seeds)
    python3 scripts/run_experiments.py --quick    # smoke test (1 seed, small cap)
"""
import argparse
import csv
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from baseline import baseline                       # noqa: E402
from brute import brute_force                       # noqa: E402
from ea import MAX_GEN, ea                          # noqa: E402
from model import fleet_bounds, load_instance       # noqa: E402

SEEDS = (0, 1, 2, 3, 4)
SMALL = ("syn6.json", "syn7.json", "syn8.json")
SCALE = "syn30_seed42.json"


def _write_csv(path, fieldnames, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"  wrote {path.relative_to(ROOT)} ({len(rows)} rows)")


def _run_ea(inst, seed, pop_size, max_gen):
    """Run the EA, tolerating a seed that cannot build a feasible population."""
    started = time.perf_counter()
    try:
        result = ea(inst, seed, pop_size=pop_size, max_gen=max_gen)
    except SystemExit as exc:
        return {"result": None, "seconds": time.perf_counter() - started, "error": str(exc)}
    return {"result": result, "seconds": time.perf_counter() - started, "error": None}


# ---------------------------------------------------------------- experiment 1
def verification(instances_dir, seeds, out_dir, pop_size):
    print("[1/4] verification (brute-force optimum vs EA)")
    rows = []
    for name in SMALL:
        path = instances_dir / name
        if not path.exists():
            print(f"  skip {name}: not found")
            continue
        inst = load_instance(path)
        optimum, n_feasible, n_total = brute_force(inst)
        print(f"  {name}: brute optimum={optimum} feasible={n_feasible}/{n_total}")
        for seed in seeds:
            run = _run_ea(inst, seed, pop_size, MAX_GEN)
            best = run["result"]["best_fitness"] if run["result"] else None
            rows.append({
                "instance": name,
                "n": len(inst["customers"]),
                "brute_optimum": optimum,
                "brute_feasible": n_feasible,
                "brute_total": n_total,
                "seed": seed,
                "ea_best": best,
                "matches_optimum": best == optimum,
                "generations": run["result"]["generations"] if run["result"] else None,
                "seconds": round(run["seconds"], 3),
            })
    _write_csv(out_dir / "verification.csv",
               ["instance", "n", "brute_optimum", "brute_feasible", "brute_total",
                "seed", "ea_best", "matches_optimum", "generations", "seconds"], rows)
    return rows


# ---------------------------------------------------------------- experiment 2
def convergence(instances_dir, seeds, out_dir, pop_size, max_gen):
    print("[2/4] convergence on syn30")
    path = instances_dir / SCALE
    if not path.exists():
        print(f"  skip: {SCALE} not found")
        return [], []
    inst = load_instance(path)
    history_rows, summary_rows = [], []
    for seed in seeds:
        run = _run_ea(inst, seed, pop_size, max_gen)
        if run["result"] is None:
            print(f"  seed {seed}: no feasible population ({run['error']})")
            summary_rows.append({"seed": seed, "best_fitness": None, "generations": None,
                                 "evaluations": None, "seconds": round(run["seconds"], 3)})
            continue
        result = run["result"]
        for generation, best in enumerate(result["history"]):
            history_rows.append({"seed": seed, "generation": generation, "best_fitness": best})
        summary_rows.append({
            "seed": seed,
            "best_fitness": result["best_fitness"],
            "generations": result["generations"],
            "evaluations": result["evaluations"],
            "seconds": round(run["seconds"], 3),
        })
        print(f"  seed {seed}: best={result['best_fitness']:.1f} "
              f"gens={result['generations']} evals={result['evaluations']} "
              f"{run['seconds']:.1f}s")
    _write_csv(out_dir / "convergence.csv", ["seed", "generation", "best_fitness"], history_rows)
    _write_csv(out_dir / "convergence_summary.csv",
               ["seed", "best_fitness", "generations", "evaluations", "seconds"], summary_rows)
    return history_rows, summary_rows


# ---------------------------------------------------------------- experiment 3
def sensitivity(instances_dir, seeds, out_dir, pop_size, max_gen):
    print("[3/4] sensitivity: balance 30 vs 60, flexible vs fixed fleet")
    path = instances_dir / SCALE
    if not path.exists():
        print(f"  skip: {SCALE} not found")
        return []
    base = load_instance(path)
    settings = [
        ("balance30_flexible", dict(base)),
        ("balance60_flexible", dict(base, balance_max_min=60)),
        ("balance30_fixed_Kmin", dict(base, k_max_extra=0)),
    ]
    rows = []
    for label, inst in settings:
        kmin, kmax = fleet_bounds(inst)
        for seed in seeds:
            run = _run_ea(inst, seed, pop_size, max_gen)
            best = run["result"]["best_fitness"] if run["result"] else None
            rows.append({
                "setting": label,
                "balance_max_min": inst["balance_max_min"],
                "k_min": kmin,
                "k_max": kmax,
                "seed": seed,
                "best_fitness": best,
                "feasible": best is not None,
                "generations": run["result"]["generations"] if run["result"] else None,
                "seconds": round(run["seconds"], 3),
            })
            shown = f"{best:.1f}" if best is not None else "infeasible"
            print(f"  {label:20s} K={kmin}..{kmax} seed {seed}: {shown}")
    _write_csv(out_dir / "sensitivity.csv",
               ["setting", "balance_max_min", "k_min", "k_max", "seed",
                "best_fitness", "feasible", "generations", "seconds"], rows)
    return rows


# ---------------------------------------------------------------- experiment 4
def baseline_gap(instances_dir, seeds, out_dir, pop_size, max_gen):
    print("[4/4] baseline: NN vs EA, gap %")
    rows = []
    for name in ("syn6.json", "syn8.json", SCALE):
        path = instances_dir / name
        if not path.exists():
            print(f"  skip {name}: not found")
            continue
        inst = load_instance(path)
        nn = baseline(inst)
        nn_best = nn["fitness"] if nn else None
        print(f"  {name}: NN={'infeasible' if nn_best is None else f'{nn_best:.1f}'}")
        for seed in seeds:
            run = _run_ea(inst, seed, pop_size, max_gen)
            ea_best = run["result"]["best_fitness"] if run["result"] else None
            if ea_best is None:
                gap = None
            elif nn_best is None:
                gap = None
            else:
                gap = round((ea_best - nn_best) / nn_best * 100, 2)
            rows.append({
                "instance": name,
                "seed": seed,
                "nn_best": nn_best,
                "ea_best": ea_best,
                "gap_pct": gap,
                "note": "NN infeasible" if nn_best is None else "",
            })
            shown = f"{ea_best:.1f}" if ea_best is not None else "infeasible"
            print(f"    seed {seed}: EA={shown} gap={gap if gap is not None else 'n/a'}")
    _write_csv(out_dir / "baseline.csv",
               ["instance", "seed", "nn_best", "ea_best", "gap_pct", "note"], rows)
    return rows


# ---------------------------------------------------------------- summary
def write_summary(out_dir, verification_rows, convergence_rows, sensitivity_rows, baseline_rows):
    lines = ["# Experiment summary", "",
             "Generated by `scripts/run_experiments.py`. Full tables are the CSV files in",
             "this directory (`verification.csv`, `convergence*.csv`, `sensitivity.csv`,",
             "`baseline.csv`).", ""]

    if verification_rows:
        lines += ["## 1. Verification (exact optimum vs EA)", "",
                  "| Instance | n | Brute optimum | Feasible/total | EA seeds | All match? |",
                  "|---|---|---|---|---|---|"]
        seen = {}
        for row in verification_rows:
            seen.setdefault(row["instance"], []).append(row)
        for name, group in seen.items():
            first = group[0]
            matches = all(r["matches_optimum"] for r in group)
            seeds = ", ".join(str(r["seed"]) for r in group)
            lines.append(f"| `{name}` | {first['n']} | {first['brute_optimum']} | "
                         f"{first['brute_feasible']}/{first['brute_total']} | {seeds} | "
                         f"{'yes' if matches else 'NO'} |")
        lines.append("")

    if convergence_rows:
        values = [r["best_fitness"] for r in convergence_rows if r["best_fitness"] is not None]
        gens = [r["generations"] for r in convergence_rows if r["generations"] is not None]
        secs = [r["seconds"] for r in convergence_rows if r["seconds"] is not None]
        lines += ["## 2. Convergence (syn30)", "",
                  f"- best fitness: min {min(values):.1f}, max {max(values):.1f}" if values else "- none",
                  f"- generations to stop: {min(gens)}–{max(gens)}" if gens else "",
                  f"- wall time per run: {min(secs):.1f}–{max(secs):.1f}s" if secs else "",
                  "", "Per-generation curve: `convergence.csv`.", ""]

    if sensitivity_rows:
        lines += ["## 3. Sensitivity", "",
                  "| Setting | K range | Feasible runs | Best fitness |",
                  "|---|---|---|---|"]
        groups = {}
        for row in sensitivity_rows:
            groups.setdefault(row["setting"], []).append(row)
        for setting, group in groups.items():
            feasible = [r for r in group if r["best_fitness"] is not None]
            best = min((r["best_fitness"] for r in feasible), default=None)
            lines.append(f"| `{setting}` | {group[0]['k_min']}..{group[0]['k_max']} | "
                         f"{len(feasible)}/{len(group)} | "
                         f"{f'{best:.1f}' if best is not None else 'infeasible'} |")
        lines += [
            "",
            "> These are heuristic results, not proven optima. A relaxed setting showing a",
            "> *higher* cost (e.g. balance60 above balance30) usually means the EA stopped in a",
            "> worse local optimum or hit the generation cap — it does **not** mean relaxing a",
            "> constraint makes the problem harder. See `docs/FINDINGS.md` F-010.",
            "",
        ]

    if baseline_rows:
        lines += ["## 4. Baseline (NN vs EA)", "",
                  "| Instance | seed | NN | EA | gap % |",
                  "|---|---|---|---|---|"]
        for row in baseline_rows:
            nn = "infeasible" if row["nn_best"] is None else f"{row['nn_best']:.1f}"
            ea_v = "infeasible" if row["ea_best"] is None else f"{row['ea_best']:.1f}"
            gap = "n/a" if row["gap_pct"] is None else f"{row['gap_pct']}%"
            lines.append(f"| `{row['instance']}` | {row['seed']} | {nn} | {ea_v} | {gap} |")
        lines.append("")

    path = out_dir / "SUMMARY.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  wrote {path.relative_to(ROOT)}")


def _number(row, key, cast):
    value = row.get(key)
    return None if value in (None, "") else cast(value)


def _load_tables(out_dir):
    """Re-read the CSVs so SUMMARY.md can be regenerated without re-running experiments."""
    def read(name):
        path = out_dir / name
        if not path.exists():
            return []
        with open(path, newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    verification_rows = [{
        "instance": row["instance"],
        "n": _number(row, "n", int),
        "brute_optimum": _number(row, "brute_optimum", int),
        "brute_feasible": _number(row, "brute_feasible", int),
        "brute_total": _number(row, "brute_total", int),
        "seed": _number(row, "seed", int),
        "ea_best": _number(row, "ea_best", float),
        "matches_optimum": row["matches_optimum"].lower() == "true",
        "generations": _number(row, "generations", int),
        "seconds": _number(row, "seconds", float),
    } for row in read("verification.csv")]

    convergence_rows = [{
        "seed": _number(row, "seed", int),
        "best_fitness": _number(row, "best_fitness", float),
        "generations": _number(row, "generations", int),
        "evaluations": _number(row, "evaluations", int),
        "seconds": _number(row, "seconds", float),
    } for row in read("convergence_summary.csv")]

    sensitivity_rows = [{
        "setting": row["setting"],
        "balance_max_min": _number(row, "balance_max_min", int),
        "k_min": _number(row, "k_min", int),
        "k_max": _number(row, "k_max", int),
        "seed": _number(row, "seed", int),
        "best_fitness": _number(row, "best_fitness", float),
        "feasible": row["feasible"].lower() == "true",
        "generations": _number(row, "generations", int),
        "seconds": _number(row, "seconds", float),
    } for row in read("sensitivity.csv")]

    baseline_rows = [{
        "instance": row["instance"],
        "seed": _number(row, "seed", int),
        "nn_best": _number(row, "nn_best", float),
        "ea_best": _number(row, "ea_best", float),
        "gap_pct": _number(row, "gap_pct", float),
        "note": row.get("note", ""),
    } for row in read("baseline.csv")]

    return verification_rows, convergence_rows, sensitivity_rows, baseline_rows


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run all CVRPTW experiments (DESIGN section 9)")
    parser.add_argument("--instances-dir", default=str(ROOT / "data" / "instances"))
    parser.add_argument("--out-dir", default=str(ROOT / "reports" / "tables"))
    parser.add_argument("--seeds", type=int, default=5,
                        help="number of EA seeds starting at 0 (default 5)")
    parser.add_argument("--pop", type=int, default=40)
    parser.add_argument("--max-gen", type=int, default=MAX_GEN)
    parser.add_argument("--only", choices=["verify", "convergence", "sensitivity", "baseline"],
                        help="run a single experiment (default: all four)")
    parser.add_argument("--summary-only", action="store_true",
                        help="regenerate SUMMARY.md from the existing CSVs, run nothing")
    parser.add_argument("--quick", action="store_true",
                        help="smoke test: 1 seed, 60 generations, small population")
    args = parser.parse_args(argv)

    instances_dir = Path(args.instances_dir)
    out_dir = Path(args.out_dir)

    if args.summary_only:
        write_summary(out_dir, *_load_tables(out_dir))
        return

    seeds = (0,) if args.quick else tuple(range(args.seeds))
    pop_size = 10 if args.quick else args.pop
    max_gen = 60 if args.quick else args.max_gen

    print(f"seeds={seeds} pop={pop_size} max_gen={max_gen} only={args.only or 'all'}")
    started = time.perf_counter()
    verification_rows = convergence_summary = sensitivity_rows = baseline_rows = []

    if args.only in (None, "verify"):
        verification_rows = verification(instances_dir, seeds, out_dir, pop_size)
    if args.only in (None, "convergence"):
        _, convergence_summary = convergence(instances_dir, seeds, out_dir, pop_size, max_gen)
    if args.only in (None, "sensitivity"):
        sensitivity_rows = sensitivity(instances_dir, seeds, out_dir, pop_size, max_gen)
    if args.only in (None, "baseline"):
        baseline_rows = baseline_gap(instances_dir, seeds, out_dir, pop_size, max_gen)

    if args.only is None:
        write_summary(out_dir, verification_rows, convergence_summary,
                      sensitivity_rows, baseline_rows)
    else:
        print("  (single experiment: SUMMARY.md not rewritten)")
    print(f"done in {time.perf_counter() - started:.1f}s")


if __name__ == "__main__":
    main()
