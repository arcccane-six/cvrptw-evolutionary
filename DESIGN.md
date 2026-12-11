# DESIGN — Repo Portfolio CVRPTW + Evolutionary Algorithm

Versi: final spec (disetujui Arkan, Desember 2026)
Tujuan: brief untuk coding agent (VS Code). Bahasa desain: campuran ID/EN.

## 1. Posisi & Audiens

- Posisi repo: **"from spreadsheet to code" + "case study"** — Excel (6 pelanggan) = bukti mekanisme
  yang bisa diaudit; Python = solver skala penuh; semuanya diverifikasi (mirror + brute-force).
- Audiens: (1) recruiter data analyst, (2) praktisi yang mau implementasi CVRPTW dengan EA.
- README bilingual praktis: EN utama + section "pakai untuk kasus lo".
- Data: **synthetic**, dibuat generator ber-seed (bukan manual, bukan dataset publik).
- Workbook 6-node tetap artefak pembelajaran; **tidak** di-upgrade ke N truck di Excel.
- Nama file di repo: workbook/EA_CVRPTW_Latihan_Excel.xlsx (+ README 10 baris).

## 2. Model & Constraint (final)

| Elemen | Keputusan |
|---|---|
| Method | EA (tournament → OX → swap/inversion → elitism) |
| Skala v1 | 30 pelanggan (coba 40 kalau nyaman) |
| Fleet | Fleksibel: K_min = ceil(demand/kapasitas), K_max = K_min + 2; truck ekstra kena fixed cost di fitness |
| Time windows | **Multi TW hard** per pelanggan: datang lebih awal = nunggu; mulai service harus ≤ latest dari SALAH SATU window; telat dari semua = infeasible |
| Balance | Spread (max − min) durasi antar truck TERPAKAI ≤ 30 menit (hard). Route kosong nggak dihitung |
| Depot | Punya jam buka/tutup; pulang setelah tutup = infeasible |
| Fitness (min) | total jarak + fixed_cost_per_truck × jumlah truck terpakai |
| Stopping | best fitness nggak membaik ≥ 0,5% relatif selama 30 generasi berturut-turut → stop; max_gen 500 sebagai rem |
| Infeasible | tidak pernah masuk seleksi/populasi |

Angka jam: menit dari 00:00 (480 = 08:00). Travel time & service & window = **kelipatan 5** (warisan workbook).

## 3. Struktur repo

```
cvrptw-evolutionary/
  README.md
  docs/design.md             # dokumen ini (keputusan desain & brief agent)
  workbook/                  # Excel 6-node + README 10 baris
  src/
    model.py                 # load instance, travel matrix, route_eval, decode/split, fitness  (pure functions)
    ea.py                    # tournament, OX, swap, ea() loop + stopping
    baseline.py              # nearest neighbor (TW-aware)
    brute.py                 # exact optimum utk <= 10 pelanggan (itertools.permutations)
    generate_instance.py     # generator synthetic ber-seed
    visualize.py             # figure SVG: route map + timeline multi-TW + node-arc graph
  data/instances/            # JSON: syn6 (mirror workbook), syn10, syn30_seed42 ...
  visualisation/             # SVG hasil src/visualize.py (dibuat otomatis)
  notebooks/01_mirror.ipynb  # mirror Excel vs Python (0 selisih)
  reports/tables/            # CSV hasil eksperimen
  scripts/run_experiments.py # satu command: verifikasi + konvergensi + sensitivitas
  requirements.txt
```

Tanpa: Docker, Makefile, test framework, DEAP, Streamlit/dashboard.
Dependencies: **stdlib saja** kalau bisa (math, json, random, itertools, argparse, csv) — zero-dependency jadi nilai plus; numpy boleh kalau terbukti perlu.

## 4. Format instance (JSON)

