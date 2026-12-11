"""model.py — evaluation core CVRPTW multi-TW + balance.

Pure functions: instance + travel matrix in, score/verdict out.
No randomness, no generation loop (that is ea.py's job).
Full rules: docs/design.md sections 4-6.
"""
import json
import math


# ---------------------------------------------------------------- loading
def load_instance(path):
    """Read instance JSON and validate. Raise ValueError if malformed."""
    with open(path) as f:
        inst = json.load(f)
    validate(inst)
    return inst


def validate(inst):
    n = len(inst["customers"])
    ids = [c["id"] for c in inst["customers"]]
    if ids != list(range(1, n + 1)):
        raise ValueError(f"customer ids must be 1..{n}, got {ids}")
    T = inst["travel_min"]
    if len(T) != n + 1 or any(len(row) != n + 1 for row in T):
        raise ValueError("travel_min must be an (n+1)x(n+1) matrix")
    for i in range(n + 1):
        for j in range(n + 1):
            if i == j:
                if T[i][j] != 0:
                    raise ValueError(f"travel diagonal must be 0, got {T[i][j]}")
            else:
                if T[i][j] % 5 != 0 or T[i][j] < 10:
                    # ponytail: workbook convention (multiples of 5, 10-30 min);
                    # relax to a warning if real data is used later.
                    raise ValueError(f"travel [{i}][{j}]={T[i][j]} must be a multiple of 5 and >= 10")
                if T[i][j] != T[j][i]:
                    raise ValueError("travel matrix must be symmetric")
    d_open, d_close = inst["depot"]["tw"][0]
    for c in inst["customers"]:
        if not 0 < c["demand"] <= inst["capacity"]:
            raise ValueError(f"customer {c['id']} demand must satisfy 0 < d <= capacity")
        if c["service"] % 5 != 0:
            raise ValueError(f"customer {c['id']} service must be a multiple of 5")
        for o, l in c["tw"]:
            if o % 5 != 0 or l % 5 != 0 or o >= l:
                raise ValueError(
                    f"customer {c['id']} window [{o},{l}] must be a multiple of 5 with open < close"
                )
            if o < d_open or l > d_close:
                raise ValueError(f"customer {c['id']} window outside depot operating hours")
    fleet_bounds(inst)  # make sure kmin/kmax are valid


def travel_matrix(inst):
    """Return the travel matrix (validation already ran in load_instance)."""
    return inst["travel_min"]


def fleet_bounds(inst):
    """Realistic fleet: K_min from demand/capacity, K_max = K_min + k_max_extra."""
    total = sum(c["demand"] for c in inst["customers"])
    kmin = math.ceil(total / inst["capacity"])
    return kmin, kmin + inst.get("k_max_extra", 2)


# ---------------------------------------------------------------- evaluation
def _simulate_route(inst, T, route, trace=None):
    """Single source of truth for route timing.

    Returns (duration, distance, return_leg) or None. When `trace` is a list, one dict per
    stop is appended describing arrival, waiting, service and which time window was used.
    """
    if not route:
        return None
    load = sum(inst["customers"][c - 1]["demand"] for c in route)
    if load > inst["capacity"]:
        return None                                    # hard capacity
    d_open, d_close = inst["depot"]["tw"][0]
    t, dist, prev = d_open, 0, 0
    for cid in route:
        cust = inst["customers"][cid - 1]
        leg = T[prev][cid]
        t += leg
        dist += leg
        # MULTI TW: first window that still works (latest >= max(arrival, open)).
        start, used = None, None
        for index, (opening, latest) in enumerate(cust["tw"]):
            candidate = t if t > opening else opening
            if candidate <= latest:
                start, used = candidate, index
                break
        if start is None:
            return None                                # late for every window
        if trace is not None:
            trace.append({
                "id": cid,
                "arrival": t,
                "wait": start - t,
                "service_start": start,
                "service_end": start + cust["service"],
                "leg": leg,
                "window_index": used,
                "window": [cust["tw"][used][0], cust["tw"][used][1]],
            })
        t = start + cust["service"]
        prev = cid
    back = T[prev][0]
    t += back
    dist += back
    if t > d_close:
        return None                                    # returns after depot closes
    return t - d_open, dist, back


def route_eval(inst, T, route):
    """Schedule one route -> (duration_minutes, distance) | None on a hard-constraint violation.

    Duration includes waiting time (arriving before a window opens).
    """
    result = _simulate_route(inst, T, route)
    if result is None:
        return None
    duration, distance, _ = result
    return duration, distance


