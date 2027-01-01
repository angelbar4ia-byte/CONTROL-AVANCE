"""Instalación eléctrica como elementos de la biblioteca: la **salida** (contacto, apagador, luminaria…) y el **recorrido** de ducto y de cableado.

Decisiones del usuario (2026-12-03, por analogía con la hidrosanitaria, PR 222):

1. Dos formas de medir: un **punto** del plano por salida (pza) y una **línea** (el recorrido, ml): de **ducto** (poliducto o poliflex, con tipo y diámetro) y de **cableado** (por
   calibre, en metros de conductor, porque el catálogo solo trae el cable por rollo y dentro de cada salida).
2. Las recetas salen de los conceptos y APU del catálogo vigente (``CATALOGO_DE_MATRICES.csv`` y ``ANALISIS_DE_BASICOS_CONCEPTOS.csv`` de opus; el catálogo no se edita). Una salida
   toma **varios conceptos a la vez**, cada uno en su etapa (como en el presupuesto del catálogo): la **salida** con su ducto (IEC-01xxx / 03010, losa), la **ranura** y conexión en muro
   (IEC-02xxx, PB o PA), el **cableado** (IEC-10xxx, etapa de cableado) y el **mecanismo** (placa, tapa o luminaria: IEC-11xxx, IEC-10140…10144, IEC-20xxx, IEC-01201, en
   iluminación y accesorios). Cada concepto se resuelve contra la partida del árbol por espacio (capa espacio): el nivel y la etapa los pone la partida.
3. Cada salida del catálogo **ya incluye** su ducto y su cable en el APU. El recorrido medido **solo cuenta el exceso**: ``exceso = máx(0, medido − lo que ya traen las salidas
   conectadas)``; si la resta da menos de cero no suma. La tarjeta muestra la resta. En el ducto se resta el ducto de la salida (``IEC-01xxx``) de cualquier tipo y diámetro; en el
   cableado, el cable del **mismo calibre** que traen el cableado y la luminaria de la salida (APU, con su desperdicio). Una salida se conecta a **un** recorrido de ducto y a **un**
   recorrido de cableado como máximo (si no, su tubo o su cable se restaría dos veces).
4. El exceso se paga con conceptos nuevos por ml, **propuestos** (regla F7), con clave provisional ``EJ-890``…``EJ-898``, sin precio ni destajo: poliducto de 1/2" y 3/4", poliflex
   de 1/2", 3/4" y 1", y cable de calibre 14, 12, 10 y 8 (``EJ-899`` queda libre).
5. Los recorridos quedan **sin mano de obra** (sin destajo): el catálogo no trae destajo por ml y no se inventa uno. Cada salida trae el destajo de su APU (MOE-, por pieza). Nota del
   cerebro (D-384): la eléctrica se infla en mano de obra y ``PRECIO_REAL`` no registra ni una fila de destajo eléctrico: este módulo no ajusta ni inventa nada al respecto.
6. Las anomalías del catálogo las revisa el usuario (ver ``ANOMALIAS``): este módulo **no depende** de ellas (no usa ``IEC-02020`` con su chalupa en negativo ni ``IEC-01070``, el murete
   de $2,148, ni nada «en revisión») y no propone correcciones; solo las anota.
7. Piezas puntuales: el **centro de carga** (``IEC-01200`` con la tapa ``IEC-01201``) y la **acometida** caben como salidas; el medidor, los interruptores sueltos y el murete no tienen
   concepto propio (solo van dentro de ``IEC-01201`` y ``IEC-01070``): pregunta abierta.

**Precedencia de campo (D-387/D-388)**: la instalación eléctrica en muro va **antes** de la cadena de cerramiento y es la única instalación donde esa regla queda como deficiencia
real. ``evaluar_precedencia`` compara, con los datos que ya hay (etapa de la partida de la ranura y de la cadena de cerramiento en el mismo nivel y espacio), y avisa si la cadena está
en una etapa anterior; no hay programa ni CPM aquí (pregunta abierta). Funciones puras, sin base de datos y sin precios.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from obractrl.domain.cuantificacion.artefactos_de_instalacion import armar_artefacto
from obractrl.domain.cuantificacion.circuitos_electricos import repartir_exceso
from obractrl.domain.cuantificacion.instalacion_hidrosanitaria import (
    ErrorDeInstalacion,
)

__all__ = [
    "ANOMALIAS",
    "APARATOS",
    "CABLES",
    "CLAVES_DE_ELEMENTO",
    "CONCEPTOS_DE_CERRAMIENTO",
    "CONCEPTOS_NUEVOS",
    "DUCTOS",
    "ELEMENTOS",
    "PENDIENTES",
    "TIPOS_DE_BIBLIOTECA",
    "Conectada",
    "EntradaDeRecorrido",
    "EntradaDeSalida",
    "ErrorDeInstalacionElectrica",
    "cable_del_concepto",
    "calcular_recorrido",
    "calcular_salida",
    "categorias_de_biblioteca",
    "concepto_nuevo_de",
    "conceptos_nuevos_de",
    "definicion_de",
    "ducto_de_los_tubos",
    "elemento_electrico",
    "es_ranura",
    "evaluar_precedencia",
    "familia_de",
    "normalizar_recorrido",
    "normalizar_salida",
    "repartir_por_circuito",
    "tubo_de_salida",
]


class ErrorDeInstalacionElectrica(ErrorDeInstalacion):
    """Un dato que no vale: la salida o el recorrido eléctrico no se pueden calcular con él (subclase del error hidrosanitario: la API los atiende igual)."""


# Los conceptos del catálogo vigente que usan estos elementos (clave → descripción corta, unidad y ducto/cable que su APU ya incluye). Se generan del CSV de opus y se comprueban a mano
# con `scripts/verificar_electrica_contra_csv.py`. Ducto y cable: (material, diámetro o calibre, metros). El ducto en rollo (ELE-00001, ELE-00332: RLL de 100 m «100 MTS») y en pieza
# (ELE-00043/44/88: PZ de «50 MTS») se pasa a metros; el cable viene en RLL **sin largo en el catálogo**: se supone de 100 m (supuesto E3) y se cuenta en metros de conductor.
_CONCEPTOS: dict[str, dict[str, Any]] = {
    'IEC-01010': {"descripcion": 'Salida eléctrica para contacto, ahogado en piso o en losa a base de poliducto reforzado de (1/2"), con un desarrollo de 5.00 m', "unidad": 'sal', "tubo": (('poliducto', '1/2', 5.0),)},
    'IEC-01011': {"descripcion": 'Salida eléctrica para contacto, ahogado en piso o en losa a base de poliducto reforzado de (1/2"), con un desarrollo de 4.00 m', "unidad": 'sal', "tubo": (('poliducto', '1/2', 4.0),)},
    'IEC-01012': {"descripcion": 'Salida eléctrica para contacto, ahogado en piso o en losa a base de poliducto reforzado de (1/2"), con un desarrollo de 10.00 m', "unidad": 'sal', "tubo": (('poliducto', '1/2', 10.0),)},
    'IEC-01020': {"descripcion": 'Salida eléctrica para zumbador, ahogado en piso o en losa a base de poliducto reforzado de (1/2"), con un desarrollo de 5.00 m', "unidad": 'sal', "tubo": (('poliducto', '1/2', 12.0),)},
    'IEC-01030': {"descripcion": 'Salida eléctrica para timbre, ahogado en piso o en losa a base de poliducto reforzado de (1/2"), con un desarrollo de 5.00 m', "unidad": 'sal', "tubo": (('poliducto', '1/2', 12.0),)},
    'IEC-01050': {"descripcion": 'Salida eléctrica para apagador, ahogado en piso o en losa a base de poliducto reforzado de (1/2"), con un desarrollo de 4.00 m', "unidad": 'sal', "tubo": (('poliducto', '1/2', 4.0),)},
    'IEC-01060': {"descripcion": 'Salida eléctrica para acometida, ahogado en piso o en losa a base de poliducto reforzado de (3/4"), con un desarrollo de 10.00 m', "unidad": 'sal', "tubo": (('poliducto', '3/4', 10.0),)},
    'IEC-01062': {"descripcion": 'Salida eléctrica para acometida, ahogado en piso o en losa a base de poliducto reforzado de (1"), con un desarrollo de 15.00 m', "unidad": 'sal', "tubo": (('poliflex', '1', 15.0),)},
    'IEC-01063': {"descripcion": 'Salida eléctrica para acometida, ahogado en piso o en losa a base de poliducto reforzado de (1"), con un desarrollo de 20.00 m', "unidad": 'sal', "tubo": (('poliflex', '1', 20.0),)},
    'IEC-01080': {"descripcion": 'Salida de Tv, ahogado en piso o en losa a base de poliducto reforzado de (1/2"), con un desarrollo de 10.00 m', "unidad": 'sal', "tubo": (('poliducto', '1/2', 10.0),)},
    'IEC-01090': {"descripcion": 'Salida Tv acometida aérea, sobre muro y/o castillo a base de poliducto reforzado de (1"), con un desarrollo de 12.00 m', "unidad": 'sal', "tubo": (('poliflex', '1', 12.0),)},
    'IEC-01100': {"descripcion": 'Salida eléctrica acometida para paneles solares, sobre muro y/o castillo a base de poliflex de (3/4"), con un desarrollo de 12.00 m', "unidad": 'sal', "tubo": (('poliducto', '3/4', 12.0),)},
    'IEC-01110': {"descripcion": 'Salida eléctrica acometida para paneles solares, sobre muro y/o castillo a base de poliflex de (3/4"), con un desarrollo de 4.00 m', "unidad": 'sal', "tubo": (('poliflex', '3/4', 6.0),)},
    'IEC-01130': {"descripcion": 'Salida voz y datos para acometida, ahogado en piso o en losa a base de poliducto reforzado de (3/4"), con un desarrollo de 10.00 m', "unidad": 'sal', "tubo": (('poliducto', '3/4', 10.0),)},
    'IEC-01131': {"descripcion": 'Salida voz y datos para acometida, ahogado en piso o en losa a base de poliducto reforzado de (1/2"), con un desarrollo de 15.00 m', "unidad": 'sal', "tubo": (('poliducto', '1/2', 14.0),)},
    'IEC-01132': {"descripcion": 'Salida voz y datos para acometida, ahogado en piso o en losa a base de poliducto reforzado de (3/4"), con un desarrollo de 20.00 m', "unidad": 'sal', "tubo": (('poliducto', '3/4', 20.0),)},
    'IEC-01200': {"descripcion": 'Colocación de centro de carga QO120-L125PG squared para 20 espacios', "unidad": 'sal', "tubo": ()},
    'IEC-01201': {"descripcion": 'Tapa de centro de carga QO120-L125PG squared para 20 espacios', "unidad": 'pza', "tubo": ()},
    'IEC-01210': {"descripcion": 'Salida eléctrica para centro, ahogado en piso o en losa a base de poliducto reforzado de (1/2"), con un desarrollo de 5.00 m', "unidad": 'sal', "tubo": (('poliducto', '1/2', 5.0),)},
    'IEC-01220': {"descripcion": 'Salida eléctrica para Arbotante, ahogado en piso o en losa a base de poliflex de (1/2"), con un desarrollo de 6.00 m', "unidad": 'sal', "tubo": (('poliducto', '1/2', 7.0),)},
    'IEC-01240': {"descripcion": 'Salida eléctrica para Spot escalera, en muro a base de poliducto reforzado de (1/2"), con un desarrollo de 5.00 m', "unidad": 'sal', "tubo": (('poliflex', '1/2', 1.0),)},
    'IEC-01260': {"descripcion": 'Salida eléctrica para Spot de plafón, ahogado en piso o en losa a base de poliducto reforzado de (1/2"), con un desarrollo de 3.00 m', "unidad": 'sal', "tubo": (('poliducto', '1/2', 3.0),)},
    'IEC-02010': {"descripcion": 'Ranura y conexión para contacto con chalupa de 1/2', "unidad": 'sal', "tubo": (('poliducto', '1/2', 2.0),)},
    'IEC-02030': {"descripcion": 'Ranura y conexión para zumbador con chalupa de 1/2', "unidad": 'sal', "tubo": (('poliducto', '1/2', 2.0),)},
    'IEC-02040': {"descripcion": 'Ranura y conexión para timbre con chalupa de 1/2', "unidad": 'sal', "tubo": (('poliducto', '1/2', 2.0),)},
    'IEC-02050': {"descripcion": 'Ranura y conexión para apagador con chalupa de 1/2', "unidad": 'sal', "tubo": (('poliducto', '1/2', 1.0),)},
    'IEC-02060': {"descripcion": 'Ranura y conexión para acometida', "unidad": 'sal', "tubo": ()},
    'IEC-02080': {"descripcion": 'Ranura y conexión para Tv con chalupa de 1/2', "unidad": 'sal', "tubo": (('poliducto', '1/2', 1.0),)},
    'IEC-02130': {"descripcion": 'Ranura y conexión para acometida voz y datos', "unidad": 'sal', "tubo": (('poliducto', '1/2', 1.0),)},
    'IEC-03010': {"descripcion": 'Salida para Mini split, sobre losa y muro a base de poliducto reforzado de (3/4"), con un desarrollo de 12.00 m', "unidad": 'sal', "tubo": (('poliducto', '3/4', 12.5),)},
    'IEC-10001': {"descripcion": 'Cableado acometida a centro de carga 1 cable cal. 8 negro, 1 cable cal. 8 blanco, 1 cable cal. 8 rojo, 16 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '8', 54.0),)},
    'IEC-10010': {"descripcion": 'Cableado apagador sencillo 1 cable cal. 14 negro, 1 cable cal. 14 blanco, 5 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '14', 12.0),)},
    'IEC-10020': {"descripcion": 'Cableado apagador doble, 2 cables cal. 14 negro, 2 cables cal. 14 blanco, 5 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '14', 24.0),)},
    'IEC-10030': {"descripcion": 'Cableado apagador triple, 3 cables cal. 14 negro, 3 cables cal. 14 blanco, 5 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '14', 36.0),)},
    'IEC-10040': {"descripcion": 'Cableado contacto duplex, 1 cable cal. 12 negro, 1 cable cal. 12 blanco, 1 cable verde cal. 14, 5 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '10', 2.0), ('cable', '12', 12.0), ('cable', '14', 7.0))},
    'IEC-10041': {"descripcion": 'Cableado contacto de fuerza duplex, 1 cable cal. 10 negro, 1 cable cal. 10 blanco, 1 cable verde cal. 14, 8 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '10', 18.0), ('cable', '14', 9.0))},
    'IEC-10050': {"descripcion": 'Cableado apagador/contacto, 1 cable cal. 10 negro, 1 cable cal. 10 blanco, 1 cable verde cal. 14, 6 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '10', 2.0), ('cable', '12', 12.0), ('cable', '14', 19.0))},
    'IEC-10060': {"descripcion": 'Cableado apagador doble escalera, 2 cables cal. 14 negro, 2 cables cal. 14 blanco, 5 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '14', 36.0),)},
    'IEC-10070': {"descripcion": 'Cableado apagador triple escalera, 3 cables cal. 14 negro, 3 cables cal. 14 blanco, 3 cables cal. 14 rojo, 5 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '14', 54.0),)},
    'IEC-10080': {"descripcion": 'Cableado apagador escalera, 1 cables cal. 14 negro, 1 cables cal. 14 blanco, 1 cable cal. 14. rojo. 6 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '14', 21.0),)},
    'IEC-10090': {"descripcion": 'Cableado apagador mixto interruptor sencillo + 1 escalera, 2 cables cal. 14 negro, 2 cables cal. 14 blanco, 1 cables cal. 14 rojo, 5 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '14', 30.0),)},
    'IEC-10100': {"descripcion": 'Cableado apagador mixto interruptor doble + 1 escalera, 3 cables cal. 14 negro, 3 cables cal. 14 blanco, 1 cables cal. 14 rojo, 5 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '14', 42.0),)},
    'IEC-10110': {"descripcion": 'Cableado timbre 1 cable cal. 14 negro, 1 cable cal. 14 blanco, 8 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '14', 18.0),)},
    'IEC-10120': {"descripcion": 'Cableado zumbador 1 cable cal. 14 negro, 1 cable cal. 14 blanco, 8 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '14', 18.0),)},
    'IEC-10130': {"descripcion": 'Cableado contacto duplex/USB, 1 cable cal. 12 negro, 1 cable cal. 12 blanco, 1 cable verde cal. 14, 5 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '10', 2.0), ('cable', '12', 12.0), ('cable', '14', 7.0))},
    'IEC-10140': {"descripcion": 'Ciega con placa metálica, considerando: 1 tapa ciega de 3 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-10141': {"descripcion": 'Ciega con placa metálica para TV, considerando: 1 tapa ciega de 3 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-10142': {"descripcion": 'Ciega con placa metálica para voz y datos, considerando: 1 tapa ciega de 3 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-10143': {"descripcion": 'Ciega con placa metálica para Internet Aérea, considerando: 1 tapa ciega de 3 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-10144': {"descripcion": 'Ciega con placa metálica para Paneles Solares, considerando: 1 tapa ciega de 3 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-10150': {"descripcion": 'Cableado contacto duplex intemperie, 1 cable cal. 12 negro, 1 cable cal. 12 blanco, 1 cable verde cal. 14, 5 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '10', 2.0), ('cable', '12', 12.0), ('cable', '14', 7.0))},
    'IEC-10160': {"descripcion": 'Cableado apagador mixto interruptor sencillo + 2 escalera, 3 cables cal. 14 negro, 3 cables cal. 14 blanco, 2 cables cal. 14 rojo, 5 mts de desarrollo', "unidad": 'pza', "tubo": (('cable', '14', 48.0),)},
    'IEC-11010': {"descripcion": 'Apagador sencillo con placa metálica, considerando: 1 interruptor sencillo de 3 módulos anodizado', "unidad": 'pza', "tubo": ()},
    'IEC-11020': {"descripcion": 'Apagador doble con placa metálica, considerando: 2 interruptores sencillos de 1.5 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-11030': {"descripcion": 'Apagador triple con placa metálica, considerando: 3 interruptores sencillos de 1 módulo anodizado', "unidad": 'pza', "tubo": ()},
    'IEC-11040': {"descripcion": 'Contacto duplex con placa metálica, considerando: 1 contacto duplex de 3 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-11041': {"descripcion": 'Contacto de fuerza duplex con placa metálica, considerando: 1 contacto duplex de 3 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-11050': {"descripcion": 'Apagador/Contacto con placa metálica, considerando: 1 interruptor sencillo + 1 contacto de 1.5 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-11060': {"descripcion": 'Apagador doble escalera con placa metálica, considerando: 2 interruptores escalera de 1.5 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-11070': {"descripcion": 'Apagador triple escalera con placa metálica, considerando: 3 interruptores escalera de 1 módulo anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-11080': {"descripcion": 'Apagador escalera con placa metálica, considerando: 1 interruptores escalera de 1.5 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-11100': {"descripcion": 'Apagador mixto triple con placa metálica, considerando: 2 interruptores sencillos + 1 escalera de 1 módulo anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-11110': {"descripcion": 'Timbre con placa metálica, considerando: 1 botón timbre de 3 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-11120': {"descripcion": 'Zumbador con placa metálica, considerando: 1 zumbador de 3 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-11130': {"descripcion": 'Contacto duplex/USB con placa metálica, considerando: 1 contacto duplex + 2 Salidas USB de 3 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-11150': {"descripcion": 'Contacto duplex con placa intemperie, considerando: 1 contacto duplex de 3 módulos anodizados', "unidad": 'pza', "tubo": ()},
    'IEC-20010': {"descripcion": 'Soquet de porcelana y cableado salida de centro', "unidad": 'pza', "tubo": (('cable', '14', 6.0),)},
    'IEC-20020': {"descripcion": 'Cableado para arbotante', "unidad": 'pza', "tubo": (('cable', '14', 4.0),)},
    'IEC-20030': {"descripcion": 'Luminaria tipo spot escalera y cableado', "unidad": 'pza', "tubo": (('cable', '14', 6.0),)},
    'IEC-20040': {"descripcion": 'Luminaria tipo spot plafón y cableado', "unidad": 'pza', "tubo": (('cable', '14', 4.0),)},
    'IEC-20050': {"descripcion": 'Cableado para arbotante de pérgola', "unidad": 'pza', "tubo": ()},
}

# Los insumos de ducto y de cable del catálogo y los metros que trae cada unidad (para leer el APU y para el insumo del concepto nuevo por ml).
DUCTOS: dict[str, tuple[str, str, float]] = {
    "ELE-00001": ("poliducto", "1/2", 100.0),  # RLL
    "ELE-00080": ("poliducto", "3/4", 1.0),  # M
    "ELE-00332": ("poliducto", "3/4", 100.0),  # RLL
    "ELE-00046": ("poliflex", "1", 1.0),  # M
    "ELE-00044": ("poliflex", "1", 50.0),  # PZ de «50 MTS»
    "ELE-00043": ("poliflex", "3/4", 50.0),  # PZ de «50 MTS»
    "ELE-00088": ("poliflex", "1/2", 50.0),  # PZ (el nombre no dice el largo: se supone 50 m como sus hermanos)
}
CABLES: dict[str, tuple[str, str, float]] = {
    **dict.fromkeys(("ELE-00025", "ELE-00026", "ELE-00027", "ELE-00030"), ("cable", "14", 100.0)),
    **dict.fromkeys(("ELE-00028", "ELE-00029"), ("cable", "12", 100.0)),
    **dict.fromkeys(("ELE-00031", "ELE-00032"), ("cable", "10", 100.0)),
    **dict.fromkeys(("ELE-00078", "ELE-00294", "ELE-00321"), ("cable", "8", 100.0)),
}

# ── Los elementos de la biblioteca ─────────────────────────────────────────────────────────────────────

ELEMENTOS: dict[str, dict[str, str]] = {
    "SAL-ELE": {"forma": "salida", "familia": "", "tipo": "salida_electrica", "nombre": "Salida eléctrica (contacto, apagador, luminaria…)", "se_mide_por": "punto del plano por salida (pza)"},
    "REC-DUC": {
        "forma": "recorrido", "familia": "ducto", "tipo": "recorrido_de_ducto", "nombre": "Recorrido de poliducto o poliflex",
        "se_mide_por": "metro lineal de trazo, solo el exceso sobre el ducto de las salidas",
    },
    "REC-CAB": {
        "forma": "recorrido", "familia": "cable", "tipo": "recorrido_de_cableado", "nombre": "Recorrido de cableado por calibre",
        "se_mide_por": "metro lineal de trazo por conductor, solo el exceso sobre el cable de las salidas",
    },
}
CLAVES_DE_ELEMENTO = tuple(ELEMENTOS)
TIPOS_DE_BIBLIOTECA = tuple(e["tipo"] for e in ELEMENTOS.values())

TIPOS_DE_DUCTO: dict[str, tuple[str, ...]] = {"poliducto": ("1/2", "3/4"), "poliflex": ("1/2", "3/4", "1")}
NOMBRE_DEL_MATERIAL = {"poliducto": "poliducto reforzado", "poliflex": "poliflex", "cable": "cable"}
CALIBRES = ("14", "12", "10", "8")
CONDUCTORES_MAXIMOS = 6
CONDUCTORES_POR_DEFECTO = 2
SUBIDA_MAXIMA_M = 30.0
LARGO_MAXIMO_M = 100_000.0

# Los conceptos nuevos por ml (regla F7): clave provisional, propuesto, sin precio ni destajo. El insumo es el del catálogo (ducto por metro; el rollo de 100 m del poliducto y del cable,
# la pieza de 50 m del poliflex): (clave, descripción, unidad, cantidad por ml).
CONCEPTOS_NUEVOS: dict[tuple[str, str], dict[str, Any]] = {
    ("REC-DUC", "poliducto:1/2"): {"clave": "EJ-890", "insumo": ("ELE-00001", "POLIDUCTO NARANJA 100 MTS 1/2", "RLL", 0.01)},
    ("REC-DUC", "poliducto:3/4"): {"clave": "EJ-891", "insumo": ("ELE-00080", "POLDUCTO NARANJA 100 MTS 3/4 9L", "M", 1.0)},
    ("REC-DUC", "poliflex:1/2"): {"clave": "EJ-892", "insumo": ("ELE-00088", "POLIFLEX NARANJA 1/2 5l", "PZ", 0.02)},
    ("REC-DUC", "poliflex:3/4"): {"clave": "EJ-893", "insumo": ("ELE-00043", "POLIFLEX NARANJA 50 MTS 3/4 5L", "PZ", 0.02)},
    ("REC-DUC", "poliflex:1"): {"clave": "EJ-894", "insumo": ("ELE-00046", 'POLIFLEX NARANJA 50 MTS 1" 5L', "M", 1.0)},
    ("REC-CAB", "14"): {"clave": "EJ-895", "insumo": ("ELE-00027", "CABLE NEGRO 14", "RLL", 0.01)},
    ("REC-CAB", "12"): {"clave": "EJ-896", "insumo": ("ELE-00028", "CABLE NEGRO 12", "RLL", 0.01)},
    ("REC-CAB", "10"): {"clave": "EJ-897", "insumo": ("ELE-00032", "CABLE NEGRO 10", "RLL", 0.01)},
    ("REC-CAB", "8"): {"clave": "EJ-898", "insumo": ("ELE-00078", "CABLE NEGRO 8", "RLL", 0.01)},
}
for (_elemento, _variante), _c in CONCEPTOS_NUEVOS.items():
    if _elemento == "REC-DUC":
        _clase, _pulgadas = _variante.split(":")
        _c["descripcion"] = f'{_clase.capitalize()} de {_pulgadas}" por ml instalado: solo el exceso sobre el ducto que ya traen las salidas conectadas (sin mano de obra)'
    else:
        _c["descripcion"] = f"Cable calibre {_variante} por ml de conductor instalado: solo el exceso sobre el cable que ya traen las salidas conectadas (sin mano de obra)"
    _c["unidad"] = "ml"
    _c["estado"] = "propuesto"
    _c["provisional"] = True

# ── Aparatos: qué concepto del catálogo toma cada parte ────────────────────────────────────────────────
# `variantes`: la salida con su ducto (IEC-01xxx / 03010), de la más corta a la más larga; la primera es la de omisión. `ranura`: la ranura y conexión en muro (IEC-02xxx), `None` si el
# catálogo no la trae (o está en revisión). `tipos`: (clave, etiqueta, cableado, mecanismo): el cableado (IEC-10xxx / 20020 / 20050) y el mecanismo (placa o tapa IEC-11xxx / 10140…10144 /
# 01201, o luminaria IEC-20xxx); el primero es el de omisión. `None` = el catálogo no trae esa parte.
_T = tuple[str, str, str | None, str | None]
APARATOS: dict[str, dict[str, Any]] = {
    "contacto": {
        "nombre": "Contacto", "ranura": "IEC-02010",
        "variantes": (("IEC-01011", "ducto de 4 m"), ("IEC-01010", "ducto de 5 m"), ("IEC-01012", "ducto de 10 m")),
        "tipos": (
            ("duplex", "Duplex", "IEC-10040", "IEC-11040"), ("fuerza", "De fuerza duplex", "IEC-10041", "IEC-11041"),
            ("usb", "Duplex con USB", "IEC-10130", "IEC-11130"), ("intemperie", "Duplex intemperie", "IEC-10150", "IEC-11150"),
        ),
    },
    "apagador": {
        "nombre": "Apagador", "ranura": "IEC-02050", "variantes": (("IEC-01050", "ducto de 4 m"),),
        "tipos": (
            ("sencillo", "Sencillo", "IEC-10010", "IEC-11010"), ("doble", "Doble", "IEC-10020", "IEC-11020"), ("triple", "Triple", "IEC-10030", "IEC-11030"),
            ("escalera", "De escalera", "IEC-10080", "IEC-11080"), ("doble_escalera", "Doble de escalera", "IEC-10060", "IEC-11060"),
            ("triple_escalera", "Triple de escalera", "IEC-10070", "IEC-11070"), ("mixto_1_1", "Mixto: sencillo + 1 escalera (sin placa en el catálogo)", "IEC-10090", None),
            ("mixto_2_1", "Mixto: 2 sencillos + 1 escalera", "IEC-10100", "IEC-11100"), ("mixto_1_2", "Mixto: sencillo + 2 escalera (sin placa en el catálogo)", "IEC-10160", None),
            ("apagador_contacto", "Apagador y contacto", "IEC-10050", "IEC-11050"),
        ),
    },
    "timbre": {"nombre": "Timbre", "ranura": "IEC-02040", "variantes": (("IEC-01030", "ducto de 5 m"),), "tipos": (("estandar", "Botón de timbre", "IEC-10110", "IEC-11110"),)},
    "zumbador": {"nombre": "Zumbador", "ranura": "IEC-02030", "variantes": (("IEC-01020", "ducto de 5 m"),), "tipos": (("estandar", "Zumbador", "IEC-10120", "IEC-11120"),)},
    "tv": {"nombre": "TV", "ranura": "IEC-02080", "variantes": (("IEC-01080", "ahogada en losa, 10 m"),), "tipos": (("tapa_ciega", "Tapa ciega para TV", None, "IEC-10141"),)},
    "tv_aerea": {
        "nombre": "TV acometida aérea", "ranura": None, "variantes": (("IEC-01090", "sobre muro, 12 m"),),
        "tipos": (("tapa_ciega", "Tapa ciega para internet aérea", None, "IEC-10143"),),
    },
    "voz_y_datos": {
        "nombre": "Voz y datos (acometida)", "ranura": "IEC-02130",
        "variantes": (("IEC-01130", "poliducto de 3/4, 10 m"), ("IEC-01131", "poliducto de 1/2, 15 m"), ("IEC-01132", "poliducto de 3/4, 20 m")),
        "tipos": (("tapa_ciega", "Tapa ciega para voz y datos", None, "IEC-10142"),),
    },
    "acometida": {
        "nombre": "Acometida eléctrica", "ranura": "IEC-02060",
        "variantes": (("IEC-01060", "poliducto de 3/4, 10 m"), ("IEC-01062", "poliflex de 1\", 15 m"), ("IEC-01063", "poliflex de 1\", 20 m")),
        "tipos": (("a_centro_de_carga", "Cableado a centro de carga (3 cables cal. 8, 16 m)", "IEC-10001", None),),
    },
    "paneles_solares": {
        "nombre": "Paneles solares (acometida)", "ranura": None, "variantes": (("IEC-01110", "poliflex de 3/4, 4 m"), ("IEC-01100", "poliducto de 3/4, 12 m")),
        "tipos": (("tapa_ciega", "Tapa ciega para paneles solares", None, "IEC-10144"),),
    },
    "centro": {"nombre": "Salida de centro (soquet)", "ranura": None, "variantes": (("IEC-01210", "ducto de 5 m"),), "tipos": (("soquet", "Soquet de porcelana y cableado", None, "IEC-20010"),)},
    "arbotante": {
        "nombre": "Arbotante", "ranura": None, "variantes": (("IEC-01220", "ducto de 6 m"),),
        "tipos": (("arbotante", "Cableado de arbotante", "IEC-20020", None), ("pergola", "Cableado de arbotante de pérgola", "IEC-20050", None)),
    },
    "spot_plafon": {"nombre": "Spot de plafón", "ranura": None, "variantes": (("IEC-01260", "ducto de 3 m"),), "tipos": (("estandar", "Luminaria spot de plafón y cableado", None, "IEC-20040"),)},
    "spot_escalera": {"nombre": "Spot de escalera", "ranura": None, "variantes": (("IEC-01240", "en muro"),), "tipos": (("estandar", "Luminaria spot de escalera y cableado", None, "IEC-20030"),)},
    "mini_split": {"nombre": "Mini split", "ranura": None, "variantes": (("IEC-03010", "poliducto de 3/4, 12 m"),), "tipos": (("tapa_ciega", "Tapa ciega (HVAC)", None, "IEC-10140"),)},
    "centro_de_carga": {
        "nombre": "Centro de carga (20 espacios)", "ranura": None, "variantes": (("IEC-01200", "colocación"),),
        "tipos": (("con_tapa", "Tapa con interruptores termomagnéticos", None, "IEC-01201"),),
    },
}

# Lo que el catálogo trae de raro y el usuario revisa (no se corrige ni se usa para decidir nada); el módulo no depende de ello. Texto → claves.
ANOMALIAS: tuple[dict[str, Any], ...] = (
    {"claves": ("IEC-02020",), "texto": "El registro 4x4 trae la chalupa ELE-00003 en cantidad −1 (resta su propia chalupa): su costo ($13.88) no cuadra; no se usa."},
    {"claves": ("IEC-01070",), "texto": "«Preparación eléctrica-hidráulica para murete» ($2,148.68) mezcla centro de carga, base de medidor, varilla de tierra y tubo CPVC; no se usa."},
    {"claves": ("IEC-00110", "IEC-00120", "IEC-00410", "IEC-00710"), "texto": "Aparecen en el presupuesto como agrupadoras y no están en CATALOGO_DE_MATRICES.csv."},
    {
        "claves": ("IEC-01020", "IEC-01030"),
        "texto": "Dicen «desarrollo de 5.00 m» pero su APU trae 0.12 rollo de poliducto (12 m); el módulo usa el APU (12 m).",
    },
    {"claves": ("IEC-01240",), "texto": "Dice «desarrollo de 5.00 m» pero su APU trae 0.02 pieza de poliflex (1 m); el módulo usa el APU."},
    {"claves": ("IEC-01110",), "texto": "Dice «desarrollo de 4.00 m» pero su APU trae 0.12 pieza de poliflex de 3/4 (6 m); el módulo usa el APU."},
    {"claves": ("IEC-01100", "IEC-01220", "IEC-01062", "IEC-01063"), "texto": "La descripción dice poliflex (o poliducto de 1\") y el APU trae otro tipo (poliducto 3/4, poliducto 1/2, poliflex 1\"); el módulo usa el APU."},
    {"claves": ("IEC-01131", "IEC-03010", "IEC-01220"), "texto": "El APU trae 14 m, 12.5 m y 7 m contra los 15, 12 y 6 m de la descripción; el módulo usa el APU."},
    {
        "claves": ("IEC-10040", "IEC-10050", "IEC-10130", "IEC-10150"),
        "texto": "Dicen cable calibre 12 (o 10) y el APU mezcla calibres 10, 12 y 14 (p. ej. IEC-10040: 2 m de cal. 10, 12 m de cal. 12 y 7 m de cal. 14); el módulo usa el APU.",
    },
    {"claves": ("ELE-00080", "ELE-00332"), "texto": "Poliducto de 3/4 duplicado: ELE-00080 por metro a $10.00 y ELE-00332 en rollo de 100 m a $758.51 ($7.59/m); el módulo usa el del APU de cada salida."},
    {"claves": ("ELE-00044", "ELE-00046"), "texto": 'Poliflex de 1" duplicado: ELE-00046 por metro a $29.00 y ELE-00044 en pieza de 50 m a $580.00 ($11.60/m); el módulo usa el del APU de cada salida.'},
)


def elemento_electrico(clave: str) -> bool:
    return clave in ELEMENTOS


def es_salida(clave: str) -> bool:
    return ELEMENTOS.get(clave, {}).get("forma") == "salida"


def es_recorrido(clave: str) -> bool:
    return ELEMENTOS.get(clave, {}).get("forma") == "recorrido"


def familia_de(clave: str) -> str:
    """`ducto` o `cable`: lo que mide un recorrido (y la conexión: una salida se conecta a un recorrido de cada familia)."""
    return ELEMENTOS[clave]["familia"]


def _ficha(clave: str) -> dict[str, Any]:
    c = _CONCEPTOS[clave]
    return {"clave": clave, "descripcion": c["descripcion"], "unidad": c["unidad"], "estado": "catalogo", "provisional": False}


def _ficha_nueva(c: dict[str, Any]) -> dict[str, Any]:
    return {k: c[k] for k in ("clave", "descripcion", "unidad", "estado", "provisional")}


def _aparato(aparato: str) -> dict[str, Any]:
    if not aparato:
        raise ErrorDeInstalacionElectrica(f"Falta el aparato de la salida eléctrica: {', '.join(APARATOS)}.")
    ap = APARATOS.get(aparato)
    if ap is None:
        raise ErrorDeInstalacionElectrica(f"«{aparato}» no es una salida eléctrica de la biblioteca: {', '.join(APARATOS)}.")
    return ap


def _tipo(ap: dict[str, Any], tipo: str | None) -> _T:
    tipos: tuple[_T, ...] = ap["tipos"]
    if tipo is None:
        return tipos[0]
    for t in tipos:
        if t[0] == tipo:
            return t
    raise ErrorDeInstalacionElectrica(f"El tipo «{tipo}» no es de {ap['nombre']}: {', '.join(t[0] for t in tipos)}.")


def normalizar_salida(
    aparato: str, *, variante: str | None = None, tipo: str | None = None, con_ranura: bool | None = None, con_cableado: bool | None = None, con_mecanismo: bool | None = None
) -> dict[str, Any]:
    """Los parámetros de una salida con los de omisión: la variante es la primera del aparato (la de ducto más corto), el tipo el primero, y la ranura, el cableado y el mecanismo van si el
    catálogo los trae (como en el presupuesto, donde cada contacto lleva su salida, su ranura, su cableado y su placa); los tres se pueden quitar."""
    ap = _aparato(aparato)
    validas = [v[0] for v in ap["variantes"]]
    if variante is None:
        variante = validas[0]
    if variante not in validas:
        raise ErrorDeInstalacionElectrica(f"La variante «{variante}» no es de {ap['nombre']}: {', '.join(validas)}.")
    t = _tipo(ap, tipo)
    for que, valor, clave in (("ranura", con_ranura, ap["ranura"]), ("cableado", con_cableado, t[2]), ("mecanismo", con_mecanismo, t[3])):
        if valor is not None and not isinstance(valor, bool):
            raise ErrorDeInstalacionElectrica(f"«con_{que}» es sí o no.")
        if valor and clave is None:
            raise ErrorDeInstalacionElectrica(f"El catálogo vigente no trae {que} de {ap['nombre']} ({t[1]}): queda fuera o lo trae la salida misma.")
    return {
        "aparato": aparato,
        "variante": variante,
        "tipo": t[0],
        "con_ranura": ap["ranura"] is not None if con_ranura is None else con_ranura,
        "con_cableado": t[2] is not None if con_cableado is None else con_cableado,
        "con_mecanismo": t[3] is not None if con_mecanismo is None else con_mecanismo,
    }


def tubo_de_salida(
    aparato: str, *, variante: str | None = None, tipo: str | None = None, con_cableado: bool | None = None, con_mecanismo: bool | None = None
) -> list[dict[str, Any]]:
    """El ducto y el cable que ya trae la salida en su APU: ``[{material, diametro, metros}]``. El ducto es el de la salida misma (IEC-01xxx; la caída de la ranura en el muro no se resta del
    trazo en planta); el cable, el del cableado y el del mecanismo (la luminaria trae el suyo) si van. En el cable, ``diametro`` es el calibre y ``metros`` los de conductor."""
    p = normalizar_salida(aparato, variante=variante, tipo=tipo, con_cableado=con_cableado, con_mecanismo=con_mecanismo)
    t = _tipo(_aparato(aparato), p["tipo"])
    claves = [p["variante"], *([t[2]] if p["con_cableado"] and t[2] else []), *([t[3]] if p["con_mecanismo"] and t[3] else [])]
    salida: list[dict[str, Any]] = []
    for n, clave in enumerate(claves):
        for material, diametro, metros in _CONCEPTOS[clave]["tubo"]:
            if n == 0 and material == "cable":
                continue
            salida.append({"material": material, "diametro": diametro, "metros": float(metros)})
    return salida


@dataclass(frozen=True)
class EntradaDeSalida:
    elemento_clave: str
    aparato: str
    variante: str | None = None
    tipo: str | None = None
    con_ranura: bool | None = None
    con_cableado: bool | None = None
    con_mecanismo: bool | None = None
    espacio_id: str | None = None


_NOTAS_DE_PARTE = {
    "salida": ("Salida del aparato con su ducto (losa o piso): trae el ducto, el alambre de amarre y el destajo de su APU.", ["ducto", "mano_de_obra"]),
    "ranura": ("Ranura y conexión en el muro (etapa PB o PA, según donde esté el espacio): va antes de la cadena de cerramiento (D-387/D-388).", ["ranura", "accesorios", "mano_de_obra"]),
    "cableado": ("Cableado de la salida (etapa de cableado): el cable de su APU, con desperdicio, y su destajo.", ["cable", "mano_de_obra"]),
    "mecanismo": ("Placa, tapa o luminaria de la salida (iluminación y accesorios): la pieza, sus pijas y su destajo.", ["pieza", "mano_de_obra"]),
}


def _concepto_de_parte(parte: str, clave: str) -> dict[str, Any]:
    c = _CONCEPTOS[clave]
    nota, toma = _NOTAS_DE_PARTE[parte]
    return {"parte": parte, "elemento_clave": None, "ref": None, "concepto": _ficha(clave), "toma": list(toma), "cantidad": 1.0, "unidad": c["unidad"], "nota": nota}


def _calcular_salida(i: EntradaDeSalida) -> dict[str, Any]:
    """La salida de un aparato: los conceptos del catálogo que toma (salida, ranura, cableado, mecanismo), cada uno con su cantidad de 1, y el ducto y el cable que ya incluye."""
    if not es_salida(i.elemento_clave):
        raise ErrorDeInstalacionElectrica(f"«{i.elemento_clave}» no es una salida eléctrica de la biblioteca (SAL-ELE).")
    p = normalizar_salida(i.aparato, variante=i.variante, tipo=i.tipo, con_ranura=i.con_ranura, con_cableado=i.con_cableado, con_mecanismo=i.con_mecanismo)
    ap = _aparato(p["aparato"])
    t = _tipo(ap, p["tipo"])
    conceptos = [_concepto_de_parte("salida", p["variante"])]
    advertencias: list[str] = []
    for parte, va, clave in (("ranura", p["con_ranura"], ap["ranura"]), ("cableado", p["con_cableado"], t[2]), ("mecanismo", p["con_mecanismo"], t[3])):
        if va and clave:
            conceptos.append(_concepto_de_parte(parte, clave))
        elif clave is None:
            que = {"ranura": "ranura y conexión en muro", "cableado": "cableado", "mecanismo": "placa, tapa o luminaria"}[parte]
            advertencias.append(f"El catálogo vigente no trae {que} de {ap['nombre']} ({t[1]}): no se cuenta.")
    for c in conceptos:
        c["elemento_clave"] = i.elemento_clave
    tubo = tubo_de_salida(p["aparato"], variante=p["variante"], tipo=p["tipo"], con_cableado=p["con_cableado"], con_mecanismo=p["con_mecanismo"])
    ducto_m = sum(x["metros"] for x in tubo if x["material"] != "cable")
    cable_m = sum(x["metros"] for x in tubo if x["material"] == "cable")
    return {
        "clave": i.elemento_clave,
        "forma": "salida",
        "familia": "",
        "parametros": p,
        "aparato": {"clave": p["aparato"], "nombre": ap["nombre"]},
        "salida": {"clave": p["variante"], "descripcion": _CONCEPTOS[p["variante"]]["descripcion"]},
        "tubo_incluido": tubo,
        "tubo_incluido_m": ducto_m,
        "cable_incluido_m": cable_m,
        "insumos": [],
        "conceptos": conceptos,
        "por_espacio": [{"espacio_id": i.espacio_id, "conceptos": [dict(c) for c in conceptos]}],
        "mano_de_obra": {
            "estado": "incluida_en_el_catalogo",
            "nota": "La mano de obra de la salida, de la ranura, del cableado y del mecanismo ya viene en el APU de cada concepto del catálogo (destajos MOE- por pieza). El elemento no agrega ni inventa destajos.",
        },
        "no_incluye": [
            {"clave": "recorrido", "texto": "El ducto y el cable que pasan de lo que ya trae la salida se miden con un recorrido (REC-DUC o REC-CAB) conectado a esta salida: solo cuenta el exceso."},
            {"clave": "piezas", "texto": "El medidor, los interruptores termomagnéticos sueltos, el registro 4x4 y el murete de instalaciones no se calculan en este elemento."},
        ],
        "advertencias": advertencias,
        "pendientes": [dict(x) for x in PENDIENTES],
    }


# ── El recorrido ─────────────────────────────────────────────────────────────────────────────────────


def _numero_valido(x: Any, minimo: float, maximo: float) -> bool:
    return not isinstance(x, bool) and isinstance(x, (int, float)) and math.isfinite(x) and minimo <= x <= maximo


def ducto_de_los_tubos(tubos: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """El tipo y diámetro del ducto del recorrido que sale con una salida: el ducto más largo que ya trae su APU. Vacío si no trae ducto (quedan los de omisión)."""
    ductos = [t for t in tubos if t["material"] in TIPOS_DE_DUCTO and t["diametro"] in TIPOS_DE_DUCTO[t["material"]]]
    if not ductos:
        return {}
    mejor = max(ductos, key=lambda t: t["metros"])
    return {"tipo_de_ducto": mejor["material"], "diametro": mejor["diametro"]}


def normalizar_recorrido(
    elemento_clave: str, *, tipo_de_ducto: str | None = None, diametro: str | None = None, calibre: str | None = None, conductores: int | None = None, subida_m: float | None = None
) -> dict[str, Any]:
    """Los parámetros del recorrido con los de omisión: poliducto de 1/2" en el ducto; calibre 14 con 2 conductores en el cable; sin subida."""
    if not es_recorrido(elemento_clave):
        raise ErrorDeInstalacionElectrica(f"«{elemento_clave}» no es un recorrido eléctrico de la biblioteca (REC-DUC, REC-CAB).")
    if not _numero_valido(0.0 if subida_m is None else subida_m, 0.0, SUBIDA_MAXIMA_M):
        raise ErrorDeInstalacionElectrica(f"La subida va de 0 a {SUBIDA_MAXIMA_M:g} m.")
    s = 0.0 if subida_m is None else float(subida_m)
    if familia_de(elemento_clave) == "ducto":
        if calibre is not None or conductores is not None:
            raise ErrorDeInstalacionElectrica("El calibre y los conductores son solo del recorrido de cableado.")
        t = tipo_de_ducto if tipo_de_ducto is not None else "poliducto"
        if t not in TIPOS_DE_DUCTO:
            raise ErrorDeInstalacionElectrica(f"El tipo de ducto «{t}» no existe: {', '.join(TIPOS_DE_DUCTO)}.")
        d = diametro if diametro is not None else "1/2"
        if d not in TIPOS_DE_DUCTO[t]:
            raise ErrorDeInstalacionElectrica(f"El diámetro «{d}» no es de {t} en el catálogo: {', '.join(TIPOS_DE_DUCTO[t])} pulgadas.")
        return {"tipo_de_ducto": t, "diametro": d, "calibre": None, "conductores": None, "subida_m": s}
    if tipo_de_ducto is not None or diametro is not None:
        raise ErrorDeInstalacionElectrica("El tipo de ducto y el diámetro son solo del recorrido de ducto.")
    c = calibre if calibre is not None else "14"
    if c not in CALIBRES:
        raise ErrorDeInstalacionElectrica(f"El calibre «{c}» no está en el catálogo: {', '.join(CALIBRES)}.")
    n = CONDUCTORES_POR_DEFECTO if conductores is None else conductores
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= CONDUCTORES_MAXIMOS:
        raise ErrorDeInstalacionElectrica(f"Los conductores van de 1 a {CONDUCTORES_MAXIMOS}.")
    return {"tipo_de_ducto": None, "diametro": None, "calibre": c, "conductores": n, "subida_m": s}


