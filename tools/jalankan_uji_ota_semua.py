#!/usr/bin/env python3
"""
Menjalankan skenario uji OTA T-OTA-02, T-OTA-03, T-OTA-06, T-OTA-07,
T-OTA-04 (failtest selftest), T-OTA-05 (failtest boot), dan T-OTA-01 (sukses v1.0.1)
secara berurutan dan membuat dok/dat/ota_timeline.dat untuk gnuplot.
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    hasil = os.path.join(root, "hasil")
    skrip = os.path.join(root, "tools", "uji_ota_lokal.py")

    urutan = [
        ("T-OTA-06", "", "1.0.1", "10001", 10),
        ("T-OTA-02", os.path.join(hasil, "iot5-p3-d3_v1.0.1.bin"), "1.0.1", "10001", 25),
        ("T-OTA-03", os.path.join(hasil, "iot5-p3-d3_v1.0.1.bin"), "1.0.1", "10001", 25),
        ("T-OTA-04", os.path.join(hasil, "iot5-p3-d3_v1.0.1-failtest-selftest.bin"), "1.0.1-failtest", "10001", 50),
        ("T-OTA-05", os.path.join(hasil, "iot5-p3-d3_v1.0.1-failtest-boot.bin"), "1.0.1-failtest", "10001", 60),
        ("T-OTA-01", os.path.join(hasil, "iot5-p3-d3_v1.0.1.bin"), "1.0.1", "10001", 45),
        ("T-OTA-07", os.path.join(hasil, "iot5-p3-d3_v1.0.1.bin"), "1.0.2", "10002", 60),
    ]

    for sk, bpath, ver, code, tunggu in urutan:
        print(f"\n=== MENJALANKAN {sk} ===")
        cmd = [sys.executable, skrip, "--skenario", sk, "--version", ver, "--version-code", code, "--tunggu", str(tunggu)]
        if bpath:
            cmd.extend(["--bin", bpath])
        subprocess.run(cmd, check=True)
        time.sleep(5)

    # Bangkitkan dok/dat/ota_timeline.dat dari hasil/ota_status_T-OTA-01.log
    log_01 = os.path.join(hasil, "ota_status_T-OTA-01.log")
    kode_map = {
        "DOWNLOADING": 1,
        "VERIFYING": 2,
        "SELF_TEST": 3,
        "CONFIRMED": 4,
        "FAILED": 5,
        "ROLLED_BACK": 6,
    }
    events = []
    if os.path.exists(log_01):
        with open(log_01, "r", encoding="utf-8") as f:
            for line in f:
                if "/ota/status |" not in line:
                    continue
                ts_str, _, payload_str = line.split(" | ", 2)
                d = json.loads(payload_str)
                st = d.get("state", "")
                if st in kode_map:
                    t_epoch = datetime.fromisoformat(ts_str.replace("Z", "+00:00")).timestamp()
                    events.append((t_epoch, kode_map[st]))

    if events:
        t0 = events[0][0]
        dat_path = os.path.join(root, "dok", "dat", "ota_timeline.dat")
        with open(dat_path, "w", encoding="utf-8", newline="\n") as f:
            f.write("# indeks_perangkat t_mulai_s t_selesai_s kode_keadaan\n")
            for idx, (ts_val, kode) in enumerate(events):
                t_mulai = ts_val - t0
                t_selesai = (events[idx + 1][0] - t0) if idx + 1 < len(events) else t_mulai + 1.0
                if t_selesai <= t_mulai:
                    t_selesai = t_mulai + 0.5
                f.write(f"0 {t_mulai:.2f} {t_selesai:.2f} {kode}\n")
        print(f"OK: {dat_path} dibangkitkan dari T-OTA-01.")


if __name__ == "__main__":
    main()