def schedule(inst, T, route):
    """Full timing trace for one route, for reporting and visualization.

    Returns None if the route is infeasible, else:
        {route, depart, stops[], return_leg, return_time, duration, distance}
    Each stop carries arrival, wait, service_start/end, and the time window used.
    route_eval and schedule share _simulate_route, so they cannot disagree.
    """
    if not route:
        return None
    stops = []
    result = _simulate_route(inst, T, route, stops)
    if result is None:
        return None
    duration, distance, return_leg = result
    depart = inst["depot"]["tw"][0][0]
    return {
        "route": list(route),
        "depart": depart,
        "stops": stops,
        "return_leg": return_leg,
        "return_time": depart + duration,
        "duration": duration,
        "distance": distance,
    }


def _segments(inst, T, tour):
    """Evaluate every contiguous slice tour[i:j] once -> {(i, j): (duration, distance)}.

    Slices violating TW or capacity are absent, which prunes the DP below.
    """
    seg = {}
    n = len(tour)
    for i in range(n):
        for j in range(i + 1, n + 1):
            ev = route_eval(inst, T, tour[i:j])
            if ev is not None:
                seg[(i, j)] = ev
    return seg


def _split_exactly(tour, k, seg, lo, hi):
    """Cheapest segmentation into exactly k routes with every duration in [lo, hi].

    Returns (routes, total_distance) or None. This is where the balance constraint is
    enforced: by construction every route it emits already satisfies it, so a returned
    split never needs a post-hoc spread check.
    """
    n = len(tour)
    INF = float("inf")
    dist = [[INF] * (n + 1) for _ in range(k + 1)]
    pick = [[None] * (n + 1) for _ in range(k + 1)]
    dist[0][0] = 0
    for parts in range(1, k + 1):
        for end in range(1, n + 1):
            for start in range(parts - 1, end):
                ev = seg.get((start, end))
                if ev is None or dist[parts - 1][start] == INF:
                    continue
                duration, leg = ev
                if not lo <= duration <= hi:
                    continue
                candidate = dist[parts - 1][start] + leg
                if candidate < dist[parts][end]:
                    dist[parts][end] = candidate
                    pick[parts][end] = start
    if dist[k][n] == INF:
        return None
    routes, end = [], n
    for parts in range(k, 0, -1):
        start = pick[parts][end]
        routes.append(tour[start:end])
        end = start
    routes.reverse()
    return routes, dist[k][n]


def _min_distance(tour, k, seg):
    """Cheapest total distance for exactly k routes, ignoring the balance window.

    A lower bound used to prune: no balance-feasible split can beat it.
    """
    n = len(tour)
    INF = float("inf")
    dist = [INF] * (n + 1)
    dist[0] = 0
    for _ in range(k):
        nxt = [INF] * (n + 1)
        for end in range(1, n + 1):
            for start in range(end):
                ev = seg.get((start, end))
                if ev is not None and dist[start] != INF:
                    candidate = dist[start] + ev[1]
                    if candidate < nxt[end]:
                        nxt[end] = candidate
        dist = nxt
    return dist[n]


def _best_split(inst, T, tour):
    """Lowest-cost balance-feasible split over every allowed fleet size.

    Returns (routes, cost) or None when no split satisfies the balance cap.
    """
    kmin, kmax = fleet_bounds(inst)
    balance = inst["balance_max_min"]
    fixed = inst["fixed_cost_per_truck"]
    seg = _segments(inst, T, tour)
    if not seg:
        return None

    # Exactness: in any feasible split the shortest route duration is one of the segment
    # durations, so sweeping `lo` over those values cannot miss the optimum window.
    los = sorted({duration for duration, _ in seg.values()})

    # Lower bounds (balance ignored). floors[k] + fixed*k is the best any k-route split
    # could ever reach, so it both prunes whole k values and detects a proven optimum.
    floors = {k: _min_distance(tour, k, seg) for k in range(kmin, kmax + 1)}
    reachable = {k: f for k, f in floors.items() if f != float("inf")}
    if not reachable:
        return None
    global_bound = min(f + fixed * k for k, f in reachable.items())

    best_routes, best_cost = None, None
    for k in range(kmin, kmax + 1):
        floor = reachable.get(k)
        if floor is None:
            continue
        if best_cost is not None and floor + fixed * k >= best_cost:
            continue                                    # cannot beat the incumbent
        target = floor + fixed * k
        for lo in los:
            got = _split_exactly(tour, k, seg, lo, lo + balance)
            if got is None:
                continue
            routes, distance = got
            cost = distance + fixed * k
            if best_cost is None or cost < best_cost:
                best_cost, best_routes = cost, routes
                if best_cost == target:
                    break                               # optimal split for this k
        if best_cost == global_bound:
            break                                       # proven global optimum
    if best_cost is None:
        return None
    return best_routes, best_cost


