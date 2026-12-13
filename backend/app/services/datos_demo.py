"""
datos_demo.py — Lee los datos de ejemplo de backend/app/datos_demo/*.json.

Los datos (nombres, precios, proveedores, fallas…) van en JSON para poder
cambiarlos sin tocar código; acá solo se leen. La lógica de cómo se cargan
está en setup.py (datos de ejemplo del asistente) y demo_historia.py
(historia de varios meses para informes).
"""
import json
from functools import lru_cache
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent / "datos_demo"


@lru_cache(maxsize=None)
def cargar(nombre: str) -> dict:
    """El JSON `nombre` (sin extensión) de la carpeta datos_demo."""
    with open(CARPETA / f"{nombre}.json", encoding="utf-8") as f:
        return json.load(f)
