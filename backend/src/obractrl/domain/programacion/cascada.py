"""Qué pasa con las sucesoras cuando se aplica una reprogramación (0215).

La fecha aceptada mueve la actividad **también en la ruta crítica** y con ella a lo que
le sigue:

* las sucesoras **libres** se recorren solas. Las que tienen fechas capturadas las
  recorren los mismos días hábiles; las demás las deriva el motor;
* las **asignadas** a un contratista no se mueven (P-4): se quedan donde están y se
  avisa a dónde las empujaría el cambio, para que alguien proponga su reprogramación;
* las que **ya empezaron** o tienen un **arranque fijo** tampoco se mueven, y también se
  avisan. Lo que cuelga de una que se queda quieta no se recorre por culpa de ella.

Para que «quedarse quieta» sea cierto en la ruta crítica, la que el motor movería recibe
un ancla (`inicio_dias`) en el día que ya tenía.

El desplazamiento se mide entre dos cálculos que solo difieren en la ventana de la
actividad reprogramada —la que tenía y la aceptada—, no contra la ruta vigente: una obra
cuyas fechas capturadas ya no coincidían con la ruta movería a sus sucesoras de más.

Módulo puro: sin BD ni FastAPI (§12.11).
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

from obractrl.domain.programacion.calendario import CalendarioLaboral
from obractrl.domain.programacion.cpm import (
    NodoCPM,
    ResultadoCPM,
    Tramo,
    calcular_cpm,
    span_de,
    trabajo_de,
)
from obractrl.domain.programacion.reglas import ActividadProgramable, nodos_cpm

__all__ = ["Cascada", "MotivoDeQuedarse", "SucesoraAfectada", "recorrer_sucesoras"]


class MotivoDeQuedarse(StrEnum):
    ASIGNADA = "asignada"
    INICIADA = "iniciada"
    ARRANQUE_FIJO = "arranque_fijo"


@dataclass(frozen=True, slots=True)
class SucesoraAfectada:
    actividad_id: str
    inicio_anterior: date
    inicio_nuevo: date
    """A dónde se recorrió o, si se quedó quieta, a dónde la empujaría el cambio."""
    motivo: MotivoDeQuedarse | None = None
    """Por qué no se movió. `None` = se recorrió."""

    @property
    def se_movio(self) -> bool:
        return self.motivo is None


@dataclass(frozen=True, slots=True)
class Cascada:
    cambios: dict[str, dict[str, Any]]
    """Por actividad, los campos de `ActividadProgramable` que hay que escribir."""
    sucesoras: tuple[SucesoraAfectada, ...] = ()


def recorrer_sucesoras(
    actividades: Sequence[ActividadProgramable],
    *,
    actividad_id: str,
    fecha_inicio: date | None,
    fecha_termino: date | None,
    arranque: date,
    calendario: CalendarioLaboral,
    asignadas: frozenset[str] = frozenset(),
    fijar_anclas: bool = True,
) -> Cascada:
    """Lo que hay que escribir para que el programa siga a la fecha aceptada.

    `actividades` es la obra como está hoy; las fechas son las que la actividad debe
    tener al final. `fijar_anclas=False` es para una obra sin fecha de arranque: un ancla
    cuenta días desde él y, sin arranque, se iría corriendo cada día. Entonces solo se
    mueven las fechas capturadas.
    """
    por_id = {a.id: a for a in actividades}
    movida = por_id[actividad_id]
    vigente = calcular_cpm(nodos_cpm(actividades), arranque, calendario=calendario)

    def inicio_de(a: ActividadProgramable) -> date:
        return a.fecha_inicio or vigente[a.id].inicio_temprano

    def sumar(dia: date, dias: float) -> date:
        return calendario.conversor(dia)(dias)

    def ancla(dia: date) -> Decimal:
        return Decimal(max(0, calendario.dias_entre(calendario.primer_habil(arranque), dia)))

    # --- La ventana de la reprogramada: la que tenía y la aceptada -------------
    span = span_de(float(movida.duracion_dias), movida.tramos)
    inicio_antes = inicio_de(movida)
    termino_antes = movida.fecha_termino or sumar(inicio_antes, span)
    inicio = fecha_inicio or inicio_antes
    termino = fecha_termino or sumar(
        termino_antes, calendario.dias_entre(inicio_antes, inicio)
    )
    # La duración cambia en lo que cambió la ventana, no se iguala a ella: así vale lo
    # mismo si las fechas se capturaron contando el último día o sin contarlo.
    estirado = calendario.dias_entre(inicio, termino) - calendario.dias_entre(
        inicio_antes, termino_antes
    )
    aceptada = _estirar(movida, estirado) if estirado else movida

    # --- Quién se queda quieta -------------------------------------------------
    sucesoras = _sucesoras_de(actividad_id, actividades)
    quietas: dict[str, MotivoDeQuedarse] = {}
    for ref in sucesoras:
        a = por_id[ref]
        if ref in asignadas:
            quietas[ref] = MotivoDeQuedarse.ASIGNADA
        elif a.avance_pct > 0 or a.fecha_real_termino is not None:
            quietas[ref] = MotivoDeQuedarse.INICIADA
        elif a.inicio_dias is not None:
            quietas[ref] = MotivoDeQuedarse.ARRANQUE_FIJO

    def calcular(
        reprogramada: ActividadProgramable, dia: date
    ) -> tuple[dict[str, ResultadoCPM], dict[str, date]]:
        """La ruta con las quietas ancladas y, aparte, a dónde iría cada una sin su
        ancla: un nodo sombra con sus mismas predecesoras y del que nada depende."""
        grafo: list[ActividadProgramable] = []
        for a in actividades:
            if a.id == actividad_id:
                a = replace(reprogramada, inicio_dias=ancla(dia))
            elif a.id in quietas and a.inicio_dias is None:
                a = replace(a, inicio_dias=ancla(inicio_de(a)))
            grafo.append(a)
        nodos = nodos_cpm(grafo)
        sombras = [
            NodoCPM(
                ref=f"sombra:{n.ref}",
                duracion_dias=n.duracion_dias,
                dependencias=n.dependencias,
                tramos=n.tramos,
            )
            for n in nodos
            if n.ref in quietas or n.ref == actividad_id
        ]
        ruta = calcular_cpm([*nodos, *sombras], arranque, calendario=calendario)
        return ruta, {
            ref: ruta[f"sombra:{ref}"].inicio_temprano for ref in (*quietas, actividad_id)
        }

    antes, empujada_antes = calcular(movida, inicio_antes)
    despues, empujada = calcular(aceptada, inicio)

    # --- Lo que se escribe -----------------------------------------------------
    cambios: dict[str, dict[str, Any]] = {}
    afectadas: list[SucesoraAfectada] = []

    propios: dict[str, Any] = {}
    if fecha_inicio != movida.fecha_inicio:
        propios["fecha_inicio"] = fecha_inicio
    if fecha_termino != movida.fecha_termino:
        propios["fecha_termino"] = fecha_termino
    if aceptada.duracion_dias != movida.duracion_dias:
        propios["duracion_dias"] = aceptada.duracion_dias
    if aceptada.tramos != movida.tramos:
        propios["tramos"] = aceptada.tramos
    necesita_ancla = movida.inicio_dias is not None or empujada[
        actividad_id
    ] != calendario.primer_habil(inicio)
    if fijar_anclas and necesita_ancla and ancla(inicio) != movida.inicio_dias:
        propios["inicio_dias"] = ancla(inicio)
    if propios:
        cambios[actividad_id] = propios

    for ref in sucesoras:
        a = por_id[ref]
        mostrado = inicio_de(a)

        if ref in quietas:
            sitio = calendario.primer_habil(mostrado)
            if fijar_anclas and a.inicio_dias is None and empujada[ref] != sitio:
                cambios[ref] = {"inicio_dias": ancla(mostrado)}
            # Se avisa si este cambio la empuja más allá de donde está, o si iba pegada
            # a sus predecesoras y ahora podría adelantarse. Si le sobra lugar, no.
            if empujada[ref] != empujada_antes[ref] and (
                empujada[ref] > sitio or empujada_antes[ref] == sitio
            ):
                afectadas.append(
                    SucesoraAfectada(ref, mostrado, empujada[ref], quietas[ref])
                )
            continue

        dias = calendario.dias_entre(antes[ref].inicio_temprano, despues[ref].inicio_temprano)
        if a.fecha_inicio is None and a.fecha_termino is None:
            nuevo = despues[ref].inicio_temprano if fijar_anclas else mostrado
        else:
            nuevo = sumar(mostrado, dias) if dias else mostrado
            if dias:
                cambios[ref] = {
                    campo: sumar(valor, dias)
                    for campo in ("fecha_inicio", "fecha_termino")
                    if (valor := getattr(a, campo)) is not None
                }
        if nuevo != mostrado:
            afectadas.append(SucesoraAfectada(ref, mostrado, nuevo))

    return Cascada(cambios=cambios, sucesoras=tuple(afectadas))


def _sucesoras_de(origen: str, actividades: Sequence[ActividadProgramable]) -> list[str]:
    """Todo lo que cuelga de `origen`, directo o no, de la más cercana a la más lejana."""
    directas: dict[str, list[str]] = defaultdict(list)
    for a in actividades:
        for dep in a.dependencias:
            directas[dep.ref].append(a.id)
    vistas = {origen}
    orden: list[str] = []
    cola = deque([origen])
    while cola:
        for ref in directas[cola.popleft()]:
            if ref not in vistas:
                vistas.add(ref)
                orden.append(ref)
                cola.append(ref)
    return orden


def _estirar(a: ActividadProgramable, dias: int) -> ActividadProgramable:
    """La actividad con `dias` más (o menos) de largo, sin bajar de un día.

    Con interrupciones, lo que se estira o encoge es el último tramo; si no alcanza para
    encogerlo, la actividad queda corrida en la ventana nueva.
    """
    if a.tramos:
        *previos, ultimo = a.tramos
        if ultimo.duracion_dias + dias > 0:
            tramos = (
                *previos,
                Tramo(
                    duracion_dias=ultimo.duracion_dias + dias,
                    offset_dias=ultimo.offset_dias,
                ),
            )
            return replace(
                a, tramos=tramos, duracion_dias=Decimal(str(trabajo_de(0.0, tramos)))
            )
    largo = Decimal(str(span_de(float(a.duracion_dias), a.tramos))) + dias
    return replace(a, tramos=(), duracion_dias=largo if largo > 0 else Decimal(1))
