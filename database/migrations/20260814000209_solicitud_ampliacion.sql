-- ============================================================
-- ObraCtrl · 0209 · Ampliación de construcción en la solicitud de cambio (S5)
-- Plan «solicitud de cambio desde el Cuantificador», fase S5 · D-660 · D-533 a D-535, D-575, D-582
--
-- QUÉ ES UNA AMPLIACIÓN
--
-- Es una EXTENSIÓN DE LA MISMA OBRA —una etapa o un nivel nuevo en su árbol—, con su causa; no es una obra
-- aparte (D-660). Hasta hoy se cotizaba por m² sin cuantificar nada (cotización de la 0084). Aquí la ampliación
-- entra como un tipo más de línea de la solicitud: el residente pide la etapa o el nivel (nombre, m² estimados,
-- justificación) y, cuando Control de obra la autoriza, el servidor da de alta esa etapa o ese nivel en el árbol
-- de la obra para que sus m² se cuantifiquen con las herramientas de siempre y tengan su presupuesto propio.
--
-- LO QUE NO HACE
--   · No abre control de cambio ni toca `actividad`: una ampliación no sube `cant_autorizada` de nada ni cambia
--     `cant_base` (D-659: las cantidades solo entran por `aportes.py`). Solo da de alta el nivel o la etapa.
--   · No cobra ni factura: la cotización al precio por m² es una REFERENCIA que se muestra en la solicitud.
--
-- POR QUÉ UN VALOR NUEVO EN `tipo_control_cambio`
--
-- `solicitud_cambio_linea.tipo` es de ese enum. Se le agrega `ampliacion` y se prohíbe en `control_cambio`
-- (un control de cambio nunca es una ampliación). Postgres no deja USAR un valor de enum en la misma
-- transacción que lo agrega, así que ninguna regla de aquí lo nombra como literal del enum: todas comparan
-- `tipo::text`.
--
-- EL PRECIO POR m²
--
-- Era un configurable de toda la organización (`cotizacion_precio_m2`, 17,000 por defecto) y cada cotización
-- podía llevar el suyo. Aquí nace el **precio pactado de la obra** (D-535: «a veces se pacta más barato»): lo
-- fijan Control de obra y Costos. Manda el pactado; sin él, el configurable; sin él, el de lista.
-- ============================================================

alter type tipo_control_cambio add value if not exists 'ampliacion';

-- Un control de cambio nunca es una ampliación: la ampliación no cambia cantidades de actividades.
alter table control_cambio add constraint ck_control_cambio_sin_ampliacion check (tipo::text <> 'ampliacion');

alter table solicitud_cambio_linea
  -- Qué se amplía: un nivel nuevo de la obra o una etapa nueva dentro de un nivel.
  add column ampliacion_tipo     text,
  -- El nivel del catálogo del que cuelga la etapa nueva (solo en `etapa`).
  add column ampliacion_nivel_id uuid references nivel(id) on delete restrict,
  -- Lo que se dio de alta al autorizar. Con ellos la autorización es idempotente: lo que ya existe no se duplica.
  add column nivel_creado_id     uuid references nivel(id) on delete set null,
  add column etapa_creada_id     uuid references etapa_constructiva(id) on delete set null,
  -- Referencia de cotización al precio por m² (solo si la causa es la petición nueva del cliente).
  add column precio_m2_referencia numeric(18,4),
  add column cotizacion_referencia numeric(18,4);

