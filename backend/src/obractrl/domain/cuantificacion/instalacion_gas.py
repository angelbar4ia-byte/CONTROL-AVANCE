"""Instalación de gas como elementos de la biblioteca: la **salida** de cada aparato y el **recorrido** de tubería de gas.

Mismo patrón que la instalación hidrosanitaria (`instalacion_hidrosanitaria`, 0153), con las decisiones del usuario por analogía (2026-12-03):

1. Dos formas de medir: un **punto** del plano por aparato (la *salida*, pza) y una **línea** (el *recorrido*, ml, con diámetro y material).
2. Las recetas salen de los conceptos y APU del catálogo vigente (``CATALOGO_DE_MATRICES.csv`` y ``ANALISIS_DE_BASICOS_CONCEPTOS.csv`` de opus; el catálogo no se edita). Un aparato toma
   **varios conceptos a la vez**, cada uno en su etapa: la salida (IGAS-01xxx / IGAS-03010, cimentación), la ranura y conexión en muro (IGAS-02xxx) y el equipo (EQU-xxxxx: estufa,
   asador, tanque estacionario). Cada concepto se resuelve contra la partida del árbol por espacio (capa espacio): el nivel y la etapa los pone la partida.
3. Cada salida del catálogo **ya incluye** de 5 a 33.5 m de tubo PE-AL-PE de 3/8" en su APU (más que el «desarrollo» de su descripción: el APU trae desperdicio). El recorrido medido
   **solo cuenta el exceso**: ``exceso = máx(0, largo medido − tubo de las salidas conectadas)``; si la resta da menos de cero no suma. La tarjeta muestra la resta. Una salida se
   conecta a **un** recorrido como máximo (si no, su tubo se restaría dos veces).
4. El exceso se paga con un concepto nuevo por ml, **propuesto** (regla F7), con clave provisional ``EJ-880``, sin precio ni destajo. El catálogo trae un solo tubo de gas
   (PE-AL-PE de 3/8", «GAS PRO»): no hay cobre, CPVC, PEX ni galvanizado, así que no se inventan otros diámetros ni materiales (``EJ-881``…``EJ-889`` quedan reservadas).
5. El recorrido queda **sin mano de obra** (sin destajo): los destajos MOG del catálogo son por pieza (salida, conexión) y no se inventa uno por ml.
6. Las anomalías del catálogo las revisa el usuario: este módulo **no depende** de ``IGAS-02131``/``IGAS-02132`` (cajas de válvulas «modelo RUBÍ», duplicadas, en $0 y sin APU) ni escoge entre
   los dos insumos del mismo tubo; no propone correcciones.
7. Piezas puntuales: el **tanque estacionario**, la **estufa** y el **asador** entran como «equipo» opcional (``EQU-01020``, ``EQU-02010``, ``EQU-01030``, conceptos del catálogo con APU) y la
   **caja de válvulas** como un aparato solo de «ranura» (``IGAS-02130``). Regulador, medidor y válvulas de corte no tienen concepto en el catálogo: pregunta abierta, no se inventan.

Seguridad: el gas es crítico en obra. Este módulo **no valida ni codifica valores de norma** (presión de prueba, ventilación, distancias del tanque, diámetros mínimos): solo cuantifica con
lo que dice el catálogo; cualquier valor que no está en el catálogo es un defecto editable conservador y una pregunta abierta. Funciones puras, sin base de datos y sin precios.
"""

from __future__ import annotations

import math
from typing import Any

from obractrl.domain.cuantificacion.artefactos_de_instalacion import armar_artefacto
from obractrl.domain.cuantificacion.instalacion_hidrosanitaria import (
    Conectada,
    EntradaDeRecorrido,
    EntradaDeSalida,
    ErrorDeInstalacion,
)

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
    "elemento_de_instalacion",
    "es_recorrido",
    "es_salida",
    "normalizar_recorrido",
    "normalizar_salida",
    "servicio_de",
    "tubo_de_salida",
]

