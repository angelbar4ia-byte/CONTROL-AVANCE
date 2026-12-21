"""Casos de uso de la entrega al ERP externo (S6, D-660).

Control de obra y Costos bajan un paquete con lo que ya autorizaron las
solicitudes de cambio. **Solo lectura sobre lo autorizado**: ObraCtrl no escribe
en el ERP ni lo llama; lo único que se agrega es su propia bitácora de entregas.

* `ConsultarEntregaAlErp` — vista previa: qué saldría, cuántas líneas son nuevas
  y cuántas ya se entregaron. No registra nada.
* `GenerarEntregaAlErp` — arma el paquete, lo registra (quién, cuándo, filtros,
  hash, filas) y marca las líneas como entregadas. Re-exportar lo ya entregado
  exige confirmarlo.
* `ListarEntregasAlErp` / `ObtenerEntregaAlErp` — la bitácora y el contenido de
  una entrega, tal como salió.

El punto de extensión de S4 (insumos y requisición para compras) es
`domain.obras.entrega_erp.HOJAS`: se agrega su hoja y aquí se le pasan sus filas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from obractrl.domain.obras.entrega_erp import (
    ESQUEMA_VERSION,
    ErrorDeEntregaAlErp,
    armar_fila,
    exigir_que_entregue,
    exigir_rango,
    hash_del_contenido,
)
from obractrl.domain.shared.diccionario import Rol

__all__ = [
    "FILAS_DE_VISTA_PREVIA",
    "ComandoGenerarEntrega",
    "ConsultarEntregaAlErp",
    "EntregaNoEncontrada",
    "EntregaYaExportada",
    "FiltrosDeEntrega",
    "GenerarEntregaAlErp",
    "ListarEntregasAlErp",
    "ObtenerEntregaAlErp",
    "SinLineasQueEntregar",
]

FILAS_DE_VISTA_PREVIA = 200
"""Tope de filas que devuelve la vista previa; el total y los conteos son de todo."""

_TIPOS = ("extra_catalogo", "alta_catalogo", "fuera_catalogo", "sustitucion")
_FORMATOS = ("csv", "json", "xlsx")


class EntregaNoEncontrada(LookupError):
    """La entrega no existe o está fuera de tu alcance."""


class SinLineasQueEntregar(ErrorDeEntregaAlErp):
    """Con esos filtros no hay nada que entregar."""


class EntregaYaExportada(ErrorDeEntregaAlErp):
    """Hay líneas que ya se entregaron y no se confirmó volver a entregarlas."""

    def __init__(self, mensaje: str, ya_exportadas: int, total: int) -> None:
        super().__init__(mensaje, campo="confirmar_reexportacion")
        self.ya_exportadas = ya_exportadas
        self.total = total


@dataclass(frozen=True, slots=True)
class FiltrosDeEntrega:
    obra_id: UUID
    desde: date | None = None
    hasta: date | None = None
    tipos: tuple[str, ...] = ()
    solo_no_exportado: bool = True
    """Por defecto solo lo que aún no se entregó; `False` incluye lo ya entregado."""

    def validar(self) -> None:
        exigir_rango(self.desde, self.hasta)
        for tipo in self.tipos:
            if tipo not in _TIPOS:
                raise ErrorDeEntregaAlErp(
                    f"Tipo de línea desconocido: {tipo}.", campo="tipos"
                )

    def como_dict(self) -> dict[str, Any]:
        return {
            "desde": self.desde.isoformat() if self.desde else None,
            "hasta": self.hasta.isoformat() if self.hasta else None,
            "tipos": list(self.tipos),
            "solo_no_exportado": self.solo_no_exportado,
        }


@dataclass(frozen=True, slots=True)
class VistaPrevia:
    esquema_version: str
    total: int
    nuevas: int
    ya_exportadas: int
    hash_contenido: str
    filas: list[dict[str, Any]] = field(default_factory=list)
    """Hasta `FILAS_DE_VISTA_PREVIA`; cada una con `ya_exportada` y `ultima_entrega`."""


@dataclass(frozen=True, slots=True)
class ComandoGenerarEntrega:
    filtros: FiltrosDeEntrega
    formato: str
    usuario_id: UUID
    rol: Rol
    nota: str | None = None
    confirmar_reexportacion: bool = False


def _incluidas(registros: list[dict[str, Any]], solo_no_exportado: bool) -> list[dict[str, Any]]:
    if solo_no_exportado:
        return [r for r in registros if not r["ya_exportada"]]
    return registros


class ConsultarEntregaAlErp:
    """`GET /obras/{id}/entrega-erp/vista-previa` — qué saldría, sin registrar nada."""

    def __init__(self, *, entregas) -> None:
        self._entregas = entregas

    async def ejecutar(self, filtros: FiltrosDeEntrega, rol: Rol) -> VistaPrevia:
        exigir_que_entregue(rol)
        filtros.validar()
        registros = await self._entregas.lineas_autorizadas(
            filtros.obra_id, desde=filtros.desde, hasta=filtros.hasta, tipos=filtros.tipos
        )
        incluidas = _incluidas(registros, filtros.solo_no_exportado)
        filas = [armar_fila(r) for r in incluidas]
        return VistaPrevia(
            esquema_version=ESQUEMA_VERSION,
            total=len(incluidas),
            nuevas=sum(1 for r in incluidas if not r["ya_exportada"]),
            ya_exportadas=sum(1 for r in incluidas if r["ya_exportada"]),
            hash_contenido=hash_del_contenido("lineas", filas),
            filas=[
                {**fila, "ya_exportada": r["ya_exportada"], "ultima_entrega": r["ultima_entrega"]}
                for fila, r in zip(filas[:FILAS_DE_VISTA_PREVIA], incluidas, strict=False)
            ],
        )


class GenerarEntregaAlErp:
    """`POST /obras/{id}/entregas-erp` — arma, registra y marca lo entregado."""

    def __init__(self, *, entregas, uow) -> None:
        self._entregas = entregas
        self._uow = uow

    async def ejecutar(self, cmd: ComandoGenerarEntrega) -> dict[str, Any]:
        exigir_que_entregue(cmd.rol)
        cmd.filtros.validar()
        if cmd.formato not in _FORMATOS:
            raise ErrorDeEntregaAlErp(
                f"Formato desconocido: {cmd.formato} (csv, json o xlsx).", campo="formato"
            )
        async with self._uow:
            # Serializa a quien pide «lo no exportado» al mismo tiempo en la misma obra.
            await self._entregas.bloquear_obra(cmd.filtros.obra_id)
            registros = await self._entregas.lineas_autorizadas(
                cmd.filtros.obra_id,
                desde=cmd.filtros.desde,
                hasta=cmd.filtros.hasta,
                tipos=cmd.filtros.tipos,
            )
            incluidas = _incluidas(registros, cmd.filtros.solo_no_exportado)
            if not incluidas:
                raise SinLineasQueEntregar(
                    "Con esos filtros no hay líneas autorizadas por entregar.",
                    campo="filtros",
                )
            reexportadas = sum(1 for r in incluidas if r["ya_exportada"])
            if reexportadas and not cmd.confirmar_reexportacion:
                raise EntregaYaExportada(
                    f"{reexportadas} de {len(incluidas)} líneas ya se entregaron antes. "
                    "Confirma que quieres volver a entregarlas o pide solo lo no exportado.",
                    ya_exportadas=reexportadas,
                    total=len(incluidas),
                )
            filas = [armar_fila(r) for r in incluidas]
            hash_contenido = hash_del_contenido("lineas", filas)
            registro = await self._entregas.registrar(
                {
                    "obra_id": cmd.filtros.obra_id,
                    "esquema_version": ESQUEMA_VERSION,
                    "formato": cmd.formato,
                    "filtros": cmd.filtros.como_dict(),
                    "hash_contenido": hash_contenido,
                    "filas_reexportadas": reexportadas,
                    "nota": (cmd.nota or "").strip() or None,
                    "contenido": filas,
                    "linea_ids": [r["id"] for r in incluidas],
                    "generado_por": cmd.usuario_id,
                }
            )
            await self._uow.commit()
        return {
            "id": registro["id"],
            "numero": registro["numero"],
            "generado_en": registro["generado_en"],
            "esquema_version": ESQUEMA_VERSION,
            "formato": cmd.formato,
            "filas": len(filas),
            "filas_reexportadas": reexportadas,
            "hash_contenido": hash_contenido,
        }


class ListarEntregasAlErp:
    """`GET /obras/{id}/entregas-erp` — la bitácora de la obra."""

    def __init__(self, *, entregas) -> None:
        self._entregas = entregas

    async def ejecutar(self, obra_id: UUID, rol: Rol) -> list[dict[str, Any]]:
        exigir_que_entregue(rol)
        return await self._entregas.listar(obra_id)


class ObtenerEntregaAlErp:
    """`GET /entregas-erp/{id}` — una entrega con sus filas, tal como salieron."""

    def __init__(self, *, entregas) -> None:
        self._entregas = entregas

    async def ejecutar(self, entrega_id: UUID, rol: Rol) -> dict[str, Any]:
        exigir_que_entregue(rol)
        entrega = await self._entregas.obtener(entrega_id)
        if entrega is None:
            raise EntregaNoEncontrada(
                f"La entrega {entrega_id} no existe o está fuera de tu alcance."
            )
        return entrega
