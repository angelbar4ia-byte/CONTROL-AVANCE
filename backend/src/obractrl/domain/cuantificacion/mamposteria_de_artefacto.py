"""La mampostería del artefacto: el muro de sillar y de cantera rosa como pieza reutilizable de la plantilla de muro.

Decisión del usuario (2026-11-22): «el muro de sillar y cantera rosa primero como elemento y después realizamos el artefacto; los paramétricos
utilizan los artefactos para los drivers». Los **elementos** (`muro_sillar`: BAP-01010 y EJ-840) ya calculan piezas y mezcla por geometría. El
**artefacto** es la plantilla de muro (`muro_plantilla`): aquí se le da la mampostería como **parámetros propios** y el artefacto es quien lee los
drivers, en vez de que cada pantalla o cálculo suelto tenga su junta y su desperdicio.

Lo que fija el artefacto (parámetros de la mampostería de una plantilla):

=====================  =================================================================================================================
Parámetro              De dónde sale
=====================  =================================================================================================================
Tipo de mampostería    El **material** de la plantilla (`sillar_amarillo` → BAP-01010, `cantera_rosa` → EJ-840) o el elemento de muro que
                       la plantilla lleva puesto a mano. Block hueco no tiene concepto: **bloquea** y no se calcula (no se inventa uno).
Espesor                El de la pieza del material (19 y 20 cm). No se edita: es la pieza del catálogo.
Junta                  **Propia del artefacto** (`junta_cm` del elemento de muro de la plantilla); sin ella, 2 cm (el supuesto del elemento).
Desperdicio            **Driver** `desperdicio_mamposteria` (petición > obra > valor de partida). El artefacto lo **consume**; no guarda un valor
                       suelto: cambiarlo es una propuesta de driver que solo autoriza Control de obra (migración 0141).
Mortero                La mezcla del elemento (MEZ-07010, cemento-arena 1:4). Fija: elegir otro mortero es una pregunta abierta.
=====================  =================================================================================================================

**Sin cambiar números**: con la junta y el desperdicio de siempre el artefacto da **exactamente** lo que el elemento (`calcular_muro_de_sillar`);
es el mismo cálculo, no una copia. Una prueba de regresión compara las dos salidas campo por campo. Función pura, sin base de datos.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any

from obractrl.domain.cuantificacion.muro_sillar import (
    CLAVE_DEL_DRIVER_DE_DESPERDICIO,
    CLAVE_MEZCLA,
    DESPERDICIO_POR_DEFECTO_PCT,
    ELEMENTOS_DE_SILLAR,
    JUNTA_POR_DEFECTO_CM,
    EntradaMuroDeSillar,
    ErrorDeMuroDeSillar,
    calcular_muro_de_sillar,
)
from obractrl.domain.cuantificacion.muro_ubicacion import (
    MATERIALES_DE_MURO,
    material_valido,
)

__all__ = [
    "JUNTA_MAXIMA_CM",
    "ErrorDeMamposteriaDelArtefacto",
    "calcular_mamposteria_del_artefacto",
    "elemento_de_mamposteria",
    "junta_del_artefacto",
]

JUNTA_MAXIMA_CM = 10.0


class ErrorDeMamposteriaDelArtefacto(ErrorDeMuroDeSillar):
    """La mampostería del artefacto no se puede calcular o un parámetro no vale."""


def junta_del_artefacto(valor: Any) -> Decimal | None:
    """La junta propia de la plantilla, ya revisada (cm, de 0 a 10); `None` = sin junta propia (vale la del elemento)."""
    if valor is None or valor == "":
        return None
    try:
        junta = Decimal(str(valor))
    except InvalidOperation as e:
        raise ErrorDeMamposteriaDelArtefacto("La junta va en centímetros: debe ser un número.") from e
    if not junta.is_finite() or not (0 <= junta <= Decimal(str(JUNTA_MAXIMA_CM))):
        raise ErrorDeMamposteriaDelArtefacto(f"La junta va en centímetros, entre 0 y {JUNTA_MAXIMA_CM:g}.")
    return junta


def elemento_de_mamposteria(material: str, elemento_ref: str | None = None) -> str:
    """La clave del elemento que paga la mampostería: el muro que la plantilla lleva a mano o el del material.

    Solo el sillar amarillo y la cantera rosa se calculan en el artefacto. El tabique rojo tiene su propio elemento con sus parámetros (aparejo,
    junta entre hileras, desperdicios por pieza y mezcla) y el block hueco no tiene concepto: bloquea."""
    datos = MATERIALES_DE_MURO[material_valido(material)]
    clave = (elemento_ref or datos["elemento"] or "").strip().upper()
    if not clave:
        raise ErrorDeMamposteriaDelArtefacto(
            f"{datos['nombre']} no tiene concepto en el catálogo (por capturar): la mampostería queda sin concepto y no se calcula."
        )
    if clave not in ELEMENTOS_DE_SILLAR:
        raise ErrorDeMamposteriaDelArtefacto(
            f"El artefacto calcula la mampostería de sillar amarillo y de cantera rosa; {datos['nombre']} ({clave}) se calcula con su propio elemento de la biblioteca."
        )
    return clave


def calcular_mamposteria_del_artefacto(
    material: str,
    *,
    cantidad: float = 1.0,
    desperdicio_pct: float = DESPERDICIO_POR_DEFECTO_PCT,
    junta_cm: Decimal | float | None = None,
    elemento_ref: str | None = None,
    parametros_del_elemento: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """El cálculo del elemento de sillar con los parámetros del artefacto, más el bloque `artefacto` que dice de dónde salió cada uno.

    `desperdicio_pct` ya viene resuelto por el driver (petición > obra > valor de partida). La junta es la del artefacto (`junta_cm`, o la del
    elemento de muro de la plantilla en `parametros_del_elemento['junta_cm']`) y, sin ella, la de siempre (2 cm)."""
    clave = elemento_de_mamposteria(material, elemento_ref)
    propia = junta_del_artefacto(junta_cm if junta_cm is not None else (parametros_del_elemento or {}).get("junta_cm"))
    junta = float(propia) if propia is not None else JUNTA_POR_DEFECTO_CM
    calculo = calcular_muro_de_sillar(clave, EntradaMuroDeSillar(cantidad=cantidad, junta_cm=junta, desperdicio_pct=desperdicio_pct))
    elemento = ELEMENTOS_DE_SILLAR[clave]
    avisos = list(calculo["avisos"])
    if elemento.material != material:
        avisos.append(
            f"La plantilla es de {MATERIALES_DE_MURO[material]['nombre']} pero lleva el muro {clave} ({MATERIALES_DE_MURO[elemento.material]['nombre']}): "
            "se calcula con el muro de la plantilla."
        )
    calculo["avisos"] = avisos
    calculo["artefacto"] = {
        "material": material,
        "elemento": clave,
        "espesor_cm": elemento.espesor_cm,
        "junta_cm": junta,
        "junta_fuente": "artefacto" if propia is not None else "defecto",
        "driver_de_desperdicio": CLAVE_DEL_DRIVER_DE_DESPERDICIO,
        "desperdicio_pct": desperdicio_pct,
        "mortero": CLAVE_MEZCLA,
        "concepto": elemento.concepto_clave,
        "concepto_propuesto": elemento.nuevo,
    }
    return calculo