# Los conceptos del catálogo vigente que usan estos elementos (clave → descripción corta, unidad, tubo que su APU ya incluye y el «desarrollo» que dice su descripción). Se generan del CSV
# de opus y se comprueban con `scripts/verificar_gas_contra_csv.py`. Tubo: (material, diámetro, metros). Los metros salen de la cantidad del APU × los metros del rollo: IGS-00014 es un
# rollo de 100 m («100mt») y HID-00025 uno de 25 m («25 MTS»); 0.48 rollos de 25 m para un desarrollo de 10 m es coherente, 0.48 rollos de 100 m no.
_CONCEPTOS: dict[str, dict[str, Any]] = {
    'IGAS-01010': {"descripcion": 'Salida de gas para Boiler de tubería GAS PRO de 3/8" desarrollo 5.00 mts', "unidad": 'sal', "tubo": (('pe_al_pe', '3/8', 8.0),), "desarrollo_m": 5.0},
    'IGAS-01030': {"descripcion": 'Salida de gas para Estufa de tubería GAS PRO de 3/8" desarrollo 8.00 mts', "unidad": 'sal', "tubo": (('pe_al_pe', '3/8', 12.0),), "desarrollo_m": 8.0},
    'IGAS-01050': {"descripcion": 'Salida de gas para Secadora de tubería GAS PRO de 3/8" desarrollo 5.00 mts', "unidad": 'sal', "tubo": (('pe_al_pe', '3/8', 7.0),), "desarrollo_m": 5.0},
    'IGAS-01070': {"descripcion": 'Salida de gas para Estancia de tubería GAS PRO de 3/8" desarrollo 7.00 mts', "unidad": 'sal', "tubo": (('pe_al_pe', '3/8', 10.0),), "desarrollo_m": 7.0},
    'IGAS-01090': {"descripcion": 'Salida de gas para Estudio de tubería GAS PRO de 3/8" desarrollo 10.00 mts', "unidad": 'sal', "tubo": (('pe_al_pe', '3/8', 12.0),), "desarrollo_m": 10.0},
    'IGAS-01110': {"descripcion": 'Salida de gas para Recámara de tubería GAS PRO de 3/8" desarrollo 3.00 mts', "unidad": 'sal', "tubo": (('pe_al_pe', '3/8', 5.0),), "desarrollo_m": 3.0},
    'IGAS-01111': {"descripcion": 'Salida de gas para Recámara de tubería GAS PRO de 3/8" desarrollo 8.00 mts', "unidad": 'sal', "tubo": (('pe_al_pe', '3/8', 10.0),), "desarrollo_m": 8.0},
    'IGAS-01140': {"descripcion": 'Salida de gas para Asador de tubería GAS PRO de 3/8" desarrollo 29.00 mts', "unidad": 'sal', "tubo": (('pe_al_pe', '3/8', 33.5),), "desarrollo_m": 29.0},
    'IGAS-01141': {"descripcion": 'Salida de gas para Asador de tubería GAS PRO de 3/8" desarrollo 10.00 mts', "unidad": 'sal', "tubo": (('pe_al_pe', '3/8', 12.0),), "desarrollo_m": 10.0},
    'IGAS-03010': {"descripcion": 'Acometida de gas a tanque estacionario de tubería GAS PRO de 3/8" desarrollo 8.00 mts', "unidad": 'sal', "tubo": (('pe_al_pe', '3/8', 12.0),), "desarrollo_m": 8.0},
    'IGAS-02010': {"descripcion": 'Ranura y conexión GAS PRO para Boiler de 3/8"', "unidad": 'sal', "tubo": (), "desarrollo_m": 0.0},
    'IGAS-02030': {"descripcion": 'Ranura y conexión GAS PRO para Estufa de 3/8"', "unidad": 'sal', "tubo": (), "desarrollo_m": 0.0},
    'IGAS-02050': {"descripcion": 'Ranura y conexión GAS PRO para Secadora de 3/8"', "unidad": 'sal', "tubo": (), "desarrollo_m": 0.0},
    'IGAS-02070': {"descripcion": 'Ranura y conexión GAS PRO para Estancia de 3/8"', "unidad": 'sal', "tubo": (), "desarrollo_m": 0.0},
    'IGAS-02090': {"descripcion": 'Ranura y conexión GAS PRO para Estudio de 3/8"', "unidad": 'sal', "tubo": (), "desarrollo_m": 0.0},
    'IGAS-02110': {"descripcion": 'Ranura y conexión GAS PRO para Recámara de 3/8"', "unidad": 'sal', "tubo": (), "desarrollo_m": 0.0},
    'IGAS-02120': {"descripcion": 'Ranura y conexión GAS PRO para Tanque estacionario de 3/8"', "unidad": 'sal', "tubo": (), "desarrollo_m": 0.0},
    'IGAS-02130': {"descripcion": 'Caja de válvulas GAS PRO, válvulas de paso y codos 3/8" modelo ZAFIRO', "unidad": 'sal', "tubo": (), "desarrollo_m": 0.0},
    'IGAS-02140': {"descripcion": 'Ranura y conexión GAS PRO para Asador de 3/8"', "unidad": 'sal', "tubo": (), "desarrollo_m": 0.0},
    'EQU-01020': {"descripcion": 'Tanque estacionario de gas', "unidad": 'pza', "tubo": (), "desarrollo_m": 0.0},
    'EQU-01030': {"descripcion": 'Asador de gas', "unidad": 'pza', "tubo": (), "desarrollo_m": 0.0},
    'EQU-02010': {"descripcion": 'Estufa', "unidad": 'pza', "tubo": (), "desarrollo_m": 0.0},
}

