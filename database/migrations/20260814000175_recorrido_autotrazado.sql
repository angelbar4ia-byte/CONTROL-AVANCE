-- ============================================================
-- ObraCtrl · 0175 · El recorrido de instalaciones se autotraza desde su salida (fase 3.3 del reordenamiento del Cuantificador, D-659 §11, decisión 8)
--
-- El usuario solo indica dónde está la salida del mueble (artefacto «salida» de varios elementos); el recorrido (ducto y cableado, tubería hidráulica, sanitaria o de gas) SALE CON ELLA:
-- una polilínea ortogonal del punto de la salida al ORIGEN más cercano de su instalación en la misma hoja, ajustable a mano. Esta migración guarda dos cosas:
--
--   · `origen_de_instalacion`: el punto de la hoja a donde llegan los recorridos de un servicio (el centro de carga, el hidroneumático o la toma de agua, la bajada de aguas negras, el tanque
--     de gas). NO se cobra: es solo un destino, así que no repite el concepto del centro de carga en cada nivel. Un servicio puede tener varios por hoja (la salida va al más cercano).
--   · `trazado` en las tres tablas de instalaciones de zona: 'auto' si el recorrido lo trazó el sistema desde su salida (se rehace solo cuando se mueve la salida o su origen), 'manual' si lo
--     trazó o lo ajustó el usuario (nadie lo toca). Una salida siempre es 'manual' (no hay nada que trazar).
--
-- NINGUNA cantidad cambia: los recorridos que ya existen quedan 'manual' y los nuevos se calculan igual que siempre (exceso sobre lo que traen las salidas). Los datos actuales son de ejemplo.
-- NUNCA toca catálogo (conceptos, insumos, APU, precios), prototipos ni usuarios, roles y organización. Aditiva y reversible; se puede volver a correr.
-- ============================================================

-- ── 1 · El origen de cada servicio en una hoja ─────────────────────────────────────────────────────────────
create table if not exists origen_de_instalacion (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references organizacion(id) on delete cascade,
  obra_id    uuid not null references obra(id) on delete cascade,
  plano_id   uuid not null references plano(id) on delete cascade,
  servicio   text not null,
  trazo_id   uuid not null references trazo(id) on delete cascade,
  nombre     text not null default '',
  autor_id   uuid references usuario(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint ck_origen_de_instalacion_servicio check (servicio in ('electrica', 'hidraulica', 'sanitaria', 'gas')),
  constraint ck_origen_de_instalacion_nombre check (length(nombre) <= 60)
);
-- Un punto del plano es el origen de UN servicio.
create unique index if not exists ux_origen_de_instalacion_trazo on origen_de_instalacion (trazo_id);
create index if not exists ix_origen_de_instalacion_plano on origen_de_instalacion (org_id, plano_id, servicio);
create index if not exists ix_origen_de_instalacion_obra on origen_de_instalacion (org_id, obra_id);
select app.attach_touch('origen_de_instalacion');
comment on table origen_de_instalacion is
  'El punto de una hoja a donde llegan los recorridos autotrazados de un servicio (electrica, hidraulica, sanitaria, gas). No se cobra: solo es el destino de las salidas (0175).';
comment on column origen_de_instalacion.trazo_id is 'El punto del plano que marca el origen; un punto es el origen de un solo servicio (0175).';

-- El origen es un PUNTO de una hoja de su obra.
create or replace function app.origen_de_instalacion_valido() returns trigger
language plpgsql
as $$
begin
  if not exists (select 1 from plano p where p.id = new.plano_id and p.obra_id = new.obra_id) then
    raise exception 'La hoja del origen debe ser de su obra.' using errcode = '23514';
  end if;
  if not exists (select 1 from trazo t where t.id = new.trazo_id and t.plano_id = new.plano_id and t.hueco_de is null and GeometryType(t.geometria) = 'POINT') then
    raise exception 'El origen de una instalación es un punto de su hoja.' using errcode = '23514';
  end if;
  return new;
end;
$$;
drop trigger if exists origen_de_instalacion_valido on origen_de_instalacion;
create trigger origen_de_instalacion_valido before insert or update of plano_id, obra_id, trazo_id on origen_de_instalacion
  for each row execute function app.origen_de_instalacion_valido();

alter table origen_de_instalacion enable row level security;
drop policy if exists origen_de_instalacion_lectura on origen_de_instalacion;
create policy origen_de_instalacion_lectura on origen_de_instalacion
  for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
drop policy if exists origen_de_instalacion_alta on origen_de_instalacion;
create policy origen_de_instalacion_alta on origen_de_instalacion
  for insert with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists origen_de_instalacion_cambio on origen_de_instalacion;
create policy origen_de_instalacion_cambio on origen_de_instalacion
  for update using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists origen_de_instalacion_baja on origen_de_instalacion;
create policy origen_de_instalacion_baja on origen_de_instalacion
  for delete using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
grant select, insert, update, delete on origen_de_instalacion to authenticated, obractrl_api;

-- ── 2 · Quién trazó el recorrido ───────────────────────────────────────────────────────────────────────────
do $$
declare
  t text;
begin
  foreach t in array array['instalacion_hidrosanitaria_zona', 'instalacion_gas_zona', 'instalacion_electrica_zona'] loop
    execute format('alter table %I add column if not exists trazado text not null default ''manual''', t);
    execute format('alter table %I drop constraint if exists ck_%s_trazado', t, t);
    execute format(
      'alter table %I add constraint ck_%s_trazado check (trazado in (''manual'', ''auto'') and (trazado = ''manual'' or elemento_clave like ''REC-%%''))', t, t);
    execute format('comment on column %I.trazado is %L', t,
      '''auto'': el recorrido lo trazó el sistema desde su salida y se rehace al mover la salida o su origen; ''manual'': lo trazó o ajustó el usuario y nadie lo toca. Una salida es siempre ''manual'' (0175).');
  end loop;
end $$;
