-- ============================================================
-- ObraCtrl · 0167 · Recintos detectados y línea divisoria (fase 2.4 del reordenamiento del Cuantificador, D-659 §7 y §11)
--
-- Los ESPACIOS salen de la red de muros: los recintos cerrados que forman los tramos (0165) de una hoja se detectan solos, a paño interior (cara a cara de los muros,
-- con su grosor y su alineación), y quedan como PROPUESTA que Control de obra confirma. La propuesta NO se guarda: es una función de la red (el dominio
-- `recintos.py`), así que siempre está al día. Lo que se guarda es lo CONFIRMADO, que es un espacio como los de siempre (nombre, tipo, partida del árbol, ajustes) con su contorno:
--   · `espacio.contorno_origen`  : de dónde sale su contorno. `manual` (como hasta hoy: sin contorno, solo m² tecleados), `red` (un recinto detectado de la red de muros que
--                                   sigue a la red: al mover un nodo se recalcula y conserva nombre, tipo y ajustes) o `dibujado` (opción a paño: dibujado o ajustado a mano
--                                   cuando no hay red).
--   · `espacio.plano_id`, `version_plano`, `firma_recinto`, `punto_interior`: con qué hoja y con qué recinto se reconoce al recalcular.
--   · `espacio.geometria_ejes` / `geometria_pano` y `area_ejes_m2` / `area_pano_m2`: el polígono y los m² a ejes y a paño. `area_m2` (lo que ya usaban los espacios) sigue
--                                   la de paño mientras `area_ajustada` sea falso; si alguien la teclea, queda como ajuste y la red ya no la pisa.
--   · `espacio.recinto_cerrado`  : falso cuando el recinto confirmado dejó de cerrarse (se quitó un muro): el espacio se queda con su nombre y sus ajustes y se avisa.
-- LÍNEA DIVISORIA (`linea_divisoria`): un tramo SIN grosor y sin muro que cierra o parte un recinto (la sala-comedor abierta, la cocina abierta). Cuenta para formar
--   recintos y NO es un trazo: no genera muro, cantidad ni acabado (por eso no pasa por `app.cantidad_conversion` ni por el enlace de nada). Sus extremos siguen al nodo
--   de la red al que se enganchan.
-- CARAS: cada tramo de la red sabe a qué espacio confirmado da su lado izquierdo y su lado derecho (`muro_tramo.espacio_izq_id` / `espacio_der_id`, mirando en el sentido
--   en que se trazó). Es solo el dato: los acabados por cara son posteriores.
-- SUBZONAS (`espacio_subzona`): piso por área con subzonas, p. ej. la charola del baño con otro acabado dentro del espacio. Es el dato y la API; el acabado en sí es posterior.
--
-- NINGUNA cantidad cambia: los espacios no alimentan ninguna cantidad por su área, y las cantidades siguen escribiéndose solo por la función de aportes.
-- Los datos actuales son de ejemplo. Los espacios que ya existen quedan `manual`, como estaban. Aditiva y reversible; se puede volver a correr.
-- ============================================================

-- ── Espacios: contorno ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
alter table espacio
  add column if not exists contorno_origen  text    not null default 'manual',
  add column if not exists plano_id         uuid,
  add column if not exists version_plano    integer,
  add column if not exists firma_recinto    text,
  add column if not exists geometria_ejes   geometry(Polygon, 0),
  add column if not exists geometria_pano   geometry(Polygon, 0),
  add column if not exists punto_interior   geometry(Point, 0),
  add column if not exists area_ejes_m2     numeric(10,2),
  add column if not exists area_pano_m2     numeric(10,2),
  add column if not exists area_ajustada    boolean not null default false,
  add column if not exists recinto_cerrado  boolean not null default true;

alter table espacio drop constraint if exists espacio_plano_id_fkey;
alter table espacio add constraint espacio_plano_id_fkey foreign key (plano_id) references plano(id) on delete set null;
alter table espacio drop constraint if exists ck_espacio_contorno_origen;
alter table espacio add constraint ck_espacio_contorno_origen check (contorno_origen in ('manual', 'red', 'dibujado'));
alter table espacio drop constraint if exists ck_espacio_version_plano;
alter table espacio add constraint ck_espacio_version_plano check (version_plano is null or version_plano > 0);
alter table espacio drop constraint if exists ck_espacio_areas_del_contorno;
alter table espacio add constraint ck_espacio_areas_del_contorno check (
  (area_ejes_m2 is null or area_ejes_m2 >= 0) and (area_pano_m2 is null or area_pano_m2 >= 0)
);
create index if not exists ix_espacio_plano on espacio (plano_id, version_plano) where plano_id is not null;

