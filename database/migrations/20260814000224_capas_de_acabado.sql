-- ============================================================
-- ObraCtrl · 0224 · Acabados del muro por capas (A1e, parte C1)
--
-- Un artefacto de muro lleva en cada cara una pila de capas intercambiables (repello, fina, pintura, piedra…). Cada capa trae sus conceptos del
-- presupuesto por banda de altura (0–3.00 y +3.00).
--
--   · `capa_de_acabado` / `capa_de_acabado_concepto`: el catálogo de la organización. Lo leen todos; lo escriben Costos y Control de obra.
--   · `muro_plantilla.capas`: la COPIA de las capas que lleva cada cara del artefacto (cambiar el catálogo no cambia lo guardado). NULL = sin acabados.
--   · `trazo.muro_capas`: el ajuste a mano de un muro, por lado (a/b). NULL = lo del artefacto.
--   · `obra_partida_de_capa`: la partida que se eligió a mano cuando hay duda, una vez por obra.
--
-- `muro_acabado` (trazo) y `muro_plantilla.acabado` (sí/no) se quedan sin usar: no se borra nada. Aditiva e idempotente.
-- ============================================================

create table if not exists capa_de_acabado (
  id                  uuid primary key default gen_random_uuid(),
  org_id              uuid not null references organizacion(id) on delete cascade,
  nombre              text not null,
  dibujo              text not null default 'otro',
  sigue_bajo_azulejo  boolean not null default false,
  orden               integer not null default 0,
  activa              boolean not null default true,
  creada_por          uuid references usuario(id) on delete set null,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  constraint ck_capa_de_acabado_nombre check (length(nombre) between 1 and 60 and nombre = btrim(nombre)),
  constraint ck_capa_de_acabado_dibujo check (dibujo in ('repello', 'fina', 'pintura', 'piedra', 'azulejo', 'otro')),
  constraint uq_capa_de_acabado_org unique (org_id, id)
);
create unique index if not exists ux_capa_de_acabado_nombre on capa_de_acabado (org_id, lower(nombre));
drop trigger if exists trg_capa_de_acabado_touch on capa_de_acabado;
select app.attach_touch('capa_de_acabado');

create table if not exists capa_de_acabado_concepto (
  id          uuid primary key default gen_random_uuid(),
  org_id      uuid not null references organizacion(id) on delete cascade,
  capa_id     uuid not null,
  cara        text not null,
  concepto_id uuid not null references concepto(id) on delete cascade,
  desde_m     numeric(6,3) not null default 0,
  hasta_m     numeric(6,3),
  orden       integer not null default 0,
  created_at  timestamptz not null default now(),
  constraint fk_capa_concepto_capa foreign key (org_id, capa_id) references capa_de_acabado (org_id, id) on delete cascade,
  constraint ck_capa_concepto_cara check (cara in ('interior', 'fachada')),
  constraint ck_capa_concepto_banda check (desde_m >= 0 and (hasta_m is null or hasta_m > desde_m))
);
create index if not exists ix_capa_de_acabado_concepto_capa on capa_de_acabado_concepto (capa_id, cara, orden);

create table if not exists obra_partida_de_capa (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references organizacion(id) on delete cascade,
  obra_id      uuid not null references obra(id) on delete cascade,
  concepto_id  uuid not null references concepto(id) on delete cascade,
  planta_id    uuid references nivel_de_obra(id) on delete cascade,
  fachada      boolean not null default false,
  nodo_id      uuid not null references prototipo_nodo(id) on delete cascade,
  elegida_por  uuid references usuario(id) on delete set null,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  constraint ck_obra_partida_de_capa_fachada check (not fachada or planta_id is null)
);
-- Una sola elección por obra, concepto y lugar (la fachada no tiene planta).
create unique index if not exists ux_obra_partida_de_capa on obra_partida_de_capa
  (obra_id, concepto_id, fachada, coalesce(planta_id, '00000000-0000-0000-0000-000000000000'::uuid));
drop trigger if exists trg_obra_partida_de_capa_touch on obra_partida_de_capa;
select app.attach_touch('obra_partida_de_capa');

alter table muro_plantilla add column if not exists capas jsonb;
alter table muro_plantilla drop constraint if exists ck_muro_plantilla_capas;
alter table muro_plantilla add constraint ck_muro_plantilla_capas check (capas is null or jsonb_typeof(capas) = 'object');
alter table trazo add column if not exists muro_capas jsonb;
alter table trazo drop constraint if exists ck_trazo_muro_capas;
alter table trazo add constraint ck_trazo_muro_capas check (muro_capas is null or jsonb_typeof(muro_capas) = 'object');

comment on column muro_plantilla.capas is 'Capas de acabado por cara (0224): copia del catálogo. NULL = el artefacto no lleva acabados.';
comment on column muro_plantilla.acabado is 'En desuso desde 0224 (el acabado va por capas). Se conserva.';
comment on column trazo.muro_capas is 'Ajuste a mano de las capas de un muro, por lado a/b (0224). NULL = lo del artefacto.';

-- RLS ------------------------------------------------------------------------------------------------------------------------------------------

alter table capa_de_acabado enable row level security;
alter table capa_de_acabado_concepto enable row level security;
alter table obra_partida_de_capa enable row level security;

drop policy if exists capa_de_acabado_lectura on capa_de_acabado;
create policy capa_de_acabado_lectura on capa_de_acabado for select using (org_id = app.current_org_id());
drop policy if exists capa_de_acabado_alta on capa_de_acabado;
create policy capa_de_acabado_alta on capa_de_acabado
  for insert with check (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos'));
drop policy if exists capa_de_acabado_cambio on capa_de_acabado;
create policy capa_de_acabado_cambio on capa_de_acabado
  for update using (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos'))
  with check (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos'));

drop policy if exists capa_de_acabado_concepto_lectura on capa_de_acabado_concepto;
create policy capa_de_acabado_concepto_lectura on capa_de_acabado_concepto for select using (org_id = app.current_org_id());
drop policy if exists capa_de_acabado_concepto_alta on capa_de_acabado_concepto;
create policy capa_de_acabado_concepto_alta on capa_de_acabado_concepto
  for insert with check (
    org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos')
    and exists (select 1 from concepto c where c.id = concepto_id and c.org_id = app.current_org_id())
  );
drop policy if exists capa_de_acabado_concepto_baja on capa_de_acabado_concepto;
create policy capa_de_acabado_concepto_baja on capa_de_acabado_concepto
  for delete using (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos'));

drop policy if exists obra_partida_de_capa_lectura on obra_partida_de_capa;
create policy obra_partida_de_capa_lectura on obra_partida_de_capa
  for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
drop policy if exists obra_partida_de_capa_alta on obra_partida_de_capa;
create policy obra_partida_de_capa_alta on obra_partida_de_capa
  for insert with check (
    org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos') and app.obra_visible(obra_id)
  );
drop policy if exists obra_partida_de_capa_cambio on obra_partida_de_capa;
create policy obra_partida_de_capa_cambio on obra_partida_de_capa
  for update using (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos') and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos') and app.obra_visible(obra_id));
drop policy if exists obra_partida_de_capa_baja on obra_partida_de_capa;
create policy obra_partida_de_capa_baja on obra_partida_de_capa
  for delete using (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos') and app.obra_visible(obra_id));

grant select, insert, update on capa_de_acabado to authenticated, obractrl_api;
grant select, insert, delete on capa_de_acabado_concepto to authenticated, obractrl_api;
grant select, insert, update, delete on obra_partida_de_capa to authenticated, obractrl_api;
