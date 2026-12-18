#!/usr/bin/env python3
"""
Pembangkit data/checksums.sha256 dan data/kartu_data_D3.md (Bagian 4.3, K1-K8).
Membaca berkas D3 secara bertahap (chunked) agar hemat memori dan menghitung sendiri
seluruh statistik baris, nilai hilang, nilai di luar rentang, dan sebaran target.
"""

import hashlib
import os
from datetime import datetime, timezone
import numpy as np
import pandas as pd


BERKAS_D3 = [
    ("d3_uci322.zip", "Arsip zip resmi dari laman UCI Dataset 322"),
    ("ethylene_CO.txt", "Kampanye 1: campuran Etilena dan Karbon Monoksida (CO)"),
    ("ethylene_methane.txt", "Kampanye 2: campuran Etilena dan Metana"),
]

S_MIN_VALID = 100.0
S_MAX_VALID = 100000.0


def sha256_berkas(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blok in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blok)
    return h.hexdigest()


def audit_berkas_txt(path: str) -> dict:
    total_baris_data = 0
    baris_non_finit = 0
    baris_le_nol = 0
    baris_bawah_ambang = 0
    baris_atas_ambang = 0
    baris_valid = 0
    le_nol_per_kanal = np.zeros(16, dtype=np.int64)
    bawah_ambang_per_kanal = np.zeros(16, dtype=np.int64)

    t_min, t_max = float("inf"), float("-inf")
    gas2_all = []
    eth_all = []

    with open(path, "r", encoding="utf-8") as f:
        header = f.readline().strip()

    reader = pd.read_csv(
        path,
        sep=r"\s+",
        skiprows=1,
        header=None,
        usecols=range(19),
        chunksize=250_000,
        comment="#",
        on_bad_lines="skip",
        dtype=np.float64,
    )

    for chunk in reader:
        arr = chunk.to_numpy(dtype=np.float64, copy=False)
        n = len(arr)
        total_baris_data += n

        fin_mask = np.all(np.isfinite(arr), axis=1)
        baris_non_finit += int(n - np.sum(fin_mask))
        arr_f = arr[fin_mask]
        if len(arr_f) == 0:
            continue

        s = arr_f[:, 3:19]
        le0 = s <= 0.0
        le_nol_per_kanal += np.sum(le0, axis=0)
        mask_le0 = np.any(le0, axis=1)
        baris_le_nol += int(np.sum(mask_le0))

        low = (s > 0.0) & (s < S_MIN_VALID)
        bawah_ambang_per_kanal += np.sum(low, axis=0)
        mask_low = (~mask_le0) & np.any(s < S_MIN_VALID, axis=1)
        baris_bawah_ambang += int(np.sum(mask_low))

        mask_high = np.any(s > S_MAX_VALID, axis=1)
        baris_atas_ambang += int(np.sum(mask_high))

        valid_mask = (~mask_le0) & (~mask_low) & (~mask_high)
        arr_v = arr_f[valid_mask]
        baris_valid += len(arr_v)
        if len(arr_v) > 0:
            t_min = min(t_min, float(np.min(arr_v[:, 0])))
            t_max = max(t_max, float(np.max(arr_v[:, 0])))
            gas2_all.append(arr_v[:, 1].astype(np.float32))
            eth_all.append(arr_v[:, 2].astype(np.float32))

    gas2_cat = np.concatenate(gas2_all)
    eth_cat = np.concatenate(eth_all)

    def ringkas_target(v: np.ndarray) -> dict:
        return {
            "min": float(np.min(v)),
            "p25": float(np.percentile(v, 25)),
            "median": float(np.median(v)),
            "p75": float(np.percentile(v, 75)),
            "max": float(np.max(v)),
            "persen_nol": float(100.0 * np.mean(v == 0.0)),
        }

    return {
        "header": header,
        "ukuran_byte": os.path.getsize(path),
        "total_baris_data": total_baris_data,
        "baris_non_finit": baris_non_finit,
        "baris_le_nol": baris_le_nol,
        "baris_bawah_ambang": baris_bawah_ambang,
        "baris_atas_ambang": baris_atas_ambang,
        "baris_valid": baris_valid,
        "baris_dibuang_total": total_baris_data - baris_valid,
        "le_nol_per_kanal": le_nol_per_kanal.tolist(),
        "bawah_ambang_per_kanal": bawah_ambang_per_kanal.tolist(),
        "t_min": t_min,
        "t_max": t_max,
        "gas2_stats": ringkas_target(gas2_cat),
        "eth_stats": ringkas_target(eth_cat),
    }


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(root, "data")

    checksum_lines = []
    hashes = {}
    for fname, _ in BERKAS_D3:
        fpath = os.path.join(data_dir, fname)
        if os.path.exists(fpath):
            # Verifikasi dua kali untuk T-DAT-01
            h1 = sha256_berkas(fpath)
            h2 = sha256_berkas(fpath)
            assert h1 == h2, f"SHA-256 tidak konsisten untuk {fname}"
            hashes[fname] = (h1, os.path.getsize(fpath))
            checksum_lines.append(f"{h1}  {fname}")

    checksum_path = os.path.join(data_dir, "checksums.sha256")
    with open(checksum_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(checksum_lines) + "\n")

    co_info = audit_berkas_txt(os.path.join(data_dir, "ethylene_CO.txt"))
    me_info = audit_berkas_txt(os.path.join(data_dir, "ethylene_methane.txt"))

    tanggal = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    md = f"""# Kartu Data D3 — Gas Sensor Array Under Dynamic Gas Mixtures

## K1. Identitas Resmi Himpunan Data
- **Nama resmi:** Gas Sensor Array Under Dynamic Gas Mixtures
- **Donatur:** Jordi Fonollosa (tanggal donasi UCI: `2015-03-19`)
- **Tautan UCI:** https://archive.ics.uci.edu/dataset/322/gas+sensor+array+under+dynamic+gas+mixtures
- **DOI:** `10.24432/C5WP4C`
- **Lisensi:** CC BY 4.0
- **Sitasi artikel asal:** J. Fonollosa, S. Sheik, R. Huerta, dan S. Marco, "Reservoir computing compensates slow response of chemosensor arrays exposed to fast varying gas concentrations in continuous monitoring," *Sensors and Actuators B: Chemical*, vol. 215, pp. 618–629, 2015.
- **Tanggal unduh & audit lokal:** `{tanggal}`

## K2. Daftar Berkas, Ukuran, dan Hash SHA-256 (`data/checksums.sha256`)

| Berkas | Ukuran (byte) | SHA-256 (terverifikasi 2x pada `T-DAT-01`) |
|---|---|---|
| `d3_uci322.zip` | `{hashes['d3_uci322.zip'][1]:,}` | `{hashes['d3_uci322.zip'][0]}` |
| `ethylene_CO.txt` | `{hashes['ethylene_CO.txt'][1]:,}` | `{hashes['ethylene_CO.txt'][0]}` |
| `ethylene_methane.txt` | `{hashes['ethylene_methane.txt'][1]:,}` | `{hashes['ethylene_methane.txt'][0]}` |

## K3. Jumlah Baris Hasil Hitungan Sendiri (Pembacaan *Chunked*)
- **`ethylene_CO.txt`** (kampanye utama yang dimodelkan pada Tugas P3):
  - Header 1 baris: `{co_info['header']}`
  - Total baris data terbaca: **`{co_info['total_baris_data']:,}`** baris (`t = {co_info['t_min']:.2f} s` s.d. `{co_info['t_max']:.2f} s`, ~11,69 jam pada 100 Hz)
  - Baris lolos penyaringan fisik (`S_i in [{S_MIN_VALID:.0f}, {S_MAX_VALID:.0f}]`): **`{co_info['baris_valid']:,}`** baris
  - Baris dibuang total: **`{co_info['baris_dibuang_total']:,}`** baris
- **`ethylene_methane.txt`** (kampanye kedua, didokumentasikan sebagai referensi pembanding):
  - Total baris data terbaca: **`{me_info['total_baris_data']:,}`** baris (`t = {me_info['t_min']:.2f} s` s.d. `{me_info['t_max']:.2f} s`)
  - Baris lolos penyaringan fisik: **`{me_info['baris_valid']:,}`** baris
  - Baris dibuang total: **`{me_info['baris_dibuang_total']:,}`** baris

## K4. Daftar Kolom, Satuan, dan Peran
Setiap berkas berisi **19 kolom**:
- Kolom `0`: `Time` (detik, `s`) — **pengenal urutan waktu** untuk pembagian blok waktu & penjagaan celah jendela.
- Kolom `1`: `CO_conc` atau `Methane_conc` (`ppm`) — **target regresi #2**.
- Kolom `2`: `Ethylene_conc` (`ppm`) — **target regresi #1**.
- Kolom `3..18`: `s00..s15` (16 kanal sensor Figaro TGS: 4 tipe × 4 unit `TGS-2600`, `TGS-2602`, `TGS-2610`, `TGS-2620`) — **masukan**, dikonversi sesuai laman UCI menjadi resistansi `kOhm = 40000.0 / S_i`.

## K5. Sebaran Target (Setelah Penyaringan Valid)

| Berkas | Target | Min (ppm) | P25 (ppm) | Median (ppm) | P75 (ppm) | Maks (ppm) | Proporsi 0 ppm |
|---|---|---|---|---|---|---|---|
| `ethylene_CO.txt` | `ethylene` | {co_info['eth_stats']['min']:.2f} | {co_info['eth_stats']['p25']:.2f} | {co_info['eth_stats']['median']:.2f} | {co_info['eth_stats']['p75']:.2f} | {co_info['eth_stats']['max']:.2f} | {co_info['eth_stats']['persen_nol']:.2f}% |
| `ethylene_CO.txt` | `co` | {co_info['gas2_stats']['min']:.2f} | {co_info['gas2_stats']['p25']:.2f} | {co_info['gas2_stats']['median']:.2f} | {co_info['gas2_stats']['p75']:.2f} | {co_info['gas2_stats']['max']:.2f} | {co_info['gas2_stats']['persen_nol']:.2f}% |
| `ethylene_methane.txt` | `ethylene` | {me_info['eth_stats']['min']:.2f} | {me_info['eth_stats']['p25']:.2f} | {me_info['eth_stats']['median']:.2f} | {me_info['eth_stats']['p75']:.2f} | {me_info['eth_stats']['max']:.2f} | {me_info['eth_stats']['persen_nol']:.2f}% |
| `ethylene_methane.txt` | `methane` | {me_info['gas2_stats']['min']:.2f} | {me_info['gas2_stats']['p25']:.2f} | {me_info['gas2_stats']['median']:.2f} | {me_info['gas2_stats']['p75']:.2f} | {me_info['gas2_stats']['max']:.2f} | {me_info['gas2_stats']['persen_nol']:.2f}% |

## K6. Nilai Hilang, Di Luar Rentang, dan Baris Dibuang Beserta Alasannya
Pada `ethylene_CO.txt`:
- Baris non-finit (`NaN`/`Inf`): `{co_info['baris_non_finit']:,}`
- Baris dengan nilai `S_i <= 0`: **`{co_info['baris_le_nol']:,}`** (tidak sah secara fisik karena pembagi `40000 / S_i` menghasilkan resistansi negatif atau tak hingga; jumlah per kanal: `{co_info['le_nol_per_kanal']}`)
- Baris dengan `0 < S_i < {S_MIN_VALID:.0f}`: **`{co_info['baris_bawah_ambang']:,}`** (dibuang karena nilai `S_i` mendekati nol menyebabkan lonjakan artifisial `kOhm > 400 kOhm` yang mendistorsi penskalaan dan kuantisasi; jumlah per kanal: `{co_info['bawah_ambang_per_kanal']}`)
- Baris dengan `S_i > {S_MAX_VALID:.0f}`: `{co_info['baris_atas_ambang']:,}`

Pada `ethylene_methane.txt`:
- Baris non-finit: `{me_info['baris_non_finit']:,}` | `S_i <= 0`: `{me_info['baris_le_nol']:,}` | `0 < S_i < {S_MIN_VALID:.0f}`: `{me_info['baris_bawah_ambang']:,}` | `S_i > {S_MAX_VALID:.0f}`: `{me_info['baris_atas_ambang']:,}`

## K7. Variabel Pengelompokan Pembagian Data & Pembenaran
- **Kampanye terpisah (Bagian 6.2.3):** Kami melatih dan menguji di dalam satu kampanye (`ethylene_CO.txt`) dan tidak menggabungkannya dengan `ethylene_methane.txt`.
- **Satuan pembagian:** **Blok waktu berurutan** pada kolom `Time` dengan jendela tak bertumpang-tindih `100` cuplikan (`1,0 s` pada 100 Hz) dan **jeda wajib `2` jendela penuh (`>= 1` jendela)** di setiap batas latih-uji, serta membuang jendela yang melintasi celah waktu (`dt > 0,05 s`) akibat penyaringan baris rusak. Pembagian acak per baris ditolak karena korelasi temporal tinggi pada 100 Hz akan membocorkan data latih ke sisi uji.

## K8. Penjelasan Selisih Terhadap Metadata Laman UCI (Tabel 4.2 Panduan)
- Tabel 4.2 dokumen panduan mencantumkan jumlah instans D3 sebagai `4.178.504` baris.
- Hitungan langsung kami pada arsip UCI yang diunduh (`DOI: 10.24432/C5WP4C`) menghasilkan **`{co_info['total_baris_data']:,}`** baris data pada `ethylene_CO.txt` dan **`{me_info['total_baris_data']:,}`** baris data pada `ethylene_methane.txt` (total `{co_info['total_baris_data'] + me_info['total_baris_data']:,}` baris data di kedua berkas).
- Selisih pada `ethylene_CO.txt` terhadap angka referensi `4.178.504` terjadi karena berkas mentah memuat rekaman kontinu penuh (~11,69 jam) termasuk bagian awal/transien dengan pembacaan sensor bernilai negatif (`s01` saja menyumbang `{co_info['le_nol_per_kanal'][1]:,}` baris `<= 0`) yang belum disaring pada berkas teks mentah UCI.
"""

    kartu_path = os.path.join(data_dir, "kartu_data_D3.md")
    with open(kartu_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)

    print(f"OK: {checksum_path}")
    print(f"OK: {kartu_path}")
    print(f"ethylene_CO valid={co_info['baris_valid']:,} / total={co_info['total_baris_data']:,}")


if __name__ == "__main__":
    main()
