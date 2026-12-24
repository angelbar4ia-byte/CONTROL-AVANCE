-- ============================================================
-- ObraCtrl · 0224 · Hoja de presupuesto y solicitud de precio
--
-- `presupuesto` es el del prototipo y mide a las obras. La hoja es el presupuesto que se arma **para un cliente** después de
-- cuantificar: copia las cantidades de un presupuesto (o empieza vacía), se organiza en partidas y toma los precios del catálogo
-- global. Guarda el precio y la versión con que se armó: si el catálogo cambia, se avisa y alguien decide actualizarla.
--
-- La solicitud de precio la hace quien arma la hoja cuando un concepto no tiene precio o ni siquiera está en el catálogo. Se da
-- por atendida sola cuando el concepto estrena o cambia su precio vigente, por el camino que sea.
-- ============================================================

create table hoja_presupuesto (
  id             uuid primary key default gen_random_uuid(),
  org_id         uuid not null references organizacion(id) on delete cascade,
  folio          text not null,
  nombre         text not null check (btrim(nombre) <> ''),
  cliente        text,
  notas          text,
  presupuesto_id uuid references presupuesto(id) on delete set null,
  origen         text,
  archivada_en   timestamptz,
  creada_por     uuid references usuario(id) on delete set null,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  constraint uq_hoja_presupuesto_folio unique (org_id, folio)
);
select app.attach_touch('hoja_presupuesto');
comment on table hoja_presupuesto is 'Presupuesto que se arma para un cliente después de cuantificar (0224). No es el del prototipo (`presupuesto`).';
comment on column hoja_presupuesto.presupuesto_id is 'De qué presupuesto se copiaron las cantidades. Nulo: empezó vacía o es copia de otra hoja.';
comment on column hoja_presupuesto.origen is 'De dónde salió, en palabras: sobrevive a que se borre el origen.';

create table hoja_renglon (
  id              uuid primary key default gen_random_uuid(),
  org_id          uuid not null references organizacion(id) on delete cascade,
  hoja_id         uuid not null references hoja_presupuesto(id) on delete cascade,
  parent_id       uuid,
  tipo            text not null check (tipo in ('partida', 'concepto')),
  orden           integer not null default 0,
  concepto_id     uuid references concepto(id) on delete set null,
  clave           text,
  descripcion     text not null check (btrim(descripcion) <> ''),
  unidad          text,
  cantidad        numeric(18,6),
  version_id      uuid references version_concepto(id) on delete set null,
  version_fija    boolean not null default false,
  precio_unitario numeric(18,4) check (precio_unitario > 0),
  precio_destajo  numeric(18,4),
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  constraint uq_hoja_renglon_hoja unique (id, hoja_id),
  constraint fk_hoja_renglon_parent foreign key (parent_id, hoja_id) references hoja_renglon (id, hoja_id) on delete cascade,
  constraint ck_hoja_renglon_tipo check (
    (tipo = 'partida' and concepto_id is null and cantidad is null and precio_unitario is null and version_id is null)
    or (tipo = 'concepto' and cantidad is not null and cantidad >= 0)),
  constraint ck_hoja_renglon_destajo check (precio_destajo is null or (precio_destajo >= 0 and precio_destajo <= precio_unitario))
);
select app.attach_touch('hoja_renglon');
create index ix_hoja_renglon_hoja on hoja_renglon (org_id, hoja_id, parent_id, orden);
create index ix_hoja_renglon_concepto on hoja_renglon (concepto_id) where concepto_id is not null;
comment on column hoja_renglon.precio_unitario is 'El del catálogo cuando se tomó. Nulo: sin precio; no se guarda como cero.';
comment on column hoja_renglon.version_fija is 'Alguien eligió esta versión en lugar de la principal: al actualizar precios se sigue la de los mismos parámetros.';

