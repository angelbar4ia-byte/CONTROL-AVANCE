"""SQL de la cimentación como red por nodos (migración 0172). RLS por organización y obra visible."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioCimentacionDeRedSQL"]


class RepositorioCimentacionDeRedSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    "select p.id, p.obra_id, p.escala_m_por_unidad, p.nivel_de_obra_id, n.tipo as nivel_tipo, n.cota_piso_m as nivel_cota_piso_m, nv.numero_de_nivel as nivel_numero "
                    "from plano p left join nivel_de_obra n on n.id = p.nivel_de_obra_id left join nivel nv on nv.id = n.nivel_id where p.id = :p"
                ),
                {"p": str(plano_id)},
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def piso_de_planta_baja(self, obra_id: UUID) -> float:
        valor = (
            await self._sesion.execute(
                text(
                    "select coalesce(n.cota_piso_m, 0) from nivel_de_obra n join nivel nv on nv.id = n.nivel_id "
                    "where n.obra_id = :o and n.tipo = 'planta' order by (nv.numero_de_nivel = 1) desc nulls last, n.cota_piso_m nulls last, nv.orden limit 1"
                ),
                {"o": str(obra_id)},
            )
        ).scalar_one_or_none()
        return float(valor) if valor is not None else 0.0

    async def tipos_de_la_hoja(self, plano_id: UUID, version_plano: int) -> dict[UUID, dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    "select c.trazo_id, c.tipo, c.elemento_clave, c.aparente, c.espacio_id, c.zona_id from cimentacion_tramo c join muro_tramo mt on mt.trazo_id = c.trazo_id "
                    "join trazo t on t.id = c.trazo_id where mt.plano_id = :p and t.version_plano = :v"
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        return {
            UUID(str(f["trazo_id"])): {
                "tipo": f["tipo"], "elemento_clave": f["elemento_clave"], "aparente": bool(f["aparente"]), "espacio_id": f["espacio_id"], "zona_id": f["zona_id"],
            }
            for f in filas
        }

    async def espacio_existe(self, obra_id: UUID, espacio_id: UUID) -> bool:
        return bool(
            (await self._sesion.execute(text("select 1 from espacio where id = :e and obra_id = :o"), {"e": str(espacio_id), "o": str(obra_id)})).scalar_one_or_none()
        )

    async def elementos_de_los_trazos(self, trazo_ids: list[UUID]) -> dict[UUID, list[str]]:
        salida: dict[UUID, list[str]] = {}
        if not trazo_ids:
            return salida
        ids = [str(i) for i in trazo_ids]
        consultas = (
            ("cimiento", "select trazo_id from cimiento_zona where trazo_id = any(cast(:ids as uuid[]))"),
            ("zapata_corrida", "select trazo_id from zapata_corrida_zona where trazo_id = any(cast(:ids as uuid[]))"),
            ("muro_concreto", "select trazo_id from muro_concreto_zona where trazo_id = any(cast(:ids as uuid[]))"),
            ("contratrabe", "select trazo_id from losa_elemento where trazo_id = any(cast(:ids as uuid[]))"),
        )
        for nombre, sql in consultas:
            for t in (await self._sesion.execute(text(sql), {"ids": ids})).scalars().all():
                salida.setdefault(UUID(str(t)), []).append(nombre)
        return salida

    async def fijar_tipo(
        self, trazo_id: UUID, *, obra_id: UUID, nivel_de_obra_id: UUID, tipo: str, elemento_clave: str | None, aparente: bool, espacio_id: UUID | None, zona_id: UUID | None,
        autor_id: UUID,
    ) -> None:
        await self._sesion.execute(
            text(
                "insert into cimentacion_tramo (trazo_id, org_id, obra_id, nivel_de_obra_id, tipo, elemento_clave, aparente, espacio_id, zona_id, autor_id) "
                "values (:t, cast(current_setting('app.org_id') as uuid), :o, :n, :tipo, :c, :ap, :e, :z, :a) "
                "on conflict (trazo_id) do update set tipo = excluded.tipo, elemento_clave = excluded.elemento_clave, aparente = excluded.aparente, "
                "espacio_id = excluded.espacio_id, zona_id = excluded.zona_id, autor_id = excluded.autor_id"
            ),
            {
                "t": str(trazo_id), "o": str(obra_id), "n": str(nivel_de_obra_id), "tipo": tipo, "c": elemento_clave, "ap": aparente,
                "e": str(espacio_id) if espacio_id else None, "z": str(zona_id) if zona_id else None, "a": str(autor_id),
            },
        )

    async def quitar_elementos(self, trazo_id: UUID) -> None:
        """Borra los elementos de zona que cuelgan del trazo (los de cualquier tipo): al cambiar el tipo del tramo, el elemento anterior deja de escribir."""
        for tabla in ("cimiento_zona", "zapata_corrida_zona", "muro_concreto_zona", "losa_elemento"):
            await self._sesion.execute(text(f"delete from {tabla} where trazo_id = :t"), {"t": str(trazo_id)})  # noqa: S608 (tablas fijas)

    async def crear_elemento(self, tipo: str, *, trazo_id: UUID, zona_id: UUID, elemento_clave: str | None, espacio_id: UUID | None, autor_id: UUID) -> None:
        """Crea el elemento de zona del tipo sobre el trazo del tramo, con los valores por omisión del elemento (la zona fija las cotas; la sección se edita en su panel).
        La cadena de desplante no lleva elemento de zona: su cantidad sale del propio tramo (`cadenas_de_la_obra`)."""
        p = {"z": str(zona_id), "t": str(trazo_id), "c": elemento_clave, "e": str(espacio_id) if espacio_id else None, "a": str(autor_id)}
        if tipo == "contratrabe":
            # Colado y cimbra por ml con pago propio (no se paga dos veces con la losa por m²). La cantidad guardada es la instantánea de la línea; la medida real sale del trazo.
            await self._sesion.execute(
                text(
                    "insert into losa_elemento (org_id, zona_id, elemento_clave, modo, cantidad, pago, trazo_id, espacio_id, autor_id) "
                    "select cast(current_setting('app.org_id') as uuid), :z, :c, 'ml', "
                    "greatest(round(cast(ST_Length(app.geometria_efectiva(t.id, t.geometria)) * coalesce(p.escala_m_por_unidad, 1) as numeric), 3), 0.001), 'propio', t.id, :e, :a "
                    "from trazo t join plano p on p.id = t.plano_id where t.id = :t"
                ),
                p,
            )
        elif tipo == "cimiento_mamposteria":
            await self._sesion.execute(
                text(
                    "insert into cimiento_zona (org_id, zona_id, elemento_clave, trazo_id, espacio_id, autor_id) "
                    "values (cast(current_setting('app.org_id') as uuid), :z, :c, :t, :e, :a)"
                ),
                p,
            )
        elif tipo == "zapata_corrida":
            await self._sesion.execute(
                text(
                    "insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, espacio_id, autor_id) "
                    "values (cast(current_setting('app.org_id') as uuid), :z, :c, :t, :e, :a)"
                ),
                p,
            )
        elif tipo == "muro_concreto":
            await self._sesion.execute(
                text(
                    "insert into muro_concreto_zona (org_id, zona_id, elemento_clave, trazo_id, espacio_id, autor_id) "
                    "values (cast(current_setting('app.org_id') as uuid), :z, :c, :t, :e, :a)"
                ),
                p,
            )

    async def zona_para_cimiento_corrido(self, plano_id: UUID, nivel_de_obra_id: UUID, autor_id: UUID) -> UUID:
        """La zona de la hoja a la que cuelgan los elementos de una cimentación SIN losa (cimiento corrido): la primera que no sea un vacío o, si no hay, una zona «Cimentación» sin
        polígono (no genera cantidades de losa; solo da el nivel, el espacio y las cotas a los elementos)."""
        existente = (
            await self._sesion.execute(
                text("select id from losa_zona where plano_id = :p and not sin_losa order by created_at, id limit 1"), {"p": str(plano_id)}
            )
        ).scalar_one_or_none()
        if existente is not None:
            return UUID(str(existente))
        nuevo = (
            await self._sesion.execute(
                text(
                    "insert into losa_zona (org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m, tipo_de_losa, uso_de_losa, sin_losa, autor_id) "
                    "values (app.current_org_id(), :p, :n, 'Cimentación', 0.50, 0.14, 'maciza', 'cimentacion', false, :a) returning id"
                ),
                {"p": str(plano_id), "n": str(nivel_de_obra_id), "a": str(autor_id)},
            )
        ).scalar_one()
        return UUID(str(nuevo))

    async def fijar_grosor(self, trazo_id: UUID, grosor_m: Decimal) -> None:
        await self._sesion.execute(text("update trazo set grosor_m = :g where id = :t"), {"g": grosor_m, "t": str(trazo_id)})

    async def cadenas_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los tramos de cimentación de tipo cadena de desplante de la obra con su largo NETO en metros (el del eje menos lo que recortan sus nodos). Sin escala calibrada no hay largo."""
        filas = (
            await self._sesion.execute(
                text(
                    "select c.trazo_id, c.zona_id, c.espacio_id, c.aparente, n.nivel_id, "
                    "greatest(ST_Length(app.geometria_efectiva(t.id, t.geometria)) * p.escala_m_por_unidad - mt.recorte_ini_m - mt.recorte_fin_m, 0) as largo_m "
                    "from cimentacion_tramo c join muro_tramo mt on mt.trazo_id = c.trazo_id join trazo t on t.id = c.trazo_id join plano p on p.id = t.plano_id "
                    "join nivel_de_obra n on n.id = c.nivel_de_obra_id "
                    "where c.obra_id = :o and c.tipo = 'cadena_desplante' and p.escala_m_por_unidad is not null order by c.created_at, c.trazo_id"
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def copiar_trazo_a_tramo(
        self, *, de_trazo_id: UUID, nuevo_trazo_id: UUID, plano_id: UUID, version_plano: int, wkt: str, autor_id: UUID, grosor_m: Decimal | None = None
    ) -> None:
        await self._sesion.execute(
            text(
                "insert into trazo (id, org_id, plano_id, version_plano, capa, geometria, fuente, autor_id, grosor_m, alineacion) "
                "select :n, org_id, :p, :v, capa, ST_GeomFromText(:w, 0), fuente, :a, coalesce(cast(:g as numeric), grosor_m), alineacion from trazo where id = :t"
            ),
            {"n": str(nuevo_trazo_id), "p": str(plano_id), "v": version_plano, "w": wkt, "a": str(autor_id), "t": str(de_trazo_id), "g": grosor_m},
        )
