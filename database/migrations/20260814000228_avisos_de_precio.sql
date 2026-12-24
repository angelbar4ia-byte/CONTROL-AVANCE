-- ============================================================
-- ObraCtrl · 0228 · Avisar que un precio pedido ya se resolvió
--
-- La solicitud de precio (0225) se atiende sola cuando el concepto estrena precio, por el camino que sea: el catálogo global, una
-- carga de Excel o una corrección. Por eso el aviso no sale de un solo lugar: aquí queda anotado cuáles ya se avisaron y, después de
-- cualquiera de esos pasos, se toman las que falten. Tomar y anotar es un solo paso, así que nadie recibe dos veces el mismo aviso.
-- ============================================================

alter table solicitud_precio add column avisada_en timestamptz;
comment on column solicitud_precio.avisada_en is 'Cuándo se tomó para avisarle a quien la pidió que se resolvió (0228). Nulo y resuelta: falta avisar.';

-- Lo que se resolvió antes de que hubiera avisos no se avisa ahora.
update solicitud_precio set avisada_en = now() where estado <> 'pendiente';

create index ix_solicitud_precio_por_avisar on solicitud_precio (org_id) where estado <> 'pendiente' and avisada_en is null;
-- La hoja busca la última solicitud de cada renglón, no solo la pendiente: si se rechazó, dice por qué.
create index ix_solicitud_precio_ultima_del_concepto on solicitud_precio (concepto_id, pedida_en desc);
create index ix_solicitud_precio_ultima_del_renglon on solicitud_precio (renglon_id, pedida_en desc);

create function app.tomar_precios_por_avisar()
returns table (pedida_por uuid, resuelta_por uuid, estado text, respuesta text, clave text, descripcion text, hoja text, le_faltan bigint)
language sql security definer set search_path = public, pg_temp as $$
  with tomadas as (
    update solicitud_precio s
       set avisada_en = now()
     where s.org_id = app.current_org_id() and s.estado <> 'pendiente' and s.avisada_en is null
    returning s.*
  )
  select t.pedida_por, t.resuelta_por, t.estado, t.respuesta, c.clave, t.descripcion, h.folio || ' · ' || h.nombre,
         (select count(*) from solicitud_precio p where p.org_id = t.org_id and p.pedida_por = t.pedida_por and p.estado = 'pendiente')
    from tomadas t
    left join concepto c on c.id = t.concepto_id
    left join hoja_presupuesto h on h.id = t.hoja_id
   order by t.pedida_en, t.id
$$;
comment on function app.tomar_precios_por_avisar() is
  'Las solicitudes de precio resueltas que nadie ha avisado; al tomarlas quedan anotadas (0228). Es `security definer` porque quien pone un precio en vigor no siempre puede escribir la solicitud.';
revoke all on function app.tomar_precios_por_avisar() from public;
grant execute on function app.tomar_precios_por_avisar() to obractrl_api;