# ── Los elementos de la biblioteca ─────────────────────────────────────────────────────────────────────

ELEMENTOS: dict[str, dict[str, str]] = {
    "SAL-GAS": {"servicio": "gas", "forma": "salida", "tipo": "salida_gas", "nombre": "Salida de gas de aparato", "se_mide_por": "punto del plano por aparato (pza)"},
    "REC-GAS": {
        "servicio": "gas", "forma": "recorrido", "tipo": "recorrido_gas", "nombre": "Recorrido de tubería de gas (PE-AL-PE)",
        "se_mide_por": "metro lineal de trazo, solo el exceso sobre el tubo de las salidas",
    },
}
CLAVES_DE_ELEMENTO = tuple(ELEMENTOS)
TIPOS_DE_BIBLIOTECA = tuple(e["tipo"] for e in ELEMENTOS.values())

SERVICIO = "gas"
DIAMETROS: dict[str, tuple[str, ...]] = {"gas": ("3/8",)}
MATERIAL = "pe_al_pe"
NOMBRE_DEL_MATERIAL = {"pe_al_pe": "PE-AL-PE (GAS PRO)"}
SUBIDA_MAXIMA_M = 30.0
LARGO_MAXIMO_M = 100_000.0

# El concepto nuevo por ml (regla F7): clave provisional, propuesto, sin precio ni destajo. El insumo es el tubo del catálogo: IGS-00014 (rollo de 100 m, familia Gas) por metro = 0.01 rollo.
# El mismo producto físico («2024446») está también como HID-00025 (rollo de 25 m, $34.54/m contra $22.85/m): se toma el de la familia Gas y se deja como anomalía para el usuario.
CONCEPTOS_NUEVOS: dict[tuple[str, str], dict[str, Any]] = {
    ("gas", "3/8"): {"clave": "EJ-880", "insumo": ("IGS-00014", 'Tubo Dg Pe-Al-Pe Gas 3/8" 2024446 100mt 1f', "RLL", 0.01)},
}
for _k, _c in CONCEPTOS_NUEVOS.items():
    _c["descripcion"] = f'Tubería de gas PE-AL-PE (GAS PRO) de {_k[1]}" por ml instalada: solo el exceso sobre el tubo que ya traen las salidas conectadas (sin mano de obra)'
    _c["unidad"] = "ml"
    _c["estado"] = "propuesto"
    _c["provisional"] = True

# ── Aparatos: qué concepto del catálogo toma cada parte ────────────────────────────────────────────────
# `variantes`: las salidas del catálogo del aparato (la primera es la de omisión, la más corta); vacía = el aparato no trae salida (solo ranura). `ranura`: ranura y conexión en muro
# (IGAS-02xxx). `mueble`: el equipo del catálogo (EQU-xxxxx), opcional. El calentador (boiler) lo cobra la instalación hidráulica (MSA-01090): aquí no se repite.
APARATOS: dict[str, dict[str, dict[str, Any]]] = {
    "gas": {
        "boiler": {"nombre": "Boiler (calentador)", "variantes": (("IGAS-01010", "5 m"),), "ranura": "IGAS-02010", "mueble": None},
        "estufa": {"nombre": "Estufa", "variantes": (("IGAS-01030", "8 m"),), "ranura": "IGAS-02030", "mueble": "EQU-02010"},
        "secadora": {"nombre": "Secadora", "variantes": (("IGAS-01050", "5 m"),), "ranura": "IGAS-02050", "mueble": None},
        "estancia": {"nombre": "Estancia", "variantes": (("IGAS-01070", "7 m"),), "ranura": "IGAS-02070", "mueble": None},
        "estudio": {"nombre": "Estudio", "variantes": (("IGAS-01090", "10 m"),), "ranura": "IGAS-02090", "mueble": None},
        "recamara": {"nombre": "Recámara", "variantes": (("IGAS-01110", "3 m"), ("IGAS-01111", "8 m")), "ranura": "IGAS-02110", "mueble": None},
        "asador": {"nombre": "Asador", "variantes": (("IGAS-01141", "10 m"), ("IGAS-01140", "29 m")), "ranura": "IGAS-02140", "mueble": "EQU-01030"},
        "tanque_estacionario": {"nombre": "Tanque estacionario", "variantes": (("IGAS-03010", "acometida, 8 m"),), "ranura": "IGAS-02120", "mueble": "EQU-01020"},
        "caja_de_valvulas": {"nombre": "Caja de válvulas (modelo Zafiro)", "variantes": (), "ranura": "IGAS-02130", "mueble": None},
    }
}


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


