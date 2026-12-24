-- ============================================================
-- 0221 · Con qué versión del presupuesto arrancó la obra (§7.3, §10.8)
--
-- El presupuesto cuelga del prototipo y se versiona. La obra se comparaba siempre contra el
-- VIGENTE: cargar una versión nueva cambiaba hacia atrás el presupuesto de las obras que ya
-- habían arrancado con la anterior. Desde aquí la obra guarda su versión de referencia: se fija
-- al generar sus partidas y solo la cambia Control de obra, a mano.
--
-- La referencia vale mientras sea del prototipo de la obra. Una obra con árbol propio
-- (`de_una_obra`) tiene su propio presupuesto, que se activa a mano: ahí manda el vigente.
-- ============================================================

alter table obra
  add column presupuesto_id uuid references presupuesto(id) on delete set null;

create index ix_obra_presupuesto on obra (presupuesto_id) where presupuesto_id is not null;

comment on column obra.presupuesto_id is
  'Versión del presupuesto del prototipo contra la que se compara la obra (0221). Se fija al generar sus partidas. Nulo, o de otro prototipo: se usa el vigente.';

-- Una sola respuesta a «¿cuál es el presupuesto de esta obra?». `security invoker`: RLS le aplica.
create or replace function app.presupuesto_de_obra(p_obra uuid)
returns uuid
language sql
stable
set search_path = public, app, pg_temp
as $$
  select coalesce(
    (select p.id from presupuesto p
      where p.id = o.presupuesto_id and p.prototipo_id = o.prototipo_id
        and p.estado = 'confirmada' and not pr.de_una_obra),
    (select p.id from presupuesto p where p.prototipo_id = o.prototipo_id and p.vigente)
  )
    from obra o
    join prototipo pr on pr.id = o.prototipo_id
   where o.id = p_obra
$$;
revoke all on function app.presupuesto_de_obra(uuid) from public;
grant execute on function app.presupuesto_de_obra(uuid) to authenticated, obractrl_api;

-- Las obras ya generadas toman la última versión que existía cuando nacieron sus partidas. Si el
-- presupuesto llegó después, no se adivina cuál era: se quedan con el vigente.
update obra o
   set presupuesto_id = (
         select p.id from presupuesto p
          where p.prototipo_id = o.prototipo_id and p.estado = 'confirmada'
            and p.created_at <= n.nacio
          order by p.version desc limit 1)
  from (select obra_id, min(created_at) as nacio from actividad group by obra_id) n,
       prototipo pr
 where n.obra_id = o.id and pr.id = o.prototipo_id and not pr.de_una_obra;
