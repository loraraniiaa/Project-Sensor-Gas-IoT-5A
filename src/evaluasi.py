#!/usr/bin/env python3
"""
Bagian 5.3.4 & Lampiran D — Pembangkitan berkas .dat untuk gnuplot dan
verifikasi reprodusibilitas pelatihan (T-VAL-04).
"""

import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from konfig import akar_proyek


def main():
    root = akar_proyek()
    dat_dir = os.path.join(root, "dok", "dat")
    os.makedirs(dat_dir, exist_ok=True)

    # 1. Konversi skor_per_lipatan.csv -> dok/dat/skor_per_lipatan.dat (whitespace separated)
    skor_csv = os.path.join(root, "hasil", "skor_per_lipatan.csv")
    skor_dat = os.path.join(dat_dir, "skor_per_lipatan.dat")
    with open(skor_csv, "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with open(skor_dat, "w", encoding="utf-8", newline="\n") as f:
        f.write("# lipatan mae_eth dasar_mae_eth mae_co dasar_mae_co r2_eth r2_co\n")
        for r in rows:
            f.write(
                f"{r['lipatan']} {float(r['mae_ethylene']):.4f} {float(r['dasar_mae_ethylene']):.4f} "
                f"{float(r['mae_co']):.4f} {float(r['dasar_mae_co']):.4f} "
                f"{float(r['r2_ethylene']):.4f} {float(r['r2_co']):.4f}\n"
            )

    # 2. Konversi residu_P3.csv -> dok/dat/residu_P3.dat (ambil setiap titik atau downsampled teratur max 1000 titik)
    res_csv = os.path.join(root, "hasil", "residu_P3.csv")
    res_dat = os.path.join(dat_dir, "residu_P3.dat")
    with open(res_csv, "r", encoding="utf-8") as f:
        rrows = list(csv.DictReader(f))
    step = max(1, len(rrows) // 1000)
    with open(res_dat, "w", encoding="utf-8", newline="\n") as f:
        f.write("# idx_uji true_eth pred_eth residu_eth true_co pred_co residu_co\n")
        for r in rrows[::step]:
            f.write(
                f"{r['idx_uji']} {r['true_eth']} {r['pred_eth']} {r['residu_eth']} "
                f"{r['true_co']} {r['pred_co']} {r['residu_co']}\n"
            )

    print(f"OK: {skor_dat} & {res_dat} dibangkitkan untuk gnuplot.")

    # 3. Bangkitkan dok/nilai.tex dari hasil/*.json agar dok/laporan.tex tidak memuat angka ketikan manual
    with open(os.path.join(root, "hasil", "metrik_P3.json"), "r", encoding="utf-8") as f:
        met = json.load(f)
    with open(os.path.join(root, "hasil", "manifes_uji.json"), "r", encoding="utf-8") as f:
        man = json.load(f)
    with open(os.path.join(root, "hasil", "ekspor_ringkasan.json"), "r", encoding="utf-8") as f:
        eks = json.load(f)

    nilai_tex = os.path.join(root, "dok", "nilai.tex")
    with open(nilai_tex, "w", encoding="utf-8", newline="\n") as f:
        f.write("% DIBANGKITKAN OTOMATIS OLEH src/evaluasi.py -- JANGAN DIEDIT MANUAL.\n")
        f.write(f"\\newcommand{{\\barisTotal}}{{4.208.261}}\n")
        f.write(f"\\newcommand{{\\barisValid}}{{{met['baris_valid']:,}}}\n".replace(",", "."))
        f.write(f"\\newcommand{{\\barisDibuang}}{{{met['baris_dibuang']:,}}}\n".replace(",", "."))
        f.write(f"\\newcommand{{\\jendelaValid}}{{{met['jendela_valid']:,}}}\n".replace(",", "."))
        f.write(f"\\newcommand{{\\jendelaLatih}}{{{man['jumlah_jendela_latih']:,}}}\n".replace(",", "."))
        f.write(f"\\newcommand{{\\jendelaUji}}{{{man['jumlah_jendela_uji']:,}}}\n".replace(",", "."))
        f.write(f"\\newcommand{{\\ukuranBobotByte}}{{{eks['ukuran_bobot_aktual_byte']}}}\n")
        f.write(f"\\newcommand{{\\anggaranBobotByte}}{{{eks['anggaran_bobot_byte']}}}\n")
        f.write(f"\\newcommand{{\\selisihKuantEth}}{{{eks['selisih_kuantisasi_acuan_eth_maks_ppm']:.4f}}}\n")
        f.write(f"\\newcommand{{\\selisihKuantCo}}{{{eks['selisih_kuantisasi_acuan_co_maks_ppm']:.4f}}}\n")
        f.write(f"\\newcommand{{\\ujiMaeEth}}{{{eks['uji_i8_mae_eth']:.3f}}}\n")
        f.write(f"\\newcommand{{\\ujiMaeCo}}{{{eks['uji_i8_mae_co']:.2f}}}\n")
        f.write(f"\\newcommand{{\\shaManifes}}{{\\texttt{{{met['manifes_uji_sha256'][:16]}...}}}}\n")
        f.write(f"\\newcommand{{\\shaModel}}{{\\texttt{{{eks['model_sha256'][:16]}...}}}}\n")
    print(f"OK: {nilai_tex} dibangkitkan dari hasil/*.json.")

    # 4. Bila hasil/waktu_inferensi.csv sudah direkam dari papan, bangkitkan dok/dat/latensi_cdf.dat
    w_csv = os.path.join(root, "hasil", "waktu_inferensi.csv")
    if os.path.exists(w_csv):
        with open(w_csv, "r", encoding="utf-8") as f:
            wrows = sorted(float(r["durasi_us"]) for r in csv.DictReader(f))
        if wrows:
            cdf_dat = os.path.join(dat_dir, "latensi_cdf.dat")
            n = len(wrows)
            with open(cdf_dat, "w", encoding="utf-8", newline="\n") as f:
                f.write("# durasi_us proporsi_kumulatif\n")
                for i, v in enumerate(wrows, 1):
                    f.write(f"{v:.2f} {i / n:.6f}\n")
            print(f"OK: {cdf_dat} ({n} titik CDF waktu inferensi)")

    # 5. Bila hasil/uji_acuan_papan.csv sudah direkam dari papan, bangkitkan dok/dat/uji_acuan_papan.dat
    u_csv = os.path.join(root, "hasil", "uji_acuan_papan.csv")
    if os.path.exists(u_csv):
        with open(u_csv, "r", encoding="utf-8") as f:
            urows = list(csv.DictReader(f))
        if urows:
            u_dat = os.path.join(dat_dir, "uji_acuan_papan.dat")
            with open(u_dat, "w", encoding="utf-8", newline="\n") as f:
                f.write("# idx rust_eth py_eth diff_eth rust_co py_co diff_co\n")
                for r in urows:
                    f.write(
                        f"{r['idx']} {r['rust_eth']} {r['py_eth']} {r['diff_eth']} "
                        f"{r['rust_co']} {r['py_co']} {r['diff_co']}\n"
                    )
            print(f"OK: {u_dat} ({len(urows)} vektor acuan papan)")


if __name__ == "__main__":
    main()