create table solicitud_precio (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references organizacion(id) on delete cascade,
  concepto_id  uuid references concepto(id) on delete cascade,
  renglon_id   uuid references hoja_renglon(id) on delete set null,
  hoja_id      uuid references hoja_presupuesto(id) on delete set null,
  descripcion  text not null,
  unidad       text,
  nota         text,
  estado       text not null default 'pendiente' check (estado in ('pendiente', 'atendida', 'rechazada')),
  respuesta    text,
  pedida_por   uuid references usuario(id) on delete set null,
  pedida_en    timestamptz not null default now(),
  resuelta_por uuid references usuario(id) on delete set null,
  resuelta_en  timestamptz,
  constraint ck_solicitud_precio_resuelta check ((estado = 'pendiente') = (resuelta_en is null)),
  constraint ck_solicitud_precio_rechazo check (estado <> 'rechazada' or btrim(coalesce(respuesta, '')) <> '')
);
create index ix_solicitud_precio_estado on solicitud_precio (org_id, estado, pedida_en);
create index ix_solicitud_precio_concepto on solicitud_precio (concepto_id) where estado = 'pendiente';
create unique index uq_solicitud_precio_renglon on solicitud_precio (renglon_id) where estado = 'pendiente';
comment on column solicitud_precio.concepto_id is 'Nulo: lo que se pide no está en el catálogo; Costos lo da de alta y liga la solicitud.';

-- ------------------------------------------------------------
-- Un concepto con precio nuevo deja atendidas sus solicitudes
-- ------------------------------------------------------------
create function app.atender_solicitudes_de_precio()
returns trigger language plpgsql security definer set search_path to 'public', 'pg_temp' as $$
begin
  update solicitud_precio
     set estado = 'atendida', resuelta_en = now(),
         resuelta_por = (select id from usuario where id = app.current_usuario_id())
   where concepto_id = new.concepto_id and org_id = new.org_id and estado = 'pendiente';
  return null;
end;
$$;
create trigger tr_cpu_atiende_solicitudes
  after insert or update of vigente on cpu
  for each row when (new.vigente and new.variante is null and new.precio_unitario > 0)
  execute function app.atender_solicitudes_de_precio();

-- ------------------------------------------------------------
-- RLS: las hojas llevan precios de venta en puerta; no son de obra
-- ------------------------------------------------------------
create function app.arma_presupuestos() returns boolean language sql stable as $$
  select app.current_rol() in ('control_obra', 'costos', 'proyectos')
$$;
create function app.ve_presupuestos() returns boolean language sql stable as $$
  select app.arma_presupuestos() or app.current_rol() = 'super_intendente'
$$;

alter table hoja_presupuesto enable row level security;
create policy hoja_presupuesto_lectura on hoja_presupuesto for select
  using (org_id = app.current_org_id() and app.ve_presupuestos());
create policy hoja_presupuesto_alta on hoja_presupuesto for insert
  with check (org_id = app.current_org_id() and app.arma_presupuestos());
create policy hoja_presupuesto_cambio on hoja_presupuesto for update
  using (org_id = app.current_org_id() and app.arma_presupuestos())
  with check (org_id = app.current_org_id() and app.arma_presupuestos());

alter table hoja_renglon enable row level security;
create policy hoja_renglon_lectura on hoja_renglon for select
  using (org_id = app.current_org_id() and app.ve_presupuestos());
create policy hoja_renglon_escritura on hoja_renglon for all
  using (org_id = app.current_org_id() and app.arma_presupuestos())
  with check (org_id = app.current_org_id() and app.arma_presupuestos());

alter table solicitud_precio enable row level security;
create policy solicitud_precio_lectura on solicitud_precio for select
  using (org_id = app.current_org_id() and app.ve_presupuestos());
create policy solicitud_precio_alta on solicitud_precio for insert
  with check (org_id = app.current_org_id() and app.arma_presupuestos() and estado = 'pendiente' and pedida_por = app.current_usuario_id());
create policy solicitud_precio_respuesta on solicitud_precio for update
  using (org_id = app.current_org_id() and app.current_rol() in ('control_obra', 'costos'))
  with check (org_id = app.current_org_id() and app.current_rol() in ('control_obra', 'costos'));

grant select, insert, update on hoja_presupuesto, solicitud_precio to authenticated, obractrl_api;
grant select, insert, update, delete on hoja_renglon to authenticated, obractrl_api;
revoke delete, truncate on hoja_presupuesto, solicitud_precio from authenticated, obractrl_api;
