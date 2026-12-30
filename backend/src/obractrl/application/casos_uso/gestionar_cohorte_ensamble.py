"""Caso de uso: declarar y retirar prototipos de la cohorte de un ensamble
(skill `erp-parametrico` §5.7, regla 8 y error nº10).

La cohorte **nunca se deriva, siempre se declara**: ninguna condición calculada
sobre niveles o m² separa bien a los prototipos ("separar por número de plantas"
parecía la cohorte correcta de cimentación y no lo era). Es una decisión de
quien conoce el producto, y por eso estos casos de uso solo traducen y
persisten lo que esa persona declaró.

Retirar a un prototipo cambia la declaración y nada más: lo que el ensamble ya
generó en ese prototipo no se toca (nada sale del presupuesto sin que el
usuario lo decida). Lo que sí cambia es que la tasa publicada deja de coincidir
con la cohorte de hoy, y la pantalla lo avisa (`tasa_desactualizada`).
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from obractrl.application.casos_uso.gestionar_ensamble import EnsambleNoEncontrado
from obractrl.application.casos_uso.gestionar_partes import PrototipoNoEncontrado
from obractrl.application.puertos.repositorios import (
    RepositorioEnsambles,
    RepositorioPrototipos,
    UnidadDeTrabajo,
)

__all__ = ["DeclararCohorte", "RetirarDeCohorte"]


class DeclararCohorte:
    """`POST /ensambles/{id}/cohorte` (Control de obra). Idempotente: declarar a
    un prototipo que ya está no hace nada. Devuelve la cohorte resultante."""

    def __init__(
        self,
        *,
        ensambles: RepositorioEnsambles,
        prototipos: RepositorioPrototipos,
        uow: UnidadDeTrabajo,
    ) -> None:
        self._ensambles = ensambles
        self._prototipos = prototipos
        self._uow = uow

    async def ejecutar(
        self, ensamble_id: UUID, prototipo_ids: Sequence[UUID]
    ) -> list[dict]:
        if await self._ensambles.obtener(ensamble_id) is None:
            raise EnsambleNoEncontrado(ensamble_id)
        # Todos o ninguno: un prototipo que no existe no deja la cohorte a medias.
        for prototipo_id in dict.fromkeys(prototipo_ids):
            if await self._prototipos.obtener(prototipo_id) is None:
                raise PrototipoNoEncontrado(
                    f"El prototipo {prototipo_id} no existe o está fuera de tu alcance."
                )
        async with self._uow:
            await self._ensambles.agregar_cohorte(
                ensamble_id, list(dict.fromkeys(prototipo_ids))
            )
            await self._uow.commit()
        return await self._ensambles.cohorte(ensamble_id)


class RetirarDeCohorte:
    """`DELETE /ensambles/{id}/cohorte/{prototipo_id}` (Control de obra).
    Idempotente: retirar a quien no estaba tampoco es un error. Devuelve la
    cohorte resultante."""

    def __init__(self, *, ensambles: RepositorioEnsambles, uow: UnidadDeTrabajo) -> None:
        self._ensambles = ensambles
        self._uow = uow

    async def ejecutar(self, ensamble_id: UUID, prototipo_id: UUID) -> list[dict]:
        if await self._ensambles.obtener(ensamble_id) is None:
            raise EnsambleNoEncontrado(ensamble_id)
        async with self._uow:
            await self._ensambles.quitar_de_cohorte(ensamble_id, prototipo_id)
            await self._uow.commit()
        return await self._ensambles.cohorte(ensamble_id)