def _aparato(aparato: str) -> dict[str, Any]:
    ap = APARATOS[SERVICIO].get(aparato)
    if ap is None:
        raise ErrorDeInstalacion(f"«{aparato}» no es un aparato de la instalación de gas: {', '.join(APARATOS[SERVICIO])}.")
    return ap


def normalizar_salida(elemento_clave: str, *, aparato: str, variante: str | None = None, con_ranura: bool | None = None, con_mueble: bool | None = None) -> dict[str, Any]:
    """Los parámetros de una salida con los de omisión: la variante es la primera del aparato (la más corta), la ranura va siempre que el catálogo la trae y el equipo no (se compra aparte)."""
    if not es_salida(elemento_clave):
        raise ErrorDeInstalacion(f"«{elemento_clave}» no es una salida de aparato de la biblioteca (SAL-GAS).")
    ap = _aparato(aparato)
    validas = [v[0] for v in ap["variantes"]]
    if not validas:
        if variante is not None:
            raise ErrorDeInstalacion(f"{ap['nombre']} no tiene salida ni variantes en el catálogo: solo trae su ranura y conexión.")
    else:
        if variante is None:
            variante = validas[0]
        if variante not in validas:
            raise ErrorDeInstalacion(f"La variante «{variante}» no es de {ap['nombre']}: {', '.join(validas)}.")
    for que, valor, clave in (("ranura", con_ranura, ap["ranura"]), ("mueble", con_mueble, ap["mueble"])):
        if valor is not None and not isinstance(valor, bool):
            raise ErrorDeInstalacion(f"«con_{que}» es sí o no.")
        if valor and clave is None:
            raise ErrorDeInstalacion(f"El catálogo vigente no trae {que} (equipo) de {ap['nombre']} en la instalación de gas (el calentador lo cobra la hidráulica).")
    if not validas and con_ranura is False:
        raise ErrorDeInstalacion(f"{ap['nombre']} solo trae ranura y conexión en el catálogo: sin ella no queda nada que contar.")
    return {"aparato": aparato, "variante": variante, "con_ranura": True if not validas else (True if con_ranura is None else con_ranura), "con_mueble": False if con_mueble is None else con_mueble}


def tubo_de_salida(elemento_clave: str, *, aparato: str, variante: str | None = None) -> list[dict[str, Any]]:
    """El tubo que ya trae la salida en su APU: ``[{material, diametro, metros}]`` (vacío si no trae)."""
    ap = _aparato(aparato)
    if not ap["variantes"]:
        return []
    clave = variante or str(ap["variantes"][0][0])
    if clave not in {v[0] for v in ap["variantes"]}:
        raise ErrorDeInstalacion(f"La variante «{clave}» no es de {ap['nombre']}.")
    return [{"material": m, "diametro": d, "metros": float(x)} for m, d, x in _CONCEPTOS[clave]["tubo"]]


def _concepto_de_parte(parte: str, clave: str, nota: str, toma: list[str]) -> dict[str, Any]:
    c = _CONCEPTOS[clave]
    return {"parte": parte, "elemento_clave": None, "ref": None, "concepto": _ficha(clave), "toma": toma, "cantidad": 1.0, "unidad": c["unidad"], "nota": nota}


