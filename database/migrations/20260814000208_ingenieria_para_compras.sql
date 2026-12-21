-- ============================================================
-- ObraCtrl · 0208 · Ingeniería de la diferencia para compras
-- Plan S4 de «solicitud de cambio desde el Cuantificador» · D-660
--
-- QUÉ GUARDA
--
-- Al autorizar una solicitud (por línea; la parcial vale), se calcula la
-- ingeniería de **lo adicional** —el delta autorizado, no la cantidad total— y
-- salen dos cosas:
--
--   1. La lista de insumos del delta (`solicitud_insumo`): cada insumo de la
--      composición vigente del concepto × la cantidad adicional de la línea.
--      Una línea fuera de catálogo no tiene composición: no trae insumos, solo
--      su concepto y su importe (no se inventa nada).
--   2. La requisición por proveedor (`requisicion` + `requisicion_linea`):
--      los materiales de esa lista agrupados por el proveedor sugerido del
--      catálogo de insumos (sin proveedor = grupo con proveedor vacío). Es un
--      **borrador** con folio por obra; no escribe en ningún ERP (S6).
--
-- POR QUÉ SE GUARDA Y NO SE DERIVA CADA VEZ
--
-- El delta depende del techo que la actividad tenía **al autorizar**
-- (`cant_autorizada ?? cant_base`); después de autorizar el techo ya subió y la
-- diferencia no se puede reconstruir. `solicitud_cambio_linea.cantidad_adicional`
-- congela ese delta. La lista y la requisición se vuelven a calcular (replace
-- idempotente) desde las líneas autorizadas y ese delta: autorizar dos veces o
-- recalcular no duplica nada, y si una línea deja de estar autorizada sus
-- insumos desaparecen de la requisición.
--
-- EL PROVEEDOR
--
-- No existe un catálogo de proveedores (D-175/P-39). Lo mínimo coherente es un
-- texto libre en el insumo, `proveedor_sugerido`; el catálogo de proveedores,
-- si llega, lo reemplaza sin tocar estas tablas (el grupo es un texto).
--
-- LAS FK AL INSUMO SON `on delete set null`
--
-- Lo que se pide a compras guarda su propia clave, descripción y unidad: borrar
-- o renombrar el insumo del catálogo no reescribe lo que ya se mandó pedir.
-- ============================================================

alter table insumo add column proveedor_sugerido text
  check (proveedor_sugerido is null or btrim(proveedor_sugerido) <> '');
comment on column insumo.proveedor_sugerido is
  'Proveedor sugerido/vigente al que se pide este insumo (texto libre: aún no hay catálogo de proveedores, D-175). Agrupa la requisición de una solicitud de cambio (0208).';

alter table solicitud_cambio_linea add column cantidad_adicional numeric(18,6)
  check (cantidad_adicional is null or cantidad_adicional >= 0);
comment on column solicitud_cambio_linea.cantidad_adicional is
  'El delta autorizado de la línea (lo que se AGREGA, no el total), congelado al autorizar: la cantidad pedida menos el techo que la actividad tenía en ese momento. Es la base de la ingeniería para compras (0208).';

-- ------------------------------------------------------------
-- Lista de insumos de lo adicional
-- ------------------------------------------------------------
create table solicitud_insumo (
  id                  uuid primary key default gen_random_uuid(),
  org_id              uuid not null references organizacion(id) on delete cascade,
  obra_id             uuid not null references obra(id) on delete cascade,
  solicitud_cambio_id uuid not null references solicitud_cambio(id) on delete cascade,
  linea_id            uuid not null references solicitud_cambio_linea(id) on delete cascade,
  insumo_id           uuid references insumo(id) on delete set null,
  insumo_clave        text not null check (btrim(insumo_clave) <> ''),
  descripcion         text not null,
  unidad              text,
  tipo                text not null,
  proveedor           text not null default '',
  cantidad_adicional  numeric(18,6) not null check (cantidad_adicional >= 0),
  cantidad_por_unidad numeric(18,6) not null,
  cantidad            numeric(18,6) not null,
  costo_unitario      numeric(18,4) not null default 0,
  importe             numeric(18,2) not null default 0,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  constraint uq_solicitud_insumo unique (linea_id, insumo_clave)
);
select app.attach_touch('solicitud_insumo');
create index ix_solicitud_insumo on solicitud_insumo (solicitud_cambio_id);

comment on table solicitud_insumo is
  'Los insumos (materiales, mano de obra, equipo) de lo adicional autorizado de una línea: composición vigente del concepto × cantidad adicional. Se recalcula completo, nunca se edita a mano (0208).';
comment on column solicitud_insumo.proveedor is
  'Proveedor sugerido del insumo al calcular; vacío = sin proveedor (0208).';

