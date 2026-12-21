"""SQL de la ampliación de construcción (S5, migración 0209): dar de alta el nivel o la etapa nuevos de la obra y el precio por m².

RLS acota todo (`app.obra_visible`): ningún método filtra por organización para decidir qué es visible. Dar de alta un
nivel en la obra solo lo permite RLS a Control de obra (0157); el caso de uso lo comprueba antes para dar un mensaje claro.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioAmpliacionesSQL"]

CLAVE_PRECIO_M2 = "cotizacion_precio_m2"
"""El configurable de la organización (cotización al cliente, 0084)."""


class RepositorioAmpliacionesSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    # --- La obra ---------------------------------------------------------
    async def obra(self, obra_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, clave from obra where id = :id"), {"id": str(obra_id)}
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def nivel_del_catalogo(self, nivel_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, clave, descripcion from nivel where id = :id"), {"id": str(nivel_id)}
            )
        ).mappings().first()
        return dict(fila) if fila else None

    # --- Alta del nivel y de la etapa -------------------------------------
    async def consecutivo_libre(self, tabla: str, prefijo: str) -> int:
        """El primer consecutivo `N` tal que `<prefijo><N>` no existe como clave del catálogo (`nivel` o `etapa_constructiva`)."""
        if tabla not in ("nivel", "etapa_constructiva"):  # pragma: no cover — lo llama el propio caso de uso
            raise ValueError(f"Tabla no admitida: {tabla}")
        usadas = (
            await self._sesion.execute(
                text(f"select clave from {tabla} where clave like :patron"),
                {"patron": prefijo.replace("%", r"\%").replace("_", r"\_") + "%"},
            )
        ).scalars().all()
        ocupadas = set(usadas)
        n = 1
        while f"{prefijo}{n}" in ocupadas:
            n += 1
        return n

    async def crear_nivel(self, *, clave: str, descripcion: str, numero_de_nivel: int | None) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into nivel (org_id, clave, descripcion, orden, numero_de_nivel)
                    values (cast(current_setting('app.org_id') as uuid), :clave, :descripcion,
                            coalesce((select max(orden) + 1 from nivel), 0), :numero)
                    returning id
                    """
                ),
                {"clave": clave, "descripcion": descripcion, "numero": numero_de_nivel},
            )
        ).scalar_one()

    async def numero_de_la_planta_nueva(self, obra_id: UUID) -> int | None:
        """La planta que sigue en la obra: la última planta + 1 (la primera es 1). `None` si ya no cabe (el tope es 99)."""
        ultima = (
            await self._sesion.execute(
                text(
                    "select max(app.numero_de_nivel(nivel_id)) from nivel_de_obra "
                    "where obra_id = :o and tipo = 'planta'"
                ),
                {"o": str(obra_id)},
            )
        ).scalar()
        numero = 1 if ultima is None else int(ultima) + 1
        return numero if numero <= 99 else None

    async def poner_nivel_en_la_obra(self, obra_id: UUID, nivel_id: UUID, *, autor_id: UUID) -> UUID:
        """El nivel del catálogo entra a la obra como una planta, sin cotas (Control de obra las captura después)."""
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo, autor_id)
                    values (cast(current_setting('app.org_id') as uuid), :o, :n, 'planta', :a)
                    returning id
                    """
                ),
                {"o": str(obra_id), "n": str(nivel_id), "a": str(autor_id)},
            )
        ).scalar_one()

    async def crear_etapa(self, *, nivel_id: UUID, clave: str, descripcion: str) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into etapa_constructiva (org_id, nivel_id, clave, descripcion, orden)
                    values (cast(current_setting('app.org_id') as uuid), :nivel, :clave, :descripcion,
                            coalesce((select max(orden) + 1 from etapa_constructiva where nivel_id = :nivel), 0))
                    returning id
                    """
                ),
                {"nivel": str(nivel_id), "clave": clave, "descripcion": descripcion},
            )
        ).scalar_one()

    async def asignar_numero_de_azotea(self, obra_id: UUID) -> int | None:
        """La azotea siempre es la última planta + 1: al sumar una planta se recorre (misma regla que `niveles_de_obra`, 0157)."""
        return (
            await self._sesion.execute(
                text(
                    """
                    update nivel set numero_de_nivel = sub.numero
                      from (
                        select a.nivel_id, (select max(app.numero_de_nivel(p.nivel_id)) + 1 from nivel_de_obra p
                                             where p.obra_id = :o and p.tipo = 'planta') as numero
                          from nivel_de_obra a where a.obra_id = :o and a.tipo = 'azotea'
                      ) sub
                     where nivel.id = sub.nivel_id and sub.numero is not null and sub.numero <= 100
                       and nivel.numero_de_nivel is distinct from sub.numero
                    returning nivel.numero_de_nivel
                    """
                ),
                {"o": str(obra_id)},
            )
        ).scalar_one_or_none()

    async def anotar_lo_creado(
        self,
        linea_id: UUID,
        *,
        nivel_id: UUID | None,
        etapa_id: UUID | None,
        precio_m2: Decimal | None,
        cotizacion: Decimal | None,
    ) -> None:
        """Deja en la línea lo que se dio de alta (con ello no se duplica) y la cotización de referencia si la hay."""
        await self._sesion.execute(
            text(
                """
                update solicitud_cambio_linea
                   set nivel_creado_id = cast(:nivel as uuid),
                       etapa_creada_id = cast(:etapa as uuid),
                       precio_m2_referencia = :precio,
                       cotizacion_referencia = :cotizacion
                 where id = :id
                """
            ),
            {
                "id": str(linea_id),
                "nivel": str(nivel_id) if nivel_id else None,
                "etapa": str(etapa_id) if etapa_id else None,
                "precio": precio_m2,
                "cotizacion": cotizacion,
            },
        )

    # --- El precio por m² -------------------------------------------------
    async def precio_pactado(self, obra_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                # `usuario` también está bajo RLS: el nombre solo llega si quien consulta puede ver a esa persona
                # (hoy, de su organización); si no, queda en `None` y la pantalla usa su respaldo.
                text(
                    """
                    select p.obra_id, p.precio_m2, p.nota, p.fijado_por, p.updated_at,
                           u.nombre as fijado_por_nombre
                      from obra_precio_m2 p
                      left join usuario u on u.id = p.fijado_por
                     where p.obra_id = :o
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def precio_de_la_organizacion(self) -> Decimal | None:
        valor = (
            await self._sesion.execute(
                text(
                    """
                    select valor from configuracion
                     where clave = :clave and ambito = 'global' and ambito_id is null and vigente_hasta is null
                     limit 1
                    """
                ),
                {"clave": CLAVE_PRECIO_M2},
            )
        ).scalar()
        if valor is None or not isinstance(valor, (int, float, str)):
            return None
        return Decimal(str(valor))

    async def fijar_precio_pactado(
        self, obra_id: UUID, precio_m2: Decimal, nota: str | None, *, usuario_id: UUID
    ) -> None:
        await self._sesion.execute(
            text(
                """
                insert into obra_precio_m2 (obra_id, org_id, precio_m2, nota, fijado_por)
                values (:o, cast(current_setting('app.org_id') as uuid), :precio, :nota, :u)
                on conflict (obra_id) do update
                   set precio_m2 = excluded.precio_m2, nota = excluded.nota, fijado_por = excluded.fijado_por
                """
            ),
            {"o": str(obra_id), "precio": precio_m2, "nota": nota, "u": str(usuario_id)},
        )

    async def quitar_precio_pactado(self, obra_id: UUID) -> bool:
        r = await self._sesion.execute(text("delete from obra_precio_m2 where obra_id = :o"), {"o": str(obra_id)})
        return bool(r.rowcount)
