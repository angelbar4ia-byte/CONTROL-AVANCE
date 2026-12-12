-- ============================================================
-- ObraCtrl · 0177 · Catálogo de tipos de espacio (fase 3.2 del reordenamiento del Cuantificador, D-659 §14)
--
-- Hasta hoy el tipo de un espacio era uno de 13 valores fijos en un CHECK. Ahora es un CATÁLOGO por organización (`tipo_de_espacio`): los 13 de siempre (`base`)
-- más los que Control de obra agregue, cada uno con los datos de acabado que suele llevar un cuarto de ese tipo (acabado de muro por cara, altura del azulejo, piso,
-- plafón y altura libre). Cada obra puede AJUSTAR un tipo sin tocar el de las demás (`obra_tipo_de_espacio`: lo que viene vacío se hereda del catálogo).
--
-- `espacio.tipo` y `espacio_prototipo.tipo` siguen guardando la CLAVE del tipo (lo ya guardado no cambia); se quita el CHECK de 13 valores porque ahora la lista la
-- manda el catálogo y la valida la aplicación. Esos datos de acabado describen el cuarto: NINGUNA cantidad cambia. Aditiva y reversible.
-- ============================================================
create table if not exists tipo_de_espacio (
  id                  uuid primary key default gen_random_uuid(),
  org_id              uuid not null references organizacion(id) on delete cascade,
  clave               text not null,
  nombre              text not null,
  orden               integer not null default 0,
  base                boolean not null default false,
  muro_cara_interior  text,
  muro_cara_exterior  text,
  azulejo_altura_m    numeric(4,2),
  piso                text,
  plafon              text,
  altura_libre_m      numeric(4,2),
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  constraint ck_tipo_de_espacio_clave check (clave ~ '^[a-z][a-z0-9_]{0,39}$'),
  constraint ck_tipo_de_espacio_nombre check (length(btrim(nombre)) between 1 and 40),
  constraint ck_tipo_de_espacio_azulejo check (azulejo_altura_m is null or (azulejo_altura_m > 0 and azulejo_altura_m <= 9)),
  constraint ck_tipo_de_espacio_altura check (altura_libre_m is null or (altura_libre_m > 0 and altura_libre_m <= 9)),
  constraint uq_tipo_de_espacio_clave unique (org_id, clave)
);
create unique index if not exists ux_tipo_de_espacio_nombre on tipo_de_espacio (org_id, lower(btrim(nombre)));
select app.attach_touch('tipo_de_espacio');
comment on table tipo_de_espacio is
  'Catálogo de tipos de espacio de la organización: los 13 base más los propios, con el acabado típico del cuarto (0177). Solo clasifica y describe: no cambia ninguna cantidad.';

create table if not exists obra_tipo_de_espacio (
  id                  uuid primary key default gen_random_uuid(),
  org_id              uuid not null references organizacion(id) on delete cascade,
  obra_id             uuid not null references obra(id) on delete cascade,
  clave               text not null,
  muro_cara_interior  text,
  muro_cara_exterior  text,
  azulejo_altura_m    numeric(4,2),
  piso                text,
  plafon              text,
  altura_libre_m      numeric(4,2),
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  constraint ck_obra_tipo_de_espacio_azulejo check (azulejo_altura_m is null or (azulejo_altura_m > 0 and azulejo_altura_m <= 9)),
  constraint ck_obra_tipo_de_espacio_altura check (altura_libre_m is null or (altura_libre_m > 0 and altura_libre_m <= 9)),
  constraint uq_obra_tipo_de_espacio unique (obra_id, clave),
  constraint fk_obra_tipo_de_espacio_tipo foreign key (org_id, clave) references tipo_de_espacio (org_id, clave) on delete cascade on update cascade
);
create index if not exists ix_obra_tipo_de_espacio_obra on obra_tipo_de_espacio (org_id, obra_id);
select app.attach_touch('obra_tipo_de_espacio');
comment on table obra_tipo_de_espacio is
  'Ajuste por obra de un tipo de espacio: lo que viene vacío se hereda del catálogo de la organización (0177).';