def decode(inst, T, tour):
    """Permutation (giant tour) -> routes of the cheapest balance-feasible split.

    None means no split satisfies TW/capacity, the fleet bounds, and the balance cap.
    """
    got = _best_split(inst, T, tour)
    return None if got is None else got[0]


def fitness(inst, T, tour):
    """Score (minimize) = total distance + fixed_cost * trucks used | None = infeasible."""
    n = len(inst["customers"])
    if sorted(tour) != list(range(1, n + 1)):
        return None                                    # not a valid permutation
    got = _best_split(inst, T, tour)
    return None if got is None else got[1]


# ---------------------------------------------------------------- self-check
if __name__ == "__main__":
    # Mini-instance with 3 customers (numbers computed by hand, not invented):
    # depot (0) open 480-720; c1 & c2 morning, c3 a narrow morning window + evening.
    inst = {
        "capacity": 100, "fixed_cost_per_truck": 50, "balance_max_min": 30,
        "depot": {"id": 0, "x": 0, "y": 0, "tw": [[480, 720]]},
        "customers": [
            {"id": 1, "x": 0, "y": 0, "demand": 40, "service": 5, "tw": [[480, 600]]},
            {"id": 2, "x": 0, "y": 0, "demand": 40, "service": 5, "tw": [[600, 720]]},
            {"id": 3, "x": 0, "y": 0, "demand": 20, "service": 5,
             "tw": [[480, 500], [660, 720]]},          # multi-window
        ],
        "travel_min": [[0, 10, 10, 10],
                       [10, 0, 30, 20],
                       [10, 30, 0, 20],
                       [10, 20, 20, 0]],
    }
    T = inst["travel_min"]
    validate(inst)

    # 1) schedule + waiting: 480->c1(490,svc->495)->c3 morning closes 500, switch window 660(svc->665)->c2(685,svc->690)->depot 700
    assert route_eval(inst, T, [1, 3, 2]) == (220, 60), route_eval(inst, T, [1, 3, 2])

    # 2) multi-TW: c3 morning window exhausted (515 > 500) -> switch to evening window 660
    r13 = route_eval(inst, T, [1, 3])
    assert r13 == (195, 40), r13                       # 480->490 svc->495->515 tw1 fails->660 svc->665->675

    # 3) split under capacity 60 -> 2 trucks. Two 2-route splits exist:
    #    [1,3]+[2] durations (195,135) spread 60;  [1]+[2,3] durations (25,195) spread 170.
    #    With balance_max_min=100 only the first survives the filter, so the DP returns it.
    #    (Both cost 160 in distance terms, so this is not a tie-break assertion.)
    inst2 = dict(inst, capacity=60, balance_max_min=100)
    T2 = inst2["travel_min"]
    assert decode(inst2, T2, [1, 3, 2]) == [[1, 3], [2]], decode(inst2, T2, [1, 3, 2])

    # 3b) same split at the real 30-minute cap is rejected: durations (195, 135), spread 60.
    #     decode() returns None rather than a split that violates balance.
    strict = dict(inst, capacity=60)
    assert decode(strict, T2, [1, 3, 2]) is None, decode(strict, T2, [1, 3, 2])

    # 4) balance gate: [1,3] (195 min) vs [2] (135 min) -> difference 60 > 30 -> rejected
    assert fitness(strict, T2, [1, 3, 2]) is None
    # 4b) same pair, balance 100 -> accepted: distance 40+20 + 2*50 = 160
    assert fitness(inst2, T2, [1, 3, 2]) == 160

    # 5) balance gate: cap 50 allows 3 trucks ([1],[2],[3] = 25/135/25), spread 110 > 30 -> None
    inst3 = dict(inst, capacity=50)
    assert fitness(inst3, inst3["travel_min"], [1, 2, 3]) is None

    # 6) loader rejects malformed data
    bad = dict(inst, travel_min=[[0, 12, 10, 10], [12, 0, 30, 20],
                                 [10, 30, 0, 20], [10, 20, 20, 0]])
    try:
        validate(dict(bad))
        raise AssertionError("travel 12 (not a multiple of 5) must be rejected")
    except ValueError:
        pass

    print("model.py self-check: 6/6 PASS")
