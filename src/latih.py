#!/usr/bin/env python3
"""
Bagian 5.3.3, 5.3.4, & 6.3 — Validasi silang bersarang bebas kebocoran,
pelatihan model garis dasar (16 fitur mean) dan model utama (64 fitur Ridge),
serta pelaporan metrik per lipatan + sebaran residu.
"""

import csv
import hashlib
import json
import os
import platform
import sys

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from konfig import akar_proyek, muat_konfigurasi
from praproses import bagi_blok_waktu_dengan_jeda, pasang_penskalaan_latih, terapkan_penskalaan


def hitung_metrik_target(y_true: np.ndarray, y_pred: np.ndarray, target_names: list) -> dict:
    hasil = {}
    for gi, gname in enumerate(target_names):
        yt = y_true[:, gi]
        yp = np.maximum(y_pred[:, gi], 0.0)
        err = yp - yt
        hasil[f"mae_{gname}"] = float(mean_absolute_error(yt, yp))
        hasil[f"rmse_{gname}"] = float(np.sqrt(mean_squared_error(yt, yp)))
        hasil[f"bias_{gname}"] = float(np.mean(err))
        hasil[f"r2_{gname}"] = float(r2_score(yt, yp))
    return hasil


def main():
    root = akar_proyek()
    cfg = muat_konfigurasi()

    manifes_path = os.path.join(root, "hasil", "manifes_uji.json")
    sha_path = manifes_path + ".sha256"
    if not os.path.exists(manifes_path) or not os.path.exists(sha_path):
        raise FileNotFoundError("manifes_uji.json belum dibekukan! Jalankan src/praproses.py --bekukan dahulu.")

    with open(manifes_path, "rb") as f:
        actual_m_sha = hashlib.sha256(f.read()).hexdigest()
    with open(sha_path, "r", encoding="utf-8") as f:
        expected_m_sha = f.read().strip().split()[0]
    if actual_m_sha != expected_m_sha:
        raise ValueError("Hash manifes_uji.json berubah setelah pembekuan!")

    with open(manifes_path, "r", encoding="utf-8") as f:
        manifes = json.load(f)

    cache_path = os.path.join(root, cfg["data"]["berkas_cache_jendela"])
    npz = np.load(cache_path)
    X, y, t = npz["X"], npz["y"], npz["t"]

    seed = int(cfg["validasi"]["seed"])
    n_folds = int(cfg["validasi"]["n_lipatan"])
    gap_w = int(cfg["validasi"]["jeda_jendela"])
    alphas = [float(a) for a in cfg["validasi"]["kandidat_alpha"]]
    target_names = ["ethylene", "co"]

    folds = bagi_blok_waktu_dengan_jeda(len(X), n_folds=n_folds, gap_windows=gap_w)
    skor_lipatan = []

    for fold_id, (tr_idx, te_idx) in enumerate(folds):
        # Lingkar dalam untuk menyetel alpha tanpa melihat te_idx
        best_alpha = alphas[0]
        best_inner_mae = float("inf")
        mid = len(tr_idx) // 2
        in_tr, in_val = tr_idx[: max(1, mid - gap_w)], tr_idx[mid + gap_w :]

        if len(in_tr) > 10 and len(in_val) > 10:
            sc_in = pasang_penskalaan_latih(X[in_tr])
            X_in_tr = terapkan_penskalaan(sc_in, X[in_tr])
            X_in_val = terapkan_penskalaan(sc_in, X[in_val])
            for a in alphas:
                m_in = Ridge(alpha=a, random_state=seed).fit(X_in_tr, y[in_tr])
                p_in = np.maximum(m_in.predict(X_in_val), 0.0)
                mae_eth = mean_absolute_error(y[in_val, 0], p_in[:, 0])
                mae_co = mean_absolute_error(y[in_val, 1], p_in[:, 1]) / 30.0
                skor_gab = mae_eth + mae_co
                if skor_gab < best_inner_mae:
                    best_inner_mae = skor_gab
                    best_alpha = a

        sc_out = pasang_penskalaan_latih(X[tr_idx])
        X_tr_std = terapkan_penskalaan(sc_out, X[tr_idx])
        X_te_std = terapkan_penskalaan(sc_out, X[te_idx])

        # 1. Garis dasar: Ridge(alpha=100) hanya memakai 16 fitur mean (kolom 0..15)
        model_base = Ridge(alpha=100.0, random_state=seed).fit(X_tr_std[:, :16], y[tr_idx])
        pred_base = model_base.predict(X_te_std[:, :16])
        met_base = hitung_metrik_target(y[te_idx], pred_base, target_names)

        # 2. Model utama: Ridge(best_alpha) dengan seluruh 64 fitur jendela
        model_main = Ridge(alpha=best_alpha, random_state=seed).fit(X_tr_std, y[tr_idx])
        pred_main = model_main.predict(X_te_std)
        met_main = hitung_metrik_target(y[te_idx], pred_main, target_names)

        row = {"lipatan": fold_id + 1, "alpha": best_alpha}
        row.update(met_main)
        for k, v in met_base.items():
            row[f"dasar_{k}"] = v
        skor_lipatan.append(row)

    csv_path = os.path.join(root, "hasil", "skor_per_lipatan.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(skor_lipatan[0].keys()))
        writer.writeheader()
        writer.writerows(skor_lipatan)

    # Latih model final HANYA pada train_final_idx (blok sebelum himpunan uji beku)
    train_final_idx, test_final_idx = folds[-1]
    scaler_final = pasang_penskalaan_latih(X[train_final_idx])
    alpha_final = skor_lipatan[-1]["alpha"]
    model_final = Ridge(alpha=alpha_final, random_state=seed).fit(
        terapkan_penskalaan(scaler_final, X[train_final_idx]), y[train_final_idx]
    )

    pred_test_f32 = np.maximum(
        model_final.predict(terapkan_penskalaan(scaler_final, X[test_final_idx])), 0.0
    ).astype(np.float32)

    # Simpan berkas residu untuk diagram sebar & distribusi residu (Tabel 5.2)
    residu_path = os.path.join(root, "hasil", "residu_P3.csv")
    with open(residu_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["idx_uji", "waktu_s", "true_eth", "pred_eth", "residu_eth", "true_co", "pred_co", "residu_co"])
        for i, gi in enumerate(test_final_idx):
            re = float(pred_test_f32[i, 0] - y[gi, 0])
            rc = float(pred_test_f32[i, 1] - y[gi, 1])
            w.writerow([int(gi), f"{t[gi]:.2f}", f"{y[gi,0]:.4f}", f"{pred_test_f32[i,0]:.4f}", f"{re:.4f}", f"{y[gi,1]:.4f}", f"{pred_test_f32[i,1]:.4f}", f"{rc:.4f}"])

    with open(os.path.join(root, "hasil", "ringkasan_muat.json"), "r", encoding="utf-8") as f:
        rm = json.load(f)

    metrik = {
        "tugas": "P3",
        "dataset": "D3",
        "dataset_doi": cfg["proyek"]["dataset_doi"],
        "kampanye": cfg["data"]["kampanye"],
        "sintetis_demo": False,
        "manifes_uji_sha256": actual_m_sha,
        "baris_terbaca_total": rm["baris_total_data"],
        "baris_valid": rm["baris_valid"],
        "baris_dibuang": rm["baris_dibuang"],
        "jendela_valid": rm["jendela_valid"],
        "seed": seed,
        "alpha_final": alpha_final,
        "lipatan": skor_lipatan,
    }
    with open(os.path.join(root, "hasil", "metrik_P3.json"), "w", encoding="utf-8") as f:
        json.dump(metrik, f, indent=2)

    np.savez(
        os.path.join(root, "hasil", "model_terlatih.npz"),
        mean=scaler_final.mean_.astype(np.float32),
        scale=scaler_final.scale_.astype(np.float32),
        weights=model_final.coef_.astype(np.float32),
        bias=model_final.intercept_.astype(np.float32),
        train_final_idx=train_final_idx,
        test_final_idx=test_final_idx,
    )

    import pandas, sklearn, yaml, paho.mqtt
    lingk_path = os.path.join(root, "hasil", "lingkungan.txt")
    with open(lingk_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"python={sys.version.split()[0]}\n")
        f.write(f"platform={platform.platform()}\n")
        f.write(f"numpy={np.__version__}\n")
        f.write(f"pandas={pandas.__version__}\n")
        f.write(f"scikit-learn={sklearn.__version__}\n")
        f.write(f"pyyaml={yaml.__version__}\n")
        f.write(f"paho-mqtt={paho.mqtt.__version__}\n")
        f.write(f"seed={seed}\n")

    print("OK: Pelatihan selesai. Ringkasan 5-lipatan:")
    for r in skor_lipatan:
        print(
            f"  Lipatan {r['lipatan']} (alpha={r['alpha']}): "
            f"eth MAE={r['mae_ethylene']:.3f} R2={r['r2_ethylene']:.3f} (dasar MAE={r['dasar_mae_ethylene']:.3f}) | "
            f"CO MAE={r['mae_co']:.2f} R2={r['r2_co']:.3f} (dasar MAE={r['dasar_mae_co']:.2f})"
        )


if __name__ == "__main__":
    main()
