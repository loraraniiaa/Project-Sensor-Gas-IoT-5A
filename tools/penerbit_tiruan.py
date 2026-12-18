#!/usr/bin/env python3
"""
Penerbit Tiruan (Stub 5A untuk 5C — Milestone M2).
Menerbitkan muatan sesuai Kontrak MQTT v1.0 ke broker EMQX dengan "synthetic": true.
Kredensial dibaca dari .env (tanpa hardcoded secret).
"""

import json
import os
import ssl
import time
from datetime import datetime, timezone
import paho.mqtt.client as mqtt


def load_env(path=".env"):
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

    base_topic = f"iot5/{tenant}/{device_id}"
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{device_id}-stub")
    client.username_pw_set(user, password)
    if use_tls:
        client.tls_set(cert_reqs=ssl.CERT_NONE)
        client.tls_insecure_set(True)

    will_payload = json.dumps({
        "schema_version": "1.0",
        "device_id": device_id,
        "msg_id": f"{device_id}-will-000000000",
        "ts": utc_now(),
        "ts_sync": True,
        "uptime_ms": 0,
        "fw_version": "1.0.0",
        "mode": "replay",
        "synthetic": True,
        "status": "offline",
        "alasan": "will",
        "slot_aktif": "A",
    })
    client.will_set(f"{base_topic}/state/online", will_payload, qos=1, retain=True)
    client.connect(host, port, keepalive=30)
    client.loop_start()

    client.publish(f"{base_topic}/state/online", json.dumps({
        "schema_version": "1.0",
        "device_id": device_id,
        "msg_id": f"{device_id}-state-000000001",
        "ts": utc_now(),
        "ts_sync": True,
        "uptime_ms": 100,
        "fw_version": "1.0.0",
        "mode": "replay",
        "synthetic": True,
        "status": "online",
        "alasan": "boot",
        "slot_aktif": "A",
    }), qos=1, retain=True)

    for seq in range(1, 11):
        ts = utc_now()
        raw_msg = {
            "schema_version": "1.0",
            "device_id": device_id,
            "msg_id": f"{device_id}-raw-{seq:09d}",
            "ts": ts,
            "ts_sync": True,
            "uptime_ms": seq * 1000,
            "fw_version": "1.0.0",
            "mode": "replay",
            "synthetic": True,
            "kanal": [f"s{i:02d}" for i in range(16)],
            "nilai_adc": [2000 + seq] * 16,
            "nilai_satuan": "LSB",
            "resistansi_kohm": [round(40000.0 / (2000 + seq), 3)] * 16,
            "suhu_c": None,
            "kelembapan_rh": None,
            "catatan": "Penerbit tiruan 5A (synthetic=true).",
        }
        inf_msg = {
            "schema_version": "1.0",
            "device_id": device_id,
            "msg_id": f"{device_id}-inf-{seq:09d}",
            "ts": ts,
            "ts_sync": True,
            "uptime_ms": seq * 1000,
            "fw_version": "1.0.0",
            "mode": "replay",
            "synthetic": True,
            "model_id": "P3-ethylene_CO-ridge-i8-v1",
            "model_sha256": "stub",
            "tugas": "regresi",
            "label": None,
            "label_idx": None,
            "skor": None,
            "nilai": round(5.0 + seq * 0.3, 3),
            "nilai_detail": {"ethylene": round(5.0 + seq * 0.3, 3), "co": round(120.0 + seq * 5.0, 2)},
            "nilai_satuan": "ppm",
            "latensi_inferensi_us": 51,
            "sumber_cuplikan": f"D3_SINTETIS:jendela{seq:05d}",
        }
        client.publish(f"{base_topic}/telemetry/raw", json.dumps(raw_msg), qos=0)
        client.publish(f"{base_topic}/telemetry/inference", json.dumps(inf_msg), qos=1)
        print(f"[seq={seq}] Terbit telemetry/raw & telemetry/inference (synthetic=true)")
        time.sleep(1)

    client.publish(f"{base_topic}/state/online", json.dumps({
        "schema_version": "1.0",
        "device_id": device_id,
        "msg_id": f"{device_id}-state-000000002",
        "ts": utc_now(),
        "ts_sync": True,
        "uptime_ms": 10200,
        "fw_version": "1.0.0",
        "mode": "replay",
        "synthetic": True,
        "status": "offline",
        "alasan": "shutdown",
        "slot_aktif": "A",
    }), qos=1, retain=True)
    time.sleep(0.5)
    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
