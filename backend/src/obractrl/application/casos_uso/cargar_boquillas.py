"""Da de alta «Boquillas y marco» y lo deja en los tipos de vano que no llevan artefacto (A3)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.domain.cuantificacion.artefacto_general import exigir_que_edita
from obractrl.domain.cuantificacion.boquillas_y_marco import (
    CLAVE_PROPUESTA,
    ELEMENTOS,
    FAMILIA,
    NOMBRE,
    TIPOS,
)


class CargarBoquillas:
    """Se puede repetir: si ya está (por su clave o su nombre) no se duplica ni se toca lo que alguien cambió, tampoco en los tipos de vano."""

    def __init__(self, *, artefactos: Any, repo: Any, muebles: Any, catalogos: Any, vanos_version: Any, uow: Any) -> None:
        self._artefactos = artefactos
        self._repo = repo
        self._conceptos = muebles
        self._catalogos = catalogos
        self._vanos = vanos_version
        self._uow = uow

    async def _ya_cargado(self) -> dict[str, Any] | None:
        for a in await self._repo.listar():
            claves = {str(x).upper() for x in (a["clave"], a["clave_propuesta"]) if x}
            if CLAVE_PROPUESTA in claves or str(a["nombre"]).casefold() == NOMBRE.casefold():
                return dict(a)
        return None

    async def ejecutar(self, *, autor_id: UUID, rol: str) -> dict[str, Any]:
        exigir_que_edita(rol)
        ya = await self._ya_cargado()
        if ya is not None:
            if str(ya["forma"]) != "vano":
                motivo = f"Ya hay un artefacto «{ya['nombre']}» que no es de puerta o ventana: cámbiale el nombre o la clave y vuelve a cargar."
                no_es: dict[str, str | None] = {"elemento": None, "motivo": motivo}
                return {"artefacto_id": None, "creado": False, "tipos_de_vano": 0, "omitidos": [no_es]}
            return {"artefacto_id": ya["id"], "creado": False, "tipos_de_vano": 0, "omitidos": []}

        catalogo = await self._conceptos.conceptos_por_clave(sorted({c for e in ELEMENTOS for c in e.claves}))
        elementos: list[dict[str, Any]] = []
        omitidos: list[dict[str, str | None]] = []
        for e in ELEMENTOS:
            conceptos = [{"concepto_id": f["id"]} for c in e.claves if (f := catalogo.get(c)) is not None and f["activo"]]
            if not conceptos:
                omitidos.append({"elemento": e.nombre, "motivo": f"Ningún concepto está activo en el catálogo: {', '.join(e.claves)}."})
                continue
            elementos.append(
                {
                    "nombre": e.nombre, "cara": e.cara, "regla": e.regla, "cantidad": Decimal(1), "va": e.viene_puesto,
                    "tipos": list(e.tipos) if e.tipos is not None else None, "conceptos": conceptos,
                }
            )
        if not elementos:
            omitidos.append({"elemento": None, "motivo": "No se dio de alta: ninguno de sus conceptos está en el catálogo."})
            return {"artefacto_id": None, "creado": False, "tipos_de_vano": 0, "omitidos": omitidos}

        async with self._uow:
            await self._catalogos.asegurar_unidad("pza", "Pieza", autor_id)
            await self._catalogos.asegurar_familia(FAMILIA, autor_id)
            await self._uow.commit()
        creado = await self._artefactos.crear(
            {
                "nombre": NOMBRE, "forma": "vano", "tipos": [{"clave": c, "nombre": n} for c, n in TIPOS], "elementos": elementos,
                "clave_propuesta": CLAVE_PROPUESTA, "unidad": "pza", "familia": FAMILIA,
            },
            autor_id=autor_id, rol=rol,
        )
        async with self._uow:
            if not await self._vanos.hay_alguna():
                await self._vanos.sembrar(autor_id)
            tipos = await self._repo.asignar_a_los_tipos_sin_artefacto(creado["raiz_id"])
            await self._uow.commit()
        return {"artefacto_id": creado["id"], "creado": True, "tipos_de_vano": tipos, "omitidos": omitidos}
