"""Puerto de los recintos de la red de muros (migración 0167): los muros de una hoja, las líneas divisorias, los espacios confirmados con su contorno, las caras de los tramos
y las subzonas de piso."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioRecintos"]


@runtime_checkable
class RepositorioRecintos(Protocol):
    async def claves_de_tipos(self) -> list[str]:
        """Las claves de tipo de espacio que acepta la organización (catálogo, 0177)."""
        ...

    # ── Lectura de la hoja ──────────────────────────────────────────────────────────────────────────────

    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        """`{id, obra_id, escala_m_por_unidad, nivel_id}` (el nivel del catálogo de su nivel de obra, si lo tiene); `None` si no existe o no es visible."""
        ...

    async def segmentos(self, plano_id: UUID, version_plano: int) -> dict[str, list[dict[str, Any]]]:
        """`{tramos: [{trazo_id, ax, ay, bx, by, grosor_m, alineacion, espacio_izq_id, espacio_der_id}], divisorias: [{id, x1, y1, x2, y2, nodo_ini_id, nodo_fin_id}],
        nodos: [{id, x, y}]}`: los tramos van de nodo a nodo (sus coordenadas son las de sus nodos)."""
        ...

    async def notas(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]:
        """Los textos del plano: `[{x, y, texto}]`."""
        ...

    async def confirmados(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]:
        """Los espacios de la hoja cuyo contorno sigue a la red (`contorno_origen = 'red'`): `{id, obra_id, nombre, tipo, firma_recinto, x, y, area_m2, area_pano_m2,
        area_ajustada, recinto_cerrado}` (`x`, `y` del punto interior)."""
        ...

    async def hay_caras(self, plano_id: UUID, version_plano: int) -> bool:
        """¿Algún tramo de la hoja tiene un espacio en alguna de sus caras?"""
        ...

    async def versiones_con_cuartos(self, plano_id: UUID) -> list[int]:
        """Las versiones de la hoja que tienen espacios cuyo contorno sigue a la red."""
        ...

    async def reescalar_lo_dibujado(self, plano_id: UUID) -> None:
        """Vuelve a medir, con la escala de la hoja, los contornos dibujados (sin m² ajustados) y las subzonas (0239)."""
        ...

    async def nombres_de_espacios(self, obra_id: UUID) -> list[str]: ...

    async def espacio(self, espacio_id: UUID) -> dict[str, Any] | None:
        """`{id, obra_id, nombre, tipo, contorno_origen, plano_id, version_plano, firma_recinto, area_m2, area_ejes_m2, area_pano_m2, area_ajustada, recinto_cerrado}`."""
        ...

    async def nodo_cercano(self, plano_id: UUID, version_plano: int, x: float, y: float, tolerancia: float) -> dict[str, Any] | None:
        """El nodo de la red más cercano a `(x, y)` a `tolerancia` (unidades de plano) o menos: `{id, x, y}`."""
        ...

    # ── Escritura de los espacios confirmados ───────────────────────────────────────────────────────────

    async def crear_espacio_de_recinto(self, *, obra_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID:
        """Alta de un espacio con su contorno de la red. `datos`: `{nombre, tipo, nivel_id, plano_id, version_plano, firma, ejes, pano, punto, area_ejes_m2, area_pano_m2}`
        (`ejes`, `pano` y `punto` como WKT)."""
        ...

    async def vincular_espacio_a_recinto(self, espacio_id: UUID, datos: dict[str, Any]) -> None:
        """Un espacio que ya existía sin contorno pasa a seguir un recinto (mismos datos de contorno)."""
        ...

    async def fijar_recinto(
        self, espacio_id: UUID, *, ejes: str | None, pano: str | None, punto: str | None, area_ejes_m2: float | None, area_pano_m2: float | None, firma: str | None, cerrado: bool
    ) -> bool:
        """Recalcula el contorno de un espacio confirmado (función `app.espacio_fijar_recinto`, que no exige ser Control de obra)."""
        ...

    async def fijar_caras(self, plano_id: UUID, version_plano: int, caras: dict[UUID, tuple[UUID | None, UUID | None]]) -> int:
        """Deja en cada tramo el espacio de su lado izquierdo y de su lado derecho; solo escribe los que cambian. Devuelve cuántos cambió."""
        ...

    async def fijar_contorno_dibujado(self, espacio_id: UUID, *, plano_id: UUID, version_plano: int, pano: str, area_pano_m2: float) -> None:
        """Opción a paño: el contorno del espacio es el que se dibujó (deja de seguir a la red y suelta sus caras)."""
        ...

    async def quitar_contorno(self, espacio_id: UUID) -> None:
        """El espacio vuelve a ser `manual`: sin contorno ni caras (conserva nombre, tipo y m²)."""
        ...

    async def contorno_del_espacio(self, espacio_id: UUID) -> dict[str, Any] | None:
        """`{pano: [[x, y]…], huecos_pano: [[[x, y]…]…], ejes: …}` del espacio, o `None` si no tiene contorno."""
        ...

    # ── Línea divisoria ─────────────────────────────────────────────────────────────────────────────────

    async def crear_divisoria(
        self, divisoria_id: UUID, *, plano_id: UUID, version_plano: int, x1: float, y1: float, x2: float, y2: float,
        nodo_ini_id: UUID | None, nodo_fin_id: UUID | None, autor_id: UUID,
    ) -> None: ...

    async def divisoria(self, divisoria_id: UUID) -> dict[str, Any] | None:
        """`{id, plano_id, version_plano, x1, y1, x2, y2, nodo_ini_id, nodo_fin_id}`."""
        ...

    async def divisorias(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]: ...

    async def quitar_divisoria(self, divisoria_id: UUID) -> None: ...

    # ── Recintos descartados (0176) ─────────────────────────────────────────────────────────────────────

    async def descartados(self, plano_id: UUID, version_plano: int) -> list[str]:
        """Las firmas de los recintos que Control de obra descartó en la hoja."""
        ...

    async def descartar(self, plano_id: UUID, version_plano: int, firma: str, *, autor_id: UUID) -> None:
        """Descarta el recinto de esa firma (idempotente)."""
        ...

    async def recuperar(self, plano_id: UUID, version_plano: int, firma: str) -> bool:
        """Deja de descartarlo; falso si no estaba descartado."""
        ...

    # ── Subzonas de piso ────────────────────────────────────────────────────────────────────────────────

    async def subzonas(self, espacio_id: UUID) -> list[dict[str, Any]]:
        """`[{id, espacio_id, obra_id, nombre, acabado, concepto_id, area_m2, vertices: [[x, y]…]}]`."""
        ...

    async def subzona(self, subzona_id: UUID) -> dict[str, Any] | None: ...

    async def crear_subzona(
        self, *, espacio_id: UUID, obra_id: UUID, nombre: str, acabado: str | None, poligono: str, area_m2: Any, autor_id: UUID, concepto_id: UUID | None = None
    ) -> UUID: ...

    async def cambiar_subzona(
        self, subzona_id: UUID, *, nombre: str, acabado: str | None, poligono: str, area_m2: Any, concepto_id: UUID | None = None
    ) -> None: ...

    async def borrar_subzona(self, subzona_id: UUID) -> None: ...