-- Siembra de los 13 tipos base de UNA organización (idempotente). Es SECURITY DEFINER para que un rol que solo lee también encuentre el catálogo completo; solo inserta
-- filas de la organización que se le pasa.
create or replace function sembrar_tipos_de_espacio(p_org uuid)
returns void language sql security definer set search_path = public as $$
  insert into tipo_de_espacio (org_id, clave, nombre, orden, base, azulejo_altura_m, altura_libre_m)
  select p_org, v.clave, v.nombre, v.orden, true, v.azulejo, v.altura
    from (values
      ('recamara', 'Recámara',  1, null::numeric, 2.40::numeric),
      ('bano',     'Baño',      2, 2.10::numeric, 2.40::numeric),
      ('cocina',   'Cocina',    3, 1.20::numeric, 2.40::numeric),
      ('sala',     'Sala',      4, null,          2.40),
      ('comedor',  'Comedor',   5, null,          2.40),
      ('estancia', 'Estancia',  6, null,          2.40),
      ('cochera',  'Cochera',   7, null,          2.40),
      ('pasillo',  'Pasillo',   8, null,          2.40),
      ('escalera', 'Escalera',  9, null,          null),
      ('patio',    'Patio',    10, null,          null),
      ('azotea',   'Azotea',   11, null,          null),
      ('bodega',   'Bodega',   12, null,          2.40),
      ('otro',     'Otro',     13, null,          null)
    ) as v(clave, nombre, orden, azulejo, altura)
   where exists (select 1 from organizacion o where o.id = p_org)
  on conflict (org_id, clave) do nothing;
$$;
revoke all on function sembrar_tipos_de_espacio(uuid) from public;
grant execute on function sembrar_tipos_de_espacio(uuid) to authenticated, obractrl_api;

select sembrar_tipos_de_espacio(id) from organizacion;

-- Toda organización nueva nace con sus 13 tipos base.
create or replace function app_sembrar_tipos_al_crear_organizacion()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  perform sembrar_tipos_de_espacio(new.id);
  return new;
end;
$$;
drop trigger if exists tr_sembrar_tipos_de_espacio on organizacion;
create trigger tr_sembrar_tipos_de_espacio after insert on organizacion for each row execute function app_sembrar_tipos_al_crear_organizacion();

-- El CHECK de 13 valores sale: la lista la manda el catálogo y la integridad la guarda una llave foránea (un tipo en uso no se borra).
alter table espacio drop constraint if exists ck_espacio_tipo;
alter table espacio_prototipo drop constraint if exists ck_espacio_prototipo_tipo;
alter table espacio drop constraint if exists fk_espacio_tipo;
alter table espacio add constraint fk_espacio_tipo foreign key (org_id, tipo) references tipo_de_espacio (org_id, clave) on update cascade on delete restrict;
alter table espacio_prototipo drop constraint if exists fk_espacio_prototipo_tipo;
alter table espacio_prototipo
  add constraint fk_espacio_prototipo_tipo foreign key (org_id, tipo) references tipo_de_espacio (org_id, clave) on update cascade on delete restrict;

-- RLS: toda la organización lee; solo Control de obra escribe.
alter table tipo_de_espacio enable row level security;
drop policy if exists tipo_de_espacio_lectura on tipo_de_espacio;
create policy tipo_de_espacio_lectura on tipo_de_espacio for select using (org_id = app.current_org_id());
drop policy if exists tipo_de_espacio_alta on tipo_de_espacio;
create policy tipo_de_espacio_alta on tipo_de_espacio for insert with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists tipo_de_espacio_cambio on tipo_de_espacio;
create policy tipo_de_espacio_cambio on tipo_de_espacio for update
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra')
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists tipo_de_espacio_baja on tipo_de_espacio;
create policy tipo_de_espacio_baja on tipo_de_espacio for delete using (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
grant select, insert, update, delete on tipo_de_espacio to authenticated, obractrl_api;

alter table obra_tipo_de_espacio enable row level security;
drop policy if exists obra_tipo_de_espacio_lectura on obra_tipo_de_espacio;
create policy obra_tipo_de_espacio_lectura on obra_tipo_de_espacio for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
drop policy if exists obra_tipo_de_espacio_alta on obra_tipo_de_espacio;
create policy obra_tipo_de_espacio_alta on obra_tipo_de_espacio for insert
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists obra_tipo_de_espacio_cambio on obra_tipo_de_espacio;
create policy obra_tipo_de_espacio_cambio on obra_tipo_de_espacio for update
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists obra_tipo_de_espacio_baja on obra_tipo_de_espacio;
create policy obra_tipo_de_espacio_baja on obra_tipo_de_espacio for delete
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
grant select, insert, update, delete on obra_tipo_de_espacio to authenticated, obractrl_api;
