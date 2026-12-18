#!/usr/bin/env python3
"""
Bagian 5.3.2 & 6 — Pembagian blok waktu dengan jeda (D3),
pembekuan manifes uji (hasil/manifes_uji.json + .sha256),
penskalaan strictly-in-fold (T-VAL-03), dan uji unit pencegahan kebocoran.
"""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

import numpy as np
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from konfig import akar_proyek, muat_konfigurasi


def bagi_blok_waktu_dengan_jeda(n_windows: int, n_folds: int = 5, gap_windows: int = 2):
    """Protokol D3 (Bagian 6.2.3): blok waktu berurutan dengan jeda >= 1 jendela penuh."""
    if gap_windows < 1:
        raise ValueError("gap_windows wajib >= 1 sesuai Bagian 6.2.3")
    fold_size = n_windows // n_folds
    folds = []
    for k in range(n_folds):
        test_start = k * fold_size
        test_end = (k + 1) * fold_size if k < n_folds - 1 else n_windows
        train_idx = [
            idx for idx in range(n_windows)
            if idx < test_start - gap_windows or idx >= test_end + gap_windows
        ]
        test_idx = list(range(test_start, test_end))
        folds.append((np.array(train_idx, dtype=np.int64), np.array(test_idx, dtype=np.int64)))
    return folds


def pasang_penskalaan_latih(X_train: np.ndarray) -> StandardScaler:
    """Hitung rata-rata dan simpangan baku HANYA dari lipatan latih (T-VAL-03)."""
    return StandardScaler().fit(X_train)


def terapkan_penskalaan(scaler: StandardScaler, X: np.ndarray) -> np.ndarray:
    return scaler.transform(X).astype(np.float32)


def bekukan_manifes(cfg: dict) -> str:
    root = akar_proyek()
    cache_path = os.path.join(root, cfg["data"]["berkas_cache_jendela"])
    if not os.path.exists(cache_path):
        raise FileNotFoundError(f"Cache jendela belum ada: {cache_path}. Jalankan src/muat.py dulu.")

    data = np.load(cache_path)
    n_win = len(data["X"])
    t_arr = data["t"]

    n_folds = int(cfg["validasi"]["n_lipatan"])
    gap_w = int(cfg["validasi"]["jeda_jendela"])
    folds = bagi_blok_waktu_dengan_jeda(n_win, n_folds=n_folds, gap_windows=gap_w)
    train_final_idx, test_final_idx = folds[-1]

    manifes = {
        "schema_version": "1.0",
        "dataset": cfg["proyek"]["dataset"],
        "dataset_doi": cfg["proyek"]["dataset_doi"],
        "kampanye": cfg["data"]["kampanye"],
        "sintetis_demo": False,
        "protokol": "blok-waktu-dengan-jeda",
        "panjang_jendela_sampel": int(cfg["data"]["panjang_jendela"]),
        "lebar_jeda_jendela": gap_w,
        "jumlah_jendela_total": int(n_win),
        "jumlah_jendela_dibuang_jeda": int(n_win - len(train_final_idx) - len(test_final_idx)),
        "jumlah_jendela_latih": int(len(train_final_idx)),
        "jumlah_jendela_uji": int(len(test_final_idx)),
        "rentang_indeks_latih": [int(train_final_idx[0]), int(train_final_idx[-1])],
        "rentang_indeks_uji": [int(test_final_idx[0]), int(test_final_idx[-1])],
        "rentang_waktu_uji_s": [float(t_arr[test_final_idx[0]]), float(t_arr[test_final_idx[-1]])],
        "seed": int(cfg["validasi"]["seed"]),
        "dibekukan_pada": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    manifes_path = os.path.join(root, "hasil", "manifes_uji.json")
    os.makedirs(os.path.dirname(manifes_path), exist_ok=True)
    with open(manifes_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifes, f, indent=2)
        f.write("\n")

    with open(manifes_path, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    sha_path = manifes_path + ".sha256"
    with open(sha_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{sha}  manifes_uji.json\n")

    print(f"OK: {manifes_path} dibekukan (sha256: {sha})")
    return sha


def uji_unit_kebocoran():
    """Uji unit T-VAL-01 & T-VAL-03: pastikan nol tumpang tindih, jeda >= 1, & scaler bebas uji."""
    folds = bagi_blok_waktu_dengan_jeda(100, n_folds=5, gap_windows=2)
    for tr, te in folds:
        assert len(set(tr).intersection(set(te))) == 0, "Kebocoran indeks latih & uji!"
        for idx in te:
            assert all(abs(idx - t) > 2 for t in tr), "Jendela melanggar lebar jeda!"

    rng = np.random.default_rng(42)
    X_tr = rng.normal(0.0, 1.0, size=(50, 4))
    X_te_ekstrem = rng.normal(1000.0, 50.0, size=(20, 4))
    sc = pasang_penskalaan_latih(X_tr)
    assert np.all(np.abs(sc.mean_) < 2.0), "Scaler tercemar nilai ekstrem uji!"
    _ = terapkan_penskalaan(sc, X_te_ekstrem)
    print("UJI UNIT T-VAL-01 & T-VAL-03 LULUS: bebas kebocoran waktu, jendela, dan penskalaan.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bekukan", action="store_true", help="Bekukan manifes_uji.json + .sha256")
    parser.add_argument("--uji-unit", action="store_true", help="Jalankan uji unit T-VAL-03")
    args = parser.parse_args()

    if args.uji_unit:
        uji_unit_kebocoran()
    if args.bekukan or not args.uji_unit:
        cfg = muat_konfigurasi()
        bekukan_manifes(cfg)


if __name__ == "__main__":
    main()
