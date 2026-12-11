# FINDINGS — log temuan selama development

Log append-only. Tujuan: setiap penyimpangan dari `DESIGN.md`, temuan saat
verifikasi, dan keputusan yang belum final dicatat di sini **sebelum** masuk
README atau dokumen desain. README hanya boleh memuat angka yang sudah
terverifikasi di log ini.

Konvensi:
- Satu entri = satu temuan/keputusan. ID `F-NNN`, jangan pernah dihapus/di-renumber.
- Field: **Konteks**, **Temuan**, **Status**, **Dampak**.
- Status: `open` | `resolved` | `accepted (butuh amendemen DESIGN)`.
- Prosa Bahasa Indonesia; nama file/fungsi/variabel/angka tetap apa adanya.
- Pengukuran mentah (CSV) masuk `reports/tables/`, bukan di log ini.
- Kalau sebuah temuan mengubah spec, DESIGN.md diamendemen dan entri ini
  menunjuk ke section yang berubah.

---

## F-001 — Generator memakai *anchored windows*, bukan TW random (DESIGN §5.5)

**Konteks.** DESIGN §5.5: TW per pelanggan dibuat acak dari grid 5 menit dalam
jam operasional depot, tanpa overlap.

**Temuan.** `src/generate_instance.py` tidak menarik window secara acak. Alur
sebenarnya: `_angular_partition` (partisi sudut minimax beban) → `_nearest_neighbour`
per blok → `_simulate` untuk mendapat durasi tiap rute → shift `longest - duration`
supaya semua rute berdurasi sama → window diturunkan dari arrival aktual
(`_windows_for`). Jumlah window (0.50/0.35/0.15), lebar (60–120), grid 5 menit,
dan larangan overlap tetap mengikuti §5.5.

**Alasan.** Window acak murni menghasilkan instance 30 pelanggan yang **tidak
punya solusi fisibel**: waktu tunggu memperlebar spread durasi jauh melewati
`balance_max_min = 30`, sehingga `fitness()` selalu `None`. Ini tercatat juga
sebagai temuan pendahuluan di DESIGN §12 (feasibility solusi random 0,4%).