@dataclass(frozen=True)
class Conectada:
    """Una salida conectada al recorrido: lo que se resta es el ducto (en REC-DUC) o el cable del mismo calibre (en REC-CAB) que ya trae su APU."""

    salida_id: str
    aparato: str
    variante: str | None = None
    concepto: str | None = None
    tubo: tuple[dict[str, Any], ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class EntradaDeRecorrido:
    elemento_clave: str
    largo_m: float
    tipo_de_ducto: str | None = None
    diametro: str | None = None
    calibre: str | None = None
    conductores: int | None = None
    subida_m: float | None = None
    conectadas: tuple[Conectada, ...] = ()
    espacio_id: str | None = None
    tierra: str | None = None
    """Solo el cableado: el calibre del conductor de tierra que corre con la línea (uno) (0243)."""
    circuito: str | None = None
    """«C2»: el circuito de su manguera. Con él, lo que paga sale de `repartir_por_circuito` (`pagado`) (0243)."""
    pagado: Mapping[str, float] | None = None
    """De cada material (`"ducto"` o el calibre), lo que este recorrido paga después de aprovechar lo que a otros de su circuito les sobra."""


def _clave_nueva(elemento_clave: str, p: Mapping[str, Any]) -> tuple[str, str]:
    return (elemento_clave, f"{p['tipo_de_ducto']}:{p['diametro']}" if familia_de(elemento_clave) == "ducto" else str(p["calibre"]))


def calcular_salida(i: EntradaDeSalida) -> dict[str, Any]:
    """El cálculo de la salida más su **artefacto** (3.3): las partes de la salida, cada una un elemento de un concepto, para mostrarlas."""
    r = _calcular_salida(i)
    r["artefacto"] = armar_artefacto(i.elemento_clave, r["conceptos"])
    return r


def _medir(i: EntradaDeRecorrido) -> tuple[dict[str, Any], float, dict[str, float], list[dict[str, Any]], list[str]]:
    """``(parámetros, trayecto, lo medido por material, las restas, avisos)``. El material es `"ducto"` o el calibre del cable: la tierra es uno más (o se suma al del mismo calibre)."""
    p = normalizar_recorrido(
        i.elemento_clave, tipo_de_ducto=i.tipo_de_ducto, diametro=i.diametro, calibre=i.calibre, conductores=i.conductores, subida_m=i.subida_m
    )
    if not _numero_valido(i.largo_m, 0.0, LARGO_MAXIMO_M) or i.largo_m <= 0:
        raise ErrorDeInstalacionElectrica(f"El largo del recorrido va de más de 0 a {LARGO_MAXIMO_M:,.0f} m.")
    es_cable = familia_de(i.elemento_clave) == "cable"
    trayecto = float(i.largo_m) + p["subida_m"]
    medidos = {"ducto": trayecto}
    if es_cable:
        medidos = {p["calibre"]: trayecto * p["conductores"]}
        if i.tierra is not None:
            if i.tierra not in CALIBRES:
                raise ErrorDeInstalacionElectrica(f"El calibre de tierra «{i.tierra}» no está en el catálogo: {', '.join(CALIBRES)}.")
            medidos[i.tierra] = medidos.get(i.tierra, 0.0) + trayecto
    restas: list[dict[str, Any]] = []
    advertencias: list[str] = []
    vistas: set[str] = set()
    for c in i.conectadas:
        if c.salida_id in vistas:
            raise ErrorDeInstalacionElectrica("Una salida solo se conecta una vez al recorrido.")
        vistas.add(c.salida_id)
        if es_cable:
            del_material = [t for t in c.tubo if t["material"] == "cable" and t["diametro"] in medidos]
            otros = [t for t in c.tubo if t["material"] == "cable" and t["diametro"] not in medidos]
            if otros and not del_material:
                advertencias.append(f"El cableado de la salida de {c.aparato} es de otro calibre ({otros[0]['diametro']}): no se resta de este recorrido de calibre {p['calibre']}.")
        else:
            del_material = [t for t in c.tubo if t["material"] in TIPOS_DE_DUCTO]
        metros = sum(float(t["metros"]) for t in del_material)
        restas.append({"salida_id": c.salida_id, "aparato": c.aparato, "variante": c.variante, "concepto": c.concepto, "tubo_m": metros, "tubo": [dict(t) for t in del_material]})
    return p, trayecto, medidos, restas, advertencias


def _traidos(medidos: Mapping[str, float], restas: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    return {m: sum(float(t["metros"]) for r in restas for t in r["tubo"] if m == "ducto" or t["diametro"] == m) for m in medidos}


def repartir_por_circuito(entradas: Sequence[EntradaDeRecorrido]) -> list[EntradaDeRecorrido]:
    """Las mismas entradas con lo que paga cada una: en cada circuito, y para un mismo material, lo que a una salida le sobra lo aprovechan las demás de su manguera. Las que no van
    en circuito quedan como están. La que no se puede medir se deja sin reparto: su cálculo dirá por qué."""
    grupos: dict[tuple[str, ...], list[tuple[int, str, float, float]]] = {}
    for n, i in enumerate(entradas):
        if i.circuito is None:
            continue
        try:
            p, _, medidos, restas, _ = _medir(i)
        except ErrorDeInstalacionElectrica:
            continue
        traidos = _traidos(medidos, restas)
        for m, medido in medidos.items():
            llave = (i.circuito, m, str(p["tipo_de_ducto"]), str(p["diametro"]))
            grupos.setdefault(llave, []).append((n, m, medido, traidos[m]))
    pagado: dict[int, dict[str, float]] = {}
    for renglones in grupos.values():
        for (n, m, _, _), parte in zip(renglones, repartir_exceso([(x[2], x[3]) for x in renglones]), strict=True):
            pagado.setdefault(n, {})[m] = parte
    return [replace(i, pagado=pagado[n]) if n in pagado else i for n, i in enumerate(entradas)]


def calcular_recorrido(i: EntradaDeRecorrido) -> dict[str, Any]:
    """El recorrido: largo medido (línea del plano con la escala + subida), ducto o cable de las salidas conectadas, exceso y el concepto por ml que lo paga. Un cableado con tierra de
    otro calibre tiene dos materiales y dos conceptos."""
    p, trayecto, medidos, restas, advertencias = _medir(i)
    familia = familia_de(i.elemento_clave)
    es_cable = familia == "cable"
    traidos = _traidos(medidos, restas)
    propios = {m: max(0.0, medido - traidos[m]) for m, medido in medidos.items()}
    excesos = {m: float(i.pagado[m]) for m in medidos} if i.pagado is not None else propios
    medido = sum(medidos.values())
    traido = sum(r["tubo_m"] for r in restas)
    que = "cable" if es_cable else "ducto"
    unidad_medida = "m de conductor" if es_cable else "m"
    if i.pagado is None:
        if traido > medido:
            advertencias.append(
                f"Lo que ya traen las salidas conectadas ({traido:.2f} m de {que}) es mayor que lo medido ({medido:.2f} {unidad_medida}): el recorrido no suma. "
                "Revisa las salidas conectadas o el largo de la línea."
            )
    else:
        compartido = sum(max(0.0, propios[m] - excesos[m]) for m in medidos)
        if compartido > 1e-9:
            restas.append(
                {
                    "salida_id": "", "aparato": f"Le sobra al circuito {i.circuito}", "variante": None, "concepto": None, "tubo_m": compartido,
                    "tubo": [],
                }
            )
    if not restas:
        advertencias.append(f"El recorrido no tiene salidas conectadas: se cuenta todo lo medido. Conecta las salidas que alimenta para descontar su {que}.")
    resta = sum(r["tubo_m"] for r in restas)
    exceso = sum(excesos.values())
    conectadas = len(i.conectadas)
    conceptos: list[dict[str, Any]] = []
    insumos: list[dict[str, Any]] = []
    for material_medido, medido_del_material in medidos.items():
        nuevo = CONCEPTOS_NUEVOS[_clave_nueva(i.elemento_clave, p if not es_cable else {**p, "calibre": material_medido})]
        suyo = excesos[material_medido]
        # La cuenta escrita cuadra siempre: lo que se aprovecha de lo que traen sus salidas y, aparte, lo que le sobró a las demás de su circuito.
        traen = traidos[material_medido]
        aprovechado = min(traen, medido_del_material)
        del_circuito = medido_del_material - aprovechado - suyo
        del_calibre = "" if len(medidos) == 1 else f" de calibre {material_medido}"
        de_cuanto = "" if traen <= medido_del_material else f" de los {traen:.2f} m"
        de_donde = f"{medido_del_material:.2f} {unidad_medida} medidos{del_calibre} − {aprovechado:.2f} m{de_cuanto} que ya traen {conectadas} salidas conectadas"
        if del_circuito > 1e-9:
            de_donde += f" − {del_circuito:.2f} m que le sobran al circuito {i.circuito}"
        conceptos.append(
            {
                "parte": "recorrido", "elemento_clave": i.elemento_clave, "ref": None, "concepto": _ficha_nueva(nuevo), "toma": [que], "cantidad": suyo, "unidad": "ml",
                "nota": f"{suyo:.2f} ml de exceso = {de_donde} (concepto nuevo propuesto: no cuenta hasta autorizarse).",
                # De qué material es y cuánto se midió de él: un cableado con tierra trae dos.
                "calibre": material_medido if es_cable else None, "medido_m": medido_del_material,
            }
        )
        insumos.append(
            {
                "parte": que, "clave": nuevo["insumo"][0], "descripcion": nuevo["insumo"][1], "unidad": nuevo["insumo"][2], "cantidad": suyo * nuevo["insumo"][3],
                "nota": f"{suyo:.2f} ml de exceso × {nuevo['insumo'][3]:g} {nuevo['insumo'][2]} por ml (rollo de 100 m en el poliducto y el cable, pieza de 50 m en el poliflex: supuesto).",
            }
        )
    material = {"clave": p["tipo_de_ducto"], "nombre": NOMBRE_DEL_MATERIAL[p["tipo_de_ducto"]]} if not es_cable else {"clave": "cable", "nombre": f"Cable calibre {p['calibre']}"}
    return {
        "clave": i.elemento_clave,
        "forma": "recorrido",
        "familia": familia,
        "parametros": p,
        "material": material,
        "largo_de_la_linea_m": float(i.largo_m),
        "subida_m": p["subida_m"],
        "trayecto_m": trayecto,
        "conductores": p["conductores"],
        "medido_m": medido,
        "resta_m": resta,
        "restas": restas,
        "exceso_m": exceso,
        "suma": exceso > 0,
        "insumos": insumos,
        "conceptos": conceptos,
        "por_espacio": [{"espacio_id": i.espacio_id, "conceptos": [dict(c) for c in conceptos]}],
        "mano_de_obra": {
            "estado": "sin_mano_de_obra",
            "nota": "El recorrido no calcula mano de obra: el catálogo no trae destajo por ml para el ducto ni para el cable y no se inventa. El concepto propuesto va sin destajo ni precio.",
        },
        "no_incluye": [
            {"clave": "accesorios", "texto": "Las cajas, conectores, codos y sujeción del recorrido no se calculan: el catálogo los trae dentro de cada salida y ranura."},
            {"clave": "ranura", "texto": "La ranura en el muro y la zanja no se calculan en el recorrido (la ranura es de la salida)."},
        ],
        "advertencias": advertencias,
        "pendientes": [dict(x) for x in PENDIENTES],
    }


# ── Precedencia de campo (D-387/D-388) ────────────────────────────────────────────────────────────────

CONCEPTOS_DE_CERRAMIENTO = ("EST-02310", "EST-02320", "BAP-03030")
"""Los conceptos que pagan la cadena de cerramiento del muro: CE-1 y CE-2 de la semilla del muro confinado y la cadena de cerramiento aparente del catálogo de estructura. La lista real la
dicen los drivers del Paramétrico (pregunta E9)."""


def evaluar_precedencia(ranuras: Sequence[Mapping[str, Any]], cadenas: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Avisos de precedencia: la ranura eléctrica en muro debe ir **antes** de la cadena de cerramiento (D-387/D-388; solo la eléctrica es deficiencia real).

    ``ranuras``: las partidas donde se mide una ranura (``espacio_id``, ``espacio_nombre``, ``concepto``, ``nivel_id``, ``nivel_nombre``, ``etapa_nombre``, ``etapa_orden``);
    ``cadenas``: las partidas de las cadenas de cerramiento del árbol (``concepto``, ``nivel_id``, ``espacio_id`` o ``None`` si es general, ``etapa_nombre``, ``etapa_orden``).
    Una cadena avisa si está en el **mismo nivel** y espacio (o es general) y su etapa es **anterior** a la de la ranura; en la misma etapa no se puede decir (el orden de las
    partidas no es un programa). Sin datos de etapa no se avisa. Una vez por ranura y cadena.
    """
    avisos: list[dict[str, Any]] = []
    vistos: set[tuple[Any, ...]] = set()
    for r in ranuras:
        if r.get("etapa_orden") is None:
            continue
        for c in cadenas:
            if c.get("etapa_orden") is None or c["nivel_id"] != r["nivel_id"] or c.get("espacio_id") not in (None, r["espacio_id"]):
                continue
            if c["etapa_orden"] >= r["etapa_orden"]:
                continue
            llave = (r["espacio_id"], r["concepto"], c["concepto"], r["etapa_nombre"], c["etapa_nombre"])
            if llave in vistos:
                continue
            vistos.add(llave)
            donde = f" de {r['espacio_nombre']}" if r.get("espacio_nombre") else ""
            nivel = f" del nivel {r['nivel_nombre']}" if r.get("nivel_nombre") else ""
            avisos.append(
                {
                    "espacio_id": r["espacio_id"], "espacio_nombre": r.get("espacio_nombre"), "nivel": r.get("nivel_nombre"), "ranura": r["concepto"], "etapa_de_la_ranura": r["etapa_nombre"],
                    "cadena": c["concepto"], "etapa_de_la_cadena": c["etapa_nombre"],
                    "texto": (
                        f"La cadena de cerramiento {c['concepto']} (etapa «{c['etapa_nombre']}») está antes que la ranura eléctrica {r['concepto']} (etapa «{r['etapa_nombre']}»){donde}{nivel}: "
                        "la instalación eléctrica en muro va antes de la cadena de cerramiento (D-387/D-388); si se cuela primero, hay que picar concreto para abrir paso al poliducto."
                    ),
                }
            )
    return avisos


# ── Biblioteca, ficha y propuestas ───────────────────────────────────────────────────────────────────


def conceptos_nuevos_de(elemento_clave: str) -> list[dict[str, Any]]:
    return [{**_ficha_nueva(c), "variante": v} for (e, v), c in CONCEPTOS_NUEVOS.items() if e == elemento_clave]


def categorias_de_biblioteca() -> tuple[dict[str, Any], ...]:
    """La categoría Instalación eléctrica de la biblioteca (forma de `BIBLIOTECA`): salidas y recorridos."""
    salidas: list[dict[str, Any]] = []
    recorridos: list[dict[str, Any]] = []
    for clave, e in ELEMENTOS.items():
        ficha: dict[str, Any] = {"clave": clave, "nombre": e["nombre"], "tipo": e["tipo"], "se_mide_por": e["se_mide_por"]}
        if e["forma"] == "salida":
            ficha["concepto"] = {"clave": "IEC-01050", "descripcion": "La salida de cada aparato del catálogo vigente, con su ranura, su cableado y su mecanismo", "unidad": "sal"}
            salidas.append(ficha)
        else:
            primero = conceptos_nuevos_de(clave)[0]
            ficha["concepto"] = {"clave": primero["clave"], "descripcion": "Un concepto nuevo por tipo y diámetro (ducto) o por calibre (cable), por ml, propuesto", "unidad": "ml"}
            recorridos.append(ficha)
    return (
        {
            "clave": "instalacion_electrica",
            "nombre": "Instalación eléctrica",
            "prefijo": "ELE",
            "subcategorias": (
                {"clave": "salidas", "nombre": "Salidas eléctricas", "prefijo": "ELE", "elementos": tuple(salidas)},
                {"clave": "recorridos", "nombre": "Recorridos de ducto y cableado", "prefijo": "ELE", "elementos": tuple(recorridos)},
            ),
        },
    )


def concepto_nuevo_de(elemento_clave: str, *, tipo_de_ducto: str | None = None, diametro: str | None = None, calibre: str | None = None) -> dict[str, Any]:
    """La propuesta de concepto nuevo (clase ``concepto_nuevo``) del recorrido de ese tipo y diámetro (o calibre): clave provisional, sin destajo ni precio, con el ducto o cable del catálogo por ml."""
    p = normalizar_recorrido(elemento_clave, tipo_de_ducto=tipo_de_ducto, diametro=diametro, calibre=calibre)
    c = CONCEPTOS_NUEVOS[_clave_nueva(elemento_clave, p)]
    clave, descripcion, unidad, cantidad = c["insumo"]
    cable = familia_de(elemento_clave) == "cable"
    return {
        "elemento_clave": elemento_clave,
        "concepto_clave": c["clave"],
        "clase": "concepto_nuevo",
        "resumen": f"Concepto nuevo {c['clave']} (clave provisional): {c['descripcion']}, sin destajo ni precio",
        "detalle": {
            "descripcion": c["descripcion"],
            "unidad": c["unidad"],
            "clave_provisional": True,
            "toma": {"cable" if cable else "ducto": True},
            "insumos": {clave: cantidad},
            "motivos": [
                "Regla F7: el catálogo vigente no trae ducto ni cable por metro lineal (solo salidas por pieza con su ducto y su cable dentro del APU); el recorrido medido lleva su concepto por ml.",
                "Cada salida del catálogo ya incluye su ducto y su cable: este concepto solo se paga por el exceso del recorrido sobre lo que traen las salidas conectadas (sin doble conteo).",
                f"Insumo: {descripcion} ({unidad}); sin conexiones, cajas ni desperdicio (el usuario no los dio). Sin destajo: el catálogo no trae uno por ml y no se inventa (D-384). Sin precio.",
                "Clave provisional: pendiente de autorizar por Control de obra.",
            ],
            "cambios": [],
        },
    }


def _variante_ficha(clave: str) -> dict[str, Any]:
    c = _CONCEPTOS[clave]
    return {"clave": clave, "descripcion": c["descripcion"], "tubo_m": sum(float(t[2]) for t in c["tubo"] if t[0] != "cable")}


def definicion_de(clave: str) -> dict[str, Any] | None:
    """La ficha del elemento: qué calcula, sus conceptos, los aparatos con sus variantes y tipos, los parámetros por omisión, las anomalías del catálogo y los pendientes."""
    e = ELEMENTOS.get(clave)
    if e is None:
        return None
    base: dict[str, Any] = {
        "clave": clave,
        "nombre": e["nombre"],
        "se_mide_por": e["se_mide_por"],
        "forma": e["forma"],
        "familia": e["familia"],
        "categoria": {"clave": "instalacion_electrica", "nombre": "Instalación eléctrica"},
        "subcategoria": {"clave": "salidas" if e["forma"] == "salida" else "recorridos", "nombre": "Salidas eléctricas" if e["forma"] == "salida" else "Recorridos de ducto y cableado"},
        "pendientes": [dict(x) for x in PENDIENTES],
        "anomalias": [{"claves": list(a["claves"]), "texto": a["texto"]} for a in ANOMALIAS],
        "aparatos": [],
        "diametros": [],
        "tipos_de_ducto": [],
        "calibres": [],
        "conceptos_nuevos": [],
    }
    if e["forma"] == "salida":
        for ap_clave, ap in APARATOS.items():
            base["aparatos"].append(
                {
                    "clave": ap_clave,
                    "nombre": ap["nombre"],
                    "ranura": _ficha(ap["ranura"]) if ap["ranura"] else None,
                    "variantes": [{"etiqueta": v[1], **_variante_ficha(v[0])} for v in ap["variantes"]],
                    "tipos": [
                        {
                            "clave": t[0], "etiqueta": t[1], "cableado": _ficha(t[2]) if t[2] else None, "mecanismo": _ficha(t[3]) if t[3] else None,
                            "cable_m": sum(float(x[2]) for k in (t[2], t[3]) if k for x in _CONCEPTOS[k]["tubo"] if x[0] == "cable"),
                        }
                        for t in ap["tipos"]
                    ],
                }
            )
        base["parametros_por_defecto"] = {"variante": "la primera del aparato (ducto más corto)", "tipo": "el primero", "con_ranura": "sí, si el catálogo la trae", "con_cableado": "sí, si el catálogo lo trae", "con_mecanismo": "sí, si el catálogo lo trae"}
        base["formulas"] = [
            "Una salida = 1 salida con su ducto + 1 ranura en muro + 1 cableado + 1 mecanismo (placa, tapa o luminaria), cada uno si el catálogo lo trae y no se quita.",
            "Cada concepto se mide en la partida del árbol de su espacio, en su etapa: salida en CIM o losa, ranura en muros de PB/PA, cableado en la etapa de cableado, mecanismo en iluminación y accesorios.",
        ]
    elif familia_de(clave) == "ducto":
        base["tipos_de_ducto"] = [{"clave": t, "diametros": list(d)} for t, d in TIPOS_DE_DUCTO.items()]
        base["conceptos_nuevos"] = [{"variante": v, **_ficha_nueva(c)} for (cl, v), c in CONCEPTOS_NUEVOS.items() if cl == clave]
        base["parametros_por_defecto"] = {"tipo_de_ducto": "poliducto", "diametro": "1/2", "subida_m": 0.0}
        base["formulas"] = [
            "Medido = largo de la línea del plano con la escala + subida.",
            "Resta = suma del ducto (poliducto o poliflex, cualquier diámetro) que ya trae el APU de la salida de cada salida conectada.",
            "Exceso = máx(0, medido − resta): lo único que paga el concepto por ml.",
        ]
    else:
        base["calibres"] = list(CALIBRES)
        base["conceptos_nuevos"] = [{"variante": v, **_ficha_nueva(c)} for (cl, v), c in CONCEPTOS_NUEVOS.items() if cl == clave]
        base["parametros_por_defecto"] = {"calibre": "14", "conductores": CONDUCTORES_POR_DEFECTO, "subida_m": 0.0}
        base["formulas"] = [
            "Medido = (largo de la línea del plano con la escala + subida) × conductores, en metros de conductor.",
            "Resta = suma del cable del mismo calibre que ya traen el cableado y la luminaria de cada salida conectada (APU, con desperdicio; rollo de 100 m: supuesto).",
            "Exceso = máx(0, medido − resta): lo único que paga el concepto por ml de conductor.",
        ]
    return base


PENDIENTES: tuple[dict[str, str], ...] = (
    {
        "clave": "E1",
        "texto": "El material del usuario no dice qué variante, tipo ni partes llevan por omisión: se toma la variante de ducto más corto, el primer tipo (contacto duplex, apagador sencillo…) y las cuatro partes (salida, ranura, cableado y "
        "mecanismo) si el catálogo las trae, como en el presupuesto del catálogo; las tres últimas se pueden quitar por salida. ¿Es lo que se quiere por omisión?",
    },
    {
        "clave": "E2",
        "texto": "El ducto que ya trae cada salida es el de su APU, no el «desarrollo» escrito en la descripción: difieren en IEC-01020/01030 (12 m contra 5 m), IEC-01240, IEC-01110, IEC-01131, IEC-03010 e IEC-01220. "
        "Se usa el APU (lo que se paga) y las diferencias se anotan como anomalías del catálogo para el usuario; no se corrigen.",
    },
    {
        "clave": "E3",
        "texto": "El catálogo no dice el largo del rollo de cable ni el de poliflex 1/2 (ELE-00088): se supone rollo de 100 m para el poliducto y el cable (el nombre dice «100 MTS» en el poliducto) y pieza de 50 m "
        "para el poliflex (como dicen ELE-00043 y ELE-00044). ¿Son correctos? De ahí salen los metros de ducto y de conductor que ya trae cada salida.",
    },
    {
        "clave": "E4",
        "texto": "El recorrido de ducto resta el ducto de TODAS las salidas conectadas (poliducto o poliflex, cualquier diámetro) y el de cableado solo el cable del MISMO calibre que traen el cableado y la luminaria de "
        "la salida; la caída de la ranura en el muro (1 a 2 m de poliducto) no se resta del trazo en planta. Una salida se conecta a un recorrido de ducto y a uno de cableado. ¿Debe compararse el diámetro?",
    },
    {
        "clave": "E5",
        "texto": "El cableado por recorrido es por metro de conductor (largo × conductores, 2 por omisión, de 1 a 6): el catálogo trae el cable solo por rollo y dentro de cada cableado. Se propone un concepto por calibre "
        "(14, 12, 10 y 8) con el cable negro como insumo (el color no cambia el precio). ¿Cuántos conductores lleva un circuito típico y se necesita el calibre 16 (cordón de la pérgola)?",
    },
    {
        "clave": "E6",
        "texto": "Se proponen EJ-890…894 (poliducto 1/2 y 3/4; poliflex 1/2, 3/4 y 1\") y EJ-895…898 (cable 14, 12, 10 y 8) por ml, provisionales, sin precio ni destajo y con solo el ducto o el cable como insumo "
        "(EJ-899 queda libre). No hay poliducto de 1\" en el catálogo (las acometidas de 1\" usan poliflex). ¿Se agregan cajas, conexiones y desperdicio por ml?",
    },
    {
        "clave": "E7",
        "texto": "Mano de obra: las salidas traen el destajo de su APU (MOE-, por pieza) y los recorridos no llevan ninguno (el catálogo no trae destajo por ml y no se inventa). Nota del cerebro (D-384): la eléctrica se "
        "infla en mano de obra y PRECIO_REAL no registra ningún destajo eléctrico. ¿Qué destajo por ml se define?",
    },
    {
        "clave": "E8",
        "texto": "Piezas puntuales: entran el centro de carga (IEC-01200 con su tapa e interruptores IEC-01201) y la acometida. No hay concepto para el medidor ni para interruptores sueltos (solo van dentro de IEC-01201 y del "
        "murete IEC-01070), y el registro 4x4 (IEC-02020) y el murete no se usan por sus anomalías. ¿Se agregan como elementos de pieza cuando el catálogo los traiga?",
    },
    {
        "clave": "E9",
        "texto": "Precedencia D-387/D-388: la ranura eléctrica en muro va antes de la cadena de cerramiento. Se avisa, con las etapas del árbol, cuando la cadena (EST-02310, EST-02320 o BAP-03030) está en una etapa "
        "anterior a la ranura en el mismo nivel y espacio; en la misma etapa no se puede decir. No hay programa ni CPM aquí: ¿el aviso debe ser un bloqueo, o la secuencia la fija el programa (B-43)? ¿Qué conceptos pagan la cadena según los drivers?",
    },
    {
        "clave": "E10",
        "texto": "Etapa y nivel: no se teclean. Cada concepto se mide en la partida del árbol de su espacio donde esté (salida en CIM o losa, ranura en muros, cableado en su etapa, mecanismo en iluminación); si el árbol no la trae, "
        "avisa y no cuenta. Las agrupadoras IEC-00110/00120/00410/00710 del presupuesto no están en el catálogo de matrices.",
    },
    {
        "clave": "E11",
        "texto": "Tapas ciegas: la de TV, voz y datos, internet aérea, paneles solares y mini split (IEC-10140…10144) se toman como el mecanismo de su salida, como en el presupuesto (una por salida). El apagador mixto de "
        "sencillo + 1 y + 2 escaleras no tiene placa en el catálogo. ¿Es correcto?",
    },
)
"""Lo que el material del usuario no resuelve y se dejó con valor conservador."""


def cable_del_concepto(clave: str) -> list[dict[str, Any]]:
    """El cable que trae el APU de un cableado, placa o luminaria de las salidas (vacío si el concepto no es de esas partes)."""
    partes = {parte for ap in APARATOS.values() for t in ap["tipos"] for parte in t[2:4] if parte}
    if clave not in partes:
        return []
    return [{"material": m, "diametro": d, "metros": float(x)} for m, d, x in _CONCEPTOS[clave]["tubo"] if m == "cable"]


def es_ranura(clave: str) -> bool:
    return any(ap["ranura"] == clave for ap in APARATOS.values())
