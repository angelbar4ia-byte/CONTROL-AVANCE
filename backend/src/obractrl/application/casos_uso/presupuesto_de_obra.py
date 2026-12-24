"""Herramientas de «Presupuesto de obras» (§5.1, §3.6, §10.8).

- `ElegirPresupuestoDeObra`: Control de obra pasa una obra a otra versión del presupuesto de su prototipo.
- `CompararVersionesDePresupuesto`: qué cambió entre dos versiones; sin la segunda, contra la anterior.
- `UmbralDeDesviacion`: desde qué porcentaje se marca una desviación en la organización.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from obractrl.application.puertos.repositorios import (
    RepositorioConfiguracion,
    RepositorioPresupuestos,
    UnidadDeTrabajo,
)
from obractrl.domain.presupuesto.rendimiento import (
    UMBRAL_DESVIACION,
    umbral_en_porcentaje,
)
from obractrl.domain.presupuesto.versiones import (
    CambioDePartida,
    PartidaDeVersion,
    comparar_versiones,
)

__all__ = [
    "ComparacionDeVersiones",
    "CompararVersionesDePresupuesto",
    "ElegirPresupuestoDeObra",
    "PresupuestoNoAplicable",
    "PresupuestoNoEncontrado",
    "UmbralDeDesviacion",
]

CLAVE_UMBRAL = "umbral_desviacion"


class PresupuestoNoEncontrado(LookupError):
    """La versión no existe o está fuera del alcance."""


class PresupuestoNoAplicable(ValueError):
    """La versión existe pero no puede usarse así."""


class ElegirPresupuestoDeObra:
    def __init__(self, *, presupuestos: RepositorioPresupuestos, uow: UnidadDeTrabajo) -> None:
        self._presupuestos = presupuestos
        self._uow = uow

    async def ejecutar(self, obra_id: UUID, presupuesto_id: UUID) -> None:
        async with self._uow:
            if not await self._presupuestos.fijar_presupuesto_de_obra(obra_id, presupuesto_id):
                raise PresupuestoNoAplicable(
                    "Solo se elige una versión confirmada del prototipo de la obra. Si la obra tiene su "
                    "propio árbol, la versión se activa desde el cuantificador."
                )
            await self._uow.commit()


@dataclass(frozen=True, slots=True)
class ComparacionDeVersiones:
    version: int
    monto: Decimal
    version_base: int | None
    """`None` si es la primera versión: no hay contra qué comparar."""
    monto_base: Decimal | None
    cambios: list[CambioDePartida]


class CompararVersionesDePresupuesto:
    def __init__(self, *, presupuestos: RepositorioPresupuestos) -> None:
        self._presupuestos = presupuestos

    async def ejecutar(self, presupuesto_id: UUID, contra: UUID | None = None) -> ComparacionDeVersiones:
        version = await self._version(presupuesto_id)
        if contra is not None:
            base = await self._version(contra)
            if str(base["prototipo_id"]) != str(version["prototipo_id"]):
                raise PresupuestoNoAplicable("Las dos versiones deben ser del mismo prototipo.")
        else:
            anterior = await self._presupuestos.version_anterior(
                UUID(str(version["prototipo_id"])), int(version["version"])
            )
            if anterior is None:
                return ComparacionDeVersiones(
                    version["version"], Decimal(version["monto_total"]), None, None, []
                )
            base = anterior
        return ComparacionDeVersiones(
            version=version["version"],
            monto=Decimal(version["monto_total"]),
            version_base=base["version"],
            monto_base=Decimal(base["monto_total"]),
            cambios=comparar_versiones(await self._partidas(base), await self._partidas(version)),
        )

    async def _version(self, presupuesto_id: UUID) -> dict:
        fila = await self._presupuestos.version(presupuesto_id)
        if fila is None:
            raise PresupuestoNoEncontrado("Esa versión del presupuesto no existe o está fuera de tu alcance.")
        return fila

    async def _partidas(self, version: dict) -> list[PartidaDeVersion]:
        return [
            PartidaDeVersion(
                concepto_id=str(p["concepto_id"]) if p["concepto_id"] else None,
                concepto_clave=p["concepto_clave"],
                concepto_descripcion=p["concepto_descripcion"],
                unidad_clave=p["unidad_clave"],
                cantidad=Decimal(p["cantidad"]),
                importe=Decimal(p["importe"]),
            )
            for p in await self._presupuestos.partidas(UUID(str(version["id"])))
        ]


class UmbralDeDesviacion:
    def __init__(self, *, configuracion: RepositorioConfiguracion, uow: UnidadDeTrabajo) -> None:
        self._config = configuracion
        self._uow = uow

    async def ver(self) -> Decimal:
        """En porcentaje."""
        return umbral_en_porcentaje(await self._config.decimal(CLAVE_UMBRAL, UMBRAL_DESVIACION / 100))

    async def fijar(self, porcentaje: Decimal) -> Decimal:
        async with self._uow:
            # Como fracción, igual que lo siembra la organización y que la tasa de IVA.
            await self._config.fijar(CLAVE_UMBRAL, float(porcentaje / 100))
            await self._uow.commit()
        return await self.ver()