```json
{
  "name": "syn30_seed42",
  "capacity": 100,
  "fixed_cost_per_truck": 50,
  "balance_max_min": 30,
  "seed": 42,
  "depot": {"id": 0, "x": 0, "y": 0, "tw": [[480, 720]]},
  "customers": [
    {"id": 1, "x": 12, "y": 40, "demand": 12, "service": 5,
     "tw": [[480, 600], [660, 720]]}
  ],
  "travel_min": [[0, 10, 15], [10, 0, 20], [15, 20, 0]]
}
```

- `tw` = list of windows → multi TW.
- `travel_min`: matriks simetris, diagonal 0, semua kelipatan 5.
- Loader VALIDASI: travel kelipatan 5 & ≥ 10 antar node berbeda, TW kelipatan 5, demand > 0, TW pelanggan di dalam jam depot.
- ID pelanggan = 1..N, depot = 0. Waktu menit dari 00:00.

## 5. Spec generator (`instance-generator.py`)

Args: `--seed`, `--n`, `--out`, plus override opsional (`--capacity`, `--h` jam operasional).

Aturan pembentukan (semua deterministik dari seed):
1. Depot di (0,0). Pelanggan: posisi uniform di kotak ±50 km; beberapa "cluster" biar ada struktur.
2. Demand: int acak 5–20 (kelipatan 5).
3. Service: 5 menit semua (bisa divariasikan nanti).
4. Travel time: `t(i,j) = 5 * ceil(dist(i,j) / v / 5)`, min 10 antar node beda; diagonal 0.
5. TW per pelanggan: 1–3 window (peluang 0.5 satu, 0.35 dua, 0.15 tiga), lebar window 60–120 menit, dibuat dari grid kelipatan 5 dalam jam operasional depot, tanpa overlap.
6. Validasi: K_min yang dihasilkan demand/capacity masuk akal (2–6 truck) — kalau nggak, seed berikutnya.
7. Tulis JSON + seed-nya; jalankan loader sebagai self-check.

## 6. Evaluasi rute (aturan, = workbook)

1. Berangkat dari depot di awal jam buka.
2. Tiba = selesai layanan sebelumnya + travel. Multi TW: mulai service = `max(tiba, open)` di window PERTAMA yang `latest >= max(tiba, open)`; kalau tidak ada → infeasible.
3. Selesai rute = balik ke depot; harus ≤ jam tutup.
4. Durasi rute = waktu pulang − waktu berangkat (termasuk waktu nunggu).
5. Feasibility individu: semua pelanggan terlayani tepat 1×, kapasitas tiap rute OK, semua TW OK, spread durasi ≤ balance_max, K_min ≤ K terpakai ≤ K_max.

## 7. Chromosome & Operators

- Chromosome: permutasi 1..N (giant tour). Decode: **split DP dengan filter balance hard +
  ranking biaya** → K routes. (Amendemen Des 2026, lihat `docs/FINDINGS.md` F-006/F-007:
  split greedy diganti karena menghasilkan K jauh di atas `K_max` — 2000/2000 tour acak
  syn30 gugur `K_OUT_OF_BOUNDS` — sehingga solusi yang fisibel pun dinilai `None`. Decode
  baru menyapu `lo` atas durasi segmen, menjamin `spread <= balance_max_min` by
  construction, lalu memilih `distance + fixed_cost*K` terkecil di antara yang lolos.)
- Selection: tournament size 3 (guard: `k = min(k, len(pop))`).
- Crossover: OX (order crossover). Mutasi: swap, p mutasi kecil (0.1–0.2 per anak).
- Replacement: elitism 2 + offspring feasible.
- **Populasi awal HARUS dikonstruksi, bukan random murni.** Temuan pendahuluan (demo 6-node):
  feasibility rate solusi random hanya **0,4%** karena balance ketat → init: nearest-neighbor
  TW-aware dari beberapa titik start berbeda + sedikit random feasible (sampling dengan cap percobaan).
- Seed eksplisit untuk semuanya (reproducible).

## 8. Verifikasi (urutan wajib — jangan skip)

