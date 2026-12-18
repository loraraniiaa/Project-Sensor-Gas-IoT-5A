#!/usr/bin/env python3
"""
Alat bantu rekam keluaran serial papan ESP32-S3 menjadi berkas CSV terstruktur:
- hasil/uji_acuan_papan.csv (T-INF-01)
- hasil/waktu_inferensi.csv (T-INF-03)
- hasil/replay_hasil.csv (T-RPL-01)
- hasil/live_rekaman.csv (T-LIV-01)
"""

import argparse
import os
import re
import sys
import time
import serial

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def main():
    parser = argparse.ArgumentParser(description="Rekam CSV uji papan dari port serial")
    parser.add_argument("--port", default="COM10")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--durasi", type=int, default=45, help="Durasi rekam dalam detik")
    parser.add_argument("--no-reset", action="store_true", help="Jangan kirim pulsa RTS/DTR reset")
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    hasil_dir = os.path.join(root, "hasil")
    os.makedirs(hasil_dir, exist_ok=True)

    acuan_rows = []
    waktu_rows = []
    replay_rows = []
    live_rows = []
    total_baris = 0

    try:
        ser = serial.Serial(args.port, args.baud, timeout=0.5)
    except serial.SerialException as e:
        print(f"GAGAL membuka {args.port}: {e}")
        print("Pastikan terminal 'espflash monitor' / 'cargo-espflash' di VS Code sudah ditutup (CTRL+C) sebelum menjalankan skrip ini.")
        sys.exit(1)

    print(f"Membuka {args.port} @ {args.baud} bps selama {args.durasi} detik...")
    if not args.no_reset:
        ser.dtr = False
        ser.rts = True
        time.sleep(0.12)
        ser.rts = False
        print("Pulsa reset dikirim ke papan (atau tekan tombol RST fisik pada papan jika belum muncul log)...")
    else:
        print("Mode --no-reset: silakan tekan tombol RST fisik pada papan ESP32-S3 sekarang...")

    t0 = time.time()
    while time.time() - t0 < args.durasi:
        try:
            raw = ANSI_RE.sub("", ser.readline().decode("utf-8", errors="replace")).strip()
        except serial.SerialException:
            # Pada ESP32-S3 USB-Serial-JTAG, port dapat putus sesaat saat chip reset
            time.sleep(0.3)
            try:
                ser.close()
                ser = serial.Serial(args.port, args.baud, timeout=0.5)
            except serial.SerialException:
                pass
            continue

        if not raw:
            continue
        total_baris += 1

        if "UJI_ACUAN_CSV," in raw:
            acuan_rows.append(raw.split("UJI_ACUAN_CSV,", 1)[1])
        elif "WAKTU_INF_CSV," in raw:
            waktu_rows.append(raw.split("WAKTU_INF_CSV,", 1)[1])
        elif "REPLAY_CSV," in raw:
            replay_rows.append(raw.split("REPLAY_CSV,", 1)[1])
        elif "LIVE_CSV," in raw:
            live_rows.append(raw.split("LIVE_CSV,", 1)[1])
        else:
            print(f"[SERIAL] {raw}")
    ser.close()

    print(
        f"\nRingkasan rekam ({total_baris} baris terbaca): "
        f"acuan={len(acuan_rows)}, waktu={len(waktu_rows)}, replay={len(replay_rows)}, live={len(live_rows)}"
    )

    if acuan_rows:
        p = os.path.join(hasil_dir, "uji_acuan_papan.csv")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("idx,rust_eth,rust_co,py_eth,py_co,diff_eth,diff_co\n")
            f.write("\n".join(acuan_rows) + "\n")
        print(f"OK: {p} ({len(acuan_rows)} baris)")

    if waktu_rows:
        p = os.path.join(hasil_dir, "waktu_inferensi.csv")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("iterasi,durasi_us\n")
            f.write("\n".join(waktu_rows) + "\n")
        print(f"OK: {p} ({len(waktu_rows)} baris)")

    if replay_rows:
        p = os.path.join(hasil_dir, "replay_hasil.csv")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("seq,sumber,true_eth,pred_eth,true_co,pred_co,latensi_us\n")
            f.write("\n".join(replay_rows) + "\n")
        print(f"OK: {p} ({len(replay_rows)} baris)")

    if live_rows:
        p = os.path.join(hasil_dir, "live_rekaman.csv")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("seq,uptime_ms,hw_ok,pred_eth,pred_co,s00_kohm,s01_kohm,s02_kohm,s03_kohm\n")
            f.write("\n".join(live_rows) + "\n")
        print(f"OK: {p} ({len(live_rows)} baris)")

    if total_baris == 0:
        print("PERINGATAN: Tidak ada baris serial masuk. Pastikan kabel USB di port UART/USB-JTAG benar, lalu jalankan ulang dengan --no-reset dan tekan tombol RST di ESP32-S3.")


if __name__ == "__main__":
    main()
