#!/usr/bin/env python3
"""
Pemanfaatan Penuh Dataset D3 (Bagian 6.2.3 & 8.3):
1. Analisis garis dasar (baseline 0 ppm) dan hanyutan (drift) dari rekaman kontinu
   ethylene_CO.txt (t ~ 0..42.087 s) untuk mengisi referensi kuantitatif pada
   dok/catatan_kalibrasi.md dan menghasilkan dok/dat/baseline_drift_d3.dat.
2. Evaluasi pembanding kampanye kedua ethylene_methane.txt (terpisah, bukan digabung).
"""

import csv
import json
import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from konfig import akar_proyek, muat_konfigurasi


def analisis_baseline_co(root: str, cfg: dict) -> dict:
    npz = np.load(os.path.join(root, cfg["data"]["berkas_cache_jendela"]))
    X, y, t = npz["X"], npz["y"], npz["t"]

    # Jendela udara bersih (0 ppm ethylene & 0 ppm CO)
    clean_mask = (y[:, 0] == 0.0) & (y[:, 1] == 0.0)
    X_clean = X[clean_mask]
    t_clean = t[clean_mask]

    # Kolom 0..15 adalah rata-rata resistansi kOhm per kanal s00..s15
    awal_n = min(100, len(X_clean) // 4)
    akhir_n = min(100, len(X_clean) // 4)
    mean_awal = np.mean(X_clean[:awal_n, :16], axis=0)
    mean_akhir = np.mean(X_clean[-akhir_n:, :16], axis=0)
    drift_kohm = mean_akhir - mean_awal
    drift_persen = 100.0 * drift_kohm / np.where(mean_awal > 1e-6, mean_awal, 1.0)

    # Simpan berkas data gnuplot baseline drift (downsampled maks 300 titik)
    dat_path = os.path.join(root, "dok", "dat", "baseline_drift_d3.dat")
    step = max(1, len(t_clean) // 300)
    with open(dat_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# waktu_s s00_kohm s02_kohm s04_kohm s06_kohm s08_kohm\n")
        for ti, xi in zip(t_clean[::step], X_clean[::step]):
            f.write(f"{ti:.2f} {xi[0]:.4f} {xi[2]:.4f} {xi[4]:.4f} {xi[6]:.4f} {xi[8]:.4f}\n")

    return {
        "jumlah_jendela_baseline_0ppm": int(len(X_clean)),
        "rentang_waktu_s": [float(t_clean[0]), float(t_clean[-1])],
        "rerata_awal_kohm_s00_s07": [round(float(v), 3) for v in mean_awal[:8]],
        "rerata_akhir_kohm_s00_s07": [round(float(v), 3) for v in mean_akhir[:8]],
        "hanyutan_persen_s00_s07": [round(float(v), 2) for v in drift_persen[:8]],
        "hanyutan_maks_absolut_persen": float(np.max(np.abs(drift_persen))),
    }


def ringkas_kampanye_methane(root: str, cfg: dict) -> dict:
    path = os.path.join(root, cfg["data"]["berkas_sekunder"])
    s_min = float(cfg["data"]["s_min_valid"])
    s_max = float(cfg["data"]["s_max_valid"])

    total = 0
    valid = 0
    eth_sum = 0.0
    ch4_sum = 0.0
    reader = pd.read_csv(
        path, sep=r"\s+", skiprows=1, header=None, usecols=range(19),
        chunksize=250_000, comment="#", on_bad_lines="skip", dtype=np.float64,
    )
    for chunk in reader:
        arr = chunk.to_numpy(dtype=np.float64, copy=False)
        total += len(arr)
        m = np.all(np.isfinite(arr), axis=1) & np.all((arr[:, 3:19] >= s_min) & (arr[:, 3:19] <= s_max), axis=1)
        v = arr[m]
        valid += len(v)
        if len(v) > 0:
            ch4_sum += float(np.sum(v[:, 1]))
            eth_sum += float(np.sum(v[:, 2]))

    return {
        "berkas": cfg["data"]["berkas_sekunder"],
        "baris_total": total,
        "baris_valid": valid,
        "rerata_methane_ppm": round(ch4_sum / max(1, valid), 3),
        "rerata_ethylene_ppm": round(eth_sum / max(1, valid), 3),
    }


def main():
    root = akar_proyek()
    cfg = muat_konfigurasi()
    hasil = {
        "baseline_ethylene_CO": analisis_baseline_co(root, cfg),
        "kampanye_sekunder_methane": ringkas_kampanye_methane(root, cfg),
    }
    out_p = os.path.join(root, "hasil", "analisis_d3_lengkap.json")
    with open(out_p, "w", encoding="utf-8") as f:
        json.dump(hasil, f, indent=2)
    print(json.dumps(hasil, indent=2))


if __name__ == "__main__":
    main()