comment on column espacio.contorno_origen is
  '`manual`: sin contorno (m² tecleados, como siempre); `red`: recinto detectado de la red de muros, que la sigue; `dibujado`: contorno a paño dibujado o ajustado a mano (0167).';
comment on column espacio.firma_recinto is 'Resumen de los tramos que forman el contorno del recinto confirmado: con él, el punto interior y el área se reconoce al recalcular (0167).';
comment on column espacio.geometria_ejes is 'Polígono del espacio a ejes de los muros (coordenadas de plano) (0167).';
comment on column espacio.geometria_pano is 'Polígono del espacio a paño, de cara a cara de los muros (coordenadas de plano); puede traer huecos (0167).';
comment on column espacio.area_ajustada is 'Verdadero si alguien tecleó `area_m2`: la red deja de pisarla (0167).';
comment on column espacio.recinto_cerrado is 'Falso si el recinto confirmado dejó de cerrarse al cambiar la red: conserva nombre y ajustes y queda por revisar (0167).';

-- Solo la red (y Control de obra al confirmar) escribe estas columnas. Recalcular un recinto lo dispara quien traza o mueve un muro, que no siempre es Control de obra y no
-- puede editar la estructura de los espacios: esta función corre como dueña, pero solo toca los espacios `red` de la organización y la obra que el rol ve, y solo su contorno.
create or replace function app.espacio_fijar_recinto(
  p_espacio uuid, p_ejes text, p_pano text, p_punto text, p_area_ejes numeric, p_area_pano numeric, p_firma text, p_cerrado boolean
) returns boolean
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  v_filas integer;
begin
  update espacio e set
    geometria_ejes  = case when p_ejes  is null then e.geometria_ejes  else ST_GeomFromText(p_ejes, 0) end,
    geometria_pano  = case when p_pano  is null then e.geometria_pano  else ST_GeomFromText(p_pano, 0) end,
    punto_interior  = case when p_punto is null then e.punto_interior  else ST_GeomFromText(p_punto, 0) end,
    area_ejes_m2    = coalesce(round(p_area_ejes, 2), e.area_ejes_m2),
    area_pano_m2    = coalesce(round(p_area_pano, 2), e.area_pano_m2),
    area_m2         = case when e.area_ajustada or p_area_pano is null or round(p_area_pano, 2) <= 0 then e.area_m2 else round(p_area_pano, 2) end,
    firma_recinto   = coalesce(p_firma, e.firma_recinto),
    recinto_cerrado = p_cerrado
  where e.id = p_espacio
    and e.contorno_origen = 'red'
    and e.org_id = app.current_org_id()
    and app.obra_visible(e.obra_id);
  get diagnostics v_filas = row_count;
  return v_filas > 0;
end;
$$;
revoke all on function app.espacio_fijar_recinto(uuid, text, text, text, numeric, numeric, text, boolean) from public;
grant execute on function app.espacio_fijar_recinto(uuid, text, text, text, numeric, numeric, text, boolean) to authenticated, obractrl_api;
comment on function app.espacio_fijar_recinto(uuid, text, text, text, numeric, numeric, text, boolean) is
  'Recalcula el contorno de un espacio confirmado desde la red de muros; solo toca el contorno de los espacios `red` de la organización y la obra visibles (0167).';

-- ── Línea divisoria ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
create table if not exists linea_divisoria (
  id            uuid primary key default gen_random_uuid(),
  org_id        uuid not null references organizacion(id) on delete cascade,
  plano_id      uuid not null references plano(id) on delete cascade,
  version_plano integer not null check (version_plano > 0),
  geometria     geometry(LineString, 0) not null,
  nodo_ini_id   uuid references muro_nodo(id) on delete set null,
  nodo_fin_id   uuid references muro_nodo(id) on delete set null,
  autor_id      uuid references usuario(id) on delete set null,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  constraint ck_linea_divisoria_dos_puntos check (ST_NPoints(geometria) = 2)
);
create index if not exists ix_linea_divisoria_plano on linea_divisoria (org_id, plano_id, version_plano);
create index if not exists ix_linea_divisoria_nodo_ini on linea_divisoria (nodo_ini_id) where nodo_ini_id is not null;
create index if not exists ix_linea_divisoria_nodo_fin on linea_divisoria (nodo_fin_id) where nodo_fin_id is not null;
drop trigger if exists trg_linea_divisoria_touch on linea_divisoria;
select app.attach_touch('linea_divisoria');
comment on table linea_divisoria is
  'Una línea sin grosor y sin muro que cierra o parte un recinto (sala-comedor abierta, cocina abierta): cuenta para formar recintos y no genera muro, cantidad ni acabado (0167).';

