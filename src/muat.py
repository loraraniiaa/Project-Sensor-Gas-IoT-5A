#!/usr/bin/env python3
"""
Bagian 5.3.1 — Pembacaan bertahap (chunked) D3, verifikasi SHA-256,
penyaringan fisik, dan pembentukan jendela waktu kontinu.
"""

import hashlib
import json
import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from konfig import akar_proyek, muat_konfigurasi


def sha256_berkas(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blok in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blok)
    return h.hexdigest()


def verifikasi_checksum(root: str, rel_data_path: str) -> str:
    cs_path = os.path.join(root, "data", "checksums.sha256")
    if not os.path.exists(cs_path):
        raise FileNotFoundError(f"Checksum belum ada: {cs_path}. Jalankan tools/buat_kartu_data.py terlebih dahulu.")
    target_name = os.path.basename(rel_data_path)
    expected = None
    with open(cs_path, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) == 2 and parts[1] == target_name:
                expected = parts[0]
                break
    if expected is None:
        raise ValueError(f"Entri {target_name} tidak ditemukan pada {cs_path}")
    actual = sha256_berkas(os.path.join(root, rel_data_path))
    if actual != expected:
        raise ValueError(f"SHA-256 {target_name} tidak cocok! expected={expected} actual={actual}")
    return actual


def muat_dan_bangun_jendela(cfg: dict) -> dict:
    root = akar_proyek()
    rel_path = cfg["data"]["berkas_kampanye"]
    data_path = os.path.join(root, rel_path)
    data_sha = verifikasi_checksum(root, rel_path)

    s_min = float(cfg["data"]["s_min_valid"])
    s_max = float(cfg["data"]["s_max_valid"])
    win_len = int(cfg["data"]["panjang_jendela"])
    step_len = int(cfg["data"]["langkah_jendela"])
    max_dt = float(cfg["data"]["max_jeda_waktu_s"])

    baris_total = 0
    baris_valid = 0
    baris_dibuang = 0
    jendela_dibuang_celah = 0

    X_list = []
    y_list = []
    t_list = []
    s_raw_windows = []  # simpan cuplikan terjarang untuk replay mentah di papan

    carry = np.empty((0, 19), dtype=np.float64)
    reader = pd.read_csv(
        data_path,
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
        baris_total += len(arr)

        fin_mask = np.all(np.isfinite(arr), axis=1)
        range_mask = np.all((arr[:, 3:19] >= s_min) & (arr[:, 3:19] <= s_max), axis=1)
        valid_mask = fin_mask & range_mask

        n_v = int(np.sum(valid_mask))
        baris_valid += n_v
        baris_dibuang += int(len(arr) - n_v)

        arr_v = arr[valid_mask]
        if len(arr_v) == 0:
            continue

        if len(carry) > 0:
            arr_v = np.vstack([carry, arr_v])
            carry = np.empty((0, 19), dtype=np.float64)

        n_win = len(arr_v) // step_len
        if n_win == 0:
            carry = arr_v
            continue

        used = n_win * win_len
        blocks = arr_v[:used].reshape(n_win, win_len, 19)
        carry = arr_v[used:]

        # Pastikan tidak ada jendela yang melintasi celah waktu (dt > max_dt)
        dt = np.diff(blocks[:, :, 0], axis=1)
        kontinu_mask = np.all((dt >= 0.0) & (dt <= max_dt), axis=1)
        jendela_dibuang_celah += int(n_win - np.sum(kontinu_mask))

        blocks_ok = blocks[kontinu_mask]
        if len(blocks_ok) == 0:
            continue

        s_ok = blocks_ok[:, :, 3:19].astype(np.float32)
        kohm = (40000.0 / s_ok).astype(np.float32)
        mean_v = np.mean(kohm, axis=1)
        std_v = np.std(kohm, axis=1)
        min_v = np.min(kohm, axis=1)
        max_v = np.max(kohm, axis=1)
        feats = np.concatenate([mean_v, std_v, min_v, max_v], axis=1).astype(np.float32)

        # Kolom [0]=Time, [1]=CO, [2]=Ethylene -> target [ethylene, co]
        targets = np.stack([blocks_ok[:, -1, 2], blocks_ok[:, -1, 1]], axis=1).astype(np.float32)
        times = blocks_ok[:, -1, 0].astype(np.float64)

        X_list.append(feats)
        y_list.append(targets)
        t_list.append(times)
        s_raw_windows.append(s_ok)

    X_all = np.concatenate(X_list, axis=0)
    y_all = np.concatenate(y_list, axis=0)
    t_all = np.concatenate(t_list, axis=0)
    S_all = np.concatenate(s_raw_windows, axis=0)

    cache_path = os.path.join(root, cfg["data"]["berkas_cache_jendela"])
    np.savez_compressed(cache_path, X=X_all, y=y_all, t=t_all, S_raw=S_all)

    ringkasan = {
        "berkas": rel_path,
        "sha256": data_sha,
        "baris_total_data": baris_total,
        "baris_valid": baris_valid,
        "baris_dibuang": baris_dibuang,
        "jendela_valid": int(len(X_all)),
        "jendela_dibuang_celah_waktu": jendela_dibuang_celah,
        "panjang_jendela": win_len,
        "s_min_valid": s_min,
        "s_max_valid": s_max,
    }
    os.makedirs(os.path.join(root, "hasil"), exist_ok=True)
    with open(os.path.join(root, "hasil", "ringkasan_muat.json"), "w", encoding="utf-8") as f:
        json.dump(ringkasan, f, indent=2)
    return ringkasan


def main():
    cfg = muat_konfigurasi()
    info = muat_dan_bangun_jendela(cfg)
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