-- ------------------------------------------------------------
-- Requisición por proveedor (borrador)
-- ------------------------------------------------------------
create table requisicion (
  id                  uuid primary key default gen_random_uuid(),
  org_id              uuid not null references organizacion(id) on delete cascade,
  obra_id             uuid not null references obra(id) on delete cascade,
  solicitud_cambio_id uuid not null references solicitud_cambio(id) on delete cascade,
  folio               integer not null check (folio > 0),
  proveedor           text not null default '',
  estatus             text not null default 'borrador' check (estatus in ('borrador', 'anulada')),
  orden_cambio        text,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  -- El folio es por obra y no se reutiliza.
  constraint uq_requisicion_folio unique (obra_id, folio)
);
select app.attach_touch('requisicion');
-- Una requisición por proveedor y solicitud: recalcular la actualiza, no la duplica.
-- La caja no distingue (dos escrituras del mismo nombre son el mismo proveedor).
create unique index uq_requisicion_proveedor
  on requisicion (solicitud_cambio_id, lower(proveedor));

comment on table requisicion is
  'Requisición de materiales de lo adicional autorizado, una por proveedor de la solicitud, con folio por obra. Borrador: no escribe en ningún ERP (S6) (0208).';
comment on column requisicion.proveedor is
  'Proveedor sugerido; cadena vacía = grupo «sin proveedor» (0208).';
comment on column requisicion.orden_cambio is
  'La orden de cambio con la que Control autorizó la solicitud, copiada al calcular (0208).';

create table requisicion_linea (
  id             uuid primary key default gen_random_uuid(),
  org_id         uuid not null references organizacion(id) on delete cascade,
  obra_id        uuid not null references obra(id) on delete cascade,
  requisicion_id uuid not null references requisicion(id) on delete cascade,
  insumo_id      uuid references insumo(id) on delete set null,
  insumo_clave   text not null check (btrim(insumo_clave) <> ''),
  descripcion    text not null,
  unidad         text,
  cantidad       numeric(18,6) not null check (cantidad >= 0),
  costo_unitario numeric(18,4) not null default 0,
  importe        numeric(18,2) not null default 0,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  constraint uq_requisicion_linea unique (requisicion_id, insumo_clave)
);
select app.attach_touch('requisicion_linea');

comment on table requisicion_linea is
  'Un insumo de una requisición, consolidado entre las líneas de la solicitud (compras necesita el total por insumo, D-340) (0208).';

-- ------------------------------------------------------------
-- RLS: ven Control de obra, Super intendente y Costos (sobre las obras que su
-- alcance incluye); escriben solo Control y el Super intendente, que son quienes
-- autorizan la solicitud de la que sale todo esto.
-- ------------------------------------------------------------
alter table solicitud_insumo enable row level security;
alter table requisicion enable row level security;
alter table requisicion_linea enable row level security;

create policy solicitud_insumo_select on solicitud_insumo for select
  using (org_id = app.current_org_id() and app.obra_visible(obra_id)
         and app.current_rol()::text in ('control_obra', 'super_intendente', 'costos'));
create policy solicitud_insumo_insert on solicitud_insumo for insert
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id)
              and app.current_rol()::text in ('control_obra', 'super_intendente'));
create policy solicitud_insumo_update on solicitud_insumo for update
  using (org_id = app.current_org_id() and app.obra_visible(obra_id)
         and app.current_rol()::text in ('control_obra', 'super_intendente'))
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id)
              and app.current_rol()::text in ('control_obra', 'super_intendente'));
create policy solicitud_insumo_delete on solicitud_insumo for delete
  using (org_id = app.current_org_id() and app.obra_visible(obra_id)
         and app.current_rol()::text in ('control_obra', 'super_intendente'));

create policy requisicion_select on requisicion for select
  using (org_id = app.current_org_id() and app.obra_visible(obra_id)
         and app.current_rol()::text in ('control_obra', 'super_intendente', 'costos'));
create policy requisicion_insert on requisicion for insert
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id)
              and app.current_rol()::text in ('control_obra', 'super_intendente'));
create policy requisicion_update on requisicion for update
  using (org_id = app.current_org_id() and app.obra_visible(obra_id)
         and app.current_rol()::text in ('control_obra', 'super_intendente'))
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id)
              and app.current_rol()::text in ('control_obra', 'super_intendente'));
create policy requisicion_delete on requisicion for delete
  using (org_id = app.current_org_id() and app.obra_visible(obra_id)
         and app.current_rol()::text in ('control_obra', 'super_intendente'));

create policy requisicion_linea_select on requisicion_linea for select
  using (org_id = app.current_org_id() and app.obra_visible(obra_id)
         and app.current_rol()::text in ('control_obra', 'super_intendente', 'costos'));
create policy requisicion_linea_insert on requisicion_linea for insert
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id)
              and app.current_rol()::text in ('control_obra', 'super_intendente'));
create policy requisicion_linea_update on requisicion_linea for update
  using (org_id = app.current_org_id() and app.obra_visible(obra_id)
         and app.current_rol()::text in ('control_obra', 'super_intendente'))
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id)
              and app.current_rol()::text in ('control_obra', 'super_intendente'));
create policy requisicion_linea_delete on requisicion_linea for delete
  using (org_id = app.current_org_id() and app.obra_visible(obra_id)
         and app.current_rol()::text in ('control_obra', 'super_intendente'));

grant select, insert, update, delete
  on solicitud_insumo, requisicion, requisicion_linea to authenticated, obractrl_api;