-- Los extremos enganchados a un nodo lo siguen cuando el nodo se mueve.
create or replace function app.linea_divisoria_sigue_al_nodo() returns trigger
language plpgsql as $$
begin
  update linea_divisoria set geometria = ST_SetPoint(geometria, 0, new.geometria) where nodo_ini_id = new.id;
  update linea_divisoria set geometria = ST_SetPoint(geometria, 1, new.geometria) where nodo_fin_id = new.id;
  return null;
end;
$$;
drop trigger if exists linea_divisoria_sigue_al_nodo on muro_nodo;
create trigger linea_divisoria_sigue_al_nodo after update of geometria on muro_nodo
  for each row when (old.geometria is distinct from new.geometria) execute function app.linea_divisoria_sigue_al_nodo();

alter table linea_divisoria enable row level security;
drop policy if exists linea_divisoria_scope on linea_divisoria;
create policy linea_divisoria_scope on linea_divisoria
  for all
  using (org_id = app.current_org_id() and exists (select 1 from plano p where p.id = linea_divisoria.plano_id and app.obra_visible(p.obra_id)))
  with check (org_id = app.current_org_id() and exists (select 1 from plano p where p.id = linea_divisoria.plano_id and app.obra_visible(p.obra_id)));
grant select, insert, update, delete on linea_divisoria to authenticated, obractrl_api;

-- ── Caras del muro: a qué espacio da cada lado ──────────────────────────────────────────────────────────────────────────────────────────────
alter table muro_tramo
  add column if not exists espacio_izq_id uuid,
  add column if not exists espacio_der_id uuid;
alter table muro_tramo drop constraint if exists muro_tramo_espacio_izq_id_fkey;
alter table muro_tramo drop constraint if exists muro_tramo_espacio_der_id_fkey;
alter table muro_tramo
  add constraint muro_tramo_espacio_izq_id_fkey foreign key (espacio_izq_id) references espacio(id) on delete set null,
  add constraint muro_tramo_espacio_der_id_fkey foreign key (espacio_der_id) references espacio(id) on delete set null;
create index if not exists ix_muro_tramo_espacio_izq on muro_tramo (espacio_izq_id) where espacio_izq_id is not null;
create index if not exists ix_muro_tramo_espacio_der on muro_tramo (espacio_der_id) where espacio_der_id is not null;
comment on column muro_tramo.espacio_izq_id is
  'El espacio confirmado al que da el lado izquierdo del tramo (mirando en el sentido en que se trazó, con la pantalla y hacia abajo); null = ninguno o un recinto sin confirmar (0167).';
comment on column muro_tramo.espacio_der_id is 'Lo mismo, del lado derecho (0167).';

-- ── Subzonas del piso de un espacio ──────────────────────────────────────────────────────────────────────────────────────────────────────────
create table if not exists espacio_subzona (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references organizacion(id) on delete cascade,
  obra_id    uuid not null references obra(id) on delete cascade,
  espacio_id uuid not null references espacio(id) on delete cascade,
  nombre     text not null,
  acabado    text,
  geometria  geometry(Polygon, 0) not null,
  area_m2    numeric(10,2) not null,
  autor_id   uuid references usuario(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint ck_espacio_subzona_nombre check (length(btrim(nombre)) between 1 and 60),
  constraint ck_espacio_subzona_acabado check (acabado is null or length(btrim(acabado)) between 1 and 80),
  constraint ck_espacio_subzona_area check (area_m2 > 0 and area_m2 <= 100000)
);
create unique index if not exists ux_espacio_subzona_nombre on espacio_subzona (espacio_id, lower(btrim(nombre)));
create index if not exists ix_espacio_subzona_espacio on espacio_subzona (espacio_id);
drop trigger if exists trg_espacio_subzona_touch on espacio_subzona;
select app.attach_touch('espacio_subzona');
comment on table espacio_subzona is
  'Piso por área: una parte del espacio con otro acabado (la charola del baño). Dato y API; el acabado en sí es posterior (0167).';

alter table espacio_subzona enable row level security;
drop policy if exists espacio_subzona_lectura on espacio_subzona;
create policy espacio_subzona_lectura on espacio_subzona
  for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
drop policy if exists espacio_subzona_alta on espacio_subzona;
create policy espacio_subzona_alta on espacio_subzona
  for insert
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id)
    and exists (select 1 from espacio e where e.id = espacio_subzona.espacio_id and e.obra_id = espacio_subzona.obra_id)
  );
drop policy if exists espacio_subzona_cambio on espacio_subzona;
create policy espacio_subzona_cambio on espacio_subzona
  for update
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id))
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id)
    and exists (select 1 from espacio e where e.id = espacio_subzona.espacio_id and e.obra_id = espacio_subzona.obra_id)
  );
drop policy if exists espacio_subzona_baja on espacio_subzona;
create policy espacio_subzona_baja on espacio_subzona
  for delete using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
grant select, insert, update, delete on espacio_subzona to authenticated, obractrl_api;
