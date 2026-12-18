#!/usr/bin/env python3
"""
Bagian 7.4 & 8.2 — Memilih 100 vektor acuan (termasuk nilai ekstrem min/max)
dari himpunan uji final, membangkitkan hasil/vektor_acuan.csv, serta menyimpan
10 cuplikan jendela mentah S_i untuk mode replay di papan.
"""

import csv
import os
import sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from konfig import akar_proyek, muat_konfigurasi


def kuantisasi_i8(weights: np.ndarray):
    q = np.zeros_like(weights, dtype=np.int8)
    scales = np.zeros(weights.shape[0], dtype=np.float32)
    for r in range(weights.shape[0]):
        max_abs = float(np.max(np.abs(weights[r])))
        scale = max_abs / 127.0 if max_abs > 1e-12 else 1.0
        q[r] = np.clip(np.round(weights[r] / scale), -127, 127).astype(np.int8)
        scales[r] = np.float32(scale)
    return q, scales


def inferensi_i8(X: np.ndarray, mean: np.ndarray, scale: np.ndarray, w_q: np.ndarray, w_scale: np.ndarray, bias: np.ndarray) -> np.ndarray:
    sc = np.where(np.abs(scale) > 1e-12, scale, 1.0)
    X_std = (X - mean) / sc
    w_deq = w_q.astype(np.float32) * w_scale[:, None]
    out = X_std @ w_deq.T + bias[None, :]
    return np.maximum(out, 0.0).astype(np.float32)


def inferensi_f32(X: np.ndarray, mean: np.ndarray, scale: np.ndarray, weights: np.ndarray, bias: np.ndarray) -> np.ndarray:
    sc = np.where(np.abs(scale) > 1e-12, scale, 1.0)
    X_std = (X - mean) / sc
    out = X_std @ weights.T + bias[None, :]
    return np.maximum(out, 0.0).astype(np.float32)


def main():
    root = akar_proyek()
    cfg = muat_konfigurasi()
    seed = int(cfg["validasi"]["seed"])
    n_ref = int(cfg["model"]["jumlah_vektor_acuan"])
    n_replay = int(cfg["model"]["jumlah_cuplikan_replay"])

    m = np.load(os.path.join(root, "hasil", "model_terlatih.npz"))
    npz = np.load(os.path.join(root, cfg["data"]["berkas_cache_jendela"]))
    X, y, S_raw = npz["X"], npz["y"], npz["S_raw"]
    test_idx = m["test_final_idx"]

    X_test = X[test_idx]
    y_test = y[test_idx]
    S_test = S_raw[test_idx]

    # Sertakan kasus batas min/max untuk ethylene & CO (T-INF-02)
    extremes = [
        int(np.argmin(y_test[:, 0])),
        int(np.argmax(y_test[:, 0])),
        int(np.argmin(y_test[:, 1])),
        int(np.argmax(y_test[:, 1])),
    ]
    extremes_uniq = list(dict.fromkeys(extremes))
    rng = np.random.default_rng(seed)
    rem = [i for i in range(len(X_test)) if i not in extremes_uniq]
    picked = rng.choice(rem, size=min(n_ref - len(extremes_uniq), len(rem)), replace=False).tolist()
    ref_local_idx = (extremes_uniq + picked)[:n_ref]

    X_ref = X_test[ref_local_idx]
    y_ref_true = y_test[ref_local_idx]
    S_replay = S_test[ref_local_idx[:n_replay]]
    y_replay_true = y_ref_true[:n_replay]

    w_q, w_scale = kuantisasi_i8(m["weights"])
    y_ref_f32 = inferensi_f32(X_ref, m["mean"], m["scale"], m["weights"], m["bias"])
    y_ref_i8 = inferensi_i8(X_ref, m["mean"], m["scale"], w_q, w_scale, m["bias"])

    vektor_csv = os.path.join(root, "hasil", "vektor_acuan.csv")
    with open(vektor_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["idx", "true_eth", "true_co", "py_f32_eth", "py_f32_co", "py_i8_eth", "py_i8_co"])
        for i in range(len(X_ref)):
            w.writerow([
                i,
                f"{y_ref_true[i,0]:.4f}", f"{y_ref_true[i,1]:.4f}",
                f"{y_ref_f32[i,0]:.6f}", f"{y_ref_f32[i,1]:.6f}",
                f"{y_ref_i8[i,0]:.6f}", f"{y_ref_i8[i,1]:.6f}",
            ])

    np.savez_compressed(
        os.path.join(root, "hasil", "acuan_tertanam.npz"),
        X_ref=X_ref,
        y_ref_true=y_ref_true,
        y_ref_f32=y_ref_f32,
        y_ref_i8=y_ref_i8,
        S_replay=S_replay,
        y_replay_true=y_replay_true,
    )
    print(f"OK: {vektor_csv} ({len(X_ref)} vektor acuan + {len(S_replay)} jendela replay mentah)")


if __name__ == "__main__":
    main()
