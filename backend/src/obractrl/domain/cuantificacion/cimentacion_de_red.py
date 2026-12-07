"""La cimentación como red por nodos en su nivel (fase 2.5 del reordenamiento del Cuantificador, modelo D-659 §10 y §11).

La cimentación (nivel de obra de tipo `cimentacion`, número 0) se traza igual que los muros: tramos de dos vértices con nodos compartidos. **No hay otra red**: se reutiliza
`red_de_muros.py` (quién pasa y quién llega en un nodo, recorte a ejes, la esquina se cuenta una vez); este módulo solo añade lo propio de la cimentación y es función pura:

- **El tipo del tramo** (`TIPOS`): cimiento de mampostería, zapata corrida, cadena de desplante, contratrabe o muro de concreto, con la clave del elemento de la biblioteca de la que sale su
  concepto. El tipo no escribe cantidades: las escribe la función de aportes desde los elementos que cuelgan del trazo del tramo.
- **La altura vertical** (`altura_de_cimentacion`, `corona_de_cimentacion`): la altura de un elemento de cimentación va de su cota de DESPLANTE al piso de planta baja (cota del nivel de
  arriba), no al piso de la zona. La cota de desplante por omisión es la del nivel 0.
- **La copia de la red de planta baja** (`plan_de_copia`): los nodos y tramos de la red del nivel 1 pasan a la hoja de cimentación con la misma geometría en METROS (si las dos hojas tienen
  escalas distintas, las coordenadas se reescalan). Desde entonces cada red se edita por separado.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import uuid4

from obractrl.domain.cuantificacion.cimiento import (
    CLAVE_DE_CIMIENTO,
    CLAVE_DE_LA_CADENA_DE_DESPLANTE,
    CONCEPTO_DE_CIMIENTO,
    PERALTE_DE_LA_CADENA_DE_DESPLANTE_M,
)
from obractrl.domain.cuantificacion.muro_de_concreto import CLAVE_DE_MURO_DE_CONCRETO
from obractrl.domain.cuantificacion.red_de_muros import ErrorDeRedDeMuros, RedDeMuros
from obractrl.domain.cuantificacion.zapata_corrida import (
    CLAVE_DE_ZAPATA_CORRIDA,
    CONCEPTO_DE_ZAPATA_CORRIDA,
)

__all__ = [
    "TIPOS",
    "TIPO_POR_OMISION",
    "ErrorDeCimentacion",
    "PlanDeCopia",
    "TipoDeCimentacion",
    "altura_de_cimentacion",
    "concepto_del_tipo",
    "corona_de_cimentacion",
    "plan_de_copia",
    "tipo_de_cimentacion",
]


class ErrorDeCimentacion(ErrorDeRedDeMuros):
    """Un tipo, un nivel o una copia que la cimentación no admite."""


@dataclass(frozen=True, slots=True)
class TipoDeCimentacion:
    tipo: str
    nombre: str
    elemento_clave: str | None
    """La clave del elemento de la biblioteca (el concepto sale de él). `None` en la contratrabe: se elige la sección (CT1-15x25…)."""
    concepto: dict[str, Any] | None
    """El concepto con que se paga, tomado del elemento; `None` si el elemento aún no lo trae."""
    escribe: bool
    """¿Hay hoy un elemento de zona que escriba su cantidad (cimiento, zapata corrida, muro de concreto)? Cadena de desplante y contratrabe quedan tipadas, sin cantidad por ahora."""


TIPOS: dict[str, TipoDeCimentacion] = {
    "cimiento_mamposteria": TipoDeCimentacion("cimiento_mamposteria", "Cimiento de mampostería", CLAVE_DE_CIMIENTO, CONCEPTO_DE_CIMIENTO, True),
    "zapata_corrida": TipoDeCimentacion("zapata_corrida", "Zapata corrida", CLAVE_DE_ZAPATA_CORRIDA, CONCEPTO_DE_ZAPATA_CORRIDA, True),
    "cadena_desplante": TipoDeCimentacion("cadena_desplante", "Cadena de desplante", CLAVE_DE_LA_CADENA_DE_DESPLANTE, None, False),
    "contratrabe": TipoDeCimentacion("contratrabe", "Contratrabe", None, None, False),
    "muro_concreto": TipoDeCimentacion("muro_concreto", "Muro de cimentación de concreto", CLAVE_DE_MURO_DE_CONCRETO, None, True),
}
TIPO_POR_OMISION = "cimiento_mamposteria"
"""El tipo con que nace un tramo copiado de planta baja: el muro de cimentación de mampostería, el más común en vivienda en serie."""


def tipo_de_cimentacion(tipo: str) -> TipoDeCimentacion:
    t = TIPOS.get(tipo)
    if t is None:
        raise ErrorDeCimentacion(f"«{tipo}» no es un tipo de cimentación: {', '.join(TIPOS)}.")
    return t


def concepto_del_tipo(tipo: str, elemento_clave: str | None) -> dict[str, Any] | None:
    """El concepto del tramo, tomado del elemento: el del tipo, o el de colado y cimbra por ml de la contratrabe elegida (clave provisional)."""
    t = tipo_de_cimentacion(tipo)
    if t.tipo == "contratrabe" and elemento_clave:
        from obractrl.domain.cuantificacion.colado_por_ml import (
            clave_provisional_de_colado,
        )

        clave = clave_provisional_de_colado(elemento_clave)
        return {"clave": clave, "descripcion": f"Colado y cimbra por ml de {elemento_clave}", "unidad": "ml", "estado": "propuesto", "provisional": True} if clave else None
    return t.concepto


def corona_de_cimentacion(cota_piso_de_planta_baja_m: float) -> float:
    """La corona por omisión de un muro de cimentación: el arranque de la cadena de desplante, el piso de PLANTA BAJA menos el peralte de la cadena."""
    return round(cota_piso_de_planta_baja_m - PERALTE_DE_LA_CADENA_DE_DESPLANTE_M, 6)


def altura_de_cimentacion(cota_desplante_m: float, cota_piso_de_planta_baja_m: float, *, corona_m: float | None = None) -> float:
    """La altura del muro de cimentación: de su cota de desplante a su corona (la tecleada o, sin ella, el arranque de la cadena bajo el piso de planta baja)."""
    corona = corona_m if corona_m is not None else corona_de_cimentacion(cota_piso_de_planta_baja_m)
    altura = round(corona - cota_desplante_m, 6)
    if altura <= 0:
        raise ErrorDeCimentacion(f"La corona ({corona:g} m) debe quedar arriba del desplante ({cota_desplante_m:g} m).")
    return altura


@dataclass(frozen=True, slots=True)
class PlanDeCopia:
    nodos: list[dict[str, Any]]
    """`{id, x, y}` con ids NUEVOS, en coordenadas de la hoja destino."""
    tramos: list[dict[str, Any]]
    """`{origen_id, trazo_id, nodo_ini_id, nodo_fin_id, grosor_m, wkt}` con ids nuevos de trazo y de nodo, en el orden en que se trazaron."""


def plan_de_copia(red: RedDeMuros, *, escala_origen: float, escala_destino: float) -> PlanDeCopia:
    """Cómo se copia la red de una hoja a otra: mismos nodos y mismos tramos (ids nuevos), la misma geometría en metros.

    `escala_*` son metros por unidad de plano de cada hoja. Los recortes NO se copian: se recalculan sobre la red nueva con las reglas del dominio.
    """
    if not (math.isfinite(escala_origen) and math.isfinite(escala_destino)) or escala_origen <= 0 or escala_destino <= 0:
        raise ErrorDeCimentacion("Las dos hojas necesitan una escala válida para copiar la red.")
    if not red.tramos:
        raise ErrorDeCimentacion("La red de planta baja no tiene tramos que copiar.")
    k = escala_origen / escala_destino
    ids_nodo = {n: str(uuid4()) for n in red.nodos}
    nodos = [{"id": ids_nodo[n.id], "x": n.x * k, "y": n.y * k} for n in red.nodos.values()]
    tramos = []
    for t in sorted(red.tramos.values(), key=lambda t: t.orden):
        a, b = red.nodos[t.nodo_ini], red.nodos[t.nodo_fin]
        tramos.append(
            {
                "origen_id": t.id, "trazo_id": str(uuid4()), "nodo_ini_id": ids_nodo[t.nodo_ini], "nodo_fin_id": ids_nodo[t.nodo_fin], "grosor_m": Decimal(t.grosor_m),
                "wkt": f"LINESTRING({a.x * k!r} {a.y * k!r}, {b.x * k!r} {b.y * k!r})",
            }
        )
    return PlanDeCopia(nodos, tramos)
