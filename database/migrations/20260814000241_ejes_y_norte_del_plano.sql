-- ============================================================
-- ObraCtrl · 0241 · Ejes y norte de una hoja, para las láminas constructivas
--
--   eje_de_plano       · los ejes que alguien guardó en una hoja. `sentido` es en coordenadas del plano: `x` es la línea x = posicion y `y` la línea y = posicion.
--                        `rotulo` es la letra o el número con que se ve (se propone según cómo está girada la hoja). Sin filas, la lámina usa los propuestos.
--   plano.norte_grados · hacia dónde queda el norte: grados en el sentido del reloj desde «arriba» del plano (sin girarlo). Vacío: sin capturar.
--
-- Ninguna de las dos cosas entra en una cantidad. Lee quien ve la obra; que solo quien traza los cambie lo cuida la aplicación, como en los demás datos de la hoja.
-- Aditiva e idempotente. Reversible con su baja.
-- ============================================================

create table if not exists eje_de_plano (
  id             uuid primary key default gen_random_uuid(),
  org_id         uuid not null references organizacion(id) on delete cascade,
  plano_id       uuid not null references plano(id) on delete cascade,
  version_plano  integer not null check (version_plano > 0),
  sentido        text not null,
  rotulo         text not null,
  posicion       numeric(16,6) not null,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  constraint ck_eje_de_plano_sentido check (sentido in ('x', 'y')),
  constraint ck_eje_de_plano_rotulo check (length(btrim(rotulo)) between 1 and 4)
);
create unique index if not exists ux_eje_de_plano_rotulo on eje_de_plano (plano_id, version_plano, lower(btrim(rotulo)));
create index if not exists ix_eje_de_plano_plano on eje_de_plano (org_id, plano_id, version_plano);
select app.attach_touch('eje_de_plano');
comment on table eje_de_plano is 'Los ejes guardados de una hoja (0241), en coordenadas del plano. Sin filas, la lámina usa los que propone el sistema.';

alter table eje_de_plano enable row level security;
drop policy if exists eje_de_plano_scope on eje_de_plano;
create policy eje_de_plano_scope on eje_de_plano
  for all
  using (org_id = app.current_org_id() and exists (select 1 from plano p where p.id = eje_de_plano.plano_id and app.obra_visible(p.obra_id)))
  with check (org_id = app.current_org_id() and exists (select 1 from plano p where p.id = eje_de_plano.plano_id and app.obra_visible(p.obra_id)));
grant select, insert, update, delete on eje_de_plano to authenticated, obractrl_api;

alter table plano add column if not exists norte_grados numeric(5,1);
alter table plano drop constraint if exists ck_plano_norte;
alter table plano add constraint ck_plano_norte check (norte_grados is null or (norte_grados >= 0 and norte_grados < 360));
comment on column plano.norte_grados is 'El norte de la hoja: grados en el sentido del reloj desde «arriba» del plano sin girar; vacío: sin capturar (0241).';
