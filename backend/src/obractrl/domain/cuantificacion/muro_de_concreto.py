"""El muro de concreto armado como elemento de la biblioteca (MUR-CONCRETO): una línea del plano, su altura, su espesor y su parrilla de varillas.

Decisión del usuario (2026-12-02): el muro de concreto se paga con **dos conceptos**, «como los castillos» (que reparten el concreto y el armado con cimbra en
conceptos distintos): uno de **concreto** por m³ y otro de **acero + cimbra** por m² de muro. El catálogo vigente NO trae ninguno de los dos (el «EST-04010» del
mockup no está en `CATALOGO_DE_MATRICES.csv`), así que son conceptos **nuevos y propuestos** (regla F7) con clave provisional —EJ-850 (concreto) y EJ-851 (acero y
cimbra), las siguientes libres tras EJ-840—, sin precio ni destajo: los autoriza Control de obra y solo cuentan en una partida cuando estén en el catálogo.

Qué calcula (función pura, sin base de datos):

- **Geometría**: por tramo, ``largo × altura`` (m²). La altura la resuelve la cadena que ya existe para los muros (`resolver_muro`: altura del trazo > zona de losa >
  altura base de la plantilla > 3.00 m); los **vanos** restan (todos menos el castillo). Concreto = área neta × espesor. El espesor es **editable** por muro
  (12 cm por omisión, conservador, a confirmar).
- **Acero**: **parrillas** de varillas editables. Por parrilla: varillas verticales (número y separación) y horizontales (número y separación). Una o dos parrillas
  (una por cara). Las varillas verticales van a lo alto del muro y las horizontales a lo largo, con traslape de 40 diámetros cada 12 m de varilla comercial; los vanos
  restan el acero en la misma proporción que el área (el refuerzo de los bordes del vano no se calcula). El alambre de amarre sale del catálogo: AUX-06010 lleva
  0.20685 kg por m² de parrilla no. 3 @ 20 (25 cruces por m²), es decir 0.008274 kg por cruce.
- **Cimbra**: dos caras (2 m² por m² neto de muro) con ``MAD-00001``, la cimbra de la losa del catálogo; no incluye la de los bordes de vanos.

Sin precios ni destajos. Aditivo: nada existente cambia.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "ALAMBRE",
    "CLAVE_DE_MURO_DE_CONCRETO",
    "CONCEPTO_DE_ACERO_Y_CIMBRA",
    "CONCEPTO_DE_CONCRETO",
    "CONCRETO",
    "DEFECTOS",
    "DESPERDICIO_CONCRETO",
    "PENDIENTES",
    "VARILLAS",
    "EntradaMuroDeConcreto",
    "ErrorDeMuroDeConcreto",
    "TramoDeMuroDeConcreto",
    "calcular_muro_de_concreto",
    "categorias_de_biblioteca",
    "con_traslapes",
    "concepto_nuevo_de",
    "conceptos_nuevos",
    "definicion_de_muro_de_concreto",
    "elemento_de_muro_de_concreto",
    "validar_parametros",
]

CLAVE_DE_MURO_DE_CONCRETO = "MUR-CONCRETO"
NOMBRE = "Muro de concreto armado"
SE_MIDE_POR = "metro lineal de trazo × altura (m²) × espesor (m³)"
TIPO = "concreto_armado_muro"

CONCEPTO_DE_CONCRETO: dict[str, Any] = {
    "clave": "EJ-850",
    "descripcion": "Concreto de muro de concreto armado f'c=150 kg/cm2, colado y vibrado, por m³ (sin acero ni cimbra)",
    "unidad": "m³",
    "estado": "propuesto",
    "provisional": True,
}
"""El concepto nuevo del concreto del muro (regla F7): el catálogo no trae uno. Clave **provisional**, propuesto, sin precio ni destajo."""

CONCEPTO_DE_ACERO_Y_CIMBRA: dict[str, Any] = {
    "clave": "EJ-851",
    "descripcion": "Acero (parrilla de varillas) y cimbra a dos caras de muro de concreto armado, por m² de muro",
    "unidad": "m²",
    "estado": "propuesto",
    "provisional": True,
}
"""El concepto nuevo del acero y la cimbra del muro (regla F7). Clave **provisional**, propuesto, sin precio ni destajo."""

CONCRETO = {"clave": "MEZ-01020", "descripcion": "CONCRETO H.O. F'C=150 KG/CM2", "unidad": "m³"}
"""El concreto de los castillos y de la zapata Z-1 del catálogo (f'c = 150). Supuesto a confirmar (M2)."""
ALAMBRE = {"clave": "ACE-00001", "descripcion": "ALAMBRE RECOCIDO", "unidad": "kg"}
CIMBRA = {"clave": "MAD-00001", "descripcion": "CIMBRA 3 MTS", "unidad": "m²"}

DESPERDICIO_CONCRETO = 0.05
"""5 % de desperdicio de concreto, el que cuenta el catálogo (EST-02110: 0.0225 m³/m × 1.05)."""
ALAMBRE_KG_POR_CRUCE = 0.20685 / 25.0
"""Del catálogo: AUX-06010 (varilla no. 3 @ 20 en los dos sentidos = 25 cruces por m²) lleva 0.20685 kg de alambre recocido por m²."""
LARGO_COMERCIAL_M = 12.0
TRASLAPE_EN_DIAMETROS = 40

VARILLAS: dict[int, dict[str, Any]] = {
    3: {"clave": "ACR-00001", "descripcion": "VARILLA 3/8", "diametro_cm": 0.953, "peso_kg_m": 0.560},
    4: {"clave": "ACR-00002", "descripcion": "VARILLA 1/2", "diametro_cm": 1.270, "peso_kg_m": 0.994},
    5: {"clave": "ACR-00003", "descripcion": "VARILLA 5/8", "diametro_cm": 1.588, "peso_kg_m": 1.552},
    6: {"clave": "ACR-00004", "descripcion": "VARILLA 3/4", "diametro_cm": 1.905, "peso_kg_m": 2.235},
}
"""Las varillas del catálogo por número (3 = 3/8", 4 = 1/2"…). El peso por metro es el nominal de la norma (no es un dato del catálogo: solo informa los kg)."""

DEFECTOS: dict[str, Any] = {
    "espesor_cm": 12.0,
    "parrillas": 1,
    "varilla_vertical": 3,
    "separacion_vertical_cm": 20.0,
    "varilla_horizontal": 3,
    "separacion_horizontal_cm": 20.0,
}
"""Los parámetros por omisión. Todos son editables; ninguno es un precio. La parrilla es la del catálogo (AUX-06010: no. 3 @ 20 en los dos sentidos)."""

DEFAULTS_CAMPOS = tuple(DEFECTOS)

_RANGOS: dict[str, tuple[float, float]] = {"espesor_cm": (8.0, 100.0), "separacion_vertical_cm": (5.0, 60.0), "separacion_horizontal_cm": (5.0, 60.0)}

PENDIENTES: tuple[dict[str, str], ...] = (
    {
        "clave": "M1",
        "texto": "El material del usuario no da el espesor: 12 cm por omisión, conservador y editable por muro. ¿Qué espesor llevan los muros de concreto del proyecto?",
    },
    {
        "clave": "M2",
        "texto": "El concreto es MEZ-01020 (f'c = 150), el de los castillos y la zapata Z-1 del catálogo; el catálogo no trae uno de muro. ¿Qué resistencia lleva el muro (¿200 o más?)",
    },
    {
        "clave": "M3",
        "texto": "La parrilla por omisión es la del catálogo (AUX-06010: varilla no. 3 @ 20 cm en los dos sentidos) en una sola parrilla centrada. Número, separación y una o dos "
        "parrillas son editables por muro. ¿Qué armado lleva el proyecto?",
    },
    {
        "clave": "M4",
        "texto": "Se pagan con dos conceptos nuevos propuestos, como los castillos: EJ-850 (concreto, m³) y EJ-851 (acero y cimbra, m² de muro). Las claves son provisionales y la "
        "unidad del segundo (m² de muro) es un supuesto. El catálogo trae «EST-04010» en el mockup, pero no existe en CATALOGO_DE_MATRICES.csv. ¿Se autorizan así?",
    },
    {
        "clave": "M5",
        "texto": "Cimbra a dos caras (2 m² por m² neto de muro) con MAD-00001; no incluye la cimbra de los bordes de vanos ni de remates. El acero de los vanos resta con el área; "
        "el refuerzo de los bordes de vano no se calcula.",
    },
    {
        "clave": "M6",
        "texto": "No incluye el arranque con la zapata o la cadena de desplante, las dalas y castillos que se midan aparte, los anclajes, el acabado ni los pasos de instalaciones. "
        "Una línea que ya mide un muro de tabique con plantilla contaría la mampostería y el concreto a la vez: el cálculo avisa.",
    },
    {
        "clave": "M7",
        "texto": "Sin destajo ni precio: la mano de obra del muro de concreto la define Costos. Las claves EJ-850 y EJ-851 las confirma Control de obra al autorizar.",
    },
)
"""Lo que el material del usuario no resuelve y se dejó con valor conservador."""


class ErrorDeMuroDeConcreto(ErrorDeCuantificacion):
    """Un dato que no vale: el muro de concreto no se puede calcular con él."""


@dataclass(frozen=True)
class TramoDeMuroDeConcreto:
    """Un tramo del muro con una sola altura: su largo, su altura (de la cadena de alturas) y los m² de vanos que restan (puertas, ventanas, pasos; no el castillo)."""

    longitud_m: float
    altura_m: float
    vanos_m2: float = 0.0


@dataclass(frozen=True)
class EntradaMuroDeConcreto:
    tramos: tuple[TramoDeMuroDeConcreto, ...]
    espesor_cm: float = DEFECTOS["espesor_cm"]
    parrillas: int = DEFECTOS["parrillas"]
    varilla_vertical: int = DEFECTOS["varilla_vertical"]
    separacion_vertical_cm: float = DEFECTOS["separacion_vertical_cm"]
    varilla_horizontal: int = DEFECTOS["varilla_horizontal"]
    separacion_horizontal_cm: float = DEFECTOS["separacion_horizontal_cm"]
    espacio_id: str | None = None


def elemento_de_muro_de_concreto(clave: str) -> bool:
    """¿La clave es la del muro de concreto de la biblioteca (``MUR-CONCRETO``)?"""
    return clave == CLAVE_DE_MURO_DE_CONCRETO


def _ficha_concepto(c: dict[str, Any]) -> dict[str, Any]:
    return {k: c[k] for k in ("clave", "descripcion", "unidad", "estado", "provisional")}


def categorias_de_biblioteca() -> tuple[dict[str, Any], ...]:
    """La categoría Muros de concreto de la biblioteca (forma de `BIBLIOTECA`)."""
    return (
        {
            "clave": "muros_concreto",
            "nombre": "Muros de concreto",
            "prefijo": "MUR",
            "subcategorias": (
                {
                    "clave": "armados",
                    "nombre": "Concreto armado",
                    "prefijo": "MUR",
                    "elementos": (
                        {
                            "clave": CLAVE_DE_MURO_DE_CONCRETO,
                            "nombre": NOMBRE,
                            "tipo": TIPO,
                            "se_mide_por": SE_MIDE_POR,
                            "concepto": {k: CONCEPTO_DE_CONCRETO[k] for k in ("clave", "descripcion", "unidad")},
                        },
                    ),
                },
            ),
        },
    )


# --------------------------------------------------------------------------------------------------------------
# Validación
# --------------------------------------------------------------------------------------------------------------


def validar_parametros(parametros: dict[str, Any]) -> dict[str, Any]:
    """Los parámetros normalizados (con los de omisión donde falten). Rechaza lo que no vale."""
    p = {**DEFECTOS, **{k: v for k, v in parametros.items() if v is not None and k in DEFECTOS}}
    for campo, (minimo, maximo) in _RANGOS.items():
        v = p[campo]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not minimo <= v <= maximo:
            raise ErrorDeMuroDeConcreto(f"«{campo}» va de {minimo:g} a {maximo:g} cm.")
        p[campo] = float(v)
    if p["parrillas"] not in (1, 2):
        raise ErrorDeMuroDeConcreto("Las parrillas son 1 (una sola, centrada) o 2 (una por cara).")
    for campo in ("varilla_vertical", "varilla_horizontal"):
        if p[campo] not in VARILLAS:
            raise ErrorDeMuroDeConcreto(f"«{campo}» es el número de varilla: {', '.join(str(n) for n in VARILLAS)} (3 = 3/8\").")
    p["parrillas"] = int(p["parrillas"])
    return p


def _validar_tramos(tramos: tuple[TramoDeMuroDeConcreto, ...]) -> None:
    if not tramos:
        raise ErrorDeMuroDeConcreto("El muro no tiene tramos: la línea no tiene largo.")
    for t in tramos:
        if not math.isfinite(t.longitud_m) or not 0 < t.longitud_m <= 100_000:
            raise ErrorDeMuroDeConcreto("El largo de un tramo va de más de 0 a 100,000 m.")
        if not math.isfinite(t.altura_m) or not 0 < t.altura_m <= 30:
            raise ErrorDeMuroDeConcreto("La altura de un tramo va de más de 0 a 30 m.")
        if not math.isfinite(t.vanos_m2) or t.vanos_m2 < 0:
            raise ErrorDeMuroDeConcreto("Los m² de vanos no pueden ser negativos.")


# --------------------------------------------------------------------------------------------------------------
# Cálculo
# --------------------------------------------------------------------------------------------------------------


def con_traslapes(largo_m: float, diametro_cm: float) -> float:
    """El largo de una varilla que no cabe en una pieza comercial de 12 m: suma un traslape de 40 diámetros por cada empalme."""
    empalmes = max(0, math.ceil(largo_m / LARGO_COMERCIAL_M - 1e-9) - 1)
    return largo_m + empalmes * TRASLAPE_EN_DIAMETROS * diametro_cm / 100.0


def _acero_del_tramo(t: TramoDeMuroDeConcreto, factor: float, p: dict[str, Any]) -> dict[str, Any]:
    sv, sh = p["separacion_vertical_cm"] / 100.0, p["separacion_horizontal_cm"] / 100.0
    n_v = math.floor(t.longitud_m / sv + 1e-9) + 1
    n_h = math.floor(t.altura_m / sh + 1e-9) + 1
    dv, dh = VARILLAS[p["varilla_vertical"]]["diametro_cm"], VARILLAS[p["varilla_horizontal"]]["diametro_cm"]
    m_v = n_v * con_traslapes(t.altura_m, dv) * p["parrillas"] * factor
    m_h = n_h * con_traslapes(t.longitud_m, dh) * p["parrillas"] * factor
    return {"verticales": n_v, "horizontales": n_h, "m_verticales": m_v, "m_horizontales": m_h, "cruces": n_v * n_h * p["parrillas"] * factor}


def calcular_muro_de_concreto(i: EntradaMuroDeConcreto) -> dict[str, Any]:
    """El muro: áreas, volumen de concreto, parrilla de acero, cimbra, los insumos, los dos conceptos que lo pagan y su cantidad."""
    p = validar_parametros(
        {k: getattr(i, k) for k in DEFAULTS_CAMPOS},
    )
    _validar_tramos(i.tramos)
    advertencias: list[str] = []
    bruta = neta = vanos_total = 0.0
    m_v = m_h = cruces = 0.0
    tramos_calculados: list[dict[str, Any]] = []
    for t in i.tramos:
        b = t.longitud_m * t.altura_m
        v = min(t.vanos_m2, b)
        if t.vanos_m2 > b + 1e-9:
            advertencias.append("Los vanos de un tramo suman más que su área: se descuenta solo el área del tramo.")
        n = b - v
        factor = n / b
        a = _acero_del_tramo(t, factor, p)
        bruta, neta, vanos_total = bruta + b, neta + n, vanos_total + v
        m_v, m_h, cruces = m_v + a["m_verticales"], m_h + a["m_horizontales"], cruces + a["cruces"]
        tramos_calculados.append(
            {
                "longitud_m": t.longitud_m, "altura_m": t.altura_m, "area_bruta_m2": b, "vanos_m2": v, "area_neta_m2": n,
                "varillas_verticales": a["verticales"], "varillas_horizontales": a["horizontales"],
            }
        )
    if neta <= 1e-9:
        raise ErrorDeMuroDeConcreto("Los vanos cubren todo el muro: no queda área que colar.")
    espesor_m = p["espesor_cm"] / 100.0
    volumen = neta * espesor_m
    cimbra = 2.0 * neta
    alturas = [t.altura_m for t in i.tramos]
    if min(alturas) < 1.0:
        advertencias.append("Parte del muro queda con menos de 1.00 m de altura.")
    if p["espesor_cm"] < 12.0:
        advertencias.append("Un espesor menor de 12 cm es poco para dos parrillas y para el colado: revisa el espesor.")

    por_clave: dict[str, dict[str, Any]] = {}
    for numero, metros in ((p["varilla_vertical"], m_v), (p["varilla_horizontal"], m_h)):
        v = VARILLAS[numero]
        acum = por_clave.setdefault(v["clave"], {"numero": numero, "descripcion": v["descripcion"], "metros": 0.0, "peso": v["peso_kg_m"]})
        acum["metros"] += metros
    acero = [
        {
            "clave": clave, "descripcion": a["descripcion"], "numero": a["numero"], "metros": a["metros"], "piezas_de_12_m": a["metros"] / LARGO_COMERCIAL_M,
            "kg": a["metros"] * a["peso"],
        }
        for clave, a in por_clave.items()
    ]
    alambre_kg = cruces * ALAMBRE_KG_POR_CRUCE
    insumos: list[dict[str, Any]] = [
        {
            "parte": "concreto", **{k: CONCRETO[k] for k in ("clave", "descripcion", "unidad")}, "cantidad": volumen * (1 + DESPERDICIO_CONCRETO),
            "nota": f"{volumen:.3f} m³ de volumen más {DESPERDICIO_CONCRETO * 100:g} % de desperdicio (el del catálogo).",
        },
        *(
            {
                "parte": "acero", "clave": a["clave"], "descripcion": a["descripcion"], "unidad": "pza", "cantidad": a["piezas_de_12_m"],
                "nota": f"{a['metros']:.1f} m de varilla (piezas de 12 m, sin redondear), con traslape de 40 diámetros cada 12 m.",
            }
            for a in acero
        ),
        {
            "parte": "acero", **{k: ALAMBRE[k] for k in ("clave", "descripcion", "unidad")}, "cantidad": alambre_kg,
            "nota": f"{cruces:.0f} cruces de varilla × {ALAMBRE_KG_POR_CRUCE:.6f} kg por cruce (derivado de AUX-06010).",
        },
        {
            "parte": "cimbra", **{k: CIMBRA[k] for k in ("clave", "descripcion", "unidad")}, "cantidad": cimbra,
            "nota": "Dos caras: 2 m² por m² neto de muro.",
        },
    ]
    conceptos = [
        {
            "parte": "concreto", "elemento_clave": CLAVE_DE_MURO_DE_CONCRETO, "ref": None, "concepto": _ficha_concepto(CONCEPTO_DE_CONCRETO),
            "toma": ["largo", "altura", "espesor"], "cantidad": volumen, "unidad": "m³",
            "nota": f"{neta:.2f} m² netos × {espesor_m:.3f} m de espesor = {volumen:.3f} m³ (concepto nuevo propuesto: no cuenta hasta autorizarse).",
        },
        {
            "parte": "acero_y_cimbra", "elemento_clave": CLAVE_DE_MURO_DE_CONCRETO, "ref": None, "concepto": _ficha_concepto(CONCEPTO_DE_ACERO_Y_CIMBRA),
            "toma": ["largo", "altura"], "cantidad": neta, "unidad": "m²",
            "nota": f"{neta:.2f} m² netos de muro con su parrilla y su cimbra a dos caras (concepto nuevo propuesto: no cuenta hasta autorizarse).",
        },
    ]
    return {
        "clave": CLAVE_DE_MURO_DE_CONCRETO,
        "parametros": p,
        "longitud_m": sum(t.longitud_m for t in i.tramos),
        "altura_minima_m": min(alturas),
        "altura_maxima_m": max(alturas),
        "area_bruta_m2": bruta,
        "vanos_m2": vanos_total,
        "area_neta_m2": neta,
        "volumen_m3": volumen,
        "cimbra_m2": cimbra,
        "tramos": tramos_calculados,
        "acero": {
            "parrillas": p["parrillas"], "varillas": acero, "metros": m_v + m_h, "kg": sum(a["kg"] for a in acero), "cruces": cruces, "alambre_kg": alambre_kg,
        },
        "insumos": insumos,
        "conceptos": conceptos,
        "por_espacio": [{"espacio_id": i.espacio_id, "conceptos": [dict(c) for c in conceptos]}],
        "no_incluye": [
            {"clave": "arranque", "texto": "El arranque con la zapata o la cadena de desplante, las dalas y los castillos se miden aparte."},
            {"clave": "vanos", "texto": "El refuerzo de los bordes de los vanos, los anclajes, los pasos de instalaciones y el acabado no se calculan."},
        ],
        "mano_de_obra": {
            "estado": "sin_mano_de_obra",
            "nota": "El elemento no calcula mano de obra con importe: los conceptos EJ-850 y EJ-851 son propuestos y no traen destajo. Sin precios.",
        },
        "advertencias": advertencias,
        "pendientes": [dict(x) for x in PENDIENTES],
    }



# --------------------------------------------------------------------------------------------------------------
# Ficha y propuestas
# --------------------------------------------------------------------------------------------------------------


def _insumos_por_m2_de_referencia() -> dict[str, float]:
    """Los insumos de **un m² de muro** con los parámetros por omisión (una parrilla no. 3 @ 20 en los dos sentidos): el elemento los recalcula por cada muro."""
    p = DEFECTOS
    por_m2 = p["parrillas"] * (1 / (p["separacion_vertical_cm"] / 100.0) + 1 / (p["separacion_horizontal_cm"] / 100.0))
    cruces = p["parrillas"] / ((p["separacion_vertical_cm"] / 100.0) * (p["separacion_horizontal_cm"] / 100.0))
    return {
        VARILLAS[p["varilla_vertical"]]["clave"]: round(por_m2 / LARGO_COMERCIAL_M, 6),
        ALAMBRE["clave"]: round(cruces * ALAMBRE_KG_POR_CRUCE, 6),
        CIMBRA["clave"]: 2.0,
    }


def concepto_nuevo_de(parte: str) -> dict[str, Any]:
    """La propuesta de concepto nuevo (clase ``concepto_nuevo``) de una parte: ``concreto`` (EJ-850, m³) o ``acero_y_cimbra`` (EJ-851, m²): clave provisional, sin destajo ni precio."""
    if parte == "concreto":
        c = CONCEPTO_DE_CONCRETO
        insumos = {CONCRETO["clave"]: round(1 + DESPERDICIO_CONCRETO, 6)}
        toma = {"volumen": True}
        motivo = "Un m³ de referencia: el concreto con 5 % de desperdicio. Solo el concreto: el acero y la cimbra van en EJ-851, como en los castillos."
    elif parte == "acero_y_cimbra":
        c = CONCEPTO_DE_ACERO_Y_CIMBRA
        insumos = _insumos_por_m2_de_referencia()
        toma = {"acero": True, "cimbra": True}
        motivo = "Un m² de referencia con la parrilla por omisión (no. 3 @ 20 en los dos sentidos) y cimbra a dos caras: el elemento recalcula los insumos con la parrilla de cada muro."
    else:
        raise ErrorDeMuroDeConcreto("La parte es «concreto» o «acero_y_cimbra».")
    return {
        "elemento_clave": CLAVE_DE_MURO_DE_CONCRETO,
        "concepto_clave": c["clave"],
        "clase": "concepto_nuevo",
        "resumen": f"Concepto nuevo {c['clave']} (clave provisional): {c['descripcion']}, por {c['unidad']}, sin destajo ni precio",
        "detalle": {
            "descripcion": c["descripcion"],
            "unidad": c["unidad"],
            "clave_provisional": True,
            "toma": toma,
            "insumos": insumos,
            "motivos": [
                "Regla F7: el muro de concreto es un elemento nuevo y lleva sus conceptos en el catálogo; el catálogo no trae ninguno (el EST-04010 del mockup no existe en "
                "CATALOGO_DE_MATRICES.csv).",
                motivo,
                "Sin destajo: el catálogo no trae uno para el muro de concreto. Sin precio.",
                "Clave provisional: pendiente de autorizar por Control de obra.",
            ],
            "cambios": [],
        },
    }


def conceptos_nuevos() -> list[dict[str, Any]]:
    """Las dos propuestas del muro de concreto: el concreto y el acero con cimbra."""
    return [concepto_nuevo_de("concreto"), concepto_nuevo_de("acero_y_cimbra")]


def definicion_de_muro_de_concreto(clave: str) -> dict[str, Any] | None:
    """La ficha del elemento: qué calcula, sus dos conceptos nuevos propuestos, los parámetros por omisión y los pendientes."""
    if not elemento_de_muro_de_concreto(clave):
        return None
    return {
        "clave": clave,
        "nombre": NOMBRE,
        "se_mide_por": SE_MIDE_POR,
        "categoria": {"clave": "muros_concreto", "nombre": "Muros de concreto"},
        "subcategoria": {"clave": "armados", "nombre": "Concreto armado"},
        "concepto_de_concreto": _ficha_concepto(CONCEPTO_DE_CONCRETO),
        "concepto_de_acero_y_cimbra": _ficha_concepto(CONCEPTO_DE_ACERO_Y_CIMBRA),
        "parametros_por_defecto": dict(DEFECTOS),
        "varillas": [{"numero": n, "clave": v["clave"], "descripcion": v["descripcion"]} for n, v in VARILLAS.items()],
        "concreto": {k: CONCRETO[k] for k in ("clave", "descripcion", "unidad")},
        "cimbra": {k: CIMBRA[k] for k in ("clave", "descripcion", "unidad")},
        "desperdicio_concreto": DESPERDICIO_CONCRETO,
        "pendientes": [dict(p) for p in PENDIENTES],
    }