def _calcular_salida(i: EntradaDeSalida) -> dict[str, Any]:
    """La salida de un aparato: los conceptos del catálogo que toma (salida, ranura, equipo), cada uno con su cantidad de 1, y el tubo que ya incluye."""
    p = normalizar_salida(i.elemento_clave, aparato=i.aparato, variante=i.variante, con_ranura=i.con_ranura, con_mueble=i.con_mueble)
    ap = _aparato(p["aparato"])
    tubo = tubo_de_salida(i.elemento_clave, aparato=p["aparato"], variante=p["variante"])
    conceptos: list[dict[str, Any]] = []
    salida: dict[str, Any] | None = None
    if p["variante"] is not None:
        salida = {"clave": p["variante"], "descripcion": _CONCEPTOS[p["variante"]]["descripcion"], "desarrollo_m": _CONCEPTOS[p["variante"]]["desarrollo_m"]}
        conceptos.append(
            _concepto_de_parte(
                "salida", p["variante"], "Salida del aparato en la cimentación (etapa CIM): trae su tubo, conexiones, pruebas y mano de obra en su APU.", ["tubo", "conexiones", "mano_de_obra"]
            )
        )
    advertencias: list[str] = []
    if p["con_ranura"]:
        nota = (
            "Ranura y conexión en el muro (etapa PB o PA, según donde esté el espacio). Precedencia de campo D-387: la instalación de gas en muro va antes de colar la cadena de cerramiento "
            "(el elemento no programa: lo avisa)."
        )
        conceptos.append(_concepto_de_parte("ranura", ap["ranura"], nota, ["ranura", "accesorios", "mano_de_obra"]))
    if p["con_mueble"]:
        conceptos.append(_concepto_de_parte("mueble", ap["mueble"], "Equipo del catálogo (estufa, asador o tanque estacionario) con sus conexiones y mano de obra.", ["equipo", "mano_de_obra"]))
    for c in conceptos:
        c["elemento_clave"] = i.elemento_clave
    tubo_m = sum(t["metros"] for t in tubo)
    return {
        "clave": i.elemento_clave,
        "forma": "salida",
        "servicio": SERVICIO,
        "parametros": p,
        "aparato": {"clave": p["aparato"], "nombre": ap["nombre"]},
        "salida": salida,
        "tubo_incluido": tubo,
        "tubo_incluido_m": tubo_m,
        "insumos": [],
        "conceptos": conceptos,
        "por_espacio": [{"espacio_id": i.espacio_id, "conceptos": [dict(c) for c in conceptos]}],
        "mano_de_obra": {
            "estado": "incluida_en_el_catalogo",
            "nota": "La mano de obra de la salida, de la ranura y del equipo ya viene en el APU de cada concepto del catálogo (destajos MOG por pieza). El elemento no agrega ni inventa destajos.",
        },
        "no_incluye": [
            {"clave": "recorrido", "texto": "El tubo que pasa de lo que ya trae la salida se mide con un recorrido (REC-GAS) conectado a esta salida: solo cuenta el exceso."},
            {"clave": "piezas", "texto": "Regulador, medidor y válvulas de corte no tienen concepto en el catálogo vigente y no se calculan; el tanque estacionario, la estufa y el asador son equipo opcional."},
            {"clave": "norma", "texto": "No valida valores de norma (presión y prueba de hermeticidad, ventilación, distancias del tanque): solo cuantifica con el catálogo."},
        ],
        "advertencias": advertencias,
        "pendientes": [dict(x) for x in PENDIENTES],
    }


# ── El recorrido ─────────────────────────────────────────────────────────────────────────────────────


