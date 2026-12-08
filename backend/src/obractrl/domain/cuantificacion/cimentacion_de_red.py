"""La cimentación como red por nodos en su nivel (fase 2.5 del reordenamiento del Cuantificador, modelo D-659 §10 y §11).

Las obras llevan LOSA DE CIMENTACIÓN (losa de concreto armado colada sobre el terreno en toda la planta) con CONTRATRABES (trabes que cuelgan hacia abajo) bajo los muros; los muros
de planta baja desplantan directo sobre la losa (sin cimiento, sin cadena de desplante, sin muro de cimentación). El nivel 0 tiene así su losa (`losa_zona` de una hoja del nivel 0) y su
RED: tramos de dos vértices con nodos compartidos que siguen los ejes de los muros de PB y son contratrabes. Los otros tipos quedan para obras con cimiento corrido.

**No hay otra red**: se reutiliza `red_de_muros.py` (quién pasa y quién llega en un nodo, recorte a ejes, la esquina se cuenta una vez); este módulo solo añade lo propio de la cimentación y
es función pura:

- **El tipo del tramo** (`TIPOS`): contratrabe (por omisión), cimiento de mampostería, zapata corrida, cadena de desplante o muro de concreto, con la clave del elemento de la biblioteca de la
  que sale su concepto y su sección (la contratrabe: categoría «contratrabes», subcategoría «cimentacion»; su colado y cimbra por ml y su acero se calculan con `colado_por_ml` y
  `elementos_lineales`, sin duplicar). Dar tipo CREA el elemento y su cantidad la escribe la función de aportes.
- **Las cotas** (`cotas_de_contratrabe`): el lecho inferior de la contratrabe es la cota de DESPLANTE (nivel 0); el superior es la cara superior de la losa de cimentación, de donde
  arranca el muro de PB. `corona_de_cimentacion`: con losa, un muro de cimentación llega al lecho inferior de la losa; sin ella, a la cadena de desplante (piso de PB − 0.20).
- **La altura vertical** (`altura_de_cimentacion`): de la cota de DESPLANTE a la corona.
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
    CONCEPTO_DE_CIMIENTO,
    PERALTE_DE_LA_CADENA_DE_DESPLANTE_M,
)
from obractrl.domain.cuantificacion.elementos_lineales import elemento_estructural
from obractrl.domain.cuantificacion.muro_de_concreto import CLAVE_DE_MURO_DE_CONCRETO
from obractrl.domain.cuantificacion.red_de_muros import ErrorDeRedDeMuros, RedDeMuros
from obractrl.domain.cuantificacion.zapata_corrida import (
    CLAVE_DE_ZAPATA_CORRIDA,
    CONCEPTO_DE_ZAPATA_CORRIDA,
)

__all__ = [
    "CLAVE_DE_CADENA_APARENTE",
    "CLAVE_DE_CADENA_DE_DESPLANTE_LISA",
    "CLAVE_DE_CONTRATRABE_POR_OMISION",
    "TIPOS",
    "TIPO_POR_OMISION",
    "ErrorDeCimentacion",
    "PlanDeCopia",
    "TipoDeCimentacion",
    "altura_de_cimentacion",
    "ancho_de_contratrabe_m",
    "concepto_de_la_cadena",
    "concepto_del_tipo",
    "corona_de_cimentacion",
    "cotas_de_contratrabe",
    "plan_de_copia",
    "tipo_de_cimentacion",
]


class ErrorDeCimentacion(ErrorDeRedDeMuros):
    """Un tipo, un nivel o una copia que la cimentación no admite."""


CLAVE_DE_CONTRATRABE_POR_OMISION = "CT1-15x25"
"""La contratrabe con que nace un tramo de cimentación: la CT1 de 15 × 25 cm de la biblioteca (se cambia por tramo)."""
CLAVE_DE_CADENA_DE_DESPLANTE_LISA = "BAP-01100"
CLAVE_DE_CADENA_APARENTE = "BAP-03010"
"""La cadena de desplante se paga con BAP-01100 (CD-1) y, si queda aparente, con BAP-03010 (CDA-1): conceptos del catálogo, por metro."""


@dataclass(frozen=True, slots=True)
class TipoDeCimentacion:
    tipo: str
    nombre: str
    elemento_clave: str | None
    """La clave del elemento de la biblioteca (el concepto sale de él). En la contratrabe es la sección (CT1-15x25…), que se elige por tramo."""
    concepto: dict[str, Any] | None
    """El concepto con que se paga, tomado del elemento; `None` si depende de la clave elegida (contratrabe) o de si es aparente (cadena de desplante)."""
    escribe: bool
    """¿Dar el tipo crea un elemento que escribe su cantidad por la función de aportes? Sí en todos: contratrabe (matriz de la losa, pago propio), cimiento, zapata corrida, muro de concreto
    y cadena de desplante (su toma sale del tramo)."""


TIPOS: dict[str, TipoDeCimentacion] = {
    "contratrabe": TipoDeCimentacion("contratrabe", "Contratrabe", CLAVE_DE_CONTRATRABE_POR_OMISION, None, True),
    "cimiento_mamposteria": TipoDeCimentacion("cimiento_mamposteria", "Cimiento de mampostería", CLAVE_DE_CIMIENTO, CONCEPTO_DE_CIMIENTO, True),
    "zapata_corrida": TipoDeCimentacion("zapata_corrida", "Zapata corrida", CLAVE_DE_ZAPATA_CORRIDA, CONCEPTO_DE_ZAPATA_CORRIDA, True),
    "cadena_desplante": TipoDeCimentacion("cadena_desplante", "Cadena de desplante", CLAVE_DE_CADENA_DE_DESPLANTE_LISA, None, True),
    "muro_concreto": TipoDeCimentacion("muro_concreto", "Muro de cimentación de concreto", CLAVE_DE_MURO_DE_CONCRETO, None, True),
}
TIPO_POR_OMISION = "contratrabe"
"""El tipo con que nace un tramo copiado de planta baja: la contratrabe, que sigue el eje del muro de PB bajo la losa de cimentación."""


def tipo_de_cimentacion(tipo: str) -> TipoDeCimentacion:
    t = TIPOS.get(tipo)
    if t is None:
        raise ErrorDeCimentacion(f"«{tipo}» no es un tipo de cimentación: {', '.join(TIPOS)}.")
    return t


def concepto_de_la_cadena(aparente: bool) -> dict[str, Any]:
    """El concepto de la cadena de desplante: BAP-01100 (CD-1) o, si es aparente, BAP-03010 (CDA-1). Existen en el catálogo; se miden por metro."""
    clave = CLAVE_DE_CADENA_APARENTE if aparente else CLAVE_DE_CADENA_DE_DESPLANTE_LISA
    nombre = "Cadena de desplante aparente CDA-1" if aparente else "Cadena de desplante CD-1"
    return {"clave": clave, "descripcion": nombre, "unidad": "m", "estado": "catalogo", "provisional": False}


def concepto_del_tipo(tipo: str, elemento_clave: str | None, *, aparente: bool = False) -> dict[str, Any] | None:
    """El concepto del tramo, tomado del elemento: el del tipo, el de la cadena (según sea aparente) o el de colado y cimbra por ml de la contratrabe elegida (clave provisional)."""
    t = tipo_de_cimentacion(tipo)
    if t.tipo == "cadena_desplante":
        return concepto_de_la_cadena(aparente)
    if t.tipo == "contratrabe":
        clave_de_elemento = elemento_clave or t.elemento_clave
        if not clave_de_elemento:
            return None
        from obractrl.domain.cuantificacion.colado_por_ml import (
            clave_provisional_de_colado,
        )

        clave = clave_provisional_de_colado(clave_de_elemento)
        return {"clave": clave, "descripcion": f"Colado y cimbra por ml de {clave_de_elemento}", "unidad": "ml", "estado": "propuesto", "provisional": True} if clave else None
    return t.concepto


def ancho_de_contratrabe_m(elemento_clave: str) -> float:
    """El ancho de la contratrabe de la biblioteca (el grosor con que se dibuja y se recorta en los nodos)."""
    e = elemento_estructural(elemento_clave)
    if e is None or e.get("categoria") != "contratrabes" or e.get("ancho_cm") is None:
        raise ErrorDeCimentacion("La contratrabe lleva la clave de una contratrabe de la biblioteca (CT1-15x25, CT2-15x20…).")
    return round(float(e["ancho_cm"]) / 100.0, 4)


def cotas_de_contratrabe(*, desplante_m: float | None, cara_superior_de_la_losa_m: float | None, elemento_clave: str) -> dict[str, Any]:
    """Las cotas de una contratrabe: lecho inferior = cota de desplante (nivel 0); lecho superior = cara superior de la losa de cimentación (de ahí arranca el muro de PB).

    El peralte DISPONIBLE (de un lecho al otro) se compara con el de la sección elegida: si no coinciden avisa (no cambia ninguna cantidad: el colado y el acero se miden por ml de la sección)."""
    e = elemento_estructural(elemento_clave)
    peralte = round(float(e["peralte_cm"]) / 100.0, 4) if e is not None and e.get("peralte_cm") is not None else None
    disponible = round(cara_superior_de_la_losa_m - desplante_m, 4) if desplante_m is not None and cara_superior_de_la_losa_m is not None else None
    aviso = None
    if disponible is not None and disponible <= 0:
        aviso = f"La cara superior de la losa ({cara_superior_de_la_losa_m:g} m) debe quedar arriba del desplante ({desplante_m:g} m)."
    elif disponible is not None and peralte is not None and abs(disponible - peralte) > 0.005:
        aviso = f"Entre el desplante y la cara superior de la losa hay {disponible:g} m y la sección {elemento_clave} tiene {peralte:g} m de peralte: revisa las cotas o la sección."
    return {
        "lecho_inferior_m": desplante_m, "lecho_superior_m": cara_superior_de_la_losa_m, "peralte_disponible_m": disponible, "peralte_de_la_seccion_m": peralte, "aviso": aviso,
        "arranque_del_muro_de_pb_m": cara_superior_de_la_losa_m,
    }


def corona_de_cimentacion(cota_piso_de_planta_baja_m: float, *, lecho_inferior_de_la_losa_m: float | None = None) -> float:
    """La corona por omisión de un muro de cimentación. Con losa de cimentación en el nivel 0 llega al lecho inferior de la losa; sin ella (cimiento corrido) es el arranque de la
    cadena de desplante: el piso de PLANTA BAJA menos el peralte de la cadena."""
    if lecho_inferior_de_la_losa_m is not None:
        return round(lecho_inferior_de_la_losa_m, 6)
    return round(cota_piso_de_planta_baja_m - PERALTE_DE_LA_CADENA_DE_DESPLANTE_M, 6)


def altura_de_cimentacion(cota_desplante_m: float, cota_piso_de_planta_baja_m: float, *, corona_m: float | None = None, lecho_inferior_de_la_losa_m: float | None = None) -> float:
    """La altura del muro de cimentación: de su cota de desplante a su corona (la tecleada o, sin ella, el arranque de la cadena bajo el piso de planta baja)."""
    corona = corona_m if corona_m is not None else corona_de_cimentacion(cota_piso_de_planta_baja_m, lecho_inferior_de_la_losa_m=lecho_inferior_de_la_losa_m)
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