1. **Workbook ↔ Python**: instance syn6 = data workbook; bandingkan jadwal per stop, durasi, verdict → 0 selisih.
2. **Python ↔ brute-force**: syn6 → brute semua permutasi; EA (≥3 seed) harus ketemu optimum exact.
   (Amendemen Des 2026: n=10 tidak lagi praktis — decode DP membuat `fitness` ~0,58 ms/eval,
   jadi 10! ≈ 35 menit. Batas praktis sekarang n=7 ≈ 1,1 s dan n=8 ≈ 11,6 s; tambahkan syn7/syn8
   sebagai titik verifikasi, bukan syn10. Lihat `docs/FINDINGS.md` F-007.)
   Contoh sudah terbukti di demo 6-node: brute-force 4/720 feasible, optimum 404.2563, EA 3 seed = sama persis.
3. **EA ↔ baseline**: di syn30, EA harus lebih baik dari nearest neighbor di mayoritas seed — kalau nggak, itu temuan, jangan disembunyikan.
4. Self-check assert di tiap modul non-trivial (route_eval, decode, stopping logic).
5. **Visualisasi**: `src/visualize.py` menghasilkan satu SVG per instance (route map,
   timeline per kendaraan dengan SEMUA window, dan node-arc graph). Timeline juga menampilkan
   waktu tunggu dan penanda balance (spread vs cap) — dua hal yang tidak ada di ilustrasi
   referensi. Output ke `visualisation/`, dibuat otomatis. SVG divalidasi dengan
   `xml.etree.ElementTree` di self-check.

## 9. Eksperimen (`scripts/run_experiments.py` → CSV `reports/tables/`)

1. Verifikasi kecil: optimum brute, jumlah feasible, hasil EA per seed.
2. Konvergensi syn30: 5 seed × (gen sampai stop, best fitness, waktu). **Timing dicatat di MacBook M1 (8 GB) Arkan** — angka README berasal dari mesin dia, bukan server.
3. Sensitivitas: balance 30 vs 60 menit; fleet fleksibel vs K fixed (dampak ke feasibility & fitness).
4. Baseline: NN vs EA, gap %.
5. Template tabel hasil → folder `reports/tables/` (CSV + markdown ringkas).

## 10. Outline README (findings-first)

1. Hook dari eksperimen syn30 (mis. "solusi jarak terpendek gugur balance 30 menit; EA pilih +1 truck").
2. Model & constraint (multi TW, balance, fleet fleksibel).
3. Correctness: workbook 6-node, cocok brute-force (tabel).
4. Scale-up: hasil syn30, konvergensi (plot generasi vs fitness), gap vs NN, timing M1.
   Sertakan figure dari `visualisation/` (route map + timeline multi-TW + node-arc graph).
5. Cara pakai untuk instance sendiri (ganti JSON).
6. Limitasi & roadmap: data synthetic (bukan validasi industri), Solomon/ML4VRP (GECCO) sebagai benchmark lanjutan, local search hybrid.

## 11. Brief siap-tempel untuk agent

> Build sesuai DESIGN.md section 3–9. Stdlib only. Populasi awal dikonstruksi (NN TW-aware + sampling dengan cap) — JANGAN random murni (feasibility rate 0,4% di 6 node). Self-check: brute.py harus membuktikan EA = optimum exact pada syn6 di semua seed. Fitness & evaluasi = pure functions tanpa state global. Output eksperimen hanya ke reports/tables/. Seed eksplisit di mana-mana.

## 12. Temuan pendahuluan (demo 6-node, Desember 2026)

- Random-solution feasibility 13/3000 = 0,4% → init murni random tidak layak; konstruksi NN wajib.
- EA 3 seed = optimum exact 404.2563 (brute-force 720 permutasi, 4 feasible).
- Stopping rule terbukti: stagnan terhitung, stop di gen 30.
- Split greedy TW/capacity-aware memadai untuk demo; di 30 node perlu dicek apakah split yang
  lebih pintar (balance-aware) dibutuhkan — evaluasi saat sensitivity fleet.
