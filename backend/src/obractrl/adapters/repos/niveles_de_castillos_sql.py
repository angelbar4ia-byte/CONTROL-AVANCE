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

# Tres conjuntos (castillos, muros con su caja, losas) que se calculan una vez y se cruzan por la caja: antes cada castillo llamaba `app.geometria_efectiva` contra cada muro. Un muro
# (línea) no admite huecos: solo un área, así que `geometria_efectiva` se aplica a las losas y no a los muros.
_SQL = """
with castillos as materialized (
  select c.id, c.plano_id, c.created_at, coalesce(p.escala_m_por_unidad, 1) as escala, greatest(0.08, coalesce(tc.grosor_m, 0) / 2 + 0.05) as cerca_m,
         case when c.nodo_id is not null then n.geometria
              else ST_LineInterpolatePoint(tt.geometria, least(1.0, greatest(0.0, c.distancia_m / nullif(ST_Length(tt.geometria) * coalesce(p.escala_m_por_unidad, 1), 0)))) end as punto
    from muro_castillo c
    join plano p on p.id = c.plano_id
    join trazo tc on tc.id = c.cargo_tramo_id
    left join muro_nodo n on n.id = c.nodo_id
    left join trazo tt on tt.id = c.tramo_id
   where p.obra_id = :o and not c.suprimido and (cast(:p as uuid) is null or c.plano_id = :p)
), muros as materialized (
  select t.id, mt.plano_id, t.geometria as linea, r.cerca, ST_Expand(t.geometria, r.cerca) as caja
    from muro_tramo mt
    join plano p on p.id = mt.plano_id
    join trazo t on t.id = mt.trazo_id and t.hueco_de is null and not t.propuesta
   cross join lateral (select (greatest(0.08, coalesce(t.grosor_m, 0) / 2 + 0.05) / coalesce(p.escala_m_por_unidad, 1))::float8 as cerca) r
   where p.obra_id = :o and (cast(:p as uuid) is null or mt.plano_id = :p)
), losas as materialized (
  select tl.losa_zona_id, tl.plano_id, app.geometria_efectiva(tl.id, tl.geometria) as area
    from trazo tl
    join plano p on p.id = tl.plano_id
    join losa_zona z on z.id = tl.losa_zona_id and not z.sin_losa
   where p.obra_id = :o and tl.hueco_de is null and (cast(:p as uuid) is null or tl.plano_id = :p)
)
select c.id as castillo_id,
       coalesce((select jsonb_agg(jsonb_build_object('trazo_id', m.id, 'posicion_m', ST_LineLocatePoint(m.linea, c.punto) * ST_Length(m.linea) * c.escala))
                   from muros m where m.plano_id = c.plano_id and m.caja && c.punto and ST_DWithin(c.punto, m.linea, m.cerca)), '[]'::jsonb) as llegan,
       coalesce((select jsonb_agg(distinct l.losa_zona_id)
                   from losas l where l.plano_id = c.plano_id and ST_DWithin(c.punto, l.area, c.cerca_m / c.escala)), '[]'::jsonb) as zonas
  from castillos c
 where c.punto is not null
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
