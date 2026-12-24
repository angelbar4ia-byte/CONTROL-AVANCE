-- ============================================================
-- ObraCtrl · 0230 · Historial del costo de cada insumo
--
-- El insumo guarda solo su costo de hoy. Cada cambio se anota aquí, venga de la carga del catálogo, del almacén o de una edición. El
-- costo de un insumo es el que usa la matriz: el actualizado y, si no hay, el base.
--
-- La historia empieza con lo que ya sabía la bitácora (0023), que guarda qué columnas cambió cada quien. Se reconstruye hacia atrás
-- desde el costo de hoy.
-- ============================================================

create function app.costo_de_catalogo(p_actualizado numeric, p_base numeric)
returns numeric language sql immutable as $$
  select coalesce(nullif(p_actualizado, 0), nullif(p_base, 0))
$$;
comment on function app.costo_de_catalogo(numeric, numeric) is 'El costo que rige de un insumo; un cero es un costo que falta (0230).';

create table insumo_costo (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references organizacion(id) on delete cascade,
  insumo_id  uuid not null references insumo(id) on delete cascade,
  costo      numeric(18,4) check (costo > 0),
  origen     text,
  usuario_id uuid references usuario(id) on delete set null,
  desde      timestamptz not null default now(),
  constraint uq_insumo_costo unique (insumo_id, desde)
);
create index ix_insumo_costo_org on insumo_costo (org_id);
comment on table insumo_costo is 'Cada costo que ha tenido un insumo en el catálogo (0230). Lo escribe el disparador de `insumo`.';
comment on column insumo_costo.costo is 'Nulo: desde ese día el insumo se quedó sin costo.';
comment on column insumo_costo.desde is 'Cuándo entró al catálogo; no es la fecha del precio del proveedor.';

create function app.anotar_costo_de_insumo()
returns trigger language plpgsql security definer set search_path to 'public', 'pg_temp' as $$
declare
  v_costo numeric := app.costo_de_catalogo(new.costo_base_actualizado, new.costo_base);
begin
  if tg_op = 'UPDATE' and v_costo is not distinct from app.costo_de_catalogo(old.costo_base_actualizado, old.costo_base) then
    return null;
  end if;
  if tg_op = 'INSERT' and v_costo is null then
    return null;
  end if;
  -- Una carga da de alta el insumo y enseguida lo completa: en la misma transacción solo cuenta el último. Si otra más larga termina
  -- después, tampoco se anota antes de lo que ya había.
  insert into insumo_costo (org_id, insumo_id, costo, origen, usuario_id, desde)
  values (new.org_id, new.id, v_costo, new.origen, (select id from usuario where id = app.current_usuario_id()),
          greatest(now(), (select max(desde) from insumo_costo where insumo_id = new.id)))
  on conflict (insumo_id, desde) do update
     set costo = excluded.costo, origen = excluded.origen, usuario_id = excluded.usuario_id;
  return null;
end;
$$;
create trigger trg_insumo_costo after insert or update of costo_base, costo_base_actualizado on insumo
  for each row execute function app.anotar_costo_de_insumo();
revoke all on function app.anotar_costo_de_insumo() from public;

alter table insumo_costo enable row level security;
create policy insumo_costo_lectura on insumo_costo for select using (org_id = app.current_org_id());
grant select on insumo_costo to authenticated, obractrl_api;
revoke insert, update, delete, truncate on insumo_costo from authenticated, obractrl_api;

-- Lo que ya se sabía ----------------------------------------------------------------------------------------------------------

do $$
declare
  e         record;
  v_estado  jsonb;
  v_antes   jsonb;
  v_costo   numeric;
begin
  for e in
    select i.id as insumo_id, i.org_id, i.created_at,
           jsonb_build_object('costo_base', i.costo_base, 'costo_base_actualizado', i.costo_base_actualizado, 'origen', i.origen) as hoy,
           b.fecha, b.usuario_id, b.datos -> 'antes' as antes,
           row_number() over (partition by i.id order by b.fecha desc nulls last, b.ctid desc) = 1 as es_el_ultimo,
           row_number() over (partition by i.id order by b.fecha desc nulls last, b.ctid desc) = count(*) over (partition by i.id) as es_el_primero
      from insumo i
      left join bitacora b on b.org_id = i.org_id and b.entidad = 'insumo' and b.entidad_id = i.id and b.accion = 'update'
                          and (b.datos -> 'antes') ?| array['costo_base', 'costo_base_actualizado', 'origen']
     order by i.id, b.fecha desc nulls last, b.ctid desc
  loop
    if e.es_el_ultimo then
      v_estado := e.hoy;
    end if;
    v_costo := app.costo_de_catalogo((v_estado ->> 'costo_base_actualizado')::numeric, (v_estado ->> 'costo_base')::numeric);
    if e.fecha is not null then
      v_antes := v_estado || e.antes;
      if v_costo is distinct from app.costo_de_catalogo((v_antes ->> 'costo_base_actualizado')::numeric, (v_antes ->> 'costo_base')::numeric) then
        insert into insumo_costo (org_id, insumo_id, costo, origen, usuario_id, desde)
        values (e.org_id, e.insumo_id, v_costo, v_estado ->> 'origen', e.usuario_id, e.fecha)
        on conflict (insumo_id, desde) do nothing;
      end if;
      v_estado := v_antes;
      v_costo := app.costo_de_catalogo((v_estado ->> 'costo_base_actualizado')::numeric, (v_estado ->> 'costo_base')::numeric);
    end if;
    if e.es_el_primero and v_costo is not null then
      insert into insumo_costo (org_id, insumo_id, costo, origen, usuario_id, desde)
      values (e.org_id, e.insumo_id, v_costo, v_estado ->> 'origen',
              (select x.usuario_id from bitacora x
                where x.org_id = e.org_id and x.entidad = 'insumo' and x.entidad_id = e.insumo_id and x.accion = 'insert' limit 1),
              e.created_at)
      on conflict (insumo_id, desde) do nothing;
    end if;
  end loop;
end;
$$;
