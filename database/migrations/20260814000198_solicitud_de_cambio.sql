-- ============================================================
-- ObraCtrl · 0198 · Solicitud de cambio (SOV de obra) con líneas tecleadas
-- Plan S1 de «solicitud de cambio desde el Cuantificador» · D-660 · D-557 a D-559
--
-- POR QUÉ ENVUELVE Y NO REEMPLAZA
--
-- Un `control_cambio` (0049) ya agrupa renglones, pero de **un solo tipo** y con
-- una causa que no guarda. Lo que el residente lleva a Control de obra es el SOV
-- de la obra: varios renglones de tipos mezclados (más cantidad en un muro, una
-- partida del catálogo que faltaba, un trabajo fuera de catálogo) bajo un mismo
-- motivo y una misma causa.
--
-- La solicitud es esa capa de arriba: encabezado + líneas con tipo propio. Al
-- autorizarla, el servidor **abre un control de cambio por cada tipo** de sus
-- líneas y los resuelve con el mismo caso de uso de siempre
-- (`ResolverControlDeCambio`): sube `cant_autorizada`, da de alta, sustituye.
-- Nada de eso se reescribe, así que `/controles-cambio`, la comprobación del
-- excedente y los números de la prueba de referencia no se mueven.
--
-- `cant_base` no se toca aquí ni en ningún camino de esta tabla.
--
-- LA CAUSA
--
-- Las nueve de `CausaRaiz` (CONOCIMIENTO §13.6). El residente propone una
-- (opcional: puede no saber cuál es); Control de obra la **confirma o corrige al
-- autorizar** y es la que cuenta. No hay tipo enum de Postgres: es texto con
-- CHECK para que agregar o renombrar una causa no obligue a `alter type`.
-- ============================================================

create type estatus_solicitud_cambio as enum ('solicitada', 'autorizada', 'rechazada');

create table solicitud_cambio (
  id               uuid primary key default gen_random_uuid(),
  org_id           uuid not null references organizacion(id) on delete cascade,
  obra_id          uuid not null references obra(id) on delete cascade,
  estatus          estatus_solicitud_cambio not null default 'solicitada',

  nivel_id         uuid references nivel(id),
  etapa_id         uuid references etapa_constructiva(id),

  motivo           text not null check (btrim(motivo) <> ''),
  causa_propuesta  text,
  solicitado_por   uuid not null references usuario(id),
  solicitado_en    timestamptz not null default now(),

  -- Lo que captura Control de obra al resolver.
  causa            text,
  impacto          text,
  orden_cambio     text,
  autorizado_por   uuid references usuario(id),
  resuelto_en      timestamptz,
  nota_resolucion  text,
  descuenta_ejecutado boolean not null default false,

  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),

  constraint ck_solicitud_cambio_causa_propuesta check (
    causa_propuesta is null or causa_propuesta in (
      'error_de_ejecucion', 'necesario_para_ejecutar', 'omision_de_presupuesto',
      'omision_de_proyecto', 'peticion_nueva_del_cliente',
      'contrato_cambiado_sin_propagar', 'falta_de_insumos',
      'temporalidad_o_clima', 'mejora_de_proyecto')
  ),
  constraint ck_solicitud_cambio_causa check (
    causa is null or causa in (
      'error_de_ejecucion', 'necesario_para_ejecutar', 'omision_de_presupuesto',
      'omision_de_proyecto', 'peticion_nueva_del_cliente',
      'contrato_cambiado_sin_propagar', 'falta_de_insumos',
      'temporalidad_o_clima', 'mejora_de_proyecto')
  ),
  -- Autorizar sin causa, impacto y orden de cambio no autoriza nada; la base lo
  -- repite porque es la última frontera.
  constraint ck_solicitud_cambio_autorizada_completa check (
    estatus <> 'autorizada'
    or (causa is not null
        and btrim(coalesce(impacto, '')) <> ''
        and btrim(coalesce(orden_cambio, '')) <> '')
  ),
  -- El rechazo deja rastro: sin el porqué, el residente vuelve a pedir lo mismo.
  constraint ck_solicitud_cambio_rechazada_con_nota check (
    estatus <> 'rechazada' or btrim(coalesce(nota_resolucion, '')) <> ''
  )
);
select app.attach_touch('solicitud_cambio');
create index ix_solicitud_cambio on solicitud_cambio (org_id, obra_id, estatus);