**Status.** `accepted (butuh amendemen DESIGN)`. §5.5 dan §12 perlu ditulis ulang
untuk menjelaskan konstruksi anchored + alasannya — ini justru poin kuat
portofolio ("generator menjamin instance punya solusi fisibel, dan itu
didokumentasikan").

**Dampak.** Setiap instance hasil generator dijamin memuat ≥1 solusi fisibel.
Konsekuensinya, benchmark tidak lagi "netral": window berkorelasi dengan solusi
referensi. Harus disebut di bagian Limitasi README.

---

## F-002 — Generator ditulis terhadap API `model.py` versi lama

**Konteks.** DESIGN §3 menetapkan `model.py` sebagai API kanonik:
`route_eval(inst, T, route) -> (duration_minutes, distance) | None`.

**Temuan.** Versi generator yang lama mengimpor `TIME_STEP` dan `evaluate` dari
`model` (keduanya tidak ada), memanggil `route_eval(inst, route)` dengan 2 argumen,
dan membaca hasil sebagai dict (`["feasible"]`, `["duration"]`, `["travel"]`).
Akibatnya `ImportError` pada setiap run, dan bahkan kalau import lolos, indexing
tuple akan gagal.

**Resolusi.** `model.py` **tidak** disentuh. Pemanggil yang diperbaiki:
import jadi `fleet_bounds, load_instance, route_eval`; `TIME_STEP = 5` dijadikan
konstanta lokal modul (konvensi grid 5 menit milik generator, bukan model);
`route_eval(inst, inst["travel_min"], route)` dengan `None` = infeasible dan akses
tuple `[0]` (durasi) / `[1]` (jarak).

**Status.** `resolved`. Terverifikasi: `model.py` self-check 6/6, generator
seed 42 n=30 jalan, output byte-identical pada dua run. Perbaikan ini kemudian
ikut terbawa saat file dipindah ke `src/generate_instance.py` (commit `7d465d6`);
`src/draft-code/draft2_generate_instance.py` sekarang 0 byte.

**Dampak.** Aturan kerja: kalau generator/EA/brute bentrok dengan `model.py`,
**pemanggil** yang dibetulkan. `evaluate()` tidak pernah ada di API.

---

## F-003 — Angka syn6 tidak cocok dengan DESIGN §12 dan README-draft

**Konteks.** DESIGN §12 dan `README-draft.md` mengklaim untuk demo 6-node:
optimum exact `404.2563`, `4/720` permutasi fisibel, feasibility random 0,4%.

**Temuan.** Hasil `python3 src/brute.py --instance data/instances/syn6.json`
sekarang: `optimum=310, feasible=235/720`. Selisih besar, dan penyebabnya
struktural: `data/instances/syn6.json` adalah **output generator (seed 7,
capacity 45)**, bukan mirror workbook. `workbook/` masih kosong, jadi angka
404.2563 tidak punya artefak yang bisa diaudit.

**Status.** `open`. Perlu keputusan: (a) bangun workbook 6-node lalu jadikan
mirror sebagai target verifikasi §8.1, atau (b) turunkan klaim 404.2563 dan pakai
`syn6.json` sebagai baseline verifikasi. Selama belum diputuskan, README tidak
boleh memuat kedua angka.

**Dampak.** Verifikasi §8.1 (workbook ↔ Python) **tidak bisa dijalankan** sampai
`workbook/` terisi. Verifikasi §8.2 (Python ↔ brute) sudah bisa jalan di syn6/syn10.

---

## F-004 — `brute.py` ada tapi belum di-commit

**Konteks.** `git log`: `419c4f2` draft+generator, `7d465d6` pindah ke `src/`.

**Temuan.** `src/brute.py` berstatus untracked. Self-check LULUS; dipakai sebagai
acuan exact optimum (DESIGN §8.2). Batas praktis: `n!` permutasi × `fitness()`
Python murni — `10! = 3.628.800`, jadi n=10 harus diukur dulu sebelum dijadikan
bagian `run_experiments.py`.

**Status.** `open` (repo hygiene + perlu pengukuran waktu n=10).

---

## F-005 — `--h` tidak kelipatan 5 bisa menghasilkan instance invalid

**Konteks.** `model.validate` mewajibkan semua window pelanggan kelipatan 5 dan
`open >= d_open` depot, tapi **tidak** mewajibkan jam depot sendiri kelipatan 5.

**Temuan.** `_windows_for` melakukan `opens -= opens % TIME_STEP` agar window
jatuh di grid 5 menit. Dengan `--h` non-grid (mis. `483,963`), jam depot di
instance tetap `483` (dicetak apa adanya), tapi window dihitung dari `opens = 480`,
sehingga window acak bisa mulai di `480 < d_open = 483`.

Dua akibat, keduanya terukur pada `build_instance(s, 30, 100, 483, 963)` untuk
`seed = 1..59`:
- **26 dari 59 seed** menghasilkan window di luar jam depot.
- Bukan sekadar seed dilewati: `load_instance` dipanggil **di luar** blok
  `try/except ValueError` di `generate()`, jadi kasus ini lolos ke user sebagai
  traceback. `python3 generate_instance.py --seed 3 --n 30 --h 483,963` → exit 1,
  `ValueError: window cust 26 keluar jam operasional depot`.

Seed 42 lolos hanya karena kebetulan (tidak ada arrival yang jatuh tepat di base
`480`). Default `--h 480,960` aman karena `480 % 5 == 0`.

**Status.** `open`, prioritas sedang (crash, bukan degradasi). Opsi perbaikan:
floor jam depot di `main()` sebelum dipakai (`opens -= opens % TIME_STEP` pada
`depot.tw` **dan** `closes`), atau tolak `--h` non-kelipatan-5 secara eksplisit.
Belum diperbaiki karena di luar cakupan perbaikan API generator.

**Dampak.** Hanya menyentuh `--h` non-standar. Instance default (`480,960`) dan
instance yang sudah tersimpan tidak terpengaruh. Jangan pakai `--h` non-kelipatan-5
sampai ini diperbaiki.

---

## F-006 — `decode` greedy memecah rute berlebihan → K melampaui `kmax` (BLOCKER untuk EA)

**Konteks.** DESIGN §7: chromosome = giant tour, decode = split greedy, fitness dihitung
atas hasil decode. §2: `K_min <= K terpakai <= K_max` adalah hard constraint.

**Temuan.** `model.decode` menutup rute segera setelah `route_eval(cur + [cid])` gagal,
tanpa memperhitungkan sisa pelanggan. Akibatnya K yang dihasilkan jauh di atas `kmax`,
lalu `fitness()` langsung mengembalikan `None` karena K di luar batas — sebelum TW dan
balance sempat dievaluasi.

Distribusi K dari 300 tour acak, `syn30_seed42` (K=4..6):

```
K:  8  9 10 11 12 13 14 15
n:  2 15 63 100 87 29  2  2      → 0% dalam batas
```

`syn10_seed42` (K=2..4): K=3:53, 4:162, **5:78, 6:7** → hanya ~17% dalam batas.

Verdict 2000 tour acak di syn30: **2000/2000 `K_OUT_OF_BOUNDS`**. Balance dan TW tidak
pernah sempat menjadi penyebab kegagalan. Konsekuensinya feasibility rate tour acak
= **0,00%**, bukan 0,4% seperti disebut DESIGN §12.

**Kontrol.** Solusi yang dibangun generator memang fisibel: K=4, durasi
`[335, 335, 335, 335]`, spread 0. Tapi `fitness(reference_tour)` = **None**, karena
greedy split memecah tour yang sama menjadi K=4 dengan durasi `[390, 335, 335, 335]`,
spread 55 > 30.

**Dampak pada EA.** Populasi awal konstruktif tidak akan menolong: manifestasinya
bukan "tidak ketemu solusi fisibel", tapi "fitness buta terhadap solusi yang ada".
Mengukur lanskap di sekitar tour referensi (DP-split yang balance-aware):

- 1-opt (geser 1 pelanggan): **179/870 = 20,6% fisibel**
- pairwise swap: **62/435 = 14,3% fisibel**

Jadi ruang fisibelnya *tidak* sempit — yang rusak adalah fungsi penilainya.

**Status.** `resolved` — lihat F-007 untuk implementasinya.

**Opsi yang dipertimbangkan.**
- (a) `decode` diganti split DP (minimax / min-distance).
- (b) Multi-K multi-segmentasi.
- (c) Longgarkan `balance_max_min`. Terukur: melebarkan window saja **tidak** menolong
  (faktor 3× → masih 0/200). Pelebaran 6–10× baru memberi 7–8% fisibel. Ditolak, lihat F-006a.

**Catatan.** Ini menyentuh `model.py` — file yang selama ini diperlakukan sebagai API
kanonik. Perubahan disetujui eksplisit dan didokumentasikan di F-007.

### F-006a — Relaksasi `balance_max_min` sendirian TIDAK menolong

Sweep 2D (`kmax` × `balance`) di `syn30_seed42`, 200 tour acak, sel = jumlah fisibel
(greedy / DP):

```
kmax | bal=30  bal=50  bal=75  bal=100  bal=150  bal=200
   6 |  0/0     0/0     0/0     0/0      0/0      0/0
   8 |  0/0     0/0     0/0     0/0      0/0      0/0
   9 |  0/0     0/0     0/0     0/0      0/1      2/2
  10 |  0/0     0/0     0/0     0/0      2/7     19/14
  11 |  0/0     0/0     0/0     0/1      3/15    31/49
  12 |  0/0     0/0     0/0     0/1      4/35    40/85
```

**Kesimpulan.** Pada armada sesuai desain (`kmax = 6`), angka `balance` boleh dinaikkan
sampai **200 menit (≈6,7×)** dan hasilnya tetap **0**. Yang mengikat adalah K dan TW,
bukan balance. `kmax` harus ≥ 9 lebih dulu sebelum balance mulai berpengaruh.

Spread minimum yang bisa dicapai greedy decode dari 200 tour acak (dengan `kmax=12`):
**min 110, median 245, max 415 menit**. Jadi kalau tetap memakai decode greedy dan ingin
tour acak lolos, `balance_max_min` perlu ≥ 110–245 menit — tapi itu sudah bukan instance
yang sama lagi: batas 30 menit adalah inti masalahnya di repo ini.

Ini memperkuat F-006: **memperbaiki `decode` lebih tepat daripada melonggarkan balance.**
Dengan decode yang benar (DP), tour referensi menghasilkan spread **0** pada `kmax=6`.

---

## F-007 — `decode` diganti: split DP dengan filter balance hard + ranking biaya

**Konteks.** Keputusan desain: balance tetap **hard** (`<= balance_max_min`), lalu di antara
split yang lolos dipilih **biaya terendah** (`distance + fixed_cost_per_truck * K`).
Menjawab F-006.

**Implementasi.** `src/model.py`:

- `_segments(inst, T, tour)` — evaluasi semua slice kontigu `tour[i:j]` sekali.
- `_split_exactly(tour, k, seg, lo, hi)` — DP, tepat `k` rute, setiap durasi di `[lo, hi]`,
  minimalkan total jarak. Balance dijamin **oleh konstruksi**.
- `_best_split(inst, T, tour)` — loop `k in [kmin,kmax]` × `lo` (durasi unik segmen),
  ranking biaya. Mengembalikan `(routes, cost)` atau `None`.
- `decode()` → routes terbaik atau `None`; `fitness()` → `cost` atau `None`.

**Kenapa exact.** Pada sembarang split fisibel, durasi rute terpendek adalah salah satu
durasi segmen; jadi menyapu `lo` atas himpunan itu tidak mungkin melewatkan optimum.

**Kenapa bukan minimax.** Minimax meminimalkan durasi **terpanjang** dan tidak melihat yang
terpendek. **Koreksi klaim awal:** minimax *tidak* memilih `[335,335,335,390]` saat ada
`[335,335,335,335]` — max 390 > 335, jadi split itu kalah. Kegagalan minimax yang
sebenarnya: (i) tie-break di nilai max yang sama tidak memperhatikan spread, dan (ii) loop
`k` lebih besar boleh menang kalau jaraknya lebih murah, padahal itu menciptakan rute pendek.
Terukur: minimax hanya 23,9% fisibel di 1-opt vs **45,5%** untuk filter window.

**Hasil terukur.**

| Metrik | greedy (lama) | window filter (baru) |
|---|---|---|
| `syn6` optimum | 310 | **310** (tidak berubah) |
| `syn6` tour fisibel | 235/720 | **416/720** |
| `syn30` tour referensi | `None` | **1160** |
| 1-opt fisibel (syn30) | — | **45,5%** |

**Biaya performa.** Awalnya 0,15 ms/eval (n=6), 0,58 ms (n=10), **14 ms** (n=30).
Setelah pruning lower-bound (`_min_distance`, F-007a): 0,14 / 0,26 / **1,10 ms**. EA syn30
turun dari 4m17s ke 1m48s per run.

**Konsekuensi.** `brute.py` di n=10 sekarang ~16 menit (dulu ~2 menit). Batas praktis
brute-force: n=7 ≈ 1,1 s, n=8 ≈ 11,6 s. Verifikasi exact tetap sah di syn6 (target §8.2
semula) dan syn7/syn8.

**Status.** `resolved`. DESIGN §7 diamendemen.

---

## F-007a — Pruning lower-bound di `_best_split`

**Temuan.** `_best_split` menyapu semua pasangan `k × lo` — 3 × 35 = 105 DP di syn30.
Sebagian besar tidak mungkin menang.

**Perbaikan.** `_min_distance(tour, k, seg)`: jarak minimum untuk tepat `k` rute **tanpa**
filter balance. Nilainya adalah batas bawah keras untuk k tersebut.
- `k` dilewati bila `floor + fixed*k >= best_cost` (tidak mungkin mengalahkan incumbent).
- Sapuan `lo` berhenti untuk `k` itu bila biaya incumbent menyamai `floor + fixed*k`.
- Seluruh loop berhenti bila `best_cost == global_bound` (terbukti optimal).

**Verifikasi.** Hasil identik sebelum/sesudah: `model.py` 6/6, `brute.py` PASS,
`syn6` optimum 310 feasible 416/720, EA syn30 seed 0 = **1105 dengan tour yang sama**.
Waktu evaluasi syn30 turun **14 ms → 1,10 ms**.

---

## F-008 — `src/ea.py` selesai; EA = optimum exact pada n=6/7/8

**Implementasi** (DESIGN §7): chromosome giant tour; tournament 3; OX; swap mutation
`p=0.15`; elitism 2; stopping: tanpa perbaikan relatif ≥0,5% selama 30 generasi, cap 500;
seed eksplisit. `fitness` di-cache per `tuple(tour)`; populasi awal konstruktif
(partisi angular per beban → NN dalam blok, plus NN TW-aware dari tiap start), lalu
sampling acak dengan cap.

**Hasil verifikasi.**

| Instance | Brute optimum | EA (seed 0/1/2) | Generasi |
|---|---|---|---|
| mini (3 cust) | 110 | 110 | 30 |
| `syn6` | 310 | 310, 310, 310, 310, 310 (5 seed) | 30–33 |
| `syn7` | 510 | 510, 510, 510 | 31–33 |
| `syn8` | 455 | 455, 455, 455 | 31–34 |
| `syn30_seed42` | — | **1105 / 1110 / 1130** (seed 0/1/2) | 44–77 |

**Determinisme.** Seed sama → output identik (dicek dua run: `gens=30 evals=708`, tour sama).

**Status.** `resolved`. Catatan: ketiga seed EA mengalahkan solusi referensi generator di
syn30 (1105/1110/1130 < 1160) — generator hanya menjamin *satu* solusi fisibel, bukan
yang terbaik. Waktu: ~1m48s/run (pop 40) setelah pruning F-007a.

---

## F-009 — `src/baseline.py` (NN TW-aware); NN TIDAK fisibel di syn8/syn10/syn30

**Implementasi.** `build_routes`: konstruksi rute greedy, tiap langkah menambah pelanggan
terdekat yang menjaga rute tetap TW/kapasitas-feasible; rute ditutup bila tak ada lagi yang
muat. Multi-start dari setiap pelanggan pertama, ambil yang terbaik. Deterministik (tanpa RNG).
Diskor dengan `model.fitness` — objective yang sama persis dengan EA, jadi perbandingannya
apple-to-apple; satu-satunya beda adalah cara menyusun urutan.

**Hasil.**

| Instance | NN | EA |
|---|---|---|
| mini (3 cust) | feasible, ≥110 | 110 |
| `syn6` | **315** (2 rute) | **310** (2 rute) |
| `syn8` | **tidak fisibel** (spread 205 > 30) | **455** |
| `syn10_seed42` | **tidak fisibel** (spread 50 > 30) | **555** |
| `syn30_seed42` | **tidak fisibel** (spread 70 > 30, K=6) | **1105** |
| `syn30` seed 43–46 | tidak fisibel (spread 80–165) | — |

**Bukan bug.** Sudah diverifikasi: tour NN itu juga `None` setelah DP-decode, jadi bukan
soal split. Rute NN memang TW-feasible tetapi durasinya tidak seimbang.

**Status.** `resolved`. Temuan sampingan (lihat F-010).

---

## F-010 — Hook README: separuh benar. "Jarak terpendek melanggar balance" ✅, "tambah satu truk" ❌

**Konteks.** `README-draft.md` dan DESIGN §1/§12 mengklaim: (i) solusi jarak-terpendek
infeasible karena melanggar balance, dan (ii) **menambah satu truk** membuatnya fisibel
dengan biaya kecil.

**Uji exact** (brute-force semua permutasi; balance=30 vs balance dibuang):

`syn6.json` (n=6, K=2..4):

| K | Optimum seimbang | Optimum tanpa balance | Spread tanpa balance |
|---|---|---|---|
| 2 | **310** (spread 15) | 285 | **120 > 30** ✗ |
| 3 | 415 (spread 30) | 350 | 190 ✗ |
| 4 | 545 (spread 30) | — | — |

`syn8` (n=8): K=2 → seimbang **455** vs tanpa balance 420 (spread 60 ✗); K=3 → 565 vs 495.

**Kesimpulan.**
- **Bagian (i) BENAR.** Rencana termurah K=2 memang melanggar balance — spread 120 di syn6,
  60 di syn8. Rutenya `[[1,2,4,5],[3,6]]` dengan durasi `[115, 235]`.
- **Bagian (ii) SALAH.** Memperbaikinya **bukan** dengan menambah truk: pada syn6, K=3
  seimbang = **415**, jauh lebih mahal daripada K=2 seimbang = **310**. Perbaikan datang
  dari **menyusun ulang urutan pada K yang sama** (+25), bukan menambah armada.
  Selisih 285→310 adalah 8,8%.

**Status.** `open`. Hook README harus ditulis ulang menjadi: *"rencana termurah melanggar
batas keseimbangan antar-truk; EA menemukan susunan yang fisibel dengan biaya hanya ~9%
lebih tinggi, tanpa menambah armada."* Jangan salin klaim "tambah satu truk".

---

## F-011 — `scripts/run_experiments.py` (DESIGN §9)

**Implementasi.** Satu command menjalankan: (1) verifikasi brute vs EA di syn6/syn7/syn8,
(2) konvergensi syn30 per generasi untuk 5 seed, (3) sensitivitas balance 30 vs 60 dan
armada fleksibel vs K tetap (=K_min), (4) NN vs EA gap %. Output CSV + `SUMMARY.md` ke
`reports/tables/`. Opsi `--quick` untuk smoke test (1 seed, pop 10, 60 generasi).

**Smoke test (`--quick`, 2m14s).** Verifikasi syn6/syn7/syn8 = optimum exact; konvergensi
syn30 seed 0 = 1125; sensitivitas balance30 1125 / balance60 1145 / K tetap 1150.

**Run penuh (5 seed, 2122,5 s ≈ 35 menit).**

Verifikasi — EA = optimum exact di **semua** seed:

| Instance | n | Brute optimum | Feasible/total | EA (5 seed) |
|---|---|---|---|---|
| `syn6` | 6 | 310 | 416/720 | 310 ×5 ✓ |
| `syn7` | 7 | 510 | 267/5040 | 510 ×5 ✓ |
| `syn8` | 8 | 455 | 2161/40320 | 455 ×5 ✓ |

Konvergensi syn30: best **1105–1130**, berhenti di generasi **44–77**, waktu
**80,3–138,3 s** per run (MacBook M1). Evaluasi 13,5k–21,7k.

Sensitivitas (5/5 fisibel di semua setting):

| Setting | K | min | mean | max |
|---|---|---|---|---|
| `balance30_flexible` | 4..6 | **1105** | 1117,0 | 1130 |
| `balance60_flexible` | 4..6 | 1110 | 1123,0 | 1135 |
| `balance30_fixed_Kmin` | 4..4 | **1105** | **1108,0** | 1115 |

Cara membaca (penting, jangan salah tafsir):
- `balance60` adalah **relaksasi** dari `balance30`, jadi optimum sejatinya **≤**. Hasilnya
  justru lebih buruk (mean 1123 vs 1117) → itu **noise heuristik**, bukan bukti bahwa
  melonggarkan constraint merugikan. Sama seperti F-010. Yang bisa disimpulkan: pada
  instance ini balance 30 **bukan** constraint yang membatasi kualitas solusi.
- **Armada tetap (K=4) justru lebih konsisten**: mean 1108 vs 1117, dan best sama (1105).
  Artinya fleksibilitas K=4..6 **tidak memberi manfaat** di syn30 — EA tetap memilih K=4.
  Ini menyangkal klaim README "menambah truk menguntungkan" (konsisten dengan F-010).
  Tapi hati-hati: ini satu instance; jangan generalisasi tanpa mengulang di seed instance lain.

Baseline (5 seed):
- `syn6`: NN **315** vs EA **310** → gap **−1,59%** (EA lebih baik; ini satu-satunya instance
  dengan gap yang terdefinisi).
- `syn8` dan `syn30`: NN **tidak fisibel** di semua seed → gap **n/a**. Bukan bug (F-009).

**Status.** `resolved`. Angka tabel di atas adalah hasil run penuh dan siap dikutip README.
CATATAN: `reports/tables/SUMMARY.md` dihasilkan penuh; untuk memperbarui tanpa menjalankan
ulang semuanya, pakai `python3 scripts/run_experiments.py --summary-only`.

---

## F-012 — `schedule()` + `src/visualize.py` (SVG stdlib, tiga panel)

**Konteks.** `route_eval` menghitung jadwal lengkap lalu membuangnya, jadi timeline tidak bisa
digambar tanpa menghitung ulang — duplikasi logika yang cepat atau lambat menyimpang.

**Implementasi.**
- `model._simulate_route(inst, T, route, trace=None)` — inti tunggal; mengembalikan
  `(duration, distance, return_leg)` dan mengisi `trace` per stop
  (`arrival`, `wait`, `service_start/end`, `leg`, `window_index`, `window`).
- `route_eval` = pembungkus tipis (perilaku identik).
- `model.schedule(inst, T, route)` — dipakai visualisasi dan laporan.
- `src/visualize.py` — SVG dibangun dari string + `xml.sax.saxutils.escape`; **tanpa
  dependensi baru**. Tiga panel: route map, timeline per kendaraan, node-arc graph.
  Output default `visualisation/routes_<name>.svg`, folder dibuat otomatis.

**Dua hal yang sengaja berbeda dari ilustrasi referensi.**
1. **Multi-TW**: setiap pelanggan punya 1–3 window; semuanya digambar, window yang benar-benar
   dipakai diberi garis tepi. Referensi hanya menggambar satu window.
2. **Penanda balance**: strip durasi per kendaraan + band `[min, min+cap]`. Ini constraint inti
   repo dan tidak ada di referensi.

**Mode padat.** `n > 12` → font kecil, label `travel/return` dan window di graf dimatikan,
busur "mungkin" tidak digambar (n=30 akan jadi kabut).

**Verifikasi.**
- `model.py` 6/6 PASS; `brute.py`/`ea.py`/`baseline.py` PASS; `syn6` tetap 310, 416/720.
- `schedule()` vs `route_eval`: 0 mismatch pada 2 rute syn6 dan 4 rute syn30; invariant
  `wait >= 0`, `service_start >= arrival`, `return_time == depart + duration` semua terpenuhi.
- Performa: 1,08 ms/eval di syn30 (sebelum refactor 1,10) — tidak ada regresi.
- SVG divalidasi `ElementTree`; `routes_syn6.svg` 16 KB, `routes_syn30_seed42.svg` 39 KB.
- Diperiksa visual dengan rasterisasi (qlmanage) untuk kedua instance.

**Status.** `resolved`.

---

## Item terbuka (bukan temuan, sekadar TODO)

- `README.md` sudah ditulis dari angka terukur; **jangan** salin `README-draft.md` (placeholder,
  angka F-003, klaim F-010) — draf itu sekarang usang.
- `docs/design.md` belum ada; spec masih di `DESIGN.md` root.
- `src/draft-code/draft2_generate_instance.py` 0 byte — kandidat dihapus.
- F-003 masih terbuka: keputusan soal workbook 6-node dan angka 404.2563.
- Verifikasi §8.2 di `syn10` tidak lagi praktis (F-007); pakai syn6/syn7/syn8 atau
  turunkan batas "small instance" di DESIGN.
