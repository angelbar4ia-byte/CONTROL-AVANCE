"""La zapata corrida como elemento de la biblioteca (ZAP-CORRIDA): una línea del plano con ancho, peralte y desplante; concreto, acero, cimbra, excavación y relleno por geometría.

Decisión del usuario (2026-12-02): la zapata corrida (EST-03110 en el mockup) se mide con una **línea** del plano con **ancho**, **peralte** y **desplante** (cotas). El concreto, el
acero y la cimbra salen por geometría; la **excavación** y el **relleno** de la zanja van **incluidos en el elemento**: no hay concepto aparte para ellos. El catálogo vigente no
trae ese concepto (`EST-03110` no está en `CATALOGO_DE_MATRICES.csv`; solo trae la zapata aislada Z-1, EST-03020, por pieza), así que se propone un concepto **nuevo** (clave
provisional ``EJ-860``, la siguiente libre tras el del muro de concreto, por metro de zapata, sin precio ni destajo), que autoriza Control de obra (regla F7); mientras no esté en el
catálogo se informa pero no se escribe en ninguna partida.

Fórmulas (función pura, sin base de datos; ``L`` = largo de la línea del plano con la escala, medidas en metros):

- **Concreto** = ``ancho × peralte × L`` (con 5 % de desperdicio a comprar, el del catálogo).
- **Cimbra** = ``2 × peralte × L`` (las dos caras laterales; el fondo y el lomo no llevan).
- **Acero**: varillas **transversales** (a lo ancho, número y separación editables) ``⌊L ÷ sep⌋ + 1`` de ``ancho − 2 × recubrimiento + 2 × gancho (10 cm)`` y **longitudinales**
  ``⌊(ancho − 2 × recubrimiento) ÷ sep⌋ + 1`` de largo ``L`` (con traslape de 40 diámetros cada 12 m). Alambre de amarre por cruce, el derivado del catálogo (AUX-06010).
- **Zanja** (excavación): la **profundidad** es la cota del terreno (por omisión, el piso terminado de la zona) menos la cota de desplante (el fondo de la zapata); el **ancho de la
  zanja** es ``ancho + holgura`` (la holgura total es editable, 20 cm por omisión: 10 cm de cada lado para trabajar). ``excavación = ancho de la zanja × profundidad × L``.
- **Relleno** = ``excavación − concreto de la zapata − lo que se levanta sobre ella`` (``ancho de lo que desplanta × (profundidad − peralte) × L``; por omisión 0: el valor conservador
  no descuenta nada). El relleno usa el material de la excavación: no se compra ni se mide aparte.

El concepto se mide por **metro** de zapata corrida (el largo de la línea). Sin precios ni destajos. Aditivo: nada existente cambia.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from obractrl.domain.cuantificacion.muro_de_concreto import (
    ALAMBRE,
    ALAMBRE_KG_POR_CRUCE,
    CIMBRA,
    CONCRETO,
    DESPERDICIO_CONCRETO,
    LARGO_COMERCIAL_M,
    VARILLAS,
    con_traslapes,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "CLAVE_DE_ZAPATA_CORRIDA",
    "CONCEPTO_DE_ZAPATA_CORRIDA",
    "DEFECTOS",
    "PENDIENTES",
    "EntradaZapataCorrida",
    "ErrorDeZapataCorrida",
    "calcular_zapata_corrida",
    "categorias_de_biblioteca",
    "concepto_nuevo_de",
    "definicion_de_zapata_corrida",
    "elemento_de_zapata_corrida",
    "validar_parametros",
]

CLAVE_DE_ZAPATA_CORRIDA = "ZAP-CORRIDA"
NOMBRE = "Zapata corrida de concreto armado"
SE_MIDE_POR = "metro lineal de trazo (ancho × peralte × desplante)"
TIPO = "zapata_corrida"
GANCHO_CM = 10.0
"""El gancho de cada extremo de la varilla transversal, el de la receta del acero de los demás elementos."""

CONCEPTO_DE_ZAPATA_CORRIDA: dict[str, Any] = {
    "clave": "EJ-860",
    "descripcion": "Zapata corrida de concreto armado, por m: excavación de la zanja, cimbra, acero, concreto y relleno de la zanja",
    "unidad": "m",
    "estado": "propuesto",
    "provisional": True,
}
"""El concepto nuevo de la zapata corrida (regla F7): el catálogo solo trae la zapata aislada Z-1 por pieza. Clave **provisional**, propuesto, sin precio ni destajo."""

DEFECTOS: dict[str, Any] = {
    "ancho_cm": 60.0,
    "peralte_cm": 20.0,
    "holgura_zanja_cm": 20.0,
    "ancho_de_lo_que_desplanta_cm": 0.0,
    "varilla_transversal": 3,
    "separacion_transversal_cm": 15.0,
    "varilla_longitudinal": 3,
    "separacion_longitudinal_cm": 15.0,
    "recubrimiento_cm": 5.0,
}
"""Los parámetros por omisión; todos editables, ninguno es un precio. Ancho y peralte son los de la zapata aislada Z-1 del catálogo (60 × 60 × 20) y la parrilla es la suya (varilla
de 3/8 a cada 15 cm en los dos sentidos)."""

_RANGOS: dict[str, tuple[float, float]] = {
    "ancho_cm": (20.0, 300.0),
    "peralte_cm": (10.0, 100.0),
    "holgura_zanja_cm": (0.0, 100.0),
    "ancho_de_lo_que_desplanta_cm": (0.0, 100.0),
    "separacion_transversal_cm": (5.0, 60.0),
    "separacion_longitudinal_cm": (5.0, 60.0),
    "recubrimiento_cm": (2.0, 15.0),
}

PENDIENTES: tuple[dict[str, str], ...] = (
    {
        "clave": "Z1",
        "texto": "El material del usuario no da el ancho ni el peralte de la zapata corrida: 60 cm de ancho y 20 cm de peralte por omisión (los de la zapata aislada Z-1), editables por zapata. "
        "¿Qué sección lleva la zapata corrida del proyecto?",
    },
    {
        "clave": "Z2",
        "texto": "La excavación se calcula con la holgura editable de 20 cm sobre el ancho (10 cm por lado): el material del usuario no dice cuánto. El terreno se toma al nivel del piso de la "
        "zona (editable). ¿Qué holgura y qué cota de terreno?",
    },
    {
        "clave": "Z3",
        "texto": "Excavación y relleno de la zanja van incluidos en el elemento, sin concepto aparte (decisión del usuario). El relleno es lo excavado menos la zapata y menos lo que se levanta "
        "encima (por omisión nada). Se informan en el cálculo pero no se pagan por separado ni se escriben en otra partida.",
    },
    {
        "clave": "Z4",
        "texto": "El concreto es MEZ-01020 (f'c = 150, el de la zapata Z-1 del catálogo); la parrilla es no. 3 @ 15 cm en los dos sentidos (la de Z-1) con 5 cm de recubrimiento en contacto con el "
        "terreno. ¿Confirmas resistencia, varilla y separación?",
    },
    {
        "clave": "Z5",
        "texto": "Se paga con un solo concepto nuevo propuesto, EJ-860 por metro de zapata (el mockup trae EST-03110, que no existe en CATALOGO_DE_MATRICES.csv). La clave es provisional y la unidad "
        "(metro) un supuesto: lo autoriza Control de obra. Sin destajo ni precio.",
    },
    {
        "clave": "Z6",
        "texto": "Una línea mide un solo cimiento: o un muro de cimentación de piedra o una zapata corrida, nunca los dos (Q107). Si la zapata soporta un muro de concreto, la línea del muro es otra "
        "medición. El dado, el castillo de arranque y la cadena de desplante se miden aparte.",
    },
)
"""Lo que el material del usuario no resuelve y se dejó con valor conservador."""


class ErrorDeZapataCorrida(ErrorDeCuantificacion):
    """Un dato que no vale: la zapata corrida no se puede calcular con él."""


@dataclass(frozen=True)
class EntradaZapataCorrida:
    longitud_m: float
    cota_desplante_m: float
    cota_terreno_m: float
    ancho_cm: float = DEFECTOS["ancho_cm"]
    peralte_cm: float = DEFECTOS["peralte_cm"]
    holgura_zanja_cm: float = DEFECTOS["holgura_zanja_cm"]
    ancho_de_lo_que_desplanta_cm: float = DEFECTOS["ancho_de_lo_que_desplanta_cm"]
    varilla_transversal: int = DEFECTOS["varilla_transversal"]
    separacion_transversal_cm: float = DEFECTOS["separacion_transversal_cm"]
    varilla_longitudinal: int = DEFECTOS["varilla_longitudinal"]
    separacion_longitudinal_cm: float = DEFECTOS["separacion_longitudinal_cm"]
    recubrimiento_cm: float = DEFECTOS["recubrimiento_cm"]
    espacio_id: str | None = None


DEFAULTS_CAMPOS = tuple(DEFECTOS)


def elemento_de_zapata_corrida(clave: str) -> bool:
    """¿La clave es la de la zapata corrida de la biblioteca (``ZAP-CORRIDA``)?"""
    return clave == CLAVE_DE_ZAPATA_CORRIDA


def _ficha_concepto(c: dict[str, Any]) -> dict[str, Any]:
    return {k: c[k] for k in ("clave", "descripcion", "unidad", "estado", "provisional")}


def categorias_de_biblioteca() -> tuple[dict[str, Any], ...]:
    """La categoría Zapatas de la biblioteca (forma de `BIBLIOTECA`)."""
    return (
        {
            "clave": "zapatas",
            "nombre": "Zapatas",
            "prefijo": "ZAP",
            "subcategorias": (
                {
                    "clave": "corridas",
                    "nombre": "Zapatas corridas",
                    "prefijo": "ZAP",
                    "elementos": (
                        {
                            "clave": CLAVE_DE_ZAPATA_CORRIDA,
                            "nombre": NOMBRE,
                            "tipo": TIPO,
                            "se_mide_por": SE_MIDE_POR,
                            "concepto": {k: CONCEPTO_DE_ZAPATA_CORRIDA[k] for k in ("clave", "descripcion", "unidad")},
                        },
                    ),
                },
            ),
        },
    )


def validar_parametros(parametros: dict[str, Any]) -> dict[str, Any]:
    """Los parámetros normalizados (con los de omisión donde falten). Rechaza lo que no vale."""
    p = {**DEFECTOS, **{k: v for k, v in parametros.items() if v is not None and k in DEFECTOS}}
    for campo, (minimo, maximo) in _RANGOS.items():
        v = p[campo]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not minimo <= v <= maximo:
            raise ErrorDeZapataCorrida(f"«{campo}» va de {minimo:g} a {maximo:g} cm.")
        p[campo] = float(v)
    for campo in ("varilla_transversal", "varilla_longitudinal"):
        if p[campo] not in VARILLAS:
            raise ErrorDeZapataCorrida(f"«{campo}» es el número de varilla: {', '.join(str(n) for n in VARILLAS)} (3 = 3/8\").")
    if p["ancho_de_lo_que_desplanta_cm"] >= p["ancho_cm"]:
        raise ErrorDeZapataCorrida("Lo que desplanta sobre la zapata debe ser más angosto que la zapata.")
    if p["ancho_cm"] - 2 * p["recubrimiento_cm"] <= 0:
        raise ErrorDeZapataCorrida("El recubrimiento deja sin ancho para el acero.")
    return p


def calcular_zapata_corrida(i: EntradaZapataCorrida) -> dict[str, Any]:
    """La zapata: sección, zanja, concreto, acero, cimbra, excavación y relleno, los insumos, el concepto que la paga y su cantidad (los metros de la línea)."""
    p = validar_parametros({k: getattr(i, k) for k in DEFAULTS_CAMPOS})
    for que, v in (("La cota de desplante", i.cota_desplante_m), ("La cota del terreno", i.cota_terreno_m)):
        if not math.isfinite(v) or not -30.0 <= v <= 100.0:
            raise ErrorDeZapataCorrida(f"{que} va de -30 a 100 m.")
    if not math.isfinite(i.longitud_m) or not 0 < i.longitud_m <= 100_000:
        raise ErrorDeZapataCorrida("La longitud de la zapata va de más de 0 a 100,000 m.")
    ancho, peralte = p["ancho_cm"] / 100.0, p["peralte_cm"] / 100.0
    profundidad = i.cota_terreno_m - i.cota_desplante_m
    if profundidad <= 1e-9:
        raise ErrorDeZapataCorrida("El terreno debe estar por encima del desplante: la zanja tiene profundidad.")
    if profundidad > 20.0:
        raise ErrorDeZapataCorrida("La profundidad de la zanja (terreno − desplante) va de más de 0 a 20 m.")
    advertencias: list[str] = []
    if profundidad < peralte - 1e-9:
        advertencias.append("El terreno queda por debajo del lomo de la zapata (la zanja es menos honda que el peralte): revisa las cotas.")
    if i.cota_desplante_m > 0:
        advertencias.append("El desplante está por encima del piso terminado de PB (cota positiva): revisa que no sea una cota de otra referencia.")

    largo = i.longitud_m
    ancho_zanja = ancho + p["holgura_zanja_cm"] / 100.0
    concreto = ancho * peralte * largo
    excavacion = ancho_zanja * profundidad * largo
    encima = (p["ancho_de_lo_que_desplanta_cm"] / 100.0) * max(0.0, profundidad - peralte) * largo
    relleno = max(0.0, excavacion - concreto - encima)
    cimbra = 2.0 * peralte * largo

    rec = p["recubrimiento_cm"] / 100.0
    util = ancho - 2 * rec
    dl = VARILLAS[p["varilla_longitudinal"]]["diametro_cm"]
    n_t = math.floor(largo / (p["separacion_transversal_cm"] / 100.0) + 1e-9) + 1
    n_l = math.floor(util / (p["separacion_longitudinal_cm"] / 100.0) + 1e-9) + 1
    m_t = n_t * (util + 2 * GANCHO_CM / 100.0)
    m_l = n_l * con_traslapes(largo, dl)
    por_clave: dict[str, dict[str, Any]] = {}
    for numero, metros in ((p["varilla_transversal"], m_t), (p["varilla_longitudinal"], m_l)):
        v = VARILLAS[numero]
        acum = por_clave.setdefault(v["clave"], {"numero": numero, "descripcion": v["descripcion"], "metros": 0.0, "peso": v["peso_kg_m"]})
        acum["metros"] += metros
    acero = [
        {"clave": c, "descripcion": a["descripcion"], "numero": a["numero"], "metros": a["metros"], "piezas_de_12_m": a["metros"] / LARGO_COMERCIAL_M, "kg": a["metros"] * a["peso"]}
        for c, a in por_clave.items()
    ]
    cruces = float(n_t * n_l)
    alambre_kg = cruces * ALAMBRE_KG_POR_CRUCE
    if n_t > 5000:
        advertencias.append("La zapata lleva más de 5,000 varillas transversales: revisa el largo y la separación.")

    insumos: list[dict[str, Any]] = [
        {
            "parte": "concreto", **{k: CONCRETO[k] for k in ("clave", "descripcion", "unidad")}, "cantidad": concreto * (1 + DESPERDICIO_CONCRETO),
            "nota": f"{concreto:.3f} m³ de volumen más {DESPERDICIO_CONCRETO * 100:g} % de desperdicio (el del catálogo).",
        },
        *(
            {
                "parte": "acero", "clave": a["clave"], "descripcion": a["descripcion"], "unidad": "pza", "cantidad": a["piezas_de_12_m"],
                "nota": f"{a['metros']:.1f} m de varilla (piezas de 12 m, sin redondear), con traslape de 40 diámetros cada 12 m en las longitudinales.",
            }
            for a in acero
        ),
        {
            "parte": "acero", **{k: ALAMBRE[k] for k in ("clave", "descripcion", "unidad")}, "cantidad": alambre_kg,
            "nota": f"{cruces:.0f} cruces de varilla × {ALAMBRE_KG_POR_CRUCE:.6f} kg por cruce (derivado de AUX-06010).",
        },
        {
            "parte": "cimbra", **{k: CIMBRA[k] for k in ("clave", "descripcion", "unidad")}, "cantidad": cimbra,
            "nota": "Las dos caras laterales: 2 × peralte × largo.",
        },
    ]
    conceptos = [
        {
            "parte": "zapata", "elemento_clave": CLAVE_DE_ZAPATA_CORRIDA, "ref": None, "concepto": _ficha_concepto(CONCEPTO_DE_ZAPATA_CORRIDA),
            "toma": ["longitud", "ancho", "peralte", "desplante"], "cantidad": largo, "unidad": "m",
            "nota": (
                f"{largo:.2f} m de zapata corrida: incluye la excavación ({excavacion:.3f} m³) y el relleno ({relleno:.3f} m³) de la zanja, sin concepto aparte "
                "(concepto nuevo propuesto: no cuenta hasta autorizarse)."
            ),
        }
    ]
    return {
        "clave": CLAVE_DE_ZAPATA_CORRIDA,
        "parametros": p,
        "cotas": {"desplante_m": i.cota_desplante_m, "terreno_m": i.cota_terreno_m, "lomo_m": i.cota_desplante_m + peralte, "profundidad_m": profundidad},
        "longitud_m": largo,
        "seccion": {"ancho_m": ancho, "peralte_m": peralte, "area_m2": ancho * peralte, "ancho_de_la_zanja_m": ancho_zanja},
        "volumenes": {
            "concreto_m3": concreto, "excavacion_m3": excavacion, "relleno_m3": relleno, "sobre_la_zapata_m3": encima, "cimbra_m2": cimbra,
        },
        "acero": {
            "transversales": n_t, "longitudinales": n_l, "varillas": acero, "metros": m_t + m_l, "kg": sum(a["kg"] for a in acero), "cruces": cruces, "alambre_kg": alambre_kg,
        },
        "insumos": insumos,
        "conceptos": conceptos,
        "por_espacio": [{"espacio_id": i.espacio_id, "conceptos": [dict(c) for c in conceptos]}],
        "no_incluye": [
            {"clave": "dado", "texto": "El dado, el castillo de arranque, la cadena de desplante y el muro que se levanta sobre la zapata se miden aparte."},
            {"clave": "plantilla", "texto": "La plantilla de limpieza, el afine del fondo y el acarreo del material sobrante de la excavación no se calculan."},
        ],
        "mano_de_obra": {
            "estado": "sin_mano_de_obra",
            "nota": "El elemento no calcula mano de obra con importe: el concepto EJ-860 es propuesto y no trae destajo. Sin precios.",
        },
        "advertencias": advertencias,
        "pendientes": [dict(x) for x in PENDIENTES],
    }


def _insumos_por_metro_de_referencia() -> dict[str, float]:
    """Los insumos de **un metro** de zapata con los parámetros por omisión: el elemento los recalcula con la sección y los cotas de cada zapata."""
    p = DEFECTOS
    ancho, peralte = p["ancho_cm"] / 100.0, p["peralte_cm"] / 100.0
    util = ancho - 2 * p["recubrimiento_cm"] / 100.0
    m_t = (1 / (p["separacion_transversal_cm"] / 100.0)) * (util + 2 * GANCHO_CM / 100.0)
    m_l = (math.floor(util / (p["separacion_longitudinal_cm"] / 100.0)) + 1) * 1.0
    cruces = (1 / (p["separacion_transversal_cm"] / 100.0)) * (math.floor(util / (p["separacion_longitudinal_cm"] / 100.0)) + 1)
    return {
        CONCRETO["clave"]: round(ancho * peralte * (1 + DESPERDICIO_CONCRETO), 6),
        VARILLAS[p["varilla_transversal"]]["clave"]: round((m_t + m_l) / LARGO_COMERCIAL_M, 6),
        ALAMBRE["clave"]: round(cruces * ALAMBRE_KG_POR_CRUCE, 6),
        CIMBRA["clave"]: round(2 * peralte, 6),
    }


def concepto_nuevo_de() -> dict[str, Any]:
    """La propuesta de concepto nuevo (clase ``concepto_nuevo``) de la zapata corrida por metro: clave provisional, sin destajo ni precio. Los insumos son los de **un metro** de
    zapata de 60 × 20 con la parrilla por omisión; el elemento los recalcula con la sección de cada zapata. La excavación y el relleno de la zanja van incluidos (sin insumo: son
    volúmenes de la zanja)."""
    c = CONCEPTO_DE_ZAPATA_CORRIDA
    return {
        "elemento_clave": CLAVE_DE_ZAPATA_CORRIDA,
        "concepto_clave": c["clave"],
        "clase": "concepto_nuevo",
        "resumen": f"Concepto nuevo {c['clave']} (clave provisional): {c['descripcion']}, sin destajo ni precio",
        "detalle": {
            "descripcion": c["descripcion"],
            "unidad": c["unidad"],
            "clave_provisional": True,
            "toma": {"concreto": True, "acero": True, "cimbra": True, "excavacion": True, "relleno": True},
            "insumos": _insumos_por_metro_de_referencia(),
            "motivos": [
                "Regla F7: la zapata corrida es un elemento nuevo y lleva su concepto en el catálogo; el catálogo solo trae la zapata aislada Z-1 (EST-03020) por pieza (el EST-03110 del "
                "mockup no existe en CATALOGO_DE_MATRICES.csv).",
                "Un metro de referencia con la sección por omisión (60 × 20 cm, parrilla no. 3 @ 15): el elemento recalcula los insumos con la sección y las cotas de cada zapata.",
                "La excavación y el relleno de la zanja van incluidos en el concepto (decisión del usuario): no hay concepto aparte para ellos.",
                "Sin destajo: el catálogo no trae uno para la zapata corrida. Sin precio.",
                "Clave provisional: pendiente de autorizar por Control de obra.",
            ],
            "cambios": [],
        },
    }


def definicion_de_zapata_corrida(clave: str) -> dict[str, Any] | None:
    """La ficha del elemento: qué calcula, su concepto nuevo propuesto, los parámetros por omisión y los pendientes."""
    if not elemento_de_zapata_corrida(clave):
        return None
    return {
        "clave": clave,
        "nombre": NOMBRE,
        "se_mide_por": SE_MIDE_POR,
        "categoria": {"clave": "zapatas", "nombre": "Zapatas"},
        "subcategoria": {"clave": "corridas", "nombre": "Zapatas corridas"},
        "concepto": _ficha_concepto(CONCEPTO_DE_ZAPATA_CORRIDA),
        "parametros_por_defecto": dict(DEFECTOS),
        "varillas": [{"numero": n, "clave": v["clave"], "descripcion": v["descripcion"]} for n, v in VARILLAS.items()],
        "concreto": {k: CONCRETO[k] for k in ("clave", "descripcion", "unidad")},
        "cimbra": {k: CIMBRA[k] for k in ("clave", "descripcion", "unidad")},
        "desperdicio_concreto": DESPERDICIO_CONCRETO,
        "formulas": [
            "Concreto = ancho × peralte × largo.",
            "Cimbra = 2 × peralte × largo.",
            "Excavación = (ancho + holgura) × (cota del terreno − cota de desplante) × largo.",
            "Relleno = excavación − concreto − lo que se levanta sobre la zapata.",
            "Acero: varillas transversales ⌊largo ÷ separación⌋ + 1 y longitudinales ⌊(ancho − 2 × recubrimiento) ÷ separación⌋ + 1.",
        ],
        "pendientes": [dict(p) for p in PENDIENTES],
    }
