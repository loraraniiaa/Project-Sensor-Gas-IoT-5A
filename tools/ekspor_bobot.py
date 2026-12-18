#!/usr/bin/env python3
"""
Bagian 7.3 — Kuantisasi bobot (int8), penegakan Gerbang Mutu G3
(anggaran memori + ambang selisih kuantisasi f32 vs i8), dan pembangkitan
otomatis firmware/src/model.rs beserta hash SHA-256.
"""

import hashlib
import json
import os
import sys
import numpy as np
from sklearn.metrics import mean_absolute_error, mean_squared_error

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from konfig import akar_proyek, muat_konfigurasi
from buat_vektor_acuan import inferensi_f32, inferensi_i8, kuantisasi_i8


def fmt_f32(arr: np.ndarray) -> str:
    return ", ".join(f"{float(v):.8e}" for v in arr)


def fmt_i8(arr: np.ndarray) -> str:
    return ", ".join(str(int(v)) for v in arr)


def main():
    root = akar_proyek()
    cfg = muat_konfigurasi()
    seed = int(cfg["validasi"]["seed"])

    m = np.load(os.path.join(root, "hasil", "model_terlatih.npz"))
    acuan = np.load(os.path.join(root, "hasil", "acuan_tertanam.npz"))
    npz = np.load(os.path.join(root, cfg["data"]["berkas_cache_jendela"]))
    X_test = npz["X"][m["test_final_idx"]]
    y_test = npz["y"][m["test_final_idx"]]

    w_q, w_scale = kuantisasi_i8(m["weights"])
    bobot_bytes = (
        w_q.nbytes
        + w_scale.nbytes
        + m["bias"].nbytes
        + m["mean"].nbytes
        + m["scale"].nbytes
    )

    anggaran_bobot = int(cfg["model"]["anggaran_bobot_byte"])
    if bobot_bytes > anggaran_bobot:
        raise RuntimeError(f"GERBANG G3 GAGAL: ukuran bobot {bobot_bytes} B > anggaran {anggaran_bobot} B")

    pred_f32 = inferensi_f32(X_test, m["mean"], m["scale"], m["weights"], m["bias"])
    pred_i8 = inferensi_i8(X_test, m["mean"], m["scale"], w_q, w_scale, m["bias"])

    diff_ref_eth = float(np.max(np.abs(acuan["y_ref_f32"][:, 0] - acuan["y_ref_i8"][:, 0])))
    diff_ref_co = float(np.max(np.abs(acuan["y_ref_f32"][:, 1] - acuan["y_ref_i8"][:, 1])))
    amb_eth = float(cfg["model"]["ambang_kuantisasi_eth_ppm"])
    amb_co = float(cfg["model"]["ambang_kuantisasi_co_ppm"])

    g3_lulus = (diff_ref_eth <= amb_eth) and (diff_ref_co <= amb_co)
    if not g3_lulus:
        raise RuntimeError(
            f"GERBANG G3 GAGAL: selisih kuantisasi eth={diff_ref_eth:.4f} (ambang {amb_eth}), "
            f"co={diff_ref_co:.4f} (ambang {amb_co})"
        )

    hash_input = w_q.tobytes() + w_scale.tobytes() + m["bias"].tobytes() + m["mean"].tobytes() + m["scale"].tobytes()
    model_sha = hashlib.sha256(hash_input).hexdigest()

    with open(os.path.join(root, "hasil", "ringkasan_muat.json"), "r", encoding="utf-8") as f:
        data_sha = json.load(f)["sha256"]

    X_ref = acuan["X_ref"]
    y_ref_i8 = acuan["y_ref_i8"]
    y_ref_true = acuan["y_ref_true"]
    S_replay = acuan["S_replay"]
    y_replay_true = acuan["y_replay_true"]

    model_rs_path = os.path.join(root, "firmware", "src", "model.rs")
    with open(model_rs_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("// DIBANGKITKAN OTOMATIS OLEH tools/ekspor_bobot.py -- JANGAN DIEDIT MANUAL.\n")
        f.write(f"// sumber_data : {cfg['data']['berkas_kampanye']} (sha256: {data_sha})\n")
        f.write(f"// seed        : {seed} | skema: int8 simetris per target\n\n")
        f.write(f"pub const MODEL_ID: &str = \"P3-{cfg['data']['kampanye']}-ridge-i8-v1\";\n")
        f.write(f"pub const MODEL_SHA256: &str = \"{model_sha}\";\n")
        f.write("pub const TARGET_NAMA: [&str; 2] = [\"ethylene\", \"co\"];\n")
        f.write("pub const JUMLAH_KANAL: usize = 16;\n")
        f.write("pub const PANJANG_JENDELA: usize = 100;\n")
        f.write("pub const JUMLAH_FITUR: usize = 64;\n")
        f.write("pub const JUMLAH_TARGET: usize = 2;\n")
        f.write(f"pub const JUMLAH_VEKTOR_ACUAN: usize = {len(X_ref)};\n")
        f.write(f"pub const JUMLAH_CUPLIKAN_REPLAY: usize = {len(S_replay)};\n\n")
        f.write(f"pub const FITUR_RERATA: [f32; JUMLAH_FITUR] = [{fmt_f32(m['mean'])}];\n")
        f.write(f"pub const FITUR_SKALA: [f32; JUMLAH_FITUR] = [{fmt_f32(m['scale'])}];\n\n")
        f.write("pub const BOBOT_Q: [[i8; JUMLAH_FITUR]; JUMLAH_TARGET] = [\n")
        for r in range(2):
            f.write(f"    [{fmt_i8(w_q[r])}],\n")
        f.write("];\n")
        f.write(f"pub const BOBOT_SKALA: [f32; JUMLAH_TARGET] = [{fmt_f32(w_scale)}];\n")
        f.write(f"pub const BIAS: [f32; JUMLAH_TARGET] = [{fmt_f32(m['bias'])}];\n\n")
        f.write("pub const VEKTOR_ACUAN: [[f32; JUMLAH_FITUR]; JUMLAH_VEKTOR_ACUAN] = [\n")
        for i in range(len(X_ref)):
            f.write(f"    [{fmt_f32(X_ref[i])}],\n")
        f.write("];\n")
        f.write("pub const KELUARAN_ACUAN: [[f32; JUMLAH_TARGET]; JUMLAH_VEKTOR_ACUAN] = [\n")
        for i in range(len(y_ref_i8)):
            f.write(f"    [{fmt_f32(y_ref_i8[i])}],\n")
        f.write("];\n")
        f.write("pub const TARGET_ACUAN_ASLI: [[f32; JUMLAH_TARGET]; JUMLAH_VEKTOR_ACUAN] = [\n")
        for i in range(len(y_ref_true)):
            f.write(f"    [{fmt_f32(y_ref_true[i])}],\n")
        f.write("];\n")
        f.write("/// Cuplikan jendela mentah S_i (100x16) agar mode replay di papan menjalankan\n")
        f.write("/// konversi 40000/S_i dan ekstraksi fitur jendela identik dengan Python.\n")
        f.write("pub const CUPLIKAN_REPLAY_MENTAH: [[[f32; JUMLAH_KANAL]; PANJANG_JENDELA]; JUMLAH_CUPLIKAN_REPLAY] = [\n")
        for wi in range(len(S_replay)):
            f.write("    [\n")
            for si in range(len(S_replay[wi])):
                f.write(f"        [{fmt_f32(S_replay[wi][si])}],\n")
            f.write("    ],\n")
        f.write("];\n")
        f.write("pub const TARGET_REPLAY_ASLI: [[f32; JUMLAH_TARGET]; JUMLAH_CUPLIKAN_REPLAY] = [\n")
        for i in range(len(y_replay_true)):
            f.write(f"    [{fmt_f32(y_replay_true[i])}],\n")
        f.write("];\n")

    ringkasan = {
        "anggaran_bobot_byte": anggaran_bobot,
        "ukuran_bobot_aktual_byte": int(bobot_bytes),
        "model_sha256": model_sha,
        "selisih_kuantisasi_acuan_eth_maks_ppm": diff_ref_eth,
        "selisih_kuantisasi_acuan_co_maks_ppm": diff_ref_co,
        "uji_f32_mae_eth": float(mean_absolute_error(y_test[:, 0], pred_f32[:, 0])),
        "uji_i8_mae_eth": float(mean_absolute_error(y_test[:, 0], pred_i8[:, 0])),
        "uji_f32_rmse_eth": float(np.sqrt(mean_squared_error(y_test[:, 0], pred_f32[:, 0]))),
        "uji_i8_rmse_eth": float(np.sqrt(mean_squared_error(y_test[:, 0], pred_i8[:, 0]))),
        "uji_f32_mae_co": float(mean_absolute_error(y_test[:, 1], pred_f32[:, 1])),
        "uji_i8_mae_co": float(mean_absolute_error(y_test[:, 1], pred_i8[:, 1])),
        "uji_f32_rmse_co": float(np.sqrt(mean_squared_error(y_test[:, 1], pred_f32[:, 1]))),
        "uji_i8_rmse_co": float(np.sqrt(mean_squared_error(y_test[:, 1], pred_i8[:, 1]))),
        "gerbang_g3_lulus": g3_lulus,
    }
    with open(os.path.join(root, "hasil", "ekspor_ringkasan.json"), "w", encoding="utf-8") as f:
        json.dump(ringkasan, f, indent=2)

    print(f"OK: {model_rs_path} ({bobot_bytes} B / {anggaran_bobot} B)")
    print(f"MODEL_SHA256 = {model_sha}")
    print(f"G3 LULUS: max diff eth={diff_ref_eth:.5f} ppm, co={diff_ref_co:.5f} ppm")


if __name__ == "__main__":
    main()
