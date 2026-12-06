-- Revierte la 0160 en forma: vuelve `enlace_ranura` (vacía: los enlaces de ejemplo borrados no regresan) y las cadenas CE-1 y CE-2 a «cerramiento».
-- Las plantillas de muro reescritas no se restauran (no hay forma de distinguir lo que traían de lo que se capturó después).
create table if not exists enlace_ranura (
  id          uuid primary key default gen_random_uuid(),
  org_id      uuid not null references organizacion(id) on delete cascade,
  obra_id     uuid not null references obra(id) on delete cascade,
  ranura      text not null,
  nivel_id    uuid references nivel(id) on delete cascade,
  etapa_id    uuid references etapa_constructiva(id) on delete cascade,
  ubicacion   text,
  espacio_id  uuid references espacio(id) on delete cascade,
  concepto_id uuid not null references concepto(id) on delete cascade,
  actualizado_por uuid references usuario(id) on delete set null,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  constraint ck_enlace_ranura_ranura check (
    ranura ~ '^(mamposteria:[a-z_0-9]+|acabado:[a-z_0-9]+:[a-z_0-9]+|elemento:[A-Za-z0-9._-]+:(acero|colado|completo))$'
  ),
  constraint ck_enlace_ranura_ubicacion check (
    ubicacion is null or ubicacion in ('interior', 'fachada_a', 'fachada_b', 'pretil', 'barda')
  )
);
select app.attach_touch('enlace_ranura');
create unique index if not exists ux_enlace_ranura_capa on enlace_ranura (
  org_id, obra_id, ranura,
  coalesce(nivel_id, '00000000-0000-0000-0000-000000000000'::uuid),
  coalesce(etapa_id, '00000000-0000-0000-0000-000000000000'::uuid),
  coalesce(ubicacion, ''),
  coalesce(espacio_id, '00000000-0000-0000-0000-000000000000'::uuid)
);
create index if not exists ix_enlace_ranura_obra on enlace_ranura (org_id, obra_id);
create index if not exists ix_enlace_ranura_concepto on enlace_ranura (concepto_id);
comment on table enlace_ranura is
  'Enlace, en una obra, de una ranura (concepto que necesita un elemento o una plantilla) con un concepto del Presupuesto, por capa (nivel, etapa, ubicación, espacio) (0134, 0143).';

alter table enlace_ranura enable row level security;
drop policy if exists enlace_ranura_lectura on enlace_ranura;
drop policy if exists enlace_ranura_escritura on enlace_ranura;
drop policy if exists enlace_ranura_cambio on enlace_ranura;
drop policy if exists enlace_ranura_baja on enlace_ranura;
create policy enlace_ranura_lectura on enlace_ranura
  for select
  using (org_id = app.current_org_id() and app.obra_visible(obra_id));
create policy enlace_ranura_escritura on enlace_ranura
  for insert
  with check (org_id = app.current_org_id() and app.current_rol() in ('control_obra', 'costos') and app.obra_visible(obra_id));
create policy enlace_ranura_cambio on enlace_ranura
  for update
  using (org_id = app.current_org_id() and app.current_rol() in ('control_obra', 'costos') and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.current_rol() in ('control_obra', 'costos') and app.obra_visible(obra_id));
create policy enlace_ranura_baja on enlace_ranura
  for delete
  using (org_id = app.current_org_id() and app.current_rol() in ('control_obra', 'costos') and app.obra_visible(obra_id));
grant select, insert, update, delete on enlace_ranura to authenticated, obractrl_api;
drop trigger if exists trg_enlace_ranura_bitacora on enlace_ranura;
create trigger trg_enlace_ranura_bitacora
  after insert or update or delete on enlace_ranura
  for each row execute function app.bitacora_registrar();

update elemento_parametrico
   set subcategoria = 'cerramiento',
       firma = app.firma_elemento(categoria, 'cerramiento', tipo, parametros, materiales)
 where categoria = 'cadenas' and subcategoria in ('intermedia', 'sobre_vano') and upper(btrim(clave)) in ('CE-1', 'CE-2')
   and not exists (select 1 from elemento_parametrico o where o.org_id = elemento_parametrico.org_id and o.id <> elemento_parametrico.id
                      and o.firma = app.firma_elemento(elemento_parametrico.categoria, 'cerramiento', elemento_parametrico.tipo, elemento_parametrico.parametros, elemento_parametrico.materiales));
