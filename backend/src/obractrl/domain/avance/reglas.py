"""Reglas de captura de avance.

Spec §6 (reglas de negocio clave) · §11.1 (única fuente de verdad).

Estas reglas se definen **una sola vez, aquí**. El backend las aplica de forma
autoritativa; el frontend las refleja para UX desde ``packages/shared``; la BD
las repite como ``CHECK`` porque es la última frontera de la ruta directa de
PowerSync (§12.5). Si una cambia, cambia en los tres lados a la vez.

Reglas:
  * ``cant_programada ≤ cant_base × 1.2``
  * ``cant_ejecutada ≥ 0`` — y **puede exceder lo programado**: el excedente se
    registra y queda pendiente de comprobación y validación (migración 0066;
    cerebro WORKFLOWS.md §8.1, «registrar nunca se bloquea»)
  * ``avance_pct = cant_ejecutada / cant_base × 100`` (topado en 100)
  * auto-estatus: ``≥ 90% → casi`` · ``> 0 → en_proceso``

Módulo puro: sin BD, sin FastAPI, 100% testeable (§12.11).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from obractrl.domain.obras.control_cambio import techo_de
from obractrl.domain.shared.diccionario import EstatusActividad
from obractrl.domain.shared.valores import Avance

__all__ = [
    "MENSAJE_SOLICITUD_DE_CAMBIO",
    "UMBRAL_CASI_PCT",
    "CapturaAvance",
    "ErrorDeCaptura",
    "aplicar_captura",
    "calcular_avance",
    "excedente_de",
    "resolver_estatus",
    "validar_ejecucion",
    "validar_programacion",
]

MENSAJE_SOLICITUD_DE_CAMBIO = (
    "Todo lo que pasa del proyecto se pide en «Solicitud de cambio» y lo "
    "autoriza Control de obra."
)
"""Adónde manda el rechazo (D-660). No hay tolerancia libre: el techo de lo
programable es `cant_autorizada ?? cant_base` (más lo respetado, 0203), y la
base lo repite en `ck_actividad_programada_vs_base`. Ver `techo_de`."""

UMBRAL_CASI_PCT = Decimal("90")
"""Umbral fijo del auto-estatus ``casi`` (§6). Mismo razonamiento que arriba:
no es un configurable de §8.7, y el trigger `app.actividad_recalcular` de la
BD codifica este mismo 90 a propósito, para no divergir."""


class ErrorDeCaptura(ValueError):
    """Violación de una regla de captura (§6).

    Lleva el ``campo`` para que el borde lo mapee a un error
    ``problem+json`` con la ruta del campo (§11.2).
    """

    def __init__(self, mensaje: str, campo: str) -> None:
        super().__init__(mensaje)
        self.campo = campo


@dataclass(frozen=True, slots=True)
class CapturaAvance:
    """Resultado de aplicar una captura: cantidades ya validadas y derivadas."""

    cant_base: Decimal
    cant_programada: Decimal
    cant_ejecutada: Decimal
    avance: Avance
    estatus: EstatusActividad
    cant_excedente: Decimal = Decimal(0)
    """Lo ejecutado de más pendiente de comprobación y validación."""


def validar_programacion(cant_programada: Decimal, techo: Decimal) -> None:
    """``cant_programada ≤ techo`` (§6, D-660).

    El techo es `techo_de(...)`: lo que Control autorizó o, si no hay nada
    autorizado, el proyecto. Programar por encima es pedir una diferencia con
    el proyecto, y eso se pide en una solicitud de cambio, no se captura.
    """
    if cant_programada < 0:
        raise ErrorDeCaptura(
            "La cantidad programada no puede ser negativa.", "cant_programada"
        )

    if cant_programada > techo:
        raise ErrorDeCaptura(
            f"La cantidad programada ({cant_programada}) pasa de lo autorizado "
            f"para esta actividad ({techo}). {MENSAJE_SOLICITUD_DE_CAMBIO}",
            "cant_programada",
        )


def validar_ejecucion(cant_ejecutada: Decimal) -> None:
    """``cant_ejecutada ≥ 0``.

    **Ya no se compara con lo programado.** Antes se rechazaba lo ejecutado de
    más; la obra real ejecuta de más y hay que poder decirlo (cerebro:
    «registrar nunca se bloquea»). Lo que pasa de lo programado se registra y
    se vuelve excedente: ver `excedente_de`.
    """
    if cant_ejecutada < 0:
        raise ErrorDeCaptura(
            "La cantidad ejecutada no puede ser negativa.", "cant_ejecutada"
        )


def excedente_de(
    cant_ejecutada: Decimal,
    cant_programada: Decimal,
    cant_perdida: Decimal = Decimal(0),
) -> Decimal:
    """Lo ejecutado por encima de lo programado que **aún no se decidió**.

    ``max(ejecutada − programada − perdida, 0)``. Es un dato derivado, nunca
    guardado: lo que se guarda es lo que Control decide (subir el techo al
    validarlo, o la pérdida acumulada). Es lo que va a comprobación y validación.
    """
    return max(cant_ejecutada - cant_programada - cant_perdida, Decimal(0))


def calcular_avance(cant_ejecutada: Decimal, cant_base: Decimal) -> Avance:
    """``avance_pct = cant_ejecutada / cant_base × 100`` (§6)."""
    return Avance.de_cantidades(cant_ejecutada, cant_base)


def resolver_estatus(
    avance: Avance,
    estatus_actual: EstatusActividad,
    umbral_casi: Decimal = UMBRAL_CASI_PCT,
) -> EstatusActividad:
    """Auto-estatus: ``≥ 90% → casi`` · ``> 0 → en_proceso`` (§6).

    Los estatus de flujo (``pendiente_cierre``, ``concluida``, ``retrasada``,
    ``extra_catalogo``) los fija el caso de uso correspondiente y **no se
    pisan**: una actividad con cierre solicitado no vuelve sola a ``en_proceso``.
    """
    if not estatus_actual.es_automatico:
        return estatus_actual

    if avance.pct >= umbral_casi:
        return EstatusActividad.CASI
    if avance.esta_iniciado:
        return EstatusActividad.EN_PROCESO
    return EstatusActividad.PROGRAMADA


def aplicar_captura(
    *,
    cant_base: Decimal,
    cant_programada: Decimal,
    cant_ejecutada: Decimal,
    cant_perdida: Decimal = Decimal(0),
    estatus_actual: EstatusActividad = EstatusActividad.PROGRAMADA,
    cant_autorizada: Decimal | None = None,
    cant_programada_respetada: Decimal | None = None,
    umbral_casi: Decimal = UMBRAL_CASI_PCT,
) -> CapturaAvance:
    """Valida y deriva una captura completa (§6).

    Es la entrada única del motor de avance: la usan el endpoint web
    (``PATCH /actividades/{id}/avance``) y la conciliación offline del móvil,
    para que ambas rutas apliquen exactamente las mismas reglas (§11.3, B).
    """
    validar_programacion(
        cant_programada,
        techo_de(
            cant_base=cant_base,
            cant_autorizada=cant_autorizada,
            cant_programada_respetada=cant_programada_respetada,
        ),
    )
    validar_ejecucion(cant_ejecutada)

    avance = calcular_avance(cant_ejecutada, cant_base)
    estatus = resolver_estatus(avance, estatus_actual, umbral_casi)

    return CapturaAvance(
        cant_base=cant_base,
        cant_programada=cant_programada,
        cant_ejecutada=cant_ejecutada,
        avance=avance,
        estatus=estatus,
        cant_excedente=excedente_de(cant_ejecutada, cant_programada, cant_perdida),
    )
