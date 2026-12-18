#!/usr/bin/env python3
"""
Penguji OTA Lokal (T-OTA-01 s.d. T-OTA-07) untuk memverifikasi klien OTA di papan
sebelum dan sesudah integrasi dengan server OTA Kelas 5C.
Merekam seluruh transisi ota/status & ota/ack ke hasil/ota_status_<skenario>.log.
"""

import argparse
import base64
import hashlib
import json
import os
import ssl
import threading
import time
from datetime import datetime, timezone
import paho.mqtt.client as mqtt


def load_env(path):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    parser = argparse.ArgumentParser(description="Penguji OTA MQTT Lokal (T-OTA-01..07)")
    parser.add_argument("--skenario", required=True, choices=[
        "T-OTA-01", "T-OTA-02", "T-OTA-03", "T-OTA-04", "T-OTA-05", "T-OTA-06", "T-OTA-07"
    ])
    parser.add_argument("--bin", default="", help="Path ke berkas .bin firmware target")
    parser.add_argument("--version", default="1.0.1")
    parser.add_argument("--version-code", type=int, default=10001)
    parser.add_argument("--chunk-size", type=int, default=2048)
    parser.add_argument("--tunggu", type=int, default=60)
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_env(os.path.join(root, ".env"))

    host = os.environ["EMQX_HOST"]
    port = int(os.environ.get("EMQX_PORT", "8883"))
    tls_env = os.environ.get("EMQX_TLS", os.environ.get("MQTT_TLS", "")).lower()
    use_tls = (tls_env not in ("false", "0")) if tls_env else (port not in (1883, 43571))
    user = os.environ["EMQX_USER"]
    password = os.environ["EMQX_PASS"]
    tenant = os.environ.get("TENANT_ID", "g09")
    device_id = os.environ.get("DEVICE_ID", "g09-b01")
    base = f"iot5/{tenant}/{device_id}"

    log_path = os.path.join(root, "hasil", f"ota_status_{args.skenario}.log")
    logs = []
    acks = {}
    status_history = []
    lock = threading.Lock()
    connected_ev = threading.Event()
    sub_count = 0
    sub_ev = threading.Event()

    def on_connect(c, u, flags, reason_code, properties=None):
        connected_ev.set()
        c.subscribe(f"{base}/ota/status", qos=1)
        c.subscribe(f"{base}/ota/ack", qos=1)

    def on_subscribe(c, u, mid, reason_code_list, properties=None):
        nonlocal sub_count
        with lock:
            sub_count += 1
            if sub_count >= 2:
                sub_ev.set()

    def on_message(c, u, m):
        txt = m.payload.decode("utf-8", errors="replace")
        line = f"{utc_now()} | {m.topic} | {txt}"
        with lock:
            logs.append(line)
            if m.topic.endswith("/ota/ack"):
                try:
                    d = json.loads(txt)
                    acks[(d.get("campaign_id"), d.get("seq"))] = d
                except Exception:
                    pass
            elif m.topic.endswith("/ota/status"):
                try:
                    d = json.loads(txt)
                    status_history.append(d)
                except Exception:
                    pass
        print(line, flush=True)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{device_id}-ota-tester")
    client.username_pw_set(user, password)
    if use_tls:
        client.tls_set(cert_reqs=ssl.CERT_NONE)
        client.tls_insecure_set(True)
    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message
    for c_try in range(3):
        try:
            client.connect(host, port, keepalive=30)
            break
        except Exception as exc:
            if c_try == 2:
                raise
            print(f"PERINGATAN: Gagal connect EMQX (percobaan {c_try+1}/3): {exc}; mencoba ulang...", flush=True)
            time.sleep(3)
    client.loop_start()

    if not connected_ev.wait(timeout=15):
        client.loop_stop()
        client.disconnect()
        raise RuntimeError("Timeout menunggu koneksi MQTT ke EMQX")
    sub_ev.wait(timeout=10)

    fw_bytes = b""
    if args.bin and os.path.exists(args.bin):
        with open(args.bin, "rb") as f:
            fw_bytes = f.read()
    else:
        fw_bytes = b"\xE9" + b"\x00" * 4095  # dummy image untuk uji T-OTA-02/03/06

    fw_sha = hashlib.sha256(fw_bytes).hexdigest()
    if args.skenario == "T-OTA-02":
        fw_sha = "0" * 64  # sengaja salah hash

    fw_code = args.version_code
    if args.skenario == "T-OTA-06":
        fw_code = 50  # sengaja versi lebih rendah untuk menguji penolakan downgrade

    chunk_size = args.chunk_size
    chunks = [fw_bytes[i : i + chunk_size] for i in range(0, len(fw_bytes), chunk_size)]
    campaign_id = f"ota-{args.skenario.lower()}-{int(time.time())}"

    manifest = {
        "schema_version": "1.0",
        "campaign_id": campaign_id,
        "device_id": device_id,
        "ts": utc_now(),
        "fw_version": args.version,
        "fw_version_code": fw_code,
        "fw_sha256": fw_sha,
        "fw_size_byte": len(fw_bytes),
        "chunk_size_byte": chunk_size,
        "chunk_count": len(chunks),
        "chunk_encoding": "base64",
        "min_fw_version_code": 10000,
        "allow_downgrade": False,
        "timeout_unduh_s": 15 if args.skenario == "T-OTA-03" else 300,
        "timeout_self_test_s": 30,
    }
    def has_campaign_state(target_states):
        with lock:
            return any(
                d.get("campaign_id") == campaign_id and d.get("state") in target_states
                for d in status_history
            )

    def campaign_terminal():
        with lock:
            saw_outcome = any(
                d.get("campaign_id") == campaign_id
                and d.get("state") in ("CONFIRMED", "FAILED", "ROLLED_BACK")
                for d in status_history
            )
            saw_idle_after = False
            for d in status_history:
                if d.get("campaign_id") == campaign_id and d.get("state") in ("CONFIRMED", "FAILED", "ROLLED_BACK"):
                    saw_idle_after = False
                elif d.get("state") == "IDLE" and d.get("alasan") in ("kampanye_selesai", "kampanye_dibatalkan", "rollback_selesai"):
                    if d.get("campaign_id") in (campaign_id, "none"):
                        saw_idle_after = True
            return saw_outcome and saw_idle_after

    def has_unexpected_idle_after_download():
        with lock:
            saw_dl = any(
                d.get("campaign_id") == campaign_id and d.get("state") == "DOWNLOADING"
                for d in status_history
            )
            if not saw_dl:
                return False
            last_st = status_history[-1] if status_history else {}
            return last_st.get("state") == "IDLE" and last_st.get("campaign_id") == "none"

    client.publish(f"{base}/ota/offer", json.dumps(manifest), qos=1)

    # Tunggu perangkat masuk DOWNLOADING atau langsung FAILED (maks 15 detik)
    t_offer = time.time()
    while time.time() - t_offer < 15:
        if has_campaign_state(("DOWNLOADING", "FAILED")):
            break
        time.sleep(0.1)

    if args.skenario != "T-OTA-06" and not has_campaign_state(("FAILED",)):
        order = []
        in_flight = []
        if not has_campaign_state(("DOWNLOADING",)):
            print(f"PERINGATAN: Perangkat belum masuk DOWNLOADING dalam 15 detik; melewati pengiriman potongan untuk {args.skenario}.", flush=True)
        else:
            limit = min(40, max(1, len(chunks) // 2)) if args.skenario == "T-OTA-03" else len(chunks)
            order = list(range(limit))
            if args.skenario == "T-OTA-07" and limit >= 4:
                # Kirim tidak berurutan (1 sebelum 0) dan duplikat (seq=1, seq=0) sebelum potongan terakhir
                order = [1, 0, 1, 2, 0] + list(range(3, limit))

        def send_chunk(s):
            raw_c = chunks[s]
            pl = {
                "schema_version": "1.0",
                "campaign_id": campaign_id,
                "device_id": device_id,
                "seq": s,
                "total": len(chunks),
                "data": base64.b64encode(raw_c).decode("ascii"),
                "chunk_sha256": hashlib.sha256(raw_c).hexdigest(),
            }
            client.publish(f"{base}/ota/chunk", json.dumps(pl), qos=1)

        for idx, seq in enumerate(order):
            window = 1 if (args.skenario == "T-OTA-07" and idx < 10) else 4
            if has_campaign_state(("FAILED",)) or has_unexpected_idle_after_download():
                break
            with lock:
                acks.pop((campaign_id, seq), None)
            send_chunk(seq)
            in_flight.append([seq, time.time(), 0])

            # Jaga jendela in-flight agar antrean perangkat tidak penuh
            while len(in_flight) >= window:
                if has_campaign_state(("FAILED",)) or has_unexpected_idle_after_download():
                    break
                with lock:
                    in_flight = [item for item in in_flight if (campaign_id, item[0]) not in acks]
                if len(in_flight) < window:
                    break
                if time.time() - in_flight[0][1] > 6.0:
                    if in_flight[0][2] < 3:
                        in_flight[0][2] += 1
                        in_flight[0][1] = time.time()
                        send_chunk(in_flight[0][0])
                    else:
                        in_flight.pop(0)
                        break
                time.sleep(0.02)

            if args.skenario == "T-OTA-03":
                time.sleep(0.08)

        # Tunggu ack potongan terakhir bila belum gagal
        t_flush = time.time()
        while in_flight and time.time() - t_flush < 12.0:
            if has_campaign_state(("FAILED",)) or has_unexpected_idle_after_download():
                break
            with lock:
                in_flight = [item for item in in_flight if (campaign_id, item[0]) not in acks]
            time.sleep(0.05)

    t_wait = time.time()
    while time.time() - t_wait < args.tunggu:
        if campaign_terminal():
            time.sleep(1.0)
            break
        time.sleep(0.5)

    client.loop_stop()
    client.disconnect()

    with open(log_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(("\n".join(logs) + "\n") if logs else "")
    print(f"OK: Log tersimpan di {log_path} ({len(logs)} baris)")


if __name__ == "__main__":
    main()
