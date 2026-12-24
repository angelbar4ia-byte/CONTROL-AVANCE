-- ============================================================
-- ObraCtrl · 0227 · Cotización al cliente de una hoja de presupuesto y su paso a obra
--
-- `cotizacion_cliente` (0084) cotiza lo que una obra modificó. Esta cotiza una hoja, antes de que haya obra. Guarda una foto de lo
-- que se le mandó al cliente: si la hoja o el catálogo cambian, la cotización no. Emitir otra reemplaza a la que seguía sin
-- respuesta; una hoja tiene a lo más una aceptada, y de esa nace la obra.
-- ============================================================

create table cotizacion_de_hoja (
  id             uuid primary key default gen_random_uuid(),
  org_id         uuid not null references organizacion(id) on delete cascade,
  hoja_id        uuid not null references hoja_presupuesto(id) on delete cascade,
  folio          text not null,
  nombre         text not null,
  cliente        text not null check (btrim(cliente) <> ''),
  condiciones    text,
  vence_en       date,
  renglones      jsonb not null,
  costo_directo  numeric(18,2) not null check (costo_directo >= 0),
  subtotal       numeric(18,2) not null check (subtotal > 0),
  iva_pct        numeric(5,2) check (iva_pct between 0 and 100),
  iva            numeric(18,2),
  total          numeric(18,2) not null,
  estado         text not null default 'enviada' check (estado in ('enviada', 'aceptada', 'rechazada', 'reemplazada')),
  respuesta      text,
  creada_por     uuid references usuario(id) on delete set null,
  creada_en      timestamptz not null default now(),
  respondida_por uuid references usuario(id) on delete set null,
  respondida_en  timestamptz,
  obra_id        uuid references obra(id) on delete set null,
  constraint uq_cotizacion_de_hoja_folio unique (org_id, folio),
  constraint ck_cotizacion_de_hoja_iva check ((iva_pct is null) = (iva is null) and total = subtotal + coalesce(iva, 0)),
  constraint ck_cotizacion_de_hoja_respuesta check ((estado in ('aceptada', 'rechazada')) = (respondida_en is not null)),
  constraint ck_cotizacion_de_hoja_obra check (obra_id is null or estado = 'aceptada')
);
create index ix_cotizacion_de_hoja on cotizacion_de_hoja (org_id, hoja_id, creada_en desc);
create unique index uq_cotizacion_de_hoja_enviada on cotizacion_de_hoja (hoja_id) where estado = 'enviada';
create unique index uq_cotizacion_de_hoja_aceptada on cotizacion_de_hoja (hoja_id) where estado = 'aceptada';
create index ix_cotizacion_de_hoja_obra on cotizacion_de_hoja (obra_id) where obra_id is not null;
comment on table cotizacion_de_hoja is 'Lo que se le cotizó a un cliente a partir de una hoja de presupuesto (0227). No se reescribe.';
comment on column cotizacion_de_hoja.iva_pct is 'Nulo: los precios se cotizaron «más IVA», sin sumarlo.';
comment on column cotizacion_de_hoja.vence_en is 'Último día en que vale. Nulo: sin vigencia escrita.';
comment on column cotizacion_de_hoja.obra_id is 'La obra que nació de ella.';

-- Lo cotizado no se reescribe: cambia una vez de estado y, ya aceptada, se le anota su obra.
create function app.cotizacion_de_hoja_no_se_reescribe()
returns trigger language plpgsql as $$
begin
  if to_jsonb(new) - array['estado', 'respuesta', 'respondida_por', 'respondida_en', 'obra_id', 'creada_por']
     is distinct from to_jsonb(old) - array['estado', 'respuesta', 'respondida_por', 'respondida_en', 'obra_id', 'creada_por'] then
    raise exception 'Una cotización emitida no se reescribe: emite otra.' using errcode = 'check_violation';
  end if;
  if old.estado <> 'enviada' and new.estado <> old.estado then
    raise exception 'Esta cotización ya tiene respuesta o fue reemplazada.' using errcode = 'check_violation';
  end if;
  return new;
end;
$$;
create trigger tr_cotizacion_de_hoja_fija before update on cotizacion_de_hoja
  for each row execute function app.cotizacion_de_hoja_no_se_reescribe();

alter table cotizacion_de_hoja enable row level security;
create policy cotizacion_de_hoja_lectura on cotizacion_de_hoja for select
  using (org_id = app.current_org_id() and app.ve_presupuestos());
create policy cotizacion_de_hoja_alta on cotizacion_de_hoja for insert
  with check (org_id = app.current_org_id() and app.arma_presupuestos() and estado = 'enviada' and obra_id is null);
create policy cotizacion_de_hoja_respuesta on cotizacion_de_hoja for update
  using (org_id = app.current_org_id() and app.arma_presupuestos())
  with check (org_id = app.current_org_id() and app.arma_presupuestos());
grant select, insert, update on cotizacion_de_hoja to authenticated, obractrl_api;
revoke delete, truncate on cotizacion_de_hoja from authenticated, obractrl_api;

alter table obra drop constraint ck_obra_forma_de_arranque;
alter table obra add constraint ck_obra_forma_de_arranque check (
  forma_de_arranque is null
  or forma_de_arranque in ('prototipo', 'catalogo_base', 'ingenieria', 'desde_cero', 'prototipo_nuevo', 'cotizacion'));