def normalizar_recorrido(
    elemento_clave: str, *, diametro: str | None = None, servicio_de_agua: str | None = None, subida_m: float | None = None
) -> dict[str, Any]:
    """Los parámetros del recorrido con los de omisión (3/8″, el único diámetro del catálogo, sin subida)."""
    if not es_recorrido(elemento_clave):
        raise ErrorDeInstalacion(f"«{elemento_clave}» no es un recorrido de tubería de la biblioteca (REC-GAS).")
    validos = DIAMETROS[SERVICIO]
    d = diametro if diametro is not None else validos[0]
    if d not in validos:
        raise ErrorDeInstalacion(f"El diámetro «{d}» no es de la tubería de gas del catálogo: {', '.join(validos)} pulgadas.")
    if servicio_de_agua is not None:
        raise ErrorDeInstalacion("El servicio fría/caliente es solo de la instalación hidráulica.")
    s = 0.0 if subida_m is None else subida_m
    if isinstance(s, bool) or not isinstance(s, (int, float)) or not math.isfinite(s) or not 0.0 <= s <= SUBIDA_MAXIMA_M:
        raise ErrorDeInstalacion(f"La subida va de 0 a {SUBIDA_MAXIMA_M:g} m.")
    return {"diametro": d, "servicio_de_agua": None, "subida_m": float(s)}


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
    medido = float(i.largo_m) + p["subida_m"]
    restas: list[dict[str, Any]] = []
    advertencias: list[str] = []
    vistas: set[str] = set()
    for c in i.conectadas:
        if c.salida_id in vistas:
            raise ErrorDeInstalacion("Una salida solo se conecta una vez al recorrido.")
        vistas.add(c.salida_id)
        del_material = [t for t in c.tubo if t["material"] == MATERIAL]
        metros = sum(float(t["metros"]) for t in del_material)
        restas.append({"salida_id": c.salida_id, "aparato": c.aparato, "variante": c.variante, "concepto": c.concepto, "tubo_m": metros, "tubo": [dict(t) for t in del_material]})
    resta = sum(r["tubo_m"] for r in restas)
    exceso = max(0.0, medido - resta)
    if resta > medido:
        advertencias.append(
            f"El tubo que ya traen las salidas conectadas ({resta:.2f} m) es mayor que lo medido ({medido:.2f} m): el recorrido no suma. Revisa las salidas conectadas o el largo de la línea."
        )
    if not restas:
        advertencias.append("El recorrido no tiene salidas conectadas: se cuenta todo el largo medido. Conecta las salidas que alimenta para descontar su tubo.")
    nuevo = CONCEPTOS_NUEVOS[(SERVICIO, p["diametro"])]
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
        "servicio": SERVICIO,
        "parametros": p,
        "material": {"clave": MATERIAL, "nombre": NOMBRE_DEL_MATERIAL[MATERIAL]},
        "largo_de_la_linea_m": float(i.largo_m),
        "subida_m": p["subida_m"],
        "medido_m": medido,
        "resta_m": resta,
        "restas": restas,
        "exceso_m": exceso,
        "suma": exceso > 0,
        "insumos": [
            {
                "parte": "tubo", "clave": nuevo["insumo"][0], "descripcion": nuevo["insumo"][1], "unidad": nuevo["insumo"][2], "cantidad": exceso * nuevo["insumo"][3],
                "nota": f"{exceso:.2f} ml de exceso × {nuevo['insumo'][3]:g} {nuevo['insumo'][2]} por ml (rollo de 100 m: supuesto del nombre del insumo).",
            }
        ],
        "conceptos": [concepto],
        "por_espacio": [{"espacio_id": i.espacio_id, "conceptos": [dict(concepto)]}],
        "mano_de_obra": {
            "estado": "sin_mano_de_obra",
            "nota": "El recorrido no calcula mano de obra: el catálogo no trae destajo por ml para la tubería de gas (los MOG son por pieza) y no se inventa. El concepto propuesto va sin destajo ni precio.",
        },
        "no_incluye": [
            {"clave": "conexiones", "texto": "Las conexiones del recorrido (codos, tees, válvulas) no se calculan: el catálogo las trae dentro de cada salida y ranura."},
            {"clave": "pruebas", "texto": "Las pruebas de hermeticidad no se calculan ni se validan contra ninguna norma."},
        ],
        "advertencias": advertencias,
        "pendientes": [dict(x) for x in PENDIENTES],
    }


# ── Biblioteca, ficha y propuestas ───────────────────────────────────────────────────────────────────


def conceptos_nuevos_de(servicio: str) -> list[dict[str, Any]]:
    return [c for (s, _), c in CONCEPTOS_NUEVOS.items() if s == servicio]


def categorias_de_biblioteca() -> tuple[dict[str, Any], ...]:
    """La categoría Instalación de gas de la biblioteca (forma de `BIBLIOTECA`)."""
    elementos: dict[str, list[dict[str, Any]]] = {"salida": [], "recorrido": []}
    for clave, e in ELEMENTOS.items():
        ficha: dict[str, Any] = {"clave": clave, "nombre": e["nombre"], "tipo": e["tipo"], "se_mide_por": e["se_mide_por"]}
        if e["forma"] == "salida":
            ficha["concepto"] = {"clave": "IGAS-01030", "descripcion": "La salida de cada aparato del catálogo vigente (un concepto por aparato)", "unidad": "sal"}
        else:
            ficha["concepto"] = {"clave": conceptos_nuevos_de(SERVICIO)[0]["clave"], "descripcion": "Un concepto nuevo por diámetro (por ml), propuesto", "unidad": "ml"}
        elementos[e["forma"]].append(ficha)
    return (
        {
            "clave": "instalacion_gas",
            "nombre": "Instalación de gas",
            "prefijo": "GAS",
            "subcategorias": (
                {"clave": "salidas", "nombre": "Salidas de aparato", "prefijo": "GAS", "elementos": tuple(elementos["salida"])},
                {"clave": "recorridos", "nombre": "Recorridos de tubería", "prefijo": "GAS", "elementos": tuple(elementos["recorrido"])},
            ),
        },
    )


