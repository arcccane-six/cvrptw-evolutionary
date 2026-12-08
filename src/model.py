"""model.py — evaluation core CVRPTW multi-TW + balance.

Pure functions: masuk instance + matriks travel, keluar skor/verdict.
Nggak ada random, nggak ada loop generasi (itu tugas ea.py).
Aturan lengkap: docs/design.md section 4-6.
"""
import json
import math


# ---------------------------------------------------------------- loading
def load_instance(path):
    """Baca JSON instance + validasi. Raise ValueError kalau rusak."""
    with open(path) as f:
        inst = json.load(f)
    validate(inst)
    return inst


def validate(inst):
    n = len(inst["customers"])
    ids = [c["id"] for c in inst["customers"]]
    if ids != list(range(1, n + 1)):
        raise ValueError(f"id pelanggan harus 1..{n}, dapat {ids}")
    T = inst["travel_min"]
    if len(T) != n + 1 or any(len(row) != n + 1 for row in T):
        raise ValueError("travel_min harus matriks (n+1)x(n+1)")
    for i in range(n + 1):
        for j in range(n + 1):
            if i == j:
                if T[i][j] != 0:
                    raise ValueError(f"diagonal travel harus 0, dapat {T[i][j]}")
            else:
                if T[i][j] % 5 != 0 or T[i][j] < 10:
                    # ponytail: konvensi workbook (kelipatan 5, 10-30 mnt);
                    # longgarkan jadi warning kalau nanti pakai data real.
                    raise ValueError(f"travel [{i}][{j}]={T[i][j]} harus kelipatan 5 & >= 10")
                if T[i][j] != T[j][i]:
                    raise ValueError("matriks travel harus simetris")
    d_open, d_close = inst["depot"]["tw"][0]
    for c in inst["customers"]:
        if not 0 < c["demand"] <= inst["capacity"]:
            raise ValueError(f"demand cust {c['id']} harus 0 < d <= kapasitas")
        if c["service"] % 5 != 0:
            raise ValueError(f"service cust {c['id']} harus kelipatan 5")
        for o, l in c["tw"]:
            if o % 5 != 0 or l % 5 != 0 or o >= l:
                raise ValueError(f"window cust {c['id']} [{o},{l}] harus kelipatan 5 & open < close")
            if o < d_open or l > d_close:
                raise ValueError(f"window cust {c['id']} keluar jam operasional depot")
    fleet_bounds(inst)  # biar kmin/kmax valid


def travel_matrix(inst):
    """Kembalikan matriks travel (validasi sudah jalan di load_instance)."""
    return inst["travel_min"]


def fleet_bounds(inst):
    """Fleet realistis: K_min dari demand/kapasitas, K_max = K_min + k_max_extra."""
    total = sum(c["demand"] for c in inst["customers"])
    kmin = math.ceil(total / inst["capacity"])
    return kmin, kmin + inst.get("k_max_extra", 2)


# ---------------------------------------------------------------- evaluation
def route_eval(inst, T, route):
    """Jadwal satu rute -> (durasi_menit, jarak) | None kalau langgar hard constraint.

    Durasi termasuk waktu nunggu (datang lebih awal dari window buka).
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
        t += T[prev][cid]
        dist += T[prev][cid]
        # MULTI TW: window pertama yang masih bisa (latest >= max(tiba, open)).
        start = next((max(t, o) for o, l in cust["tw"] if max(t, o) <= l), None)
        if start is None:
            return None                                # telat dari semua window
        t = start + cust["service"]
        prev = cid
    t += T[prev][0]
    dist += T[prev][0]
    if t > d_close:
        return None                                    # pulang setelah depot tutup
    return t - d_open, dist


def decode(inst, T, tour):
    """Permutasi (giant tour) -> daftar rute via split greedy TW/capacity-aware."""
    routes, cur = [], []
    for cid in tour:
        if cur and route_eval(inst, T, cur + [cid]) is None:
            routes.append(cur)
            cur = [cid]
        else:
            cur.append(cid)
    if cur:
        routes.append(cur)
    return routes


def fitness(inst, T, tour):
    """Skor (minimize) = jarak total + fixed_cost * truck terpakai | None = infeasible."""
    n = len(inst["customers"])
    if sorted(tour) != list(range(1, n + 1)):
        return None                                    # bukan permutasi valid
    routes = decode(inst, T, tour)
    kmin, kmax = fleet_bounds(inst)
    if not kmin <= len(routes) <= kmax:
        return None
    ev = [route_eval(inst, T, r) for r in routes]
    if any(e is None for e in ev):
        return None
    durs = [e[0] for e in ev]
    if max(durs) - min(durs) > inst["balance_max_min"]:
        return None                                    # balance antar truck terpakai
    return sum(e[1] for e in ev) + inst["fixed_cost_per_truck"] * len(routes)


# ---------------------------------------------------------------- self-check
if __name__ == "__main__":
    # Mini-instance 3 pelanggan (angka dihitung manual, bukan karangan):
    # depot (0) buka 480-720; c1 & c2 pagi, c3 sempit pagi + malam.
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

    # 1) jadwal + nunggu: 480->c1(490,svc->495)->c3 pagi tutup 500, pindah window 660(svc->665)->c2(685,svc->690)->depot 700
    assert route_eval(inst, T, [1, 3, 2]) == (220, 60), route_eval(inst, T, [1, 3, 2])

    # 2) multi-TW: c3 window pagi mentok (515 > 500) -> pindah window malam 660
    r13 = route_eval(inst, T, [1, 3])
    assert r13 == (195, 40), r13                       # 480->490 svc->495->515 tw1 gagal->660 svc->665->675

    # 3) split greedy saat kapasitas mentok: cap 60, demand total 100 -> 2 truck
    inst2 = dict(inst, capacity=60)
    T2 = inst2["travel_min"]
    assert decode(inst2, T2, [1, 3, 2]) == [[1, 3], [2]], decode(inst2, T2, [1, 3, 2])

    # 4) balance gate: [1,3] (195 mnt) vs [2] (135 mnt) -> selisih 60 > 30 -> ditolak
    assert fitness(inst2, T2, [1, 3, 2]) is None
    # 4b) pasangan yang sama, balance 100 -> lolos: jarak 40+20 + 2*50 = 160
    assert fitness(dict(inst2, balance_max_min=100), T2, [1, 3, 2]) == 160

    # 5) balance gate: cap 50 memaksa 3 truck, spread 110 > 30 -> None
    inst3 = dict(inst, capacity=50)
    assert fitness(inst3, inst3["travel_min"], [1, 2, 3]) is None

    # 6) loader nolak data rusak
    bad = dict(inst, travel_min=[[0, 12, 10, 10], [12, 0, 30, 20],
                                 [10, 30, 0, 20], [10, 20, 20, 0]])
    try:
        validate(dict(bad))
        raise AssertionError("travel 12 (bukan kelipatan 5) harus ditolak")
    except ValueError:
        pass

    print("model.py self-check: 6/6 LULUS")
