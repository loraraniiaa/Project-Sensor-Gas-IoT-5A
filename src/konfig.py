#!/usr/bin/env python3
"""Pembaca terpusat src/konfigurasi.yaml (Bagian 5.3.2)."""

import os
import yaml


def akar_proyek() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def muat_konfigurasi(path: str = None) -> dict:
    if path is None:
        path = os.path.join(akar_proyek(), "src", "konfigurasi.yaml")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)