def concepto_nuevo_de(servicio: str, diametro: str) -> dict[str, Any]:
    """La propuesta de concepto nuevo (clase ``concepto_nuevo``) del recorrido de ese diámetro: clave provisional, sin destajo ni precio, con el tubo del catálogo por ml."""
    c = CONCEPTOS_NUEVOS[(servicio, diametro)]
    clave, descripcion, unidad, cantidad = c["insumo"]
    return {
        "elemento_clave": "REC-GAS",
        "concepto_clave": c["clave"],
        "clase": "concepto_nuevo",
        "resumen": f"Concepto nuevo {c['clave']} (clave provisional): {c['descripcion']}, sin destajo ni precio",
        "detalle": {
            "descripcion": c["descripcion"],
            "unidad": c["unidad"],
            "clave_provisional": True,
            "toma": {"tubo": True},
            "insumos": {clave: cantidad},
            "motivos": [
                "Regla F7: el catálogo vigente no trae tubería de gas por metro lineal (solo salidas por pieza); el recorrido medido lleva su concepto por ml.",
                "Cada salida del catálogo ya incluye su tubo: este concepto solo se paga por el exceso del recorrido sobre el tubo de las salidas conectadas (sin doble conteo).",
                f"Insumo: {descripcion} ({unidad}, 1 ml = 1/100 de rollo); sin conexiones ni desperdicio (el usuario no los dio). Sin destajo: los MOG del catálogo son por pieza y no se inventa uno por ml. Sin precio.",
                "El mismo tubo está en el catálogo con dos claves (IGS-00014 y HID-00025); se toma la de la familia Gas. Clave provisional: pendiente de autorizar por Control de obra.",
            ],
            "cambios": [],
        },
    }


def definicion_de(clave: str) -> dict[str, Any] | None:
    """La ficha del elemento: qué calcula, sus conceptos, los aparatos y variantes, los parámetros por omisión y los pendientes."""
    e = ELEMENTOS.get(clave)
    if e is None:
        return None
    base: dict[str, Any] = {
        "clave": clave,
        "nombre": e["nombre"],
        "se_mide_por": e["se_mide_por"],
        "forma": e["forma"],
        "servicio": SERVICIO,
        "categoria": {"clave": "instalacion_gas", "nombre": "Instalación de gas"},
        "subcategoria": {"clave": "salidas" if e["forma"] == "salida" else "recorridos", "nombre": "Salidas de aparato" if e["forma"] == "salida" else "Recorridos de tubería"},
        "pendientes": [dict(x) for x in PENDIENTES],
        "aparatos": [],
        "diametros": [],
        "conceptos_nuevos": [],
    }
    for ap_clave, ap in APARATOS[SERVICIO].items():
        variantes = [
            {"clave": v[0], "etiqueta": v[1], "descripcion": _CONCEPTOS[v[0]]["descripcion"], "tubo_m": sum(float(t[2]) for t in _CONCEPTOS[v[0]]["tubo"]), "desarrollo_m": _CONCEPTOS[v[0]]["desarrollo_m"]}
            for v in ap["variantes"]
        ]
        primera = ap["variantes"][0][0] if ap["variantes"] else None
        base["aparatos"].append(
            {
                "clave": ap_clave,
                "nombre": ap["nombre"],
                "salida": _ficha(primera) if primera else None,
                "ranura": _ficha(ap["ranura"]) if ap["ranura"] else None,
                "mueble": _ficha(ap["mueble"]) if ap["mueble"] else None,
                "variantes": variantes,
                "tubo_m": sum(float(t[2]) for t in _CONCEPTOS[primera]["tubo"]) if primera else 0.0,
            }
        )
    if e["forma"] == "salida":
        base["parametros_por_defecto"] = {"variante": "la primera del aparato (la más corta)", "con_ranura": "sí", "con_mueble": False}
        base["formulas"] = [
            "Una salida = 1 salida del catálogo + 1 ranura y conexión (si se marca) + 1 equipo (si se marca).",
            "Cada concepto se mide en la partida del árbol de su espacio, en su etapa: salida en CIM, ranura en muros de PB/PA, equipo en su partida.",
        ]
    else:
        base["diametros"] = list(DIAMETROS[SERVICIO])
        base["conceptos_nuevos"] = [{"diametro": d, **_ficha_nueva(CONCEPTOS_NUEVOS[(SERVICIO, d)])} for d in DIAMETROS[SERVICIO]]
        base["parametros_por_defecto"] = {"diametro": DIAMETROS[SERVICIO][0], "servicio_de_agua": None, "subida_m": 0.0}
        base["formulas"] = [
            "Medido = largo de la línea del plano con la escala + subida.",
            "Resta = suma del tubo PE-AL-PE que ya trae el APU de cada salida conectada.",
            "Exceso = máx(0, medido − resta): lo único que paga el concepto por ml.",
        ]
    return base


