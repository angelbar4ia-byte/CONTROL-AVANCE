"""La casa de la muestra (en metros), con la que se aprobaron las reglas de la tubería."""

from __future__ import annotations

MUROS = [
    ((0, 0), (8, 0)),
    ((8, 0), (8, 11)),
    ((8, 11), (3, 11)),
    ((3, 11), (0, 11)),
    ((0, 11), (0, 0)),
    ((3.4, 0), (3.4, 3.6)),
    ((5, 0), (5, 3.6)),
    ((3.4, 2.6), (5, 2.6)),
    ((0, 3.6), (3.4, 3.6)),
    ((5, 3.6), (8, 3.6)),
    ((0, 7), (3, 7)),
    ((3, 7), (3, 11)),
    ((3, 3.6), (3, 7)),
]
MUEBLES = {
    "regadera": (3.93, 0.53),
    "wc": (4.72, 1.62),
    "lavamanos": (3.62, 1.3),
    "refrigerador": (0.2, 4.15),
    "tarja": (0.2, 5.2),
    "estufa": (0.2, 6.25),
    "lavadora": (0.2, 7.55),
    "lavadero": (0.2, 8.4),
    "boiler": (0.3, 9.3),
    "coladera": (1.5, 9.8),
    "tanque": (0.45, 10.45),
    "mini_split": (7.86, 1.9),
}
TOMA = (0.9, 10.75)
LINEA_DE_DRENAJE = [(4.2, 0.7), (4.2, 4.45), (2.6, 4.45), (2.6, 10.75)]
