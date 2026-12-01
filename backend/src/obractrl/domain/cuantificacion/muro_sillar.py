"""Muros de sillar como elemento de la biblioteca: el sillar amarillo de 19 cm (BAP-01010) y la cantera rosa de 20 cm (EJ-840, concepto PROPUESTO).

**Cantera rosa** (decisión del usuario 2026-11-22: «el muro de sillar y cantera rosa primero como elemento y después realizamos el artefacto»): el mismo
elemento con otra pieza y un concepto que el catálogo no trae. La pieza es la del catálogo PET-00014 «SILLAR ROSA 45X25X20» (45 de largo × 25 de alto ×
20 de espesor, a hilo; CATALOGO_DE_MATERIALES línea 287). El concepto es **nuevo y propuesto** (clave provisional ``EJ-840``, la siguiente libre tras EJ-830; regla F7), sin
destajo ni precio, a autorizar por Control de obra. **No se liga a EST-02080**: ese concepto del catálogo dice «sillar de cantera **gris**» de 20 cm (aunque lleve la pieza PET-00014 y el
destajo MOE-02015) y nadie ha confirmado que sea la cantera rosa; queda como pregunta abierta (CR1). Calcula piezas y mezcla por geometría (junta de 2 cm editable, desperdicio
del driver ``desperdicio_mamposteria``) y no tiene composición del catálogo contra la que conciliar. El artefacto vendrá después.

**Sillar amarillo** (decisión del usuario 2026-11-20: «realizar el elemento»).

El PR 195 dejó el material `sillar_amarillo` con su concepto sugerido BAP-01010 y el aviso `material_sin_elemento`. Este módulo construye el
elemento que lo paga, con el mismo patrón que `muro_tabique` (versionado por propuestas, conciliación contra el catálogo vigente, desglose y
tarjeta en la biblioteca) y las dos reglas de la decisión:

- **F7**: todo elemento nuevo tiene su concepto en el catálogo igual que una matriz. El concepto **ya existe**: BAP-01010 («Muro de 19 cm. de
  espesor, de sillar amarillo 19x25x45, asentado con mezcla cemento-arena 1:4, acabado aparente»), es una matriz del catálogo y cubre el
  elemento completo (pieza, mezcla y destajo). Por eso el elemento **se liga a ese concepto** y no propone un concepto nuevo ni inventa precios.
- **F6**: el desperdicio del elemento lo da el driver `desperdicio_mamposteria` (petición > obra > valor de partida). El tabique de 14 cm y sus
  aparejos **no** lo leen (su desperdicio va en el elemento, M-105).

Lo que sale del catálogo (verificado con `scripts/verificar_sillar_contra_csv.py`):

=====================  ==========================================================================  =================================
Dato                   Valor                                                                       Línea del CSV
=====================  ==========================================================================  =================================
Pieza                  PET-00008 «SILLAR 19X25X45 AMARILLO», 19 (espesor) × 25 (alto) × 45 cm       ANALISIS_DE_BASICOS_CONCEPTOS:501
Mezcla                 MEZ-07010 cemento-arena 1:4, 0.0292 m³ por m²                                 ANALISIS_DE_BASICOS_CONCEPTOS:502
Destajo                MOE-02016 «MO MURO DE SILLAR- HILO», por m²                                   ANALISIS_DE_BASICOS_CONCEPTOS:503
Catálogo por m²        9 pza de sillar                                                               ANALISIS_DE_BASICOS_CONCEPTOS:501
=====================  ==========================================================================  =================================

El sillar se coloca **a hilo** (soga): la cara de 45 × 25 cm queda a la vista y la pieza aporta sus 19 cm de espesor (el nombre del concepto
dice «muro de 19 cm»). Con eso el elemento calcula las piezas y la mezcla por **geometría**, igual que el tabique, y muestra la diferencia contra
lo que trae el catálogo (el catálogo no se edita: si hace falta se propone una nueva versión de BAP-01010 y solo Control de obra la autoriza).

Supuestos (el catálogo y la especificación no los traen; todos son editables y se muestran en la tarjeta):

- **Junta de 2 cm**: el catálogo no trae el espesor de la junta del sillar. Se usa la misma de 2 cm que el usuario confirmó para el tabique (Ola 3,
  lane 3C). Para cerrarla hace falta la junta real del sillar (pregunta abierta).
- **Desperdicio** de pieza y de mezcla: **un solo** porcentaje, el del driver `desperdicio_mamposteria` (5 % de partida; el driver sigue «por
  confirmar»). No se inventa un desperdicio propio del sillar.
- **Sin herramienta ni equipo** (el catálogo no trae insumos de esa clase) y sin precios: el destajo MOE-02016 es el del catálogo y el elemento no
  lo calcula.

Función pura, sin base de datos.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from obractrl.domain.cuantificacion.comparacion_con_catalogo import (
    FilaDeComposicion,
    comparar_con_concepto,
)
from obractrl.domain.cuantificacion.muro_tabique import CLAVE_MEZCLA, MEZCLA_COMPUESTA
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "CLAVE_DEL_DRIVER_DE_DESPERDICIO",
    "CLAVE_DEL_ELEMENTO",
    "CLAVE_DE_CANTERA_ROSA",
    "CLAVE_MEZCLA",
    "CLAVE_PIEZA",
    "CLAVE_PIEZA_DE_CANTERA",
    "DESPERDICIO_POR_DEFECTO_PCT",
    "ELEMENTOS_DE_SILLAR",
    "JUNTA_POR_DEFECTO_CM",
    "ElementoDeSillarNoEncontrado",
    "EntradaMuroDeSillar",
    "ErrorDeMuroDeSillar",
    "calcular_muro_de_sillar",
    "categorias_de_biblioteca",
    "claves_de_sillar",
    "concepto_nuevo_de",
    "definicion_de",
    "elemento_de_sillar",
    "propuestas_de_actualizacion_de_apu",
]

CLAVE_DEL_ELEMENTO = "BAP-01010"
CLAVE_PIEZA = "PET-00008"
CLAVE_DE_CANTERA_ROSA = "EJ-840"
"""Clave provisional del elemento y de su concepto propuesto (la siguiente libre tras EJ-830; la autoriza o renombra Control de obra)."""
CLAVE_PIEZA_DE_CANTERA = "PET-00014"
CLAVE_DEL_DRIVER_DE_DESPERDICIO = "desperdicio_mamposteria"
ESPESOR_CM = 19.0
ALTO_CM = 25.0
LARGO_CM = 45.0
JUNTA_POR_DEFECTO_CM = 2.0
DESPERDICIO_POR_DEFECTO_PCT = 5.0
"""Debe valer lo mismo que el valor de partida del driver `desperdicio_mamposteria` (una prueba lo comprueba)."""

_DESCRIPCIONES = {
    CLAVE_PIEZA: "SILLAR 19X25X45 AMARILLO", CLAVE_PIEZA_DE_CANTERA: "SILLAR ROSA 45X25X20", CLAVE_MEZCLA: "MEZCLA CEMENTO-ARENA 1:4",
}
_C = "ANALISIS_DE_BASICOS_CONCEPTOS"
_DESTAJO = ("MOE-02016", "MO MURO DE SILLAR- HILO", "m2")

_COMPOSICION_DEL_CATALOGO: tuple[tuple[str, float, bool, float | None, str], ...] = (
    (CLAVE_PIEZA, 9.0, False, 13.0, f"{_C}:501"),
    (CLAVE_MEZCLA, 0.0292, False, 2058.26, f"{_C}:502"),
    ("MOE-02016", 1.0, True, 190.0, f"{_C}:503"),
)
"""La composición real de BAP-01010: (insumo, cantidad por m², es mano de obra, costo, línea del CSV). Solo la mano de obra lleva costo aquí."""

_DESCRIPCION_DEL_CONCEPTO = (
    "Muro de 19 cm. de espesor, de sillar amarillo 19x25x45, asentado con mezcla cemento-arena 1:4, acabado aparente"
)
_FUENTE = (
    "BAP-01010 (CATALOGO_DE_MATRICES línea 91; composición en ANALISIS_DE_BASICOS_CONCEPTOS líneas 501 a 503); pieza PET-00008 (CATALOGO_DE_MATERIALES "
    "línea 285); destajo MOE-02016 (CATALOGO_DE_TRABAJOS línea 134). La junta de 2 cm y el desperdicio del driver son supuestos, no datos del catálogo."
)

ESPESOR_CANTERA_CM = 20.0
_DESCRIPCION_DE_CANTERA = "Muro de 20 cm. de espesor, de cantera rosa 45x25x20, asentado con mezcla cemento-arena 1:4"
_FUENTE_CANTERA = (
    "Pieza PET-00014 «SILLAR ROSA 45X25X20» (CATALOGO_DE_MATERIALES línea 287); mezcla MEZ-07010 (la del sillar y el tabique). El catálogo NO trae un concepto de cantera rosa: "
    "EST-02080 (ANALISIS_DE_BASICOS_CONCEPTOS líneas 817 a 819) se llama «sillar de cantera gris», con la pieza PET-00014 y el destajo MOE-02015, y no se confirmó que sea la "
    "cantera rosa. El concepto EJ-840 es nuevo y propuesto (regla F7); la junta de 2 cm y el desperdicio del driver son supuestos."
)
_PENDIENTES_CANTERA: tuple[tuple[str, str], ...] = (
    (
        "CR1",
        "¿EST-02080 («sillar de cantera gris» de 20 cm, que lleva la pieza PET-00014 «SILLAR ROSA 45X25X20» y el destajo MOE-02015) es la cantera rosa? Sin confirmar, el elemento "
        "NO se liga a EST-02080 y se paga con el concepto nuevo propuesto EJ-840; si se confirma, Control de obra puede ligarlo o proponer una versión de EST-02080.",
    ),
    (
        "CR2",
        "El concepto EJ-840 es propuesto (clave provisional, sin destajo ni precio): lo autoriza Control de obra (regla F7). El destajo lo define Costos (MOE-02015 es el de EST-02080, no se asigna).",
    ),
    (
        "CR3",
        "La junta de la cantera no viene en el catálogo: se calcula con 2 cm (la del tabique y el sillar) y es editable. Con 2 cm y 5 % el elemento da 8.3 pza y 0.0238 m³ por m²; "
        "no hay composición del catálogo contra la que conciliar (EST-02080 trae 9 pza y 0.0292 m³, pero no se confirmó que sea la cantera rosa).",
    ),
    (
        "CR4",
        "El desperdicio sale del driver «desperdicio_mamposteria» (5 % de partida, por confirmar), uno solo para pieza y mezcla; la cantera suele pedir más (corte y labrado): "
        "Control de obra lo ajusta por obra en el Paramétrico.",
    ),
    ("CR5", "El artefacto (la plantilla simple de barda por material que usa este elemento como driver) se construye después."),
)

_PENDIENTES: tuple[tuple[str, str], ...] = (
    (
        "S1",
        "La junta del sillar no viene en el catálogo: se calcula con 2 cm (la del tabique) y es editable. Con 2 cm y 5 % el elemento da 8.3 pza y "
        "0.0226 m³ por m² contra 9 pza y 0.0292 m³ del catálogo: la diferencia se muestra y el catálogo no se edita.",
    ),
    (
        "S2",
        "El desperdicio sale del driver «desperdicio_mamposteria» (5 % de partida, por confirmar); es uno solo para la pieza y la mezcla. Si el "
        "sillar necesita otro, Control de obra lo ajusta por obra en el Paramétrico.",
    ),
    (
        "S3",
        "BAP-01010 ya es una matriz del catálogo (regla F7): el elemento se liga a ese concepto y no propone un concepto nuevo. Si Costos quiere "
        "que el catálogo refleje el cálculo, propone una nueva versión de BAP-01010 («Confirmar cálculo → actualizar APU»).",
    ),
    ("S4", "El destajo MOE-02016 es el del catálogo: el elemento no lo calcula ni pone precio."),
)


class ErrorDeMuroDeSillar(ErrorDeCuantificacion):
    """Un parámetro del muro de sillar que no vale."""


class ElementoDeSillarNoEncontrado(ErrorDeMuroDeSillar):
    """No hay un elemento de sillar con esa clave."""


@dataclass(frozen=True, slots=True)
class ElementoDeSillar:
    clave: str
    nombre: str
    nombre_nominal: str
    espesor_cm: float
    alto_cm: float
    largo_cm: float
    concepto_clave: str
    concepto_descripcion: str
    destajo: tuple[str, str, str] | None
    pieza_clave: str = CLAVE_PIEZA
    nuevo: bool = False
    """El concepto es nuevo y propuesto (clave provisional, sin destajo ni precio): el catálogo no lo trae."""
    subcategoria: tuple[str, str, str] = ("sillar", "Muros de sillar", "MS")
    etiqueta_del_concepto: str = "Concepto del catálogo (matriz BAP-01010)"
    material: str = "sillar_amarillo"
    """El material de la plantilla de muro que este elemento paga (`muro_ubicacion.MATERIALES_DE_MURO`)."""
    composicion: tuple[tuple[str, float, bool, float | None, str], ...] = ()
    """La composición del concepto en el catálogo (vacía = no hay contra qué conciliar)."""
    aparejo_texto: str = ""
    fuente: str = ""
    pendientes: tuple[tuple[str, str], ...] = ()


_LISTA: tuple[ElementoDeSillar, ...] = (
    ElementoDeSillar(
        clave=CLAVE_DEL_ELEMENTO,
        nombre="Muro de sillar amarillo 19 cm, a hilo",
        nombre_nominal="Muro de sillar amarillo de 19 cm",
        espesor_cm=ESPESOR_CM,
        alto_cm=ALTO_CM,
        largo_cm=LARGO_CM,
        concepto_clave=CLAVE_DEL_ELEMENTO,
        concepto_descripcion=_DESCRIPCION_DEL_CONCEPTO,
        destajo=_DESTAJO,
        composicion=_COMPOSICION_DEL_CATALOGO,
        aparejo_texto=(
            "colocada a hilo: la cara de 45 × 25 cm queda a la vista y tendida; el espesor del muro es el de la pieza, 19 cm. Las hiladas se traban "
            "a media pieza."
        ),
        fuente=_FUENTE,
        pendientes=_PENDIENTES,
    ),
    ElementoDeSillar(
        clave=CLAVE_DE_CANTERA_ROSA,
        nombre="Muro de cantera rosa 20 cm, a hilo",
        nombre_nominal="Muro de cantera rosa de 20 cm",
        espesor_cm=ESPESOR_CANTERA_CM,
        alto_cm=ALTO_CM,
        largo_cm=LARGO_CM,
        concepto_clave=CLAVE_DE_CANTERA_ROSA,
        concepto_descripcion=_DESCRIPCION_DE_CANTERA,
        destajo=None,
        pieza_clave=CLAVE_PIEZA_DE_CANTERA,
        nuevo=True,
        subcategoria=("cantera_rosa", "Muros de cantera rosa", "MR"),
        etiqueta_del_concepto="Concepto nuevo propuesto (clave provisional EJ-840)",
        material="cantera_rosa",
        composicion=(),
        aparejo_texto=(
            "colocada a hilo: la cara de 45 × 25 cm queda a la vista y tendida; el espesor del muro es el de la pieza, 20 cm. Las hiladas se traban "
            "a media pieza."
        ),
        fuente=_FUENTE_CANTERA,
        pendientes=_PENDIENTES_CANTERA,
    ),
)

ELEMENTOS_DE_SILLAR: dict[str, ElementoDeSillar] = {e.clave: e for e in _LISTA}


def claves_de_sillar() -> tuple[str, ...]:
    return tuple(ELEMENTOS_DE_SILLAR)


def elemento_de_sillar(clave: str) -> ElementoDeSillar:
    e = ELEMENTOS_DE_SILLAR.get(clave.strip().upper())
    if e is None:
        raise ElementoDeSillarNoEncontrado(f"No hay un elemento de sillar {clave}.")
    return e


# --- Biblioteca ------------------------------------------------------------------------------------------------------------


def categorias_de_biblioteca() -> tuple[dict[str, Any], ...]:
    """Lo que el elemento agrega a la biblioteca: Muros › Muros de sillar y Muros › Muros de cantera rosa (se unen a la categoría «Muros» del tabique)."""
    subcategorias = []
    for clave_sub, nombre_sub, prefijo in dict.fromkeys(e.subcategoria for e in _LISTA):
        elementos = tuple(
            {
                "clave": e.clave,
                "nombre": e.nombre,
                "tipo": "sillar",
                "se_mide_por": "m²",
                "concepto": {"clave": e.concepto_clave, "descripcion": e.concepto_descripcion, "unidad": "m2"},
            }
            for e in _LISTA
            if e.subcategoria[0] == clave_sub
        )
        subcategorias.append({"clave": clave_sub, "nombre": nombre_sub, "prefijo": prefijo, "elementos": elementos})
    return ({"clave": "muros", "nombre": "Muros", "prefijo": "MT", "subcategorias": tuple(subcategorias)},)


# --- Cálculo -----------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class EntradaMuroDeSillar:
    """Lo que se captura. `cantidad` son m² de muro ya sin huecos; el desperdicio ya viene resuelto (petición > obra > valor de partida)."""

    cantidad: float = 1.0
    junta_cm: float = JUNTA_POR_DEFECTO_CM
    desperdicio_pct: float = DESPERDICIO_POR_DEFECTO_PCT


def _validar(i: EntradaMuroDeSillar) -> None:
    if not (0 < i.cantidad <= 1_000_000):
        raise ErrorDeMuroDeSillar("La cantidad debe ser mayor que cero (m² del muro, ya sin huecos).")
    if not (0 <= i.junta_cm <= 10):
        raise ErrorDeMuroDeSillar("La junta va en centímetros, entre 0 y 10.")
    if not (0 <= i.desperdicio_pct <= 100):
        raise ErrorDeMuroDeSillar("El desperdicio va en por ciento, entre 0 y 100.")


def _geometria(e: ElementoDeSillar, i: EntradaMuroDeSillar) -> dict[str, Any]:
    espesor, alto, largo, j = e.espesor_cm / 100, e.alto_cm / 100, e.largo_cm / 100, i.junta_cm / 100
    volumen_de_pieza = espesor * alto * largo
    netas = 1 / ((largo + j) * (alto + j))
    mezcla_neta = max(0.0, espesor - netas * volumen_de_pieza)
    return {
        "netas": netas,
        "mezcla_neta": mezcla_neta,
        "hilada_cm": round((alto + j) * 100, 6),
        "piezas_por_hilada": 1 / (largo + j),
        "hiladas": [
            {
                "peso": 1.0,
                "espesor_cm": round(espesor * 100, 4),
                "filas": [
                    {
                        "orientacion": "hilo",
                        "etiqueta": "a hilo",
                        "visible_cm": round(largo * 100, 4),
                        "alto_cm": round(alto * 100, 4),
                        "espesor_cm": round(espesor * 100, 4),
                        "piezas_netas_m2": netas,
                    }
                ],
            }
        ],
    }


def _conciliar(e: ElementoDeSillar, piezas: float, mezcla: float) -> list[dict[str, Any]]:
    if not e.composicion:
        return []
    composicion = [
        FilaDeComposicion(
            clave=clave, cantidad=cantidad, descripcion=_DESCRIPCIONES.get(clave) or (e.destajo[1] if e.destajo else clave),
            unidad=("pza" if clave == e.pieza_clave else "m3" if clave == CLAVE_MEZCLA else "m2"),
            es_mano_de_obra=es_mo, costo=costo if es_mo else None,
        )
        for clave, cantidad, es_mo, costo, _ in e.composicion
    ]
    comparado = comparar_con_concepto({e.pieza_clave: piezas, CLAVE_MEZCLA: mezcla}, composicion, descripciones=_DESCRIPCIONES)
    return [
        {
            "concepto": {"clave": e.concepto_clave, "descripcion": e.concepto_descripcion, "unidad": "m2"},
            "sobre": "por m² de muro",
            "filas": comparado["filas"],
            "mano_de_obra": comparado["mano_de_obra"],
            "resumen": comparado["resumen"],
            "coincide": comparado["coincide"],
            "fuente_de_las_filas": [linea for *_, linea in e.composicion],
            "avisos": [],
        }
    ]


def calcular_muro_de_sillar(clave: str, i: EntradaMuroDeSillar | None = None) -> dict[str, Any]:
    """Piezas y mezcla por m², el concepto, el contraste con el catálogo y los totales de `cantidad`."""
    e = elemento_de_sillar(clave)
    entrada = i or EntradaMuroDeSillar()
    _validar(entrada)
    g = _geometria(e, entrada)
    desperdicio = entrada.desperdicio_pct / 100
    piezas = g["netas"] * (1 + desperdicio)
    mezcla = g["mezcla_neta"] * (1 + desperdicio)
    cantidad = entrada.cantidad
    total_mezcla = mezcla * cantidad
    insumos = [
        {
            "parte": "sillar", "clave": e.pieza_clave, "descripcion": _DESCRIPCIONES[e.pieza_clave], "unidad": "pza",
            "por_unidad": piezas, "total": piezas * cantidad, "a_comprar": float(math.ceil(piezas * cantidad - 1e-9)),
        },
        {
            "parte": "mezcla", "clave": CLAVE_MEZCLA, "descripcion": _DESCRIPCIONES[CLAVE_MEZCLA], "unidad": "m3",
            "por_unidad": mezcla, "total": total_mezcla, "a_comprar": None,
        },
    ]
    compuesta = [
        {"clave": k, "descripcion": d, "unidad": u, "por_m3": q, "total": q * total_mezcla, "linea": linea}
        for k, d, u, q, linea in MEZCLA_COMPUESTA
    ]
    conciliacion = _conciliar(e, piezas, mezcla)
    avisos = []
    medida = f"{e.espesor_cm:g}×{e.alto_cm:g}×{e.largo_cm:g}"
    if conciliacion and not all(f["marca"] == "=" for f in conciliacion[0]["filas"]):
        avisos.append(
            f"El catálogo trae {e.composicion[0][1]:g} pza y {e.composicion[1][1]:g} m³ por m²; con la pieza {medida}, junta de "
            f"{entrada.junta_cm:g} cm y {entrada.desperdicio_pct:g} % el cálculo da {piezas:.2f} pza y {mezcla:.4f} m³. La diferencia está en la "
            "conciliación: el catálogo no se edita."
        )
    if e.nuevo:
        avisos.append(
            f"{e.concepto_clave} es un concepto nuevo propuesto (clave provisional, sin destajo ni precio): el catálogo no trae un concepto de cantera rosa "
            "y no hay composición con la que conciliar; lo autoriza Control de obra."
        )
    return {
        "clave": e.clave,
        "nombre": e.nombre,
        "medida": "m2",
        "unidad": "m²",
        "cantidad": cantidad,
        "nivel": None,
        "concepto": {
            "clave": e.concepto_clave,
            "descripcion": e.concepto_descripcion,
            "unidad": "m2",
            "etiqueta": e.etiqueta_del_concepto,
            "estado": "propuesto" if e.nuevo else "catalogo",
            "clave_provisional": e.nuevo,
            "nivel_desde": None,
        },
        "pieza": {"insumo": e.pieza_clave, "ancho_cm": e.espesor_cm, "alto_cm": e.alto_cm, "largo_cm": e.largo_cm},
        "parametros": {
            "junta_cm": entrada.junta_cm,
            "junta_entre_hileras_cm": None,
            "desperdicio_de_pieza_pct": entrada.desperdicio_pct,
            "desperdicio_de_mezcla_pct": entrada.desperdicio_pct,
            "cama_cm": None,
            "tipo_de_sardinel": None,
            "nivel_desde_3er_nivel": None,
        },
        "geometria": {
            "espesor_real_cm": e.espesor_cm,
            "espesor_minimo_cm": e.espesor_cm,
            "espesor_medio_cm": e.espesor_cm,
            "hilada_promedio_cm": g["hilada_cm"],
            "piezas_por_hilada": g["piezas_por_hilada"],
            "hiladas": g["hiladas"],
        },
        "piezas": {"netas_por_unidad": g["netas"], "por_unidad": piezas, "total": piezas * cantidad, "a_comprar": math.ceil(piezas * cantidad - 1e-9)},
        "mezcla": {"neta_por_unidad": g["mezcla_neta"], "por_unidad": mezcla, "total_m3": total_mezcla},
        "insumos": insumos,
        "mezcla_compuesta": compuesta,
        "mano_de_obra": (
            {
                "estado": "destajo_del_catalogo",
                "destajo": {"clave": e.destajo[0], "descripcion": e.destajo[1], "unidad": e.destajo[2]},
                "cantidad": cantidad,
                "nota": "El destajo es el del catálogo y se paga por m² con el concepto; el elemento no lo calcula ni pone precio.",
            }
            if e.destajo
            else {
                "estado": "sin_destajo", "destajo": None, "cantidad": cantidad,
                "nota": "Concepto nuevo propuesto: sin destajo (pendiente de definir por Costos) y sin precio.",
            }
        ),
        "herramienta": [],
        "conciliacion": conciliacion,
        "avisos": avisos,
    }


# --- Definición ---------------------------------------------------------------------------------------------------------------


def definicion_de(clave: str) -> dict[str, Any]:
    """La ficha del elemento: sus parámetros por defecto, el aparejo, el concepto que lo paga y los pendientes."""
    e = elemento_de_sillar(clave)
    g = _geometria(e, EntradaMuroDeSillar())
    return {
        "clave": e.clave,
        "nombre": e.nombre,
        "nombre_nominal": e.nombre_nominal,
        "tipo": "sillar",
        "medida": "m2",
        "se_mide_por": "m²",
        "categoria": {"clave": "muros", "nombre": "Muros"},
        "subcategoria": {"clave": e.subcategoria[0], "nombre": e.subcategoria[1]},
        "espesor_nominal_cm": int(e.espesor_cm),
        "espesor_real_cm": e.espesor_cm,
        "aparejo": "a hilo (soga)",
        "aparejo_largo": "A hilo: la cara de 45 × 25 cm queda a la vista, tendida",
        "aparejo_texto": e.aparejo_texto,
        "planta_nota": f"Planta de la hilada: una pieza a hilo de {e.espesor_cm:g} cm de espesor.",
        "pieza": {"insumo": e.pieza_clave, "ancho_cm": e.espesor_cm, "alto_cm": e.alto_cm, "largo_cm": e.largo_cm},
        "mezcla": CLAVE_MEZCLA,
        "parametros_por_defecto": {
            "junta_cm": JUNTA_POR_DEFECTO_CM,
            "junta_entre_hileras_cm": None,
            "desperdicio_de_pieza_pct": DESPERDICIO_POR_DEFECTO_PCT,
            "desperdicio_de_mezcla_pct": DESPERDICIO_POR_DEFECTO_PCT,
            "cama_cm": None,
            "tipo_de_sardinel": None,
            "nivel_desde_3er_nivel": None,
        },
        "tipos_de_sardinel": [],
        "hiladas": [{"peso": 1.0, "filas": ["hilo"]}],
        "conceptos": [
            {
                "clave": e.concepto_clave,
                "etiqueta": e.etiqueta_del_concepto,
                "descripcion": e.concepto_descripcion,
                "unidad": "m2",
                "estado": "propuesto" if e.nuevo else "catalogo",
                "clave_provisional": e.nuevo,
                "en_catalogo": not e.nuevo,
                "destajo": {"clave": e.destajo[0], "descripcion": e.destajo[1], "unidad": e.destajo[2]} if e.destajo else None,
                "nivel_desde": None,
            }
        ],
        "driver_de_desperdicio": CLAVE_DEL_DRIVER_DE_DESPERDICIO,
        "piezas_por_unidad_de_partida": g["netas"] * (1 + DESPERDICIO_POR_DEFECTO_PCT / 100),
        "fuente": e.fuente,
        "avisos_de_catalogo": [],
        "pendientes": [{"clave": k, "texto": t} for k, t in e.pendientes],
    }


# --- Propuestas de versión de concepto ---------------------------------------------------------------------------------------------


def concepto_nuevo_de(clave: str) -> dict[str, Any]:
    """El concepto nuevo propuesto de la cantera rosa (clave provisional, sin destajo ni precio). El sillar amarillo **no** lo necesita: BAP-01010 ya es una
    matriz del catálogo y cubre el elemento (regla F7)."""
    e = elemento_de_sillar(clave)
    if not e.nuevo:
        raise ErrorDeMuroDeSillar(f"{e.clave} ya está en el catálogo (matriz {e.concepto_clave}): no hace falta un concepto nuevo.")
    r = calcular_muro_de_sillar(e.clave)
    insumos = {x["clave"]: round(x["por_unidad"], 6) for x in r["insumos"]}
    return {
        "elemento_clave": e.clave,
        "concepto_clave": e.concepto_clave,
        "clase": "concepto_nuevo",
        "resumen": f"Concepto nuevo {e.concepto_clave} (clave provisional): {e.nombre_nominal}, por m², sin destajo ni precio",
        "detalle": {
            "descripcion": e.concepto_descripcion,
            "unidad": "m2",
            "clave_provisional": True,
            "insumos": insumos,
            "motivos": [
                "El catálogo no trae un concepto de cantera rosa (EST-02080 es «sillar de cantera gris» y no se confirmó que sea la rosa): queda como concepto nuevo propuesto, "
                "pendiente de autorizar por Control de obra (regla F7).",
                "Sin destajo: pendiente de definir por Costos (MOE-02015 es el de EST-02080 y no se asigna). Sin precio.",
            ],
            "cambios": [],
        },
    }


def propuestas_de_actualizacion_de_apu(calculo: Mapping[str, Any]) -> list[dict[str, Any]]:
    """«Confirmar cálculo → actualizar APU»: una nueva versión propuesta de BAP-01010 cuando algún insumo difiere del cálculo (marca ≈ o ≠).
    Los coeficientes `antes` son los del catálogo; el catálogo no se edita. Sin cambios, no hay propuesta."""
    propuestas: list[dict[str, Any]] = []
    clave = str(calculo["clave"])
    params = calculo["parametros"]
    for bloque in calculo["conciliacion"]:
        cambios = [
            {"insumo": f["clave"], "unidad": f["unidad"], "antes": float(f["catalogo"]), "despues": round(float(f["elemento"]), 6)}
            for f in bloque["filas"]
            if f["marca"] in ("≈", "≠") and f["catalogo"] is not None and f["elemento"] is not None
        ]
        if not cambios:
            continue
        concepto = bloque["concepto"]["clave"]
        propuestas.append(
            {
                "elemento_clave": clave,
                "concepto_clave": concepto,
                "clase": "version_de_concepto",
                "resumen": f"Nueva versión de {concepto}: " + "; ".join(f"{c['insumo']} {c['antes']:g} → {c['despues']:g}" for c in cambios),
                "detalle": {
                    "cambios": cambios,
                    "motivos": [
                        f"Confirmar cálculo → actualizar APU: los coeficientes del cálculo con la pieza {calculo['pieza']['ancho_cm']:g}×{calculo['pieza']['alto_cm']:g}×{calculo['pieza']['largo_cm']:g}, "
                        f"junta de {params['junta_cm']:g} cm y {params['desperdicio_de_pieza_pct']:g} % de desperdicio (driver desperdicio_mamposteria).",
                        "La junta del sillar no viene en el catálogo (supuesto de 2 cm, editable): Control de obra decide si autoriza la versión.",
                    ],
                    "hasta_m": None,
                },
            }
        )
    return propuestas