PENDIENTES: tuple[dict[str, str], ...] = (
    {
        "clave": "G1",
        "texto": "Por omisión cada salida toma la variante más corta del aparato (recámara 3 m, asador 10 m), lleva la ranura en muro y NO lleva el equipo (estufa, asador, tanque: se compran aparte); "
        "las tres son editables. El plano no dice la variante cuando el catálogo trae dos (IGAS-01110/01111, IGAS-01140/01141). ¿Qué variante y qué equipo por omisión?",
    },
    {
        "clave": "G2",
        "texto": "Tubo que ya trae cada salida = el del APU (cantidad × metros del rollo: IGS-00014 de 100 m, HID-00025 de 25 m), que pasa del «desarrollo» de la descripción (p. ej. estufa 12 m de tubo "
        "para un desarrollo de 8 m; recámara 5 m para 3 m). Se resta lo del APU para no pagar dos veces el tubo. ¿Son correctos los rollos de 100 m y 25 m y debe restarse el APU y no el desarrollo?",
    },
    {
        "clave": "G3",
        "texto": "El catálogo solo trae un tubo de gas: PE-AL-PE de 3/8\" («GAS PRO»). No hay cobre, CPVC, PEX ni galvanizado ni otros diámetros, así que el recorrido solo tiene 3/8\" y la propuesta es "
        "un único concepto (EJ-880; EJ-881…889 reservadas). ¿Se usan otros materiales o diámetros (troncal del tanque, acometida) que el catálogo aún no tiene?",
    },
    {
        "clave": "G4",
        "texto": "El mismo tubo está con dos claves y precios distintos (IGS-00014, $22.85/m, y HID-00025, $34.54/m); las salidas usan una u otra. El concepto nuevo toma IGS-00014 (familia Gas). "
        "Anomalía del catálogo que revisa el usuario: no se propone corrección.",
    },
    {
        "clave": "G5",
        "texto": "El concepto nuevo EJ-880 va provisional, sin precio ni destajo y con solo el tubo como insumo: el usuario no dio conexiones ni desperdicio por metro. La mano de obra del recorrido queda sin destajo "
        "(los MOG son por pieza). ¿Se agregan conexiones por metro, desperdicio y un destajo por ml?",
    },
    {
        "clave": "G6",
        "texto": "Fuera del cálculo por falta de concepto en el catálogo: regulador, medidor y válvulas de corte (solo existe la caja de válvulas IGAS-02130, rotulada «modelo ZAFIRO»; las de Rubí IGAS-02131/02132 "
        "están en $0 y sin APU y no se usan) y la tapa para nicho de gas (HER-05010, Herrería). ¿Se agregan como piezas? ¿La caja de válvulas de Zafiro se usa para todos los modelos?",
    },
    {
        "clave": "G7",
        "texto": "El catálogo trae salidas de gas «para Estancia», «para Estudio» y «para Recámara» sin decir el aparato (chimenea, calefactor…) y la salida del boiler sin su calentador (lo cobra la hidráulica, MSA-01090). "
        "Se tratan como aparatos por espacio, tal cual el catálogo. ¿Qué aparato es cada uno?",
    },
    {
        "clave": "G8",
        "texto": "Precedencia de campo D-387: la gas en muro va antes de colar la cadena de cerramiento. D-388 solo exceptuó la hidráulica y la sanitaria (la eléctrica quedó como deficiencia) y dejó el gas «sin evaluar» "
        "(nunca arrancó en ALAMO 18). El elemento no programa: la ranura de gas se mide en la partida de muros de su espacio y la nota lo avisa. ¿Aplica la precedencia al gas?",
    },
    {
        "clave": "G9",
        "texto": "Seguridad: el gas es crítico en obra. Este elemento no valida ni codifica valores de norma (presión y prueba de hermeticidad, ventilación, distancia y ubicación del tanque, diámetro mínimo por "
        "demanda); los datos que no están en el catálogo quedan como pregunta abierta. ¿Qué norma y qué valores deben validarse (si alguno)?",
    },
    {
        "clave": "G10",
        "texto": "Etapa y nivel: no se teclean. Cada concepto se mide en la partida del árbol de su espacio donde esté (salida en CIM, ranura en muros de PB o PA, equipo en su partida); si el árbol no la trae, "
        "avisa y no cuenta. La línea que sube a Planta Alta o a la azotea (tanque) se mide con la «subida».",
    },
)
"""Lo que el material del usuario no resuelve y se dejó con valor conservador."""
