"""Dónde está parado cada castillo de la red y a qué nivel pertenece (D-662): los tramos que llegan a su punto (comparten su nodo o pasan por él) y las losas dibujadas que lo tocan, con la
tolerancia de los muros (medio grosor + 5 cm, mínimo 8 cm). La decisión la toma el dominio (`castillos_por_nivel`); aquí solo se leen los datos. RLS por organización."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.niveles_de_piso_a_techo_sql import (
    RepositorioNivelesDePisoATechoSQL,
    niveles_de_la_obra,
)
from obractrl.domain.cuantificacion.castillos_por_nivel import (
    TramoQueLlega,
    UbicacionDeCastillo,
    nivel_del_castillo,
)
from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import (
    acero_del_nivel,
    nivel_de_cada_muro,
)

__all__ = ["ubicar_castillos"]

_SQL = """
select c.id as castillo_id,
       coalesce((
         select jsonb_agg(jsonb_build_object('trazo_id', t.id,
                  'posicion_m', ST_LineLocatePoint(app.geometria_efectiva(t.id, t.geometria), g.punto) * ST_Length(app.geometria_efectiva(t.id, t.geometria)) * g.escala))
           from muro_tramo mt join trazo t on t.id = mt.trazo_id
          where mt.plano_id = c.plano_id and t.hueco_de is null and not t.propuesta
            and ST_DWithin(g.punto, app.geometria_efectiva(t.id, t.geometria), greatest(0.08, coalesce(t.grosor_m, 0) / 2 + 0.05) / g.escala)
       ), '[]'::jsonb) as llegan,
       coalesce((
         select jsonb_agg(distinct tl.losa_zona_id)
           from trazo tl join losa_zona z on z.id = tl.losa_zona_id and not z.sin_losa
          where tl.plano_id = c.plano_id and tl.hueco_de is null
            and ST_DWithin(g.punto, app.geometria_efectiva(tl.id, tl.geometria), greatest(0.08, coalesce(tc.grosor_m, 0) / 2 + 0.05) / g.escala)
       ), '[]'::jsonb) as zonas
  from muro_castillo c
  join plano p on p.id = c.plano_id
  join trazo tc on tc.id = c.cargo_tramo_id
 cross join lateral (
       select coalesce(p.escala_m_por_unidad, 1) as escala,
              case when c.nodo_id is not null then (select n.geometria from muro_nodo n where n.id = c.nodo_id)
                   else (select ST_LineInterpolatePoint(e.g, least(1.0, greatest(0.0, c.distancia_m / nullif(ST_Length(e.g) * coalesce(p.escala_m_por_unidad, 1), 0))))
                           from (select app.geometria_efectiva(t.id, t.geometria) as g from trazo t where t.id = c.tramo_id) e) end as punto
       ) g
 where p.obra_id = :o and not c.suprimido and g.punto is not null
   and (cast(:p as uuid) is null or c.plano_id = :p)
 order by c.created_at, c.id
"""


def _lista(valor: Any) -> list[Any]:
    return valor if isinstance(valor, list) else json.loads(valor)


async def ubicar_castillos(sesion: AsyncSession, obra_id: UUID, plano_id: UUID | None = None) -> dict[str, UbicacionDeCastillo]:
    """``castillo_id`` → su nivel, su acero y los tramos de los que sale su alto. En una obra sin niveles dados de alta no hay nivel ni acero (se pagan como siempre) y el alto sale del mayor de
    los tramos que llegan al punto."""
    niveles = await niveles_de_la_obra(sesion, obra_id)
    reales = {n.id: n for n in niveles if n.id is not None}
    filas = (await sesion.execute(text(_SQL), {"o": str(obra_id), "p": str(plano_id) if plano_id else None})).mappings().all()
    if not filas:
        return {}
    ramas = {
        str(f["id"]): str(f["nombre"])
        for f in (
            await sesion.execute(text("select n.id, n.nombre from prototipo_nodo n join obra o on o.prototipo_id = n.prototipo_id where o.id = :o"), {"o": str(obra_id)})
        ).mappings().all()
    }
    llegan_de = {str(f["castillo_id"]): [TramoQueLlega(str(t["trazo_id"]), float(t["posicion_m"])) for t in _lista(f["llegan"])] for f in filas}
    trazos = sorted({t.trazo_id for lista in llegan_de.values() for t in lista})
    muros = await RepositorioNivelesDePisoATechoSQL(sesion).muros_de_la_obra(obra_id, trazos) if trazos else []
    nivel_de_tramo = {t: n for t, (n, _o) in nivel_de_cada_muro(niveles, muros).items()}
    salida: dict[str, UbicacionDeCastillo] = {}
    for f in filas:
        cid = str(f["castillo_id"])
        zonas = [reales[str(z)] for z in _lista(f["zonas"]) if str(z) in reales]
        dado = nivel_del_castillo(llegan_de[cid], zonas, nivel_de_tramo)
        salida[cid] = UbicacionDeCastillo(dado.nivel, acero_del_nivel(dado.nivel, reales, ramas), dado.cuentan)
    return salida
