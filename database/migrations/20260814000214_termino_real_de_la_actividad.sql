-- ============================================================
-- ObraCtrl · 0214 · La fecha real de término de una actividad
--
-- QUÉ FALTABA
--
-- El desfase (§6) de una actividad terminada se mide contra su fecha real de
-- término, y esa fecha no se guardaba en ningún lado: el motor leía
-- `fecha_termino`, que es la **planeada** y que ningún flujo reescribe al
-- concluir. Resultado: una actividad con 37 días de atraso al 99 % pasaba a
-- cero en cuanto llegaba al 100 %, y el historial de atrasos se perdía.
--
-- QUÉ SE GUARDA
--
-- `fecha_real_termino` = el día en que el trabajo quedó hecho, no el día en que
-- alguien firmó el cierre:
--   · si el avance llegó al 100 %, el día de la bitácora en que la suma alcanzó
--     `cant_base` y ya no volvió a bajar;
--   · si se cerró (`concluida`) sin llegar al 100 %, el último día con trabajo
--     registrado;
--   · sin bitácora, el día en que la base se enteró.
-- Nula = no ha terminado.
--
-- POR QUÉ UN TRIGGER
--
-- El avance entra por la API y también por PowerSync (D5), que no pasa por
-- ningún caso de uso. Se recalcula de la bitácora cada vez, en lugar de sellar
-- "hoy", porque una captura sin señal llega días después de hecha y en
-- cualquier orden. Si el avance baja o la cantidad base crece, se limpia sola.
-- ============================================================

alter table actividad add column fecha_real_termino date;

comment on column actividad.fecha_real_termino is
  'Día en que el trabajo terminó de verdad (0214): lo deriva app.actividad_termino_real de la bitácora de avance. Nulo = no ha terminado. `fecha_termino` es la planeada.';

create or replace function app.actividad_termino_real()
returns trigger
language plpgsql
security definer
set search_path = app, public
as $$
declare
  v_fecha date;
begin
  if new.avance_pct < 100 and new.estatus <> 'concluida' then
    new.fecha_real_termino := null;
    return new;
  end if;

  if new.avance_pct >= 100 then
    with por_dia as (
      select r.fecha, sum(sum(r.delta_ejecutado)) over (order by r.fecha) as acumulado
        from registro_avance r
       where r.actividad_id = new.id
       group by r.fecha
    ),
    marcado as (
      -- Mismo redondeo que `avance_pct`: si no, 99.996 % sería 100 aquí y no allá.
      select fecha, round((acumulado / new.cant_base) * 100, 2) >= 100 as completo
        from por_dia
    )
    select min(m.fecha) into v_fecha
      from marcado m
     where m.completo
       and not exists (
         select 1 from marcado x where x.fecha > m.fecha and not x.completo
       );
  else
    select max(r.fecha) into v_fecha
      from registro_avance r
     where r.actividad_id = new.id and r.delta_ejecutado > 0;
  end if;

  if v_fecha is null and tg_op = 'UPDATE' then
    v_fecha := old.fecha_real_termino;
  end if;
  new.fecha_real_termino := coalesce(v_fecha, current_date);
  return new;
end;
$$;

comment on function app.actividad_termino_real() is
  '§6: deriva actividad.fecha_real_termino de registro_avance (0214).';

-- Los BEFORE corren por orden alfabético: este va después de
-- `trg_actividad_recalcular`, así que ya ve el `avance_pct` nuevo.
create trigger trg_actividad_termino_real
  before insert or update of cant_base, cant_ejecutada, cant_programada, estatus
  on actividad
  for each row execute function app.actividad_termino_real();

-- --- Lo que ya había terminado ----------------------------------------------
-- Con la misma regla. Lo que no tiene bitácora toma la validación de su cierre;
-- sin ninguna de las dos se queda nulo: la fecha no se sabe y no se inventa.
with por_dia as (
  select r.actividad_id, r.fecha, a.cant_base, a.avance_pct,
         sum(sum(r.delta_ejecutado)) over (partition by r.actividad_id order by r.fecha)
           as acumulado,
         sum(r.delta_ejecutado) filter (where r.delta_ejecutado > 0) as trabajado
    from registro_avance r
    join actividad a on a.id = r.actividad_id
   where a.avance_pct >= 100 or a.estatus = 'concluida'
   group by r.actividad_id, r.fecha, a.cant_base, a.avance_pct
),
marcado as (
  select *,
         case when cant_base > 0
              then round((acumulado / cant_base) * 100, 2) >= 100
              else false end as completo
    from por_dia
),
de_bitacora as (
  select m.actividad_id,
         case when m.avance_pct >= 100
              then min(m.fecha) filter (
                     where m.completo and m.fecha > coalesce(i.ultimo_incompleto, '-infinity'))
              else max(m.fecha) filter (where m.trabajado > 0) end as fecha
    from marcado m
    left join (select actividad_id, max(fecha) as ultimo_incompleto
                 from marcado where not completo group by actividad_id) i
      on i.actividad_id = m.actividad_id
   group by m.actividad_id, m.avance_pct
),
de_cierre as (
  select actividad_id, max(coalesce(fecha_valida, updated_at))::date as fecha
    from solicitud_cierre
   where estatus = 'validada'
   group by actividad_id
)
update actividad a
   set fecha_real_termino = coalesce(b.fecha, c.fecha)
  from actividad x
  left join de_bitacora b on b.actividad_id = x.id
  left join de_cierre   c on c.actividad_id = x.id
 where a.id = x.id
   and (x.avance_pct >= 100 or x.estatus = 'concluida')
   and coalesce(b.fecha, c.fecha) is not null;
