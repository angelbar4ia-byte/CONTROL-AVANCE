"""Casos de uso: proponer y publicar la tasa de un ensamble sobre su cohorte
(skill `erp-parametrico` §5.7, reglas 9 y 12).

**El sistema propone, el usuario decide.** `ProponerTasa` mide hoy la tasa y
muestra todo lo que la sostiene sin escribir nada; `PublicarTasa` es una
decisión aparte, que recalcula en el servidor (nunca acepta cifras de la
pantalla) y escribe la tasa **con su dispersión y su evidencia**.

La política de qué cantidades cuentan como evidencia vive en
`domain.catalogos.ensamble` (`proponer_tasa`); aquí solo se trae la materia
prima de la base y se guarda el resultado.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.gestionar_ensamble import EnsambleNoEncontrado
from obractrl.application.puertos.repositorios import (
    RepositorioConceptos,
    RepositorioEnsambles,
    UnidadDeTrabajo,
)
from obractrl.domain.catalogos.apu import ErrorDeAPU
from obractrl.domain.catalogos.ensamble import (
    MODOS_POR_DEFECTO,
    PartidaDePrototipo,
    PropuestaTasa,
    proponer_tasa,
)
from obractrl.domain.shared.diccionario import ModoCantidad

__all__ = ["EnsambleSinDivisor", "ProponerTasa", "PublicarTasa", "TasaNoPublicable"]


class EnsambleSinDivisor(ErrorDeAPU):
    """Sin divisor no hay con qué normalizar: la tasa es costo ÷ divisor
    (§5.7). Se declara al crear el ensamble."""

    def __init__(self, clave: str) -> None:
        super().__init__(
            f"El ensamble {clave!r} no tiene un divisor declarado: sin él no hay con qué "
            "normalizar la tasa (§5.7)."
        )
        self.clave = clave


class TasaNoPublicable(ErrorDeAPU):
    """Entraron menos de dos prototipos: con uno solo la dispersión no es 0%,
    es indefinida, y publicar una tasa sin dispersión es el número disfrazado
    de certeza que la regla 9 prohíbe."""

    def __init__(self, usables: int, descartadas: int, declarados: int) -> None:
        super().__init__(
            f"No se puede publicar la tasa: de {declarados} prototipo(s) de la cohorte, "
            f"{usables} cumplen lo necesario y se necesitan al menos 2 para medir una "
            "dispersión."
        )
        self.usables = usables
        self.descartadas = descartadas
        self.declarados = declarados


def _partidas_por_prototipo(
    filas: list[dict[str, Any]],
) -> dict[str, list[PartidaDePrototipo] | None]:
    """Agrupa las filas de `partidas_de_cohorte` por prototipo. `None` marca a
    un prototipo sin presupuesto vigente."""
    resultado: dict[str, list[PartidaDePrototipo] | None] = {}
    partidas: dict[str, list[PartidaDePrototipo]] = defaultdict(list)
    for fila in filas:
        clave = str(fila["prototipo_clave"])
        if fila.get("presupuesto_id") is None:
            resultado[clave] = None
            continue
        resultado.setdefault(clave, partidas[clave])
        if fila.get("concepto_clave") is None:
            continue
        modo = fila.get("modo_cantidad")
        partidas[clave].append(
            PartidaDePrototipo(
                concepto_clave=str(fila["concepto_clave"]),
                cantidad=Decimal(str(fila["cantidad"])),
                importe=Decimal(str(fila["importe"])),
                modo_cantidad=ModoCantidad(str(modo)) if modo is not None else None,
            )
        )
    return resultado


async def _proponer(
    *,
    ensambles: RepositorioEnsambles,
    conceptos: RepositorioConceptos,
    ensamble_id: UUID,
    modos: Collection[ModoCantidad | str],
) -> tuple[PropuestaTasa, tuple[str, ...]]:
    ensamble = await ensambles.obtener(ensamble_id)
    if ensamble is None:
        raise EnsambleNoEncontrado(ensamble_id)
    if not ensamble.get("divisor_concepto_id"):
        raise EnsambleSinDivisor(str(ensamble["clave"]))
    divisor = await conceptos.obtener(UUID(str(ensamble["divisor_concepto_id"])))
    if divisor is None:
        raise EnsambleSinDivisor(str(ensamble["clave"]))

    claves_del_ensamble = {
        str(f["concepto_clave"])
        for f in await ensambles.renglones_recursivos(ensamble_id)
        if f.get("concepto_clave")
    }
    prototipos = _partidas_por_prototipo(await ensambles.partidas_de_cohorte(ensamble_id))
    # Un prototipo declarado sin una sola fila (no debería ocurrir: el join es
    # izquierdo) igual cuenta como declarado.
    for fila in await ensambles.cohorte(ensamble_id):
        prototipos.setdefault(str(fila["prototipo_clave"]), None)

    propuesta = proponer_tasa(
        prototipos,
        claves_del_ensamble=claves_del_ensamble,
        clave_divisor=str(divisor["clave"]),
        modos_aceptados=modos,
    )
    return propuesta, tuple(sorted(prototipos))


class ProponerTasa:
    """`GET /ensambles/{id}/tasa/propuesta` (Control de obra y Super
    intendente). Solo lectura: mide hoy y muestra la evidencia."""

    def __init__(
        self, *, ensambles: RepositorioEnsambles, conceptos: RepositorioConceptos
    ) -> None:
        self._ensambles = ensambles
        self._conceptos = conceptos

    async def ejecutar(
        self,
        ensamble_id: UUID,
        modos: Collection[ModoCantidad | str] = MODOS_POR_DEFECTO,
    ) -> tuple[PropuestaTasa, tuple[str, ...]]:
        return await _proponer(
            ensambles=self._ensambles,
            conceptos=self._conceptos,
            ensamble_id=ensamble_id,
            modos=modos,
        )


def _evidencia(propuesta: PropuestaTasa, declarados: tuple[str, ...]) -> dict[str, Any]:
    """Lo que se guarda junto a la tasa para poder auditarla después."""
    return {
        "modos_aceptados": [str(m) for m in propuesta.modos_aceptados],
        "cohorte": list(declarados),
        "prototipos": [u.prototipo_clave for u in propuesta.usadas],
        "observaciones": [
            {
                "prototipo": u.prototipo_clave,
                "numerador": u.numerador,
                "divisor": u.divisor,
                "razon": u.razon,
                "modos": [str(m) for m in u.modos],
            }
            for u in propuesta.usadas
        ],
        "descartadas": [
            {
                "prototipo": d.prototipo_clave,
                "motivo": str(d.motivo),
                "detalle": d.detalle,
            }
            for d in propuesta.descartadas
        ],
    }


class PublicarTasa:
    """`POST /ensambles/{id}/tasa` (Control de obra).

    Recalcula en el servidor con los orígenes que el usuario aceptó y publica
    tasa, dispersión, n y evidencia **juntas** (regla 9)."""

    def __init__(
        self,
        *,
        ensambles: RepositorioEnsambles,
        conceptos: RepositorioConceptos,
        uow: UnidadDeTrabajo,
    ) -> None:
        self._ensambles = ensambles
        self._conceptos = conceptos
        self._uow = uow

    async def ejecutar(
        self,
        ensamble_id: UUID,
        modos: Collection[ModoCantidad | str] = MODOS_POR_DEFECTO,
    ) -> tuple[PropuestaTasa, tuple[str, ...]]:
        propuesta, declarados = await _proponer(
            ensambles=self._ensambles,
            conceptos=self._conceptos,
            ensamble_id=ensamble_id,
            modos=modos,
        )
        if propuesta.calculada is None:
            raise TasaNoPublicable(
                len(propuesta.usadas), len(propuesta.descartadas), len(declarados)
            )
        async with self._uow:
            await self._ensambles.publicar_tasa(
                ensamble_id,
                tasa=propuesta.calculada.tasa,
                dispersion=propuesta.calculada.dispersion,
                n=propuesta.calculada.n,
                evidencia=_evidencia(propuesta, declarados),
            )
            await self._uow.commit()
        return propuesta, declarados
