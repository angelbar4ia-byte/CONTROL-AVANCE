"""Las líneas principales de agua y drenaje (I2): qué conceptos las pagan y hasta cuántos metros cubre cada uno. Es dato, tomado de los presupuestos; las reglas
viven en `lineas_principales.py`. Se cargan junto a los muebles.

Cada línea: ``(clave propuesta, nombre, símbolo, servicio, recibe los recorridos, ((clave del concepto, metros que cubre), …))``."""

from __future__ import annotations

GRUPO_DE_LAS_LINEAS = "Líneas principales"

LINEAS = (
    ("LIN-AFR", "Línea principal de agua fría", "AF", "hidraulica", True,
     (("IHD-02002", 27), ("IHD-02003", 48), ("IHD-02001", 60))),
    ("LIN-ACA", "Línea principal de agua caliente", "AC", "hidraulica", False,
     (("IHD-02102", 27), ("IHD-02103", 48), ("IHD-02101", 60))),
    ("LIN-DRE", "Línea principal de drenaje", "DR", "sanitaria", True,
     (("ISN-02003", 15), ("ISN-02001", 24), ("ISN-02005", 24), ("ISN-02002", 30), ("ISN-02004", 30))),
    ("LIN-CIS", "Línea de cisterna a hidroneumático", "CH", "hidraulica", False,
     (("IHD-02203", 6), ("IHD-02201", 6), ("IHD-02202", 12))),
    ("LIN-TOM", "Toma domiciliaria", "TD", "hidraulica", False,
     (("IHD-02220", 12),)),
)
