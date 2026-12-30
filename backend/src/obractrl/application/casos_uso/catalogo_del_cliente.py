"""Empezar un presupuesto con el catálogo de conceptos que mandó el cliente (0232).

Son dos pasos: revisar, que no guarda nada, y crear con lo que una persona eligió para cada concepto. Lo que no se ligó entra como fuera
de catálogo y sin precio, para pedirlo. Los precios del archivo no se leen: los nuestros salen del catálogo.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.casos_uso.hojas_de_presupuesto import (
    EditarHoja,
    unidades_del_catalogo,
)
from obractrl.application.puertos.excel_del_cliente import ArchivoDelCliente
from obractrl.application.puertos.hojas_de_presupuesto import RepositorioHojas
from obractrl.application.puertos.repositorios import RepositorioUnidades
from obractrl.application.puertos.versiones_de_concepto import RepositorioCatalogoGlobal
from obractrl.domain.presupuesto.catalogo_del_cliente import (
    CatalogoDelCliente,
    leer_catalogo,
)
from obractrl.domain.presupuesto.correspondencia import (
    ConceptoPropio,
    Correspondencia,
    LigadoAntes,
    Pedido,
    Unidades,
    corresponder,
)
from obractrl.domain.presupuesto.hoja import ErrorDeHoja, TipoRenglon

__all__ = ["Filas", "ImportarCatalogoDelCliente"]

Filas = Sequence[tuple[int, Sequence[object]]]
"""Las celdas del archivo, con el número de su fila."""


class ImportarCatalogoDelCliente:
    def __init__(
        self, *, editar: EditarHoja, hojas: RepositorioHojas, catalogo: RepositorioCatalogoGlobal, unidades: RepositorioUnidades
    ) -> None:
        self._editar = editar
        self._hojas = hojas
        self._catalogo = catalogo
        self._unidades = unidades

    async def revisar(self, filas: Filas) -> dict[str, Any]:
        """Qué trae el archivo y a qué concepto del catálogo corresponde cada renglón."""
        leido = leer_catalogo(filas)
        propias = await unidades_del_catalogo(self._unidades)
        unidades = Unidades(propias)
        pedidos = {r.fila: Pedido(r.clave, r.descripcion, r.unidad) for r in leido.renglones if r.tipo is TipoRenglon.CONCEPTO}
        catalogo = [ConceptoPropio(c["concepto_id"], c["clave"], c["descripcion"], c["unidad"]) for c in await self._catalogo.catalogo()]
        ligados = [LigadoAntes(**x) for x in await self._hojas.ligados()]
        # Compara cada texto con todo el catálogo: en uno grande son segundos, y mientras tanto los demás siguen trabajando.
        encontrados = await asyncio.to_thread(corresponder, list(pedidos.values()), catalogo, unidades, ligados)
        suya = dict(zip(pedidos, encontrados, strict=True))
        iguales = {p.unidad: [u for u in propias if unidades.llave(u) == unidades.llave(p.unidad)] for p in pedidos.values()}
        return {
            "encabezados": leido.encabezados, "trae_precios": leido.trae_precios, "fuera": [asdict(f) for f in leido.fuera],
            "renglones": [
                {
                    **asdict(r),
                    **asdict(suya[r.fila] if r.tipo is TipoRenglon.CONCEPTO else Correspondencia()),
                    "unidades": iguales.get(r.unidad, []),
                }
                for r in leido.renglones
            ],
        }

    async def crear(
        self, filas: Filas, elegidos: Mapping[int, UUID | None], *, archivo: ArchivoDelCliente, nombre: str, cliente: str | None, usuario_id: UUID
    ) -> UUID:
        """`elegidos`: por la fila de cada concepto, el nuestro; nulo, fuera de catálogo. Van todos: si falta alguno, el archivo ya es otro.
        `archivo` se guarda para devolvérselo con precios."""
        leido = leer_catalogo(filas)
        if elegidos.keys() != {r.fila for r in leido.renglones if r.tipo is TipoRenglon.CONCEPTO}:
            raise ErrorDeHoja("El archivo ya no es el que revisaste: súbelo otra vez.")
        renglones = await self._renglones(leido, elegidos)
        return await self._editar.crear(nombre=nombre, cliente=cliente, usuario_id=usuario_id, del_cliente=(archivo, renglones))

    async def _renglones(self, leido: CatalogoDelCliente, elegidos: Mapping[int, UUID | None]) -> list[dict[str, Any]]:
        conceptos = await self._hojas.conceptos(sorted({c for c in elegidos.values() if c is not None}))
        unidades = Unidades(await unidades_del_catalogo(self._unidades))
        ids = [uuid4() for _ in leido.renglones]
        renglones: list[dict[str, Any]] = []
        for i, r in enumerate(leido.renglones):
            renglon: dict[str, Any] = {
                "id": ids[i], "parent_id": None if r.padre is None else ids[r.padre], "tipo": r.tipo, "orden": i,
                "descripcion": r.descripcion, "clave_cliente": r.clave, "descripcion_cliente": r.descripcion, "unidad_cliente": r.unidad,
            }
            if r.tipo is TipoRenglon.CONCEPTO:
                renglon |= {
                    "unidad": unidades.propia(r.unidad) or r.unidad, "cantidad": r.cantidad or Decimal(0), "fila_cliente": r.fila_del_precio,
                }
                if (elegido := elegidos[r.fila]) is not None:
                    concepto = conceptos.get(elegido)
                    if concepto is None:
                        raise ErrorDeHoja(f"Fila {r.fila}: el concepto que elegiste ya no está activo en el catálogo.")
                    if unidades.llave(concepto["unidad"]) != unidades.llave(r.unidad):
                        raise ErrorDeHoja(
                            f"Fila {r.fila}: el cliente la pide en {r.unidad} y {concepto['clave']} está en {concepto['unidad'] or 'ninguna unidad'}."
                        )
                    renglon |= {"concepto_id": elegido, **{k: concepto[k] for k in ("clave", "descripcion", "unidad")}}
            renglones.append(renglon)
        return renglones