alter table solicitud_cambio_linea
  add constraint ck_solicitud_linea_ampliacion_tipo check (
    ampliacion_tipo is null or ampliacion_tipo in ('nivel', 'etapa')),
  -- Una línea es de ampliación si y solo si dice qué amplía.
  add constraint ck_solicitud_linea_ampliacion_con_tipo check (
    (tipo::text = 'ampliacion') = (ampliacion_tipo is not null)),
  add constraint ck_solicitud_linea_ampliacion_con_nombre check (
    tipo::text <> 'ampliacion' or btrim(coalesce(descripcion, '')) <> ''),
  -- Una etapa nueva cuelga de un nivel; un nivel nuevo no cuelga de nada.
  add constraint ck_solicitud_linea_ampliacion_etapa_con_nivel check (
    coalesce(ampliacion_tipo, '') <> 'etapa' or ampliacion_nivel_id is not null),
  add constraint ck_solicitud_linea_ampliacion_nivel_sin_padre check (
    coalesce(ampliacion_tipo, '') <> 'nivel' or ampliacion_nivel_id is null),
  -- Solo una línea de ampliación autorizada da de alta algo, y solo del tipo que pidió.
  add constraint ck_solicitud_linea_alta_de_ampliacion check (
    (nivel_creado_id is null or ampliacion_tipo = 'nivel')
    and (etapa_creada_id is null or ampliacion_tipo = 'etapa')),
  add constraint ck_solicitud_linea_referencia_m2 check (
    (precio_m2_referencia is null) = (cotizacion_referencia is null)
    and (precio_m2_referencia is null or (precio_m2_referencia > 0 and cotizacion_referencia >= 0)
         and tipo::text = 'ampliacion'));

-- Un nivel o una etapa nacen de una sola línea: dos autorizaciones de la misma línea no duplican nada.
create unique index uq_solicitud_linea_nivel_creado on solicitud_cambio_linea (nivel_creado_id)
  where nivel_creado_id is not null;
create unique index uq_solicitud_linea_etapa_creada on solicitud_cambio_linea (etapa_creada_id)
  where etapa_creada_id is not null;

comment on column solicitud_cambio_linea.ampliacion_tipo is
  'En una línea `ampliacion`: `nivel` (un nivel nuevo en la obra) o `etapa` (una etapa nueva bajo un nivel). `cantidad` son los m² estimados y `descripcion` el nombre (0209).';
comment on column solicitud_cambio_linea.ampliacion_nivel_id is
  'El nivel del catálogo del que cuelga la etapa nueva; solo en `etapa` (0209).';
comment on column solicitud_cambio_linea.nivel_creado_id is
  'El nivel del catálogo que se dio de alta (y se puso en la obra) al autorizar la línea; con él no se duplica (0209).';
comment on column solicitud_cambio_linea.etapa_creada_id is
  'La etapa constructiva que se dio de alta al autorizar la línea; con ella no se duplica (0209).';
comment on column solicitud_cambio_linea.cotizacion_referencia is
  'm² estimados por el precio por m² de la obra al autorizar, solo si la causa es la petición nueva del cliente. Es una referencia: no cobra ni factura (0209).';

-- ------------------------------------------------------------
-- El precio por m² pactado de la obra (D-535)
-- ------------------------------------------------------------
create table obra_precio_m2 (
  obra_id      uuid primary key references obra(id) on delete cascade,
  org_id       uuid not null references organizacion(id) on delete cascade,
  precio_m2    numeric(18,4) not null check (precio_m2 > 0),
  nota         text,
  fijado_por   uuid references usuario(id) on delete set null,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);
select app.attach_touch('obra_precio_m2');
create index ix_obra_precio_m2_org on obra_precio_m2 (org_id);

comment on table obra_precio_m2 is
  'El precio por m² de construcción adicional que se pactó con el cliente de esta obra, IVA incluido (D-535). Manda sobre el configurable de la organización `cotizacion_precio_m2` y sobre el de lista (0209).';

alter table obra_precio_m2 enable row level security;
create policy obra_precio_m2_lectura on obra_precio_m2
  for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
create policy obra_precio_m2_alta on obra_precio_m2
  for insert with check (
    org_id = app.current_org_id() and app.current_rol() in ('control_obra', 'costos') and app.obra_visible(obra_id));
create policy obra_precio_m2_cambio on obra_precio_m2
  for update
  using      (org_id = app.current_org_id() and app.current_rol() in ('control_obra', 'costos') and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.current_rol() in ('control_obra', 'costos') and app.obra_visible(obra_id));
create policy obra_precio_m2_baja on obra_precio_m2
  for delete using (
    org_id = app.current_org_id() and app.current_rol() in ('control_obra', 'costos') and app.obra_visible(obra_id));
grant select, insert, update, delete on obra_precio_m2 to authenticated, obractrl_api;