comment on table solicitud_cambio is
  'El SOV de obra del residente (D-557 a D-559, D-660): encabezado de una petición con varias líneas de tipos mezclados. Al autorizarla se abre un control de cambio por tipo y se resuelven con ResolverControlDeCambio (0198).';
comment on column solicitud_cambio.causa_propuesta is
  'Una de las nueve CausaRaiz que el residente cree que aplica; opcional. La que cuenta es `causa`, la que confirma Control al autorizar (0198).';
comment on column solicitud_cambio.impacto is
  'Lo que Control anota al autorizar: cuánto y a quién le mueve (costo, tiempo, quién paga según D-559) (0198).';

create table solicitud_cambio_linea (
  id                  uuid primary key default gen_random_uuid(),
  org_id              uuid not null references organizacion(id) on delete cascade,
  solicitud_cambio_id uuid not null references solicitud_cambio(id) on delete cascade,

  -- El orden en que el residente capturó las líneas. `created_at` no sirve: todas
  -- las líneas de una solicitud se insertan en una transacción y comparten `now()`.
  orden               integer not null default 0,
  tipo                tipo_control_cambio not null,
  -- La actividad afectada (más cantidad, sustitución). Nula en lo que aún no existe.
  actividad_id        uuid references actividad(id) on delete cascade,
  concepto_id         uuid references concepto(id),
  descripcion         text,
  -- En `extra_catalogo` es la cantidad total que se necesita (el techo que
  -- Control firmaría), igual que en el control de cambio; en las demás, la
  -- cantidad del trabajo nuevo.
  cantidad            numeric(18,6) not null check (cantidad > 0),
  unidad_id           uuid references unidad(id),
  -- Estimado del residente, opcional: no es precio pactado.
  precio_unitario     numeric(18,6) not null default 0 check (precio_unitario >= 0),
  sustituye_a         uuid references actividad(id),
  justificacion       text not null check (btrim(justificacion) <> ''),
  adjunto_url         text,

  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),

  constraint ck_solicitud_linea_extra_con_actividad check (
    tipo <> 'extra_catalogo' or actividad_id is not null),
  constraint ck_solicitud_linea_alta_con_concepto check (
    tipo <> 'alta_catalogo' or concepto_id is not null),
  constraint ck_solicitud_linea_fuera_con_descripcion check (
    tipo <> 'fuera_catalogo' or btrim(coalesce(descripcion, '')) <> ''),
  constraint ck_solicitud_linea_sustitucion_con_origen check (
    tipo <> 'sustitucion' or sustituye_a is not null)
);
select app.attach_touch('solicitud_cambio_linea');
create index ix_solicitud_cambio_linea on solicitud_cambio_linea (solicitud_cambio_id);

comment on table solicitud_cambio_linea is
  'Una línea del SOV de obra (0198): tipo, concepto o actividad, cantidad solicitada, unidad, justificación y adjunto opcional. Lo fuera de catálogo se pide con descripción; nadie inventa claves.';

-- Rastro hacia atrás: de qué solicitud nació un control de cambio.
alter table control_cambio add column solicitud_cambio_id uuid references solicitud_cambio(id);
create index ix_control_cambio_solicitud on control_cambio (solicitud_cambio_id)
  where solicitud_cambio_id is not null;
comment on column control_cambio.solicitud_cambio_id is
  'La solicitud (SOV de obra) de la que nació este control de cambio al autorizarse; nulo si se pidió directo por /controles-cambio (0198).';

alter table solicitud_cambio enable row level security;
create policy solicitud_cambio_scope on solicitud_cambio
  for all
  using      (org_id = app.current_org_id() and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id));

alter table solicitud_cambio_linea enable row level security;
create policy solicitud_cambio_linea_scope on solicitud_cambio_linea
  for all
  using (
    org_id = app.current_org_id()
    and exists (
      select 1 from solicitud_cambio s
       where s.id = solicitud_cambio_linea.solicitud_cambio_id
         and app.obra_visible(s.obra_id))
  )
  with check (
    org_id = app.current_org_id()
    and exists (
      select 1 from solicitud_cambio s
       where s.id = solicitud_cambio_linea.solicitud_cambio_id
         and app.obra_visible(s.obra_id))
  );

grant select, insert, update, delete
  on solicitud_cambio, solicitud_cambio_linea to authenticated, obractrl_api;
