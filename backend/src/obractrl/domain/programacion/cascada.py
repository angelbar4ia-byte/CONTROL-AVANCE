"""Qué pasa con las sucesoras cuando se mueve la fecha de una actividad (0215, 0218).

Vale para una reprogramación que se aplica y para una fecha editada a mano. La fecha
nueva mueve la actividad **también en la ruta crítica** y con ella a lo que
le sigue:

* las sucesoras **libres** se recorren solas. Las que tienen fechas capturadas las
  recorren los mismos días hábiles; las demás las deriva el motor;
* las **asignadas** a un contratista no se mueven (P-4): se quedan donde están y se
  avisa a dónde las empujaría el cambio, para que alguien proponga su reprogramación;
* las que **ya empezaron** o tienen un **arranque fijo** tampoco se mueven, y también se
  avisan. Lo que cuelga de una que se queda quieta no se recorre por culpa de ella;
* la que se **refuerza** con más cuadrillas dura menos (`reforzar`). Empieza cuando su
  predecesora la deja, pero puede terminar cuando ya estaba programada, y entonces lo
  que sigue no se recorre.

Para que «quedarse quieta» sea cierto en la ruta crítica, la que el motor movería recibe
un ancla (`inicio_dias`) en el día que ya tenía.

El desplazamiento se mide entre dos cálculos que solo difieren en la ventana de la
actividad reprogramada —la que tenía y la aceptada—, no contra la ruta vigente: una obra
cuyas fechas capturadas ya no coincidían con la ruta movería a sus sucesoras de más.

Módulo puro: sin BD ni FastAPI (§12.11).
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_CEILING, Decimal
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
from obractrl.domain.programacion.reglas import (
    ActividadProgramable,
    ErrorDeProgramacion,
    nodos_cpm,
)

__all__ = [
    "MAX_CUADRILLAS",
    "Cascada",
    "MotivoDeQuedarse",
    "SucesoraAfectada",
    "recorrer_sucesoras",
    "reforzar",
]

MAX_CUADRILLAS = 50
"""El mismo tope que `ck_actividad_cuadrillas`."""

_MAX_SUGERIDAS = 10
"""Más que esto no es un refuerzo que se proponga solo: se dice que no alcanza."""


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
    termino_anterior: date | None = field(default=None, compare=False)
    termino_nuevo: date | None = field(default=None, compare=False)
    cuadrillas: int = field(default=1, compare=False)
    """Con cuántas queda, ya contando el refuerzo."""
    cuadrillas_sugeridas: int | None = field(default=None, compare=False)
    """Con cuántas terminaría cuando ya estaba programada. `None` = no hace falta o ni
    con `_MAX_SUGERIDAS` alcanza."""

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
    editada: ActividadProgramable | None = None,
    refuerzos: Mapping[str, int] | None = None,
) -> Cascada:
    """Lo que hay que escribir para que el programa siga a la fecha aceptada.

    `actividades` es la obra como está hoy; las fechas son las que la actividad debe
    tener al final. `fijar_anclas=False` es para una obra sin fecha de arranque: un ancla
    cuenta días desde él y, sin arranque, se iría corriendo cada día. Entonces solo se
    mueven las fechas capturadas.

    `editada` es la actividad con lo que la misma edición le cambió a su estructura. Si
    cambió su duración o sus tramos, esos mandan y no se deducen de las fechas.
    `refuerzos` son las cuadrillas nuevas de la actividad o de sus sucesoras.
    """
    refuerzos = dict(refuerzos or {})
    if editada is not None:
        actividades = [
            replace(a, dependencias=editada.dependencias) if a.id == actividad_id else a
            for a in actividades
        ]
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
    toca_fechas = (fecha_inicio, fecha_termino) != (movida.fecha_inicio, movida.fecha_termino)
    duracion_dada = editada is not None and (editada.duracion_dias, editada.tramos) != (
        movida.duracion_dias,
        movida.tramos,
    )
    if duracion_dada:
        assert editada is not None  # noqa: S101
        aceptada = replace(
            movida, duracion_dias=editada.duracion_dias, tramos=editada.tramos
        )
    else:
        aceptada = _estirar(movida, estirado) if estirado else movida
    if actividad_id in refuerzos:
        if duracion_dada or fecha_termino != movida.fecha_termino:
            # La ventana que se capturó ya dice cuánto dura con esa gente.
            aceptada = replace(aceptada, cuadrillas=refuerzos[actividad_id])
        else:
            aceptada = reforzar(aceptada, refuerzos[actividad_id])
            if fecha_termino is not None:
                fecha_termino = sumar(fecha_termino, _span(aceptada) - span)

    # --- Quién se queda quieta -------------------------------------------------
    sucesoras = _sucesoras_de(actividad_id, actividades)
    _exigir_refuerzos_validos(refuerzos, por_id, actividad_id, sucesoras, asignadas)
    reforzadas = {
        ref: reforzar(por_id[ref], cuadrillas)
        for ref, cuadrillas in refuerzos.items()
        if ref != actividad_id
    }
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
        reprogramada: ActividadProgramable,
        dia: date,
        con: Mapping[str, ActividadProgramable],
    ) -> tuple[dict[str, ResultadoCPM], dict[str, date]]:
        """La ruta con las quietas ancladas y, aparte, a dónde iría cada una sin su
        ancla: un nodo sombra con sus mismas predecesoras y del que nada depende."""
        grafo: list[ActividadProgramable] = []
        for original in actividades:
            a = con.get(original.id, original)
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

    antes, empujada_antes = calcular(movida, inicio_antes, {})
    despues, empujada = calcular(aceptada, inicio, reforzadas)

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
    if aceptada.cuadrillas != movida.cuadrillas:
        propios["cuadrillas"] = aceptada.cuadrillas
    # Reforzarla sin tocar sus fechas no la mueve: no hay nada que anclar.
    necesita_ancla = (toca_fechas or not refuerzos) and (
        movida.inicio_dias is not None
        or empujada[actividad_id] != calendario.primer_habil(inicio)
    )
    if fijar_anclas and necesita_ancla and ancla(inicio) != movida.inicio_dias:
        propios["inicio_dias"] = ancla(inicio)
    if propios:
        cambios[actividad_id] = propios

    for ref in sucesoras:
        a = por_id[ref]
        mostrado = inicio_de(a)
        termino_mostrado = a.fecha_termino or sumar(mostrado, _span(a))
        final = reforzadas.get(ref, a)
        acortado = _span(final) - _span(a)
        escribir: dict[str, Any] = {}
        if ref in reforzadas:
            escribir = {
                campo: getattr(final, campo)
                for campo in ("duracion_dias", "tramos", "cuadrillas")
                if getattr(final, campo) != getattr(a, campo)
            }
            if a.fecha_termino is not None and acortado:
                escribir["fecha_termino"] = sumar(a.fecha_termino, acortado)

        if ref in quietas:
            sitio = calendario.primer_habil(mostrado)
            if fijar_anclas and a.inicio_dias is None and empujada[ref] != sitio:
                escribir["inicio_dias"] = ancla(mostrado)
            if escribir:
                cambios[ref] = escribir
            # Se avisa si este cambio la empuja más allá de donde está, o si iba pegada
            # a sus predecesoras y ahora podría adelantarse. Si le sobra lugar, no.
            if empujada[ref] != empujada_antes[ref] and (
                empujada[ref] > sitio or empujada_antes[ref] == sitio
            ):
                afectadas.append(
                    SucesoraAfectada(
                        ref,
                        mostrado,
                        empujada[ref],
                        quietas[ref],
                        termino_anterior=termino_mostrado,
                        termino_nuevo=sumar(empujada[ref], _span(final)),
                        cuadrillas=final.cuadrillas,
                    )
                )
            continue

        dias = calendario.dias_entre(antes[ref].inicio_temprano, despues[ref].inicio_temprano)
        if a.fecha_inicio is None and a.fecha_termino is None:
            nuevo = despues[ref].inicio_temprano if fijar_anclas else mostrado
        else:
            nuevo = sumar(mostrado, dias) if dias else mostrado
            if dias:
                if a.fecha_inicio is not None:
                    escribir["fecha_inicio"] = sumar(a.fecha_inicio, dias)
                if a.fecha_termino is not None:
                    escribir["fecha_termino"] = sumar(a.fecha_termino, dias + acortado)
        if escribir:
            cambios[ref] = escribir
        if nuevo != mostrado or ref in reforzadas:
            afectadas.append(
                SucesoraAfectada(
                    ref,
                    mostrado,
                    nuevo,
                    termino_anterior=termino_mostrado,
                    termino_nuevo=sumar(termino_mostrado, dias + acortado),
                    cuadrillas=final.cuadrillas,
                    cuadrillas_sugeridas=_cuadrillas_para_absorber(a, dias),
                )
            )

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


def _span(a: ActividadProgramable) -> float:
    return span_de(float(a.duracion_dias), a.tramos)


def reforzar(a: ActividadProgramable, cuadrillas: int) -> ActividadProgramable:
    """La actividad con otras cuadrillas: lo que **falta** se hace en proporción.

    El doble de gente hace lo pendiente en la mitad de los días, redondeado al día
    completo hacia arriba. Lo ya ejecutado no se acorta.
    """
    pendiente = a.duracion_dias * (100 - min(a.avance_pct, Decimal(100))) / 100
    larga = a.duracion_dias - pendiente + pendiente * a.cuadrillas / cuadrillas
    nueva = larga.to_integral_value(ROUND_CEILING)
    if cuadrillas > a.cuadrillas:
        nueva = min(nueva, a.duracion_dias)
    dias = int(nueva - a.duracion_dias)
    if a.tramos:
        return replace(_estirar(a, dias) if dias else a, cuadrillas=cuadrillas)
    return replace(a, duracion_dias=nueva, cuadrillas=cuadrillas)


def _cuadrillas_para_absorber(a: ActividadProgramable, dias: float) -> int | None:
    """Con cuántas cuadrillas terminaría en su fecha aunque empiece `dias` más tarde."""
    if dias <= 0:
        return None
    for cuadrillas in range(a.cuadrillas + 1, _MAX_SUGERIDAS + 1):
        if _span(reforzar(a, cuadrillas)) <= _span(a) - dias:
            return cuadrillas
    return None


def _exigir_refuerzos_validos(
    refuerzos: Mapping[str, int],
    por_id: Mapping[str, ActividadProgramable],
    actividad_id: str,
    sucesoras: Sequence[str],
    asignadas: frozenset[str],
) -> None:
    for ref, cuadrillas in refuerzos.items():
        if not 1 <= cuadrillas <= MAX_CUADRILLAS:
            raise ErrorDeProgramacion(
                f"Las cuadrillas van de 1 a {MAX_CUADRILLAS}; llegaron {cuadrillas}."
            )
        if ref != actividad_id and ref not in sucesoras:
            raise ErrorDeProgramacion(
                "Solo se refuerza la actividad que se edita o las que dependen de ella."
            )
        if ref in asignadas:
            raise ErrorDeProgramacion(
                "Una de las actividades a reforzar está asignada a un contratista: su "
                "fecha se cambia proponiendo una reprogramación."
            )
        a = por_id[ref]
        if a.fecha_real_termino is not None or a.avance_pct >= 100:
            raise ErrorDeProgramacion("Una actividad terminada no se refuerza.")
        if ref != actividad_id and cuadrillas <= a.cuadrillas:
            raise ErrorDeProgramacion(
                f"Reforzar es poner más cuadrillas de las que ya tiene ({a.cuadrillas})."
            )
