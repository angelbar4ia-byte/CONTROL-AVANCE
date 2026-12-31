"""Instalación hidrosanitaria como elementos de la biblioteca: la **salida** de cada aparato y el **recorrido** de tubería, hidráulica y sanitaria por separado.

Decisiones del usuario (2026-12-03):

1. Dos formas de medir: un **punto** del plano por aparato (la *salida*, pza) y una **línea** (el *recorrido*, ml, con diámetro y material).
2. Las recetas salen de los conceptos y APU del catálogo vigente (``CATALOGO_DE_MATRICES.csv`` y ``ANALISIS_DE_BASICOS_CONCEPTOS.csv`` de opus; el catálogo no se edita).
   Un aparato toma **varios conceptos a la vez**, cada uno en su etapa: la salida (IHD-01xxx / ISN-01xxx, cimentación), la ranura y conexión en muro (IHD-02xxx / ISN-02xxx,
   muros de PB y PA) y el mueble (MSA-01xxx, MUEBLES). Cada concepto se resuelve contra la partida del árbol por espacio (capa espacio): el nivel y la etapa los pone la partida.
3. Cada salida del catálogo **ya incluye** de 1 a 9 m de tubo en su APU. El recorrido medido **solo cuenta el exceso**: ``exceso = máx(0, largo medido − tubo de las salidas
   conectadas)``; si la resta da menos de cero no suma. La tarjeta muestra la resta. Una salida se conecta a **un** recorrido como máximo (si no, su tubo se restaría dos veces).
4. El exceso se paga con conceptos nuevos por ml, **propuestos** (regla F7), con clave provisional ``EJ-870``…``EJ-878``, sin precio ni destajo: CPVC de 1/2", 3/4" y 1", PVC
   sanitario de 2", 3", 4" y 6" y PVC HD (el desagüe del condensado del mini split) de 1/2" y 3/4". En la sanitaria el material va con el diámetro.
5. Las líneas hidráulicas quedan **sin mano de obra** (sin destajo): no se inventa ninguno. Lo mismo el recorrido sanitario.
6. Las anomalías del catálogo las revisa el usuario: este módulo **no depende** de ``IHD-02050`` (ranura de regadera a $1,000.64), ``ISN-02050`` (sin APU útil), ``ISN-02061``
   (sin APU y en $0), los pares duplicados ``ISN-02002/02004``, ``ISN-02001/02005`` e ``IHD-02202/02203``; no propone correcciones. Las líneas principales de desarrollo fijo
   no se miden aquí: se miden como artefactos (`lineas_principales.py`, I2), una por planta, y los recorridos de las salidas llegan a ellas.

Hidráulica y sanitaria son elementos **separados** (D-453): cada uno trae su ``servicio`` y sus claves; la fusión «Hidrosanitarias» (B-91) podrá agruparlos después sin reescribir
estos (todo cuelga de ``servicio`` y de la tabla de aparatos). Funciones puras, sin base de datos y sin precios.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from obractrl.domain.cuantificacion.artefactos_de_instalacion import armar_artefacto
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "APARATOS",
    "CLAVES_DE_ELEMENTO",
    "CONCEPTOS_NUEVOS",
    "DIAMETROS",
    "ELEMENTOS",
    "PENDIENTES",
    "TIPOS_DE_BIBLIOTECA",
    "Conectada",
    "EntradaDeRecorrido",
    "EntradaDeSalida",
    "ErrorDeInstalacion",
    "calcular_recorrido",
    "calcular_salida",
    "categorias_de_biblioteca",
    "concepto_nuevo_de",
    "conceptos_nuevos_de",
    "definicion_de",
    "diametro_que_toma",
    "elemento_de_instalacion",
    "es_recorrido",
    "es_salida",
    "normalizar_recorrido",
    "normalizar_salida",
    "servicio_de",
    "tubo_de_salida",
]

# Los conceptos del catálogo vigente que usan estos elementos (clave → descripción corta, unidad y tubo que su APU ya incluye). Se generan del CSV de opus y se comprueban a mano con
# `scripts/verificar_hidrosanitaria_contra_csv.py`. Tubo: (material, diámetro, metros); el sanitario viene en TMO (tramo de 6 m: 0.3333 TMO = 2 m, como dice «desarrollo 2.00 m»).
_CONCEPTOS: dict[str, dict[str, Any]] = {
    'IHD-01010': {"descripcion": 'Salida hidráulica para vertedero de tubería CPVC de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '1/2', 1.0),)},
    'IHD-01020': {"descripcion": 'Salida hidráulica para lavadero de tubería CPVC de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '1/2', 1.5),)},
    'IHD-01030': {"descripcion": 'Salida hidráulica para lavamanos de tubería CPVC de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '1/2', 2.0),)},
    'IHD-01040': {"descripcion": 'Salida hidráulica para wc de tubería CPVC de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '1/2', 1.0),)},
    'IHD-01050': {"descripcion": 'Salida hidráulica para regadera de tubería CPVC de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '1/2', 3.0),)},
    'IHD-01060': {"descripcion": 'Salida hidráulica para tarja de tubería CPVC de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '1/2', 2.0),)},
    'IHD-01062': {"descripcion": 'Salida hidráulica para tarja de ASADOR de tubería CPVC de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '1/2', 2.0),)},
    'IHD-01070': {"descripcion": 'Salida hidráulica para llave nariz de tubería CPVC de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '1/2', 1.0),)},
    'IHD-01080': {"descripcion": 'Salida hidráulica para refrigerador de tubería CPVC de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '1/2', 1.0),)},
    'IHD-01090': {"descripcion": 'Salida hidráulica para boiler de tubería CPVC de 3/4"', "unidad": 'sal', "tubo": (('cpvc', '3/4', 6.0),)},
    'IHD-01100': {"descripcion": 'Salida hidráulica para hidroneumático de tubería CPVC de 1"', "unidad": 'sal', "tubo": ()},
    'IHD-01110': {"descripcion": 'Salida hidráulica para lavadora de tubería CPVC de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '1/2', 3.0),)},
    'IHD-01120': {"descripcion": 'Salida hidráulica para lavavajilla de tubería CPVC de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '1/2', 2.0),)},
    'IHD-02010': {"descripcion": 'Ranura y conexión hidráulica para vertedero de 1/2"', "unidad": 'sal', "tubo": ()},
    'IHD-02020': {"descripcion": 'Ranura y conexión hidráulica para lavadero de 1/2"', "unidad": 'sal', "tubo": ()},
    'IHD-02030': {"descripcion": 'Ranura y conexión hidráulica para lavamanos de 1/2"', "unidad": 'sal', "tubo": ()},
    'IHD-02040': {"descripcion": 'Ranura y conexión hidráulica para wc de 1/2"', "unidad": 'sal', "tubo": ()},
    'IHD-02060': {"descripcion": 'Ranura y conexión hidráulica para tarja de 1/2"', "unidad": 'sal', "tubo": ()},
    'IHD-02062': {"descripcion": 'Ranura y conexión hidráulica para tarja de ASADOR de 1/2"', "unidad": 'sal', "tubo": ()},
    'IHD-02070': {"descripcion": 'Ranura y conexión hidráulica para llave de nariz de 1/2"', "unidad": 'sal', "tubo": ()},
    'IHD-02080': {"descripcion": 'Ranura y conexión hidráulica para refrigerador de 1/2"', "unidad": 'sal', "tubo": ()},
    'IHD-02090': {"descripcion": 'Ranura y conexión hidráulica para boiler de 1/2"', "unidad": 'sal', "tubo": (('cpvc', '3/4', 3.0),)},
    'IHD-02100': {"descripcion": 'Ranura y conexión hidráulica para hidroneumático de 1/2"', "unidad": 'sal', "tubo": ()},
    'IHD-02110': {"descripcion": 'Ranura y conexión hidráulica para lavadora de 1/2"', "unidad": 'sal', "tubo": ()},
    'IHD-02120': {"descripcion": 'Ranura y conexión hidráulica para lavavajilla de 1/2"', "unidad": 'sal', "tubo": ()},
    'ISN-01010': {"descripcion": 'Salida sanitaria para vertedero', "unidad": 'sal', "tubo": (('pvc', '2', 1.0),)},
    'ISN-01020': {"descripcion": 'Salida sanitaria para lavadero', "unidad": 'sal', "tubo": (('pvc', '2', 3.0),)},
    'ISN-01030': {"descripcion": 'Salida sanitaria para lavamanos de pvc de 2", desarrollo 2.00 m, Yee 4x2', "unidad": 'sal', "tubo": (('pvc', '2', 2.0),)},
    'ISN-01031': {"descripcion": 'Salida sanitaria para lavamanos de pvc de 2", desarrollo 3.00 m. Yee 2"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 3.0),)},
    'ISN-01032': {"descripcion": 'Salida sanitaria para lavamanos de pvc de 2", desarrollo 2.00 m', "unidad": 'sal', "tubo": (('pvc', '2', 2.0),)},
    'ISN-01034': {"descripcion": 'Salida sanitaria para lavamanos de pvc de 2", desarrollo 3.00 m, Yee 2x2, 2 codos 2x45', "unidad": 'sal', "tubo": (('pvc', '2', 3.0),)},
    'ISN-01040': {"descripcion": 'Salida sanitaria para wc de pvc de 4", codo 4x90 sal. lateral, codo 4x45', "unidad": 'sal', "tubo": (('pvc', '4', 3.0),)},
    'ISN-01041': {"descripcion": 'Salida sanitaria para wc de pvc de 4", codo 4x90 sal trasera, codo 4x45', "unidad": 'sal', "tubo": (('pvc', '4', 3.0),)},
    'ISN-01042': {"descripcion": 'Salida sanitaria para wc de pvc de 4" entrepiso, codo 4x90 sal trasera', "unidad": 'sal', "tubo": (('pvc', '4', 3.0),)},
    'ISN-01043': {"descripcion": 'Salida sanitaria para wc de pvc de 4", Yee 4x4, Codo 4x45', "unidad": 'sal', "tubo": (('pvc', '4', 3.0),)},
    'ISN-01050': {"descripcion": 'Salida sanitaria para regadera de pvc de 2" desarrollo 3.00 m reducción 4"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 3.0),)},
    'ISN-01051': {"descripcion": 'Salida sanitaria para regadera de pvc de 2" desarrollo 2.00 m, Yee 4"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 2.0),)},
    'ISN-01052': {"descripcion": 'Salida sanitaria para regadera de pvc de 2" desarrollo 2.00 m, Yee 2"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 2.0),)},
    'ISN-01053': {"descripcion": 'Salida sanitaria para regadera de pvc de 2" desarrollo 2.00 m', "unidad": 'sal', "tubo": (('pvc', '2', 2.0),)},
    'ISN-01054': {"descripcion": 'Salida sanitaria para regadera de pvc de 2" desarrollo 2.00 m, Yee 4"x2", Yee 2"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 2.0),)},
    'ISN-01060': {"descripcion": 'Salida sanitaria para tarja de pvc de 2" desarrollo 3.00 m, Yee 2"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 2.0),)},
    'ISN-01063': {"descripcion": 'Salida sanitaria para tarja de pvc de 2" desarrollo 3.00 m, Yee 2"x2", Reducción 4"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 2.0),)},
    'ISN-01065': {"descripcion": 'Salida sanitaria para tarja de pvc de 2" desarrollo 6.00 m, reducción 4"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 7.0),)},
    'ISN-01067': {"descripcion": 'Salida sanitaria para tarja de pvc de 2" desarrollo 3.00 m, Yee 4"x2", 2 codos 2"x45°', "unidad": 'sal', "tubo": (('pvc', '2', 2.0),)},
    'ISN-01062': {"descripcion": 'Salida sanitaria para tarja de ASADOR de pvc de 2" desarrollo 8.00 m', "unidad": 'sal', "tubo": (('pvc', '2', 9.0),)},
    'ISN-01064': {"descripcion": 'Salida sanitaria para tarja de ASADOR de pvc de 2" desarrollo 2.00 m, reducción 4"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 3.0),)},
    'ISN-01066': {"descripcion": 'Salida sanitaria para tarja de ASADOR de pvc de 2" desarrollo 6.00 m, reducción 2"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 9.0),)},
    'ISN-01071': {"descripcion": 'Salida sanitaria en para lavadora desarrollo 2.00 m. Yee 2"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 2.0),)},
    'ISN-01072': {"descripcion": 'Salida sanitaria en para lavadora desarrollo 2.00 m. Yee 2"x2", reducción 4"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 2.0),)},
    'ISN-01080': {"descripcion": 'Salida sanitaria para respiración de pvc de 2", desarrollo 6.00 m', "unidad": 'sal', "tubo": (('pvc', '2', 6.0),)},
    'ISN-01090': {"descripcion": 'Salida sanitaria para lavavajillas de pvc de 2", desarrollo 1.00 m Yee 2"x2", 2 codos 45°', "unidad": 'sal', "tubo": (('pvc', '2', 1.0),)},
    'ISN-01091': {"descripcion": 'Salida sanitaria para lavavajillas de pvc de 2", desarrollo 1.00 m Yee 2"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 1.0),)},
    'ISN-01110': {"descripcion": 'Salida sanitaria para BAN de pvc de 3"', "unidad": 'sal', "tubo": (('pvc', '4', 4.0), ('pvc', '3', 6.0))},
    'ISN-01112': {"descripcion": 'Salida sanitaria para proyección BAN de pvc de 3", desarrollo 4.00 m', "unidad": 'sal', "tubo": (('pvc', '3', 6.0),)},
    'ISN-01111': {"descripcion": 'Salida sanitaria para BAP de pvc de 3", desarrollo 4.00 m', "unidad": 'sal', "tubo": (('pvc', '3', 4.0),)},
    'ISN-01113': {"descripcion": 'Salida sanitaria para BAP de pvc de 3", desarrollo 6.00 m', "unidad": 'sal', "tubo": (('pvc', '3', 6.0),)},
    'ISN-01114': {"descripcion": 'Salida sanitaria para BAP de pvc de 3", desarrollo 2.00 m', "unidad": 'sal', "tubo": (('pvc', '3', 2.0),)},
    'ISN-01121': {"descripcion": 'Salida sanitaria para continuar BAP de pvc de 3", desarrollo 4.00 m', "unidad": 'sal', "tubo": (('pvc', '3', 4.0),)},
    'ISN-01130': {"descripcion": 'Salida sanitaria para Mini Split de PVC HD de 1/2", desarrollo 6.00 m', "unidad": 'sal', "tubo": (('pvc_hd', '1/2', 6.0),)},
    'ISN-01131': {"descripcion": 'Salida sanitaria para Mini Split de PVC HD de 1/2", desarrollo 6.00 m. Red. bushing 1 1/2 x1/2", Yee 4"x2"', "unidad": 'sal', "tubo": (('pvc_hd', '1/2', 6.0),)},
    'ISN-01132': {"descripcion": 'Salida sanitaria para Mini Split de PVC HD de 1/2", desarrollo 6.00 m. Red. bushing 1 1/2 x1/2", Yee 2"x2"', "unidad": 'sal', "tubo": (('pvc_hd', '1/2', 6.0),)},
    'ISN-01133': {"descripcion": 'Salida sanitaria para Mini Split de PVC HD de 1/2", desarrollo 6.00 m. Tee 1/2"', "unidad": 'sal', "tubo": (('pvc_hd', '1/2', 6.0),)},
    'ISN-01140': {"descripcion": 'Salida sanitaria para coladera de pvc de 2" desarrollo 8.00 m Yee 4"x6", reducc 4"x2"', "unidad": 'sal', "tubo": (('pvc', '2', 6.0),)},
    'ISN-01141': {"descripcion": 'Salida sanitaria para coladera de jardín de pvc de 4" desarrollo 4.00 m', "unidad": 'sal', "tubo": (('pvc', '4', 4.0),)},
    'ISN-02010': {"descripcion": 'Corte y conexión coladera sanitaria para vertedero de pvc de 2" en muro', "unidad": 'sal', "tubo": ()},
    'ISN-02020': {"descripcion": 'Ranura y conexión sanitaria para lavadero de pvc de 2" en muro', "unidad": 'sal', "tubo": ()},
    'ISN-02030': {"descripcion": 'Ranura y conexión sanitaria para lavamanos de pvc de 2" en muro', "unidad": 'sal', "tubo": ()},
    'ISN-02060': {"descripcion": 'Ranura y conexión sanitaria para tarja de pvc de 2" en muro', "unidad": 'sal', "tubo": ()},
    'ISN-02062': {"descripcion": 'Ranura y conexión sanitaria para tarja ASADOR de pvc de 2" en muro', "unidad": 'sal', "tubo": ()},
    'ISN-02070': {"descripcion": 'Ranura y conexión sanitaria para lavadora de pvc de 2" en muro', "unidad": 'sal', "tubo": ()},
    'ISN-02120': {"descripcion": 'Ranura y conexión sanitaria para lavavajillas de pvc de 2" en muro', "unidad": 'sal', "tubo": ()},
    'ISN-02130': {"descripcion": 'Ranura y conexión sanitaria para Mini Split de pvc de 1/2" en muro', "unidad": 'sal', "tubo": (('pvc_hd', '1/2', 3.0),)},
    'MSA-01010': {"descripcion": 'Sanitario de cerámica en color blanco', "unidad": 'pza', "tubo": ()},
    'MSA-01021': {"descripcion": 'Regadera MUDULATI con manerales', "unidad": 'pza', "tubo": ()},
    'MSA-01030': {"descripcion": 'Monomando alto y accesorios sanitarios para lavamanos', "unidad": 'pza', "tubo": ()},
    'MSA-01040': {"descripcion": 'Colocación de Llave y tapa de coladera para vertedero', "unidad": 'pza', "tubo": ()},
    'MSA-01050': {"descripcion": 'Colocación de Lavadero y accesorios hidrosanitarios', "unidad": 'pza', "tubo": ()},
    'MSA-01061': {"descripcion": 'Mezcladora y accesorios hidrosanitarios para tarja PREMIUM', "unidad": 'pza', "tubo": ()},
    'MSA-01070': {"descripcion": 'Colocación de Llave Nariz', "unidad": 'pza', "tubo": ()},
    'MSA-01080': {"descripcion": 'Colocación de salida para refrigerador', "unidad": 'pza', "tubo": ()},
    'MSA-01090': {"descripcion": 'Colocación de calentador de 80 l', "unidad": 'pza', "tubo": ()},
    'MSA-01101': {"descripcion": 'Colocación de bomba presurizadora+ 1 hp', "unidad": 'pza', "tubo": ()},
    'MSA-01110': {"descripcion": 'Colocación de Llaves nariz para lavadora', "unidad": 'pza', "tubo": ()},
    'MSA-01120': {"descripcion": 'Colocación de rejilla de respiración', "unidad": 'pza', "tubo": ()},
    'MSA-01150': {"descripcion": 'Colocación de Llave para Asador', "unidad": 'pza', "tubo": ()},
    'MSA-01160': {"descripcion": 'Colocación de válvulas para lavavajillas', "unidad": 'pza', "tubo": ()},
    'MSA-01170': {"descripcion": 'Colocación de coladera en piso', "unidad": 'pza', "tubo": ()},
    'MSA-01171': {"descripcion": 'Colocación de coladera en piso Jardín', "unidad": 'pza', "tubo": ()},
    'MSA-01180': {"descripcion": 'Colocación de accesorios Mini Split', "unidad": 'pza', "tubo": ()},
}

# ── Los elementos de la biblioteca ─────────────────────────────────────────────────────────────────────

ELEMENTOS: dict[str, dict[str, str]] = {
    "SAL-HID": {"servicio": "hidraulica", "forma": "salida", "tipo": "salida_hidraulica", "nombre": "Salida hidráulica de aparato", "se_mide_por": "punto del plano por aparato (pza)"},
    "SAL-SAN": {"servicio": "sanitaria", "forma": "salida", "tipo": "salida_sanitaria", "nombre": "Salida sanitaria de aparato", "se_mide_por": "punto del plano por aparato (pza)"},
    "REC-HID": {"servicio": "hidraulica", "forma": "recorrido", "tipo": "recorrido_hidraulico", "nombre": "Recorrido de tubería hidráulica (CPVC)", "se_mide_por": "metro lineal de trazo, solo el exceso sobre el tubo de las salidas"},
    "REC-SAN": {"servicio": "sanitaria", "forma": "recorrido", "tipo": "recorrido_sanitario", "nombre": "Recorrido de tubería sanitaria (PVC)", "se_mide_por": "metro lineal de trazo, solo el exceso sobre el tubo de las salidas"},
}
CLAVES_DE_ELEMENTO = tuple(ELEMENTOS)
TIPOS_DE_BIBLIOTECA = tuple(e["tipo"] for e in ELEMENTOS.values())

DIAMETROS: dict[str, tuple[str, ...]] = {"hidraulica": ("1/2", "3/4", "1"), "sanitaria": ("1/2", "3/4", "2", "3", "4", "6")}
# El material va con el diámetro: en la sanitaria, 1/2″ y 3/4″ son el condensado (PVC HD) y de 2″ en adelante es PVC sanitario.
MATERIAL_DE: dict[tuple[str, str], str] = {
    (servicio, d): "cpvc" if servicio == "hidraulica" else ("pvc_hd" if d in ("1/2", "3/4") else "pvc") for servicio, diametros in DIAMETROS.items() for d in diametros
}
NOMBRE_DEL_MATERIAL = {"cpvc": "CPVC", "pvc": "PVC sanitario", "pvc_hd": "PVC HD"}
SERVICIOS_DE_AGUA = ("fria", "caliente")
SUBIDA_MAXIMA_M = 30.0
LARGO_MAXIMO_M = 100_000.0

# Los conceptos nuevos por ml (regla F7): clave provisional, propuesto, sin precio ni destajo. El insumo es el tubo del catálogo (HID-00024/23/22 por metro; SAN-00021/20/19/18 y
# HID-00061 por TMO, o sea 1/6 de tramo por metro). El catálogo no trae tubo de PVC HD de 3/4″: su concepto va sin insumo y lo dice.
CONCEPTOS_NUEVOS: dict[tuple[str, str], dict[str, Any]] = {
    ("hidraulica", "1/2"): {"clave": "EJ-870", "insumo": ("HID-00024", "TUBO CPVC 1/2 FLOWGUARD 9L", "M", 1.0)},
    ("hidraulica", "3/4"): {"clave": "EJ-871", "insumo": ("HID-00023", "TUBO CPVC 3/4 FLOWGUARD", "M", 1.0)},
    ("hidraulica", "1"): {"clave": "EJ-872", "insumo": ("HID-00022", "TUBO CPVC 1", "M", 1.0)},
    ("sanitaria", "2"): {"clave": "EJ-873", "insumo": ("SAN-00021", 'TUBO SANITARIO REFORZADO 2" 50 MM P', "TMO", round(1 / 6, 6))},
    ("sanitaria", "3"): {"clave": "EJ-874", "insumo": ("SAN-00020", 'TUBO SANITARIO REFORZADO 3" 75 MM', "TMO", round(1 / 6, 6))},
    ("sanitaria", "4"): {"clave": "EJ-875", "insumo": ("SAN-00019", 'TUBO SANITARIO REFORZADO 4" 110 MM P', "TMO", round(1 / 6, 6))},
    ("sanitaria", "6"): {"clave": "EJ-876", "insumo": ("SAN-00018", 'TUBO SANITARIO REFORZADO 6" 150 MM P', "TMO", round(1 / 6, 6))},
    ("sanitaria", "1/2"): {"clave": "EJ-877", "insumo": ("HID-00061", "TUBO HD 1/2 CED 40 NL", "TMO", round(1 / 6, 6))},
    ("sanitaria", "3/4"): {"clave": "EJ-878", "insumo": None},
}


def _falta_el_tubo(material: str, diametro: str) -> str:
    return f"El catálogo no trae tubo de {NOMBRE_DEL_MATERIAL[material]} de {diametro}″: falta darlo de alta"


for _k, _c in CONCEPTOS_NUEVOS.items():
    _c["descripcion"] = f'Tubería de {NOMBRE_DEL_MATERIAL[MATERIAL_DE[_k]]} de {_k[1]}" por ml instalada: solo el exceso sobre el tubo que ya traen las salidas conectadas (sin mano de obra)'
    if _c["insumo"] is None:
        _c["descripcion"] += f". {_falta_el_tubo(MATERIAL_DE[_k], _k[1])}"
    _c["unidad"] = "ml"
    _c["estado"] = "propuesto"
    _c["provisional"] = True

# ── Aparatos: qué concepto del catálogo toma cada parte ────────────────────────────────────────────────
# Hidráulica: salida (IHD-01xxx, cimentación), ranura y conexión en muro (IHD-02xxx), mueble (MSA-01xxx). La ranura de la regadera (IHD-02050) está en revisión del catálogo: no se usa.
# Sanitaria: variante de la salida (ISN-01xxx), ranura (ISN-02xxx; la de la regadera, ISN-02050, y la duplicada de la tarja, ISN-02061, no se usan) y, solo donde el mueble es de
# desagüe, el mueble (MSA-01120/01170/01171/01180). Los demás muebles (WC, lavabo…) los toma la hidráulica: un mueble no lo cobran los dos elementos.
APARATOS: dict[str, dict[str, dict[str, Any]]] = {
    "hidraulica": {
        "vertedero": {"nombre": "Vertedero", "salida": "IHD-01010", "ranura": "IHD-02010", "mueble": "MSA-01040"},
        "lavadero": {"nombre": "Lavadero", "salida": "IHD-01020", "ranura": "IHD-02020", "mueble": "MSA-01050"},
        "lavamanos": {"nombre": "Lavamanos", "salida": "IHD-01030", "ranura": "IHD-02030", "mueble": "MSA-01030"},
        "wc": {"nombre": "WC", "salida": "IHD-01040", "ranura": "IHD-02040", "mueble": "MSA-01010"},
        "regadera": {"nombre": "Regadera", "salida": "IHD-01050", "ranura": None, "mueble": "MSA-01021"},
        "tarja": {"nombre": "Tarja", "salida": "IHD-01060", "ranura": "IHD-02060", "mueble": "MSA-01061"},
        "tarja_asador": {"nombre": "Tarja de asador", "salida": "IHD-01062", "ranura": "IHD-02062", "mueble": "MSA-01150"},
        "llave_nariz": {"nombre": "Llave nariz", "salida": "IHD-01070", "ranura": "IHD-02070", "mueble": "MSA-01070"},
        "refrigerador": {"nombre": "Refrigerador", "salida": "IHD-01080", "ranura": "IHD-02080", "mueble": "MSA-01080"},
        "boiler": {"nombre": "Boiler (calentador)", "salida": "IHD-01090", "ranura": "IHD-02090", "mueble": "MSA-01090"},
        "hidroneumatico": {"nombre": "Hidroneumático", "salida": "IHD-01100", "ranura": "IHD-02100", "mueble": "MSA-01101"},
        "lavadora": {"nombre": "Lavadora", "salida": "IHD-01110", "ranura": "IHD-02110", "mueble": "MSA-01110"},
        "lavavajillas": {"nombre": "Lavavajillas", "salida": "IHD-01120", "ranura": "IHD-02120", "mueble": "MSA-01160"},
    },
    "sanitaria": {
        "vertedero": {"nombre": "Vertedero", "variantes": (("ISN-01010", "estándar"),), "ranura": "ISN-02010", "mueble": None},
        "lavadero": {"nombre": "Lavadero", "variantes": (("ISN-01020", "estándar"),), "ranura": "ISN-02020", "mueble": None},
        "lavamanos": {
            "nombre": "Lavamanos", "ranura": "ISN-02030", "mueble": None,
            "variantes": (("ISN-01030", "2 m, Yee 4x2"), ("ISN-01031", "3 m, Yee 2x2"), ("ISN-01032", "2 m"), ("ISN-01034", "3 m, Yee 2x2 y 2 codos 2x45")),
        },
        "wc": {
            "nombre": "WC (4″)", "ranura": None, "mueble": None,
            "variantes": (("ISN-01040", "salida lateral"), ("ISN-01041", "salida trasera"), ("ISN-01042", "entrepiso, salida trasera"), ("ISN-01043", "Yee 4x4")),
        },
        "regadera": {
            "nombre": "Regadera", "ranura": None, "mueble": None,
            "variantes": (
                ("ISN-01053", "2 m"), ("ISN-01052", "2 m, Yee 2x2"), ("ISN-01051", "2 m, Yee 4x2"), ("ISN-01054", "2 m, Yee 4x2 y Yee 2x2"), ("ISN-01050", "3 m, reducción 4x2"),
            ),
        },
        "tarja": {
            "nombre": "Tarja", "ranura": "ISN-02060", "mueble": None,
            "variantes": (("ISN-01060", "3 m, Yee 2x2"), ("ISN-01063", "3 m, Yee 2x2 y reducción 4x2"), ("ISN-01065", "6 m, reducción 4x2"), ("ISN-01067", "3 m, Yee 4x2 y 2 codos 2x45")),
        },
        "tarja_asador": {
            "nombre": "Tarja de asador", "ranura": "ISN-02062", "mueble": None,
            "variantes": (("ISN-01064", "2 m, reducción 4x2"), ("ISN-01066", "6 m, reducción 2x2"), ("ISN-01062", "8 m")),
        },
        "lavadora": {"nombre": "Lavadora", "ranura": "ISN-02070", "mueble": None, "variantes": (("ISN-01071", "2 m, Yee 2x2"), ("ISN-01072", "2 m, Yee 2x2 y reducción 4x2"))},
        "lavavajillas": {"nombre": "Lavavajillas", "ranura": "ISN-02120", "mueble": None, "variantes": (("ISN-01091", "1 m, Yee 2x2"), ("ISN-01090", "1 m, Yee 2x2 y 2 codos 45"))},
        "respiracion": {"nombre": "Respiración", "ranura": None, "mueble": "MSA-01120", "variantes": (("ISN-01080", "6 m"),)},
        "coladera": {"nombre": "Coladera", "ranura": None, "mueble": "MSA-01170", "variantes": (("ISN-01140", "8 m, Yee 4x6, reducción 4x2"),)},
        "coladera_jardin": {"nombre": "Coladera de jardín", "ranura": None, "mueble": "MSA-01171", "variantes": (("ISN-01141", "4 m"),)},
        "ban": {"nombre": "Bajada de aguas negras (BAN)", "ranura": None, "mueble": None, "variantes": (("ISN-01110", "BAN"), ("ISN-01112", "proyección BAN, 4 m"))},
        "bap": {
            "nombre": "Bajada de agua pluvial (BAP)", "ranura": None, "mueble": None,
            "variantes": (("ISN-01114", "2 m"), ("ISN-01111", "4 m"), ("ISN-01113", "6 m"), ("ISN-01121", "para continuar, 4 m")),
        },
        "mini_split": {
            "nombre": "Mini split (condensado, PVC HD)", "ranura": "ISN-02130", "mueble": "MSA-01180",
            "variantes": (("ISN-01130", "6 m"), ("ISN-01131", "6 m, reducción bushing y Yee 4x2"), ("ISN-01132", "6 m, reducción bushing y Yee 2x2"), ("ISN-01133", "6 m, Tee 1/2")),
        },
    },
}


class ErrorDeInstalacion(ErrorDeCuantificacion):
    """Un dato que no vale: la salida o el recorrido no se pueden calcular con él."""


def elemento_de_instalacion(clave: str) -> bool:
    return clave in ELEMENTOS


def es_salida(clave: str) -> bool:
    return ELEMENTOS.get(clave, {}).get("forma") == "salida"


def es_recorrido(clave: str) -> bool:
    return ELEMENTOS.get(clave, {}).get("forma") == "recorrido"


def servicio_de(clave: str) -> str:
    return ELEMENTOS[clave]["servicio"]


def _ficha(clave: str) -> dict[str, Any]:
    c = _CONCEPTOS[clave]
    return {"clave": clave, "descripcion": c["descripcion"], "unidad": c["unidad"], "estado": "catalogo", "provisional": False}


def _ficha_nueva(c: dict[str, Any]) -> dict[str, Any]:
    return {k: c[k] for k in ("clave", "descripcion", "unidad", "estado", "provisional")}


def _aparato(servicio: str, aparato: str) -> dict[str, Any]:
    ap = APARATOS[servicio].get(aparato)
    if ap is None:
        raise ErrorDeInstalacion(f"«{aparato}» no es un aparato de la instalación {servicio}: {', '.join(APARATOS[servicio])}.")
    return ap


def _variante_por_defecto(ap: dict[str, Any]) -> str:
    return str(ap["variantes"][0][0])


def normalizar_salida(elemento_clave: str, *, aparato: str, variante: str | None = None, con_ranura: bool | None = None, con_mueble: bool | None = None) -> dict[str, Any]:
    """Los parámetros de una salida con los de omisión: la variante es la primera del aparato (la más corta), la ranura va si el catálogo la trae y el mueble no (se compra aparte)."""
    if not es_salida(elemento_clave):
        raise ErrorDeInstalacion(f"«{elemento_clave}» no es una salida de aparato de la biblioteca (SAL-HID, SAL-SAN).")
    servicio = servicio_de(elemento_clave)
    ap = _aparato(servicio, aparato)
    if servicio == "hidraulica":
        if variante is not None:
            raise ErrorDeInstalacion("La salida hidráulica no tiene variantes: el catálogo trae una sola salida por aparato.")
    else:
        validas = [v[0] for v in ap["variantes"]]
        if variante is None:
            variante = _variante_por_defecto(ap)
        if variante not in validas:
            raise ErrorDeInstalacion(f"La variante «{variante}» no es de {ap['nombre']}: {', '.join(validas)}.")
    for que, valor, clave in (("ranura", con_ranura, ap["ranura"]), ("mueble", con_mueble, ap["mueble"])):
        if valor is not None and not isinstance(valor, bool):
            raise ErrorDeInstalacion(f"«con_{que}» es sí o no.")
        if valor and clave is None:
            raise ErrorDeInstalacion(f"El catálogo vigente no trae {que} de {ap['nombre']} en la instalación {servicio} (queda fuera por la revisión del catálogo o porque la cobra la otra instalación).")
    return {
        "aparato": aparato,
        "variante": variante,
        "con_ranura": bool(ap["ranura"]) if con_ranura is None else con_ranura,
        "con_mueble": False if con_mueble is None else con_mueble,
    }


def _salida_de(servicio: str, aparato: str, variante: str | None) -> str:
    ap = _aparato(servicio, aparato)
    return str(ap["salida"]) if servicio == "hidraulica" else str(variante or _variante_por_defecto(ap))


def tubo_de_salida(elemento_clave: str, *, aparato: str, variante: str | None = None) -> list[dict[str, Any]]:
    """El tubo que ya trae la salida en su APU: ``[{material, diametro, metros}]`` (vacío si no trae)."""
    clave = _salida_de(servicio_de(elemento_clave), aparato, variante)
    return [{"material": m, "diametro": d, "metros": float(x)} for m, d, x in _CONCEPTOS[clave]["tubo"]]


def diametro_que_toma(servicio: str, diametro: str, tubos: Sequence[Mapping[str, Any]], tubos_de_las_otras: Sequence[Mapping[str, Any]] = ()) -> str | None:
    """El diámetro que toma un recorrido **automático** al volverse a trazar: el del tubo de su salida cuando ninguna de sus salidas trae el material del que tiene. `None` = el suyo
    se respeta (coincide el material, o la salida no trae un tubo de los del catálogo)."""
    material = MATERIAL_DE[(servicio, diametro)]
    if any(t["material"] == material for t in (*tubos, *tubos_de_las_otras)):
        return None
    return next((str(t["diametro"]) for t in tubos if MATERIAL_DE.get((servicio, t["diametro"])) == t["material"]), None)


@dataclass(frozen=True)
class EntradaDeSalida:
    elemento_clave: str
    aparato: str
    variante: str | None = None
    con_ranura: bool | None = None
    con_mueble: bool | None = None
    espacio_id: str | None = None


def _concepto_de_parte(parte: str, clave: str, nota: str, toma: list[str]) -> dict[str, Any]:
    c = _CONCEPTOS[clave]
    return {"parte": parte, "elemento_clave": None, "ref": None, "concepto": _ficha(clave), "toma": toma, "cantidad": 1.0, "unidad": c["unidad"], "nota": nota}


def _calcular_salida(i: EntradaDeSalida) -> dict[str, Any]:
    """La salida de un aparato: los conceptos del catálogo que toma (salida, ranura, mueble), cada uno con su cantidad de 1, y el tubo que ya incluye."""
    p = normalizar_salida(i.elemento_clave, aparato=i.aparato, variante=i.variante, con_ranura=i.con_ranura, con_mueble=i.con_mueble)
    servicio = servicio_de(i.elemento_clave)
    ap = _aparato(servicio, p["aparato"])
    clave_salida = _salida_de(servicio, p["aparato"], p["variante"])
    tubo = tubo_de_salida(i.elemento_clave, aparato=p["aparato"], variante=p["variante"])
    conceptos = [
        _concepto_de_parte(
            "salida", clave_salida, "Salida del aparato en la cimentación (etapa CIM): trae su tubo, conexiones y mano de obra en su APU.", ["tubo", "conexiones", "mano_de_obra"],
        )
    ]
    advertencias: list[str] = []
    if p["con_ranura"]:
        conceptos.append(_concepto_de_parte("ranura", ap["ranura"], "Ranura y conexión en el muro (etapa PB o PA, según donde esté el espacio).", ["ranura", "accesorios", "mano_de_obra"]))
    elif ap["ranura"] is None:
        advertencias.append(f"El catálogo vigente no trae ranura y conexión de {ap['nombre']} en la instalación {servicio}: no se cuenta.")
    if p["con_mueble"]:
        conceptos.append(_concepto_de_parte("mueble", ap["mueble"], "Colocación del mueble y sus accesorios (MUEBLES/ILUM).", ["mueble", "mano_de_obra"]))
    for c in conceptos:
        c["elemento_clave"] = i.elemento_clave
    tubo_m = sum(t["metros"] for t in tubo)
    return {
        "clave": i.elemento_clave,
        "forma": "salida",
        "servicio": servicio,
        "parametros": p,
        "aparato": {"clave": p["aparato"], "nombre": ap["nombre"]},
        "salida": {"clave": clave_salida, "descripcion": _CONCEPTOS[clave_salida]["descripcion"]},
        "tubo_incluido": tubo,
        "tubo_incluido_m": tubo_m,
        "insumos": [],
        "conceptos": conceptos,
        "por_espacio": [{"espacio_id": i.espacio_id, "conceptos": [dict(c) for c in conceptos]}],
        "mano_de_obra": {
            "estado": "incluida_en_el_catalogo",
            "nota": "La mano de obra de la salida, de la ranura y del mueble ya viene en el APU de cada concepto del catálogo (destajos MOH/MOS por pieza). El elemento no agrega ni inventa destajos.",
        },
        "no_incluye": [
            {"clave": "recorrido", "texto": "El tubo que pasa de lo que ya trae la salida se mide con un recorrido (REC-HID o REC-SAN) conectado a esta salida: solo cuenta el exceso."},
            {"clave": "registro", "texto": "Registros sanitarios, cisterna, tinaco y bombas no se calculan en este elemento."},
        ],
        "advertencias": advertencias,
        "pendientes": [dict(x) for x in PENDIENTES],
    }


# ── El recorrido ─────────────────────────────────────────────────────────────────────────────────────


def normalizar_recorrido(
    elemento_clave: str, *, diametro: str | None = None, servicio_de_agua: str | None = None, subida_m: float | None = None
) -> dict[str, Any]:
    """Los parámetros del recorrido con los de omisión (1/2″ en hidráulica, 4″ en sanitaria, sin subida)."""
    if not es_recorrido(elemento_clave):
        raise ErrorDeInstalacion(f"«{elemento_clave}» no es un recorrido de tubería de la biblioteca (REC-HID, REC-SAN).")
    servicio = servicio_de(elemento_clave)
    validos = DIAMETROS[servicio]
    d = diametro if diametro is not None else ("1/2" if servicio == "hidraulica" else "4")
    if d not in validos:
        raise ErrorDeInstalacion(f"El diámetro «{d}» no es de la tubería {servicio}: {', '.join(validos)} pulgadas.")
    if servicio == "sanitaria" and servicio_de_agua is not None:
        raise ErrorDeInstalacion("El servicio fría/caliente es solo de la instalación hidráulica.")
    if servicio_de_agua is not None and servicio_de_agua not in SERVICIOS_DE_AGUA:
        raise ErrorDeInstalacion("El servicio de la tubería hidráulica es «fria» o «caliente».")
    s = 0.0 if subida_m is None else subida_m
    if isinstance(s, bool) or not isinstance(s, (int, float)) or not math.isfinite(s) or not 0.0 <= s <= SUBIDA_MAXIMA_M:
        raise ErrorDeInstalacion(f"La subida va de 0 a {SUBIDA_MAXIMA_M:g} m.")
    return {"diametro": d, "servicio_de_agua": servicio_de_agua, "subida_m": float(s)}


@dataclass(frozen=True)
class Conectada:
    """Una salida conectada al recorrido: lo que se resta es el tubo del material del recorrido (CPVC en la hidráulica; PVC sanitario o PVC HD en la sanitaria) que ya trae su APU."""

    salida_id: str
    aparato: str
    variante: str | None = None
    concepto: str | None = None
    tubo: tuple[dict[str, Any], ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class EntradaDeRecorrido:
    elemento_clave: str
    largo_m: float
    diametro: str | None = None
    servicio_de_agua: str | None = None
    subida_m: float | None = None
    conectadas: tuple[Conectada, ...] = ()
    espacio_id: str | None = None


def calcular_salida(i: EntradaDeSalida) -> dict[str, Any]:
    """El cálculo de la salida más su **artefacto** (3.3): las partes de la salida, cada una un elemento de un concepto, para mostrarlas."""
    r = _calcular_salida(i)
    r["artefacto"] = armar_artefacto(i.elemento_clave, r["conceptos"])
    return r


def calcular_recorrido(i: EntradaDeRecorrido) -> dict[str, Any]:
    """El recorrido: largo medido (línea del plano con la escala + subida), tubo de las salidas conectadas, exceso y el concepto por ml que lo paga."""
    p = normalizar_recorrido(i.elemento_clave, diametro=i.diametro, servicio_de_agua=i.servicio_de_agua, subida_m=i.subida_m)
    if not isinstance(i.largo_m, (int, float)) or not math.isfinite(i.largo_m) or not 0 < i.largo_m <= LARGO_MAXIMO_M:
        raise ErrorDeInstalacion(f"El largo del recorrido va de más de 0 a {LARGO_MAXIMO_M:,.0f} m.")
    servicio = servicio_de(i.elemento_clave)
    material = MATERIAL_DE[(servicio, p["diametro"])]
    medido = float(i.largo_m) + p["subida_m"]
    restas: list[dict[str, Any]] = []
    advertencias: list[str] = []
    vistas: set[str] = set()
    for c in i.conectadas:
        if c.salida_id in vistas:
            raise ErrorDeInstalacion("Una salida solo se conecta una vez al recorrido.")
        vistas.add(c.salida_id)
        del_material = [t for t in c.tubo if t["material"] == material]
        metros = sum(float(t["metros"]) for t in del_material)
        restas.append({"salida_id": c.salida_id, "aparato": c.aparato, "variante": c.variante, "concepto": c.concepto, "tubo_m": metros, "tubo": [dict(t) for t in del_material]})
        if c.tubo and not del_material:
            nombre = APARATOS[servicio].get(c.aparato, {}).get("nombre", c.aparato)
            advertencias.append(f"La salida de {nombre} trae tubo de otro material ({NOMBRE_DEL_MATERIAL.get(c.tubo[0]['material'], c.tubo[0]['material'])}): no se resta de este recorrido.")
    resta = sum(r["tubo_m"] for r in restas)
    exceso = max(0.0, medido - resta)
    if resta > medido:
        advertencias.append(
            f"El tubo que ya traen las salidas conectadas ({resta:.2f} m) es mayor que lo medido ({medido:.2f} m): el recorrido no suma. Revisa las salidas conectadas o el largo de la línea."
        )
    if not restas:
        advertencias.append("El recorrido no tiene salidas conectadas: se cuenta todo el largo medido. Conecta las salidas que alimenta para descontar su tubo.")
    nuevo = CONCEPTOS_NUEVOS[(servicio, p["diametro"])]
    insumos: list[dict[str, Any]] = []
    if nuevo["insumo"] is None:
        advertencias.append(f"{_falta_el_tubo(material, p['diametro'])}.")
    else:
        clave_insumo, descripcion, unidad, por_ml = nuevo["insumo"]
        insumos.append(
            {
                "parte": "tubo", "clave": clave_insumo, "descripcion": descripcion, "unidad": unidad, "cantidad": exceso * por_ml,
                "nota": f"{exceso:.2f} ml de exceso × {por_ml:g} {unidad} por ml (tramo comercial de 6 m en el sanitario: supuesto).",
            }
        )
    concepto = {
        "parte": "recorrido", "elemento_clave": i.elemento_clave, "ref": None, "concepto": _ficha_nueva(nuevo), "toma": ["tubo"], "cantidad": exceso, "unidad": "ml",
        "nota": (
            f"{exceso:.2f} ml de exceso = {medido:.2f} m medidos − {resta:.2f} m que ya traen {len(restas)} salidas conectadas "
            "(concepto nuevo propuesto: no cuenta hasta autorizarse)."
        ),
    }
    return {
        "clave": i.elemento_clave,
        "forma": "recorrido",
        "servicio": servicio,
        "parametros": p,
        "material": {"clave": material, "nombre": NOMBRE_DEL_MATERIAL[material]},
        "largo_de_la_linea_m": float(i.largo_m),
        "subida_m": p["subida_m"],
        "medido_m": medido,
        "resta_m": resta,
        "restas": restas,
        "exceso_m": exceso,
        "suma": exceso > 0,
        "insumos": insumos,
        "conceptos": [concepto],
        "por_espacio": [{"espacio_id": i.espacio_id, "conceptos": [dict(concepto)]}],
        "mano_de_obra": {
            "estado": "sin_mano_de_obra",
            "nota": "El recorrido no calcula mano de obra: el catálogo no trae destajo por ml para la tubería y no se inventa. El concepto propuesto va sin destajo ni precio.",
        },
        "no_incluye": [
            {"clave": "conexiones", "texto": "Las conexiones del recorrido (codos, tees, coples) no se calculan: el catálogo las trae dentro de cada salida y de las líneas principales, que este elemento no usa."},
            {"clave": "excavacion", "texto": "La zanja, el relleno y las pruebas de hermeticidad no se calculan."},
        ],
        "advertencias": advertencias,
        "pendientes": [dict(x) for x in PENDIENTES],
    }


# ── Biblioteca, ficha y propuestas ───────────────────────────────────────────────────────────────────


def conceptos_nuevos_de(servicio: str) -> list[dict[str, Any]]:
    return [c for (s, _), c in CONCEPTOS_NUEVOS.items() if s == servicio]


def categorias_de_biblioteca() -> tuple[dict[str, Any], ...]:
    """Las categorías Instalación hidráulica e Instalación sanitaria de la biblioteca (forma de `BIBLIOTECA`)."""
    salida = {"hidraulica": ("Salidas de aparato", "salidas"), "sanitaria": ("Salidas de aparato", "salidas")}
    categorias = []
    for servicio, nombre, prefijo in (("hidraulica", "Instalación hidráulica", "HID"), ("sanitaria", "Instalación sanitaria", "SAN")):
        elementos = {"salida": [], "recorrido": []}
        for clave, e in ELEMENTOS.items():
            if e["servicio"] != servicio:
                continue
            ficha: dict[str, Any] = {"clave": clave, "nombre": e["nombre"], "tipo": e["tipo"], "se_mide_por": e["se_mide_por"]}
            if e["forma"] == "salida":
                ficha["concepto"] = {"clave": "IHD-01040" if servicio == "hidraulica" else "ISN-01040", "descripcion": "La salida de cada aparato del catálogo vigente (un concepto por aparato)", "unidad": "sal"}
            else:
                primero = conceptos_nuevos_de(servicio)[0]
                ficha["concepto"] = {"clave": primero["clave"], "descripcion": "Un concepto nuevo por diámetro (por ml), propuesto", "unidad": "ml"}
            elementos[e["forma"]].append(ficha)
        categorias.append(
            {
                "clave": f"instalacion_{servicio}",
                "nombre": nombre,
                "prefijo": prefijo,
                "subcategorias": (
                    {"clave": "salidas", "nombre": salida[servicio][0], "prefijo": prefijo, "elementos": tuple(elementos["salida"])},
                    {"clave": "recorridos", "nombre": "Recorridos de tubería", "prefijo": prefijo, "elementos": tuple(elementos["recorrido"])},
                ),
            }
        )
    return tuple(categorias)


def concepto_nuevo_de(servicio: str, diametro: str) -> dict[str, Any]:
    """La propuesta de concepto nuevo (clase ``concepto_nuevo``) del recorrido de ese diámetro: clave provisional, sin destajo ni precio, con el tubo del catálogo por ml."""
    c = CONCEPTOS_NUEVOS[(servicio, diametro)]
    elemento = "REC-HID" if servicio == "hidraulica" else "REC-SAN"
    if c["insumo"] is None:
        insumos: dict[str, float] = {}
        del_insumo = f"{_falta_el_tubo(MATERIAL_DE[(servicio, diametro)], diametro)}."
    else:
        clave, descripcion, unidad, cantidad = c["insumo"]
        insumos = {clave: cantidad}
        del_insumo = f"Insumo: {descripcion} ({unidad})."
    return {
        "elemento_clave": elemento,
        "concepto_clave": c["clave"],
        "clase": "concepto_nuevo",
        "resumen": f"Concepto nuevo {c['clave']} (clave provisional): {c['descripcion']}, sin destajo ni precio",
        "detalle": {
            "descripcion": c["descripcion"],
            "unidad": c["unidad"],
            "clave_provisional": True,
            "toma": {"tubo": True},
            "insumos": insumos,
            "motivos": [
                "Regla F7: el catálogo vigente no trae tubería por metro lineal (solo salidas por pieza y líneas principales de desarrollo fijo); el recorrido medido lleva su concepto por ml.",
                "Cada salida del catálogo ya incluye su tubo: este concepto solo se paga por el exceso del recorrido sobre el tubo de las salidas conectadas (sin doble conteo).",
                f"{del_insumo} Sin conexiones ni desperdicio (el usuario no los dio). Sin destajo: el catálogo no trae uno por ml y no se inventa. Sin precio.",
                "Clave provisional: pendiente de autorizar por Control de obra.",
            ],
            "cambios": [],
        },
    }


def definicion_de(clave: str) -> dict[str, Any] | None:
    """La ficha del elemento: qué calcula, sus conceptos, los aparatos y variantes, los parámetros por omisión y los pendientes."""
    e = ELEMENTOS.get(clave)
    if e is None:
        return None
    servicio = e["servicio"]
    base: dict[str, Any] = {
        "clave": clave,
        "nombre": e["nombre"],
        "se_mide_por": e["se_mide_por"],
        "forma": e["forma"],
        "servicio": servicio,
        "categoria": {"clave": f"instalacion_{servicio}", "nombre": "Instalación hidráulica" if servicio == "hidraulica" else "Instalación sanitaria"},
        "subcategoria": {"clave": "salidas" if e["forma"] == "salida" else "recorridos", "nombre": "Salidas de aparato" if e["forma"] == "salida" else "Recorridos de tubería"},
        "pendientes": [dict(x) for x in PENDIENTES],
        "aparatos": [],
        "diametros": [],
        "conceptos_nuevos": [],
    }
    for ap_clave, ap in APARATOS[servicio].items():
        variantes = (
            [{"clave": v[0], "etiqueta": v[1], "descripcion": _CONCEPTOS[v[0]]["descripcion"], "tubo_m": sum(float(t[2]) for t in _CONCEPTOS[v[0]]["tubo"])} for v in ap["variantes"]]
            if servicio == "sanitaria"
            else []
        )
        salida = ap["salida"] if servicio == "hidraulica" else ap["variantes"][0][0]
        base["aparatos"].append(
            {
                "clave": ap_clave,
                "nombre": ap["nombre"],
                "salida": _ficha(salida),
                "ranura": _ficha(ap["ranura"]) if ap["ranura"] else None,
                "mueble": _ficha(ap["mueble"]) if ap["mueble"] else None,
                "variantes": variantes,
                "tubo_m": sum(float(t[2]) for t in _CONCEPTOS[salida]["tubo"]),
            }
        )
    if e["forma"] == "salida":
        base["parametros_por_defecto"] = {"variante": "la primera del aparato (sanitaria)", "con_ranura": "sí, si el catálogo la trae", "con_mueble": False}
        base["formulas"] = [
            "Una salida = 1 salida del catálogo + 1 ranura y conexión (si el catálogo la trae y se marca) + 1 mueble (si se marca).",
            "Cada concepto se mide en la partida del árbol de su espacio, en su etapa: salida en CIM, ranura en muros de PB/PA, mueble en MUEBLES.",
        ]
    else:
        base["diametros"] = list(DIAMETROS[servicio])
        base["conceptos_nuevos"] = [{"diametro": d, **_ficha_nueva(c)} for (s, d), c in CONCEPTOS_NUEVOS.items() if s == servicio]  # por clave
        base["parametros_por_defecto"] = {"diametro": "1/2" if servicio == "hidraulica" else "4", "servicio_de_agua": None, "subida_m": 0.0}
        base["formulas"] = [
            "Medido = largo de la línea del plano con la escala + subida.",
            "Resta = suma del tubo que ya trae el APU de cada salida conectada, del mismo material que el recorrido (CPVC, PVC sanitario o PVC HD).",
            "Exceso = máx(0, medido − resta): lo único que paga el concepto por ml.",
        ]
    return base


PENDIENTES: tuple[dict[str, str], ...] = (
    {
        "clave": "H1",
        "texto": "El material del usuario no dice qué variante sanitaria usar cuando el plano no lo indica (ISN-01030/31/32/34 en el lavamanos, etc.): se toma la primera de cada aparato, editable por "
        "salida. La ranura va por omisión si el catálogo la trae y el mueble no (se compra aparte), ambos editables. ¿Qué variante y qué ranura/mueble por omisión?",
    },
    {
        "clave": "H2",
        "texto": "Tubo que ya trae cada salida = el de su APU: CPVC en metros; el sanitario viene en TMO y se toma el tramo de 6 m (0.3333 TMO = 2 m, que es el «desarrollo 2.00 m» de la descripción). "
        "En ISN-01062/64/65/66 el APU trae 1 m más que el desarrollo escrito. ¿Es correcto el tramo de 6 m y se resta lo del APU?",
    },
    {
        "clave": "H3",
        "texto": "El recorrido resta el tubo de TODAS las salidas conectadas del mismo material (CPVC, PVC sanitario o PVC HD), sin comparar diámetros, porque el último tramo de la línea es el de la salida. "
        "Una salida se conecta a un solo recorrido. ¿Debe compararse el diámetro?",
    },
    {
        "clave": "H4",
        "texto": "Por las anomalías del catálogo que revisa el usuario NO se usan IHD-02050 (ranura de regadera), ISN-02050 ni ISN-02061. "
        "La regadera queda sin ranura y la tarja usa ISN-02060. No se proponen correcciones. Las líneas principales (ISN-02001…05, IHD-02001…03/02101…03/02201…03) ya se miden, "
        "como artefactos; falta revisar los metros que no coinciden entre la descripción y el análisis de precio.",
    },
    {
        "clave": "H5",
        "texto": "Se proponen EJ-870/871/872 (CPVC 1/2, 3/4, 1″) , EJ-873…876 (PVC 2, 3, 4, 6″) y EJ-877/878 (PVC HD 1/2 y 3/4″) por ml, provisionales, sin precio ni destajo y con solo el tubo como insumo "
        "(el catálogo no trae el de PVC HD de 3/4″): el usuario no dio conexiones ni desperdicio por ml. ¿Se agregan conexiones por metro y desperdicio?",
    },
    {"clave": "H6", "texto": "La mano de obra del recorrido queda sin destajo (el catálogo no trae uno por ml y no se inventa). ¿Qué destajo MOH/MOS por ml se define?"},
    {
        "clave": "H7",
        "texto": "El mueble lo cobra la instalación hidráulica (WC, lavamanos, regadera, tarja…); la sanitaria solo cobra coladera, coladera de jardín, respiración y accesorios de mini split. "
        "Así un mueble no se cuenta dos veces si el aparato lleva las dos salidas. ¿Es lo que se quiere?",
    },
    {
        "clave": "H8",
        "texto": "Fuera de este elemento por ahora: registro sanitario (OBE-01020/01021), cisterna, tinaco, bomba y calentador como pieza propia (el calentador entra como mueble del boiler, MSA-01090). "
        "¿Se agregan como elementos de pieza? También: ¿qué es IHD-00110, que sale en el presupuesto sin matriz?",
    },
    {
        "clave": "H9",
        "texto": "Etapa y nivel: no se teclean. Cada concepto se mide en la partida del árbol de su espacio donde esté (salida en CIM, ranura en muros de PB o PA, mueble en MUEBLES); si el árbol no la "
        "trae, avisa y no cuenta. La línea hidráulica o sanitaria que sube a Planta Alta se mide con la «subida» (D-388); no cruza la cadena de otra forma.",
    },
    {"clave": "H10", "texto": "Las bajadas pluviales (BAP), la BAN, la coladera de jardín y el mini split entran como salidas sanitarias. ¿Las pluviales y exteriores se miden aparte (obra exterior)?"},
    {
        "clave": "H11",
        "texto": "Fusión «Hidrosanitarias» (B-91, D-460): no se construye. Los dos servicios son elementos separados con `servicio` propio, de modo que la fusión podrá agruparlos con claves ECO nuevas "
        "sin reescribir estos.",
    },
)
"""Lo que el material del usuario no resuelve y se dejó con valor conservador."""
