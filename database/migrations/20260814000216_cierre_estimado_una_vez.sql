-- ============================================================
-- 0216 · Un cierre validado se estima una sola vez (§11.3 E)
--
-- El renglón de la estimación guardaba la actividad pero no el cierre del que salió, y con
-- eso no se podía saber qué estaba ya cobrado:
--   · generar dos veces la misma semana incluía los mismos cierres en las dos;
--   · un cierre validado después de bloquear la semana no entraba en ninguna.
-- Con el cierre en el renglón, lo pendiente es «lo validado que no está en ninguna estimación».
-- ============================================================

alter table estimacion_concepto
  add column solicitud_cierre_id uuid references solicitud_cierre(id) on delete set null;

comment on column estimacion_concepto.solicitud_cierre_id is
  'El cierre validado que cobra este renglón (0216). Único: un cierre se estima una sola vez. Nulo en renglones anteriores que no se pudieron ligar.';

-- Lo ya estimado se liga a su cierre: el último validado de esa actividad antes de crear el
-- renglón. Si el mismo cierre está en dos estimaciones, se liga al renglón más antiguo; el
-- otro queda sin ligar, que es la señal de que ese cierre se estimó dos veces.
with candidato as (
  select ec.id as renglon, ec.created_at,
         (select sc.id
            from solicitud_cierre sc
           where sc.actividad_id = ec.actividad_id
             and sc.estatus = 'validada'
             and sc.fecha_valida <= ec.created_at
           order by sc.fecha_valida desc, sc.id
           limit 1) as cierre
    from estimacion_concepto ec
   where ec.actividad_id is not null
),
primero as (
  select distinct on (cierre) cierre, renglon
    from candidato
   where cierre is not null
   order by cierre, created_at, renglon
)
update estimacion_concepto ec
   set solicitud_cierre_id = p.cierre
  from primero p
 where ec.id = p.renglon;

create unique index uq_estimacion_concepto_cierre
  on estimacion_concepto (solicitud_cierre_id)
  where solicitud_cierre_id is not null;
