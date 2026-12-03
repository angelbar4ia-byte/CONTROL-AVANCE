-- ============================================================
-- ObraCtrl · 0155 · La instalación de gas como elementos de la zona de losa
--
--   · `instalacion_gas_zona`: un elemento de la instalación de gas medido en el plano. Dos elementos de la biblioteca:
--       - `SAL-GAS`  : la SALIDA de un aparato, un PUNTO del plano (pza). `aparato` (boiler, estufa, secadora, estancia, estudio, recamara, asador, tanque_estacionario, caja_de_valvulas),
--         `variante` (la clave exacta IGAS-01xxx cuando el catálogo trae más de una), `con_ranura` (ranura y conexión en muro, IGAS-02xxx) y `con_mueble` (el equipo EQU-xxxxx: estufa,
--         asador, tanque estacionario). Cada concepto sale del catálogo vigente y se mide en la partida del espacio donde esté en el árbol.
--       - `REC-GAS`  : el RECORRIDO de tubería, una LÍNEA del plano (ml). `diametro` (3/8, el único tubo de gas del catálogo: PE-AL-PE «GAS PRO») y `subida_m` (tubo que sube a Planta Alta o
--         a la azotea). Solo cuenta el EXCESO sobre el tubo que ya trae cada salida conectada (concepto nuevo EJ-880, propuesto).
--     `servicio_de_agua` se conserva (siempre nulo) porque el repositorio es el mismo de la hidrosanitaria (0153). `trazo_id`: el punto o la línea; el largo se deriva al calcular (con la
--     escala). Un trazo mide UNA instalación. `espacio_id` (0143): su cantidad se escribe en la partida de ese espacio.
--   · `instalacion_gas_conexion`: las salidas que un recorrido alimenta (su tubo se resta del recorrido). Una salida se conecta a UN solo recorrido (si no, su tubo se restaría dos veces) y solo
--     a uno de su misma zona.
-- No toca el catálogo ni usa las claves en revisión (IGAS-02131/02132). No codifica valores de norma. Solo Control de obra escribe. Aditiva y reversible.
-- ============================================================

create table if not exists instalacion_gas_zona (
  id               uuid primary key default gen_random_uuid(),
  org_id           uuid not null references organizacion(id) on delete cascade,
  zona_id          uuid not null references losa_zona(id) on delete cascade,
  elemento_clave   text not null,
  trazo_id         uuid not null references trazo(id) on delete cascade,
  aparato          text,
  variante         text,
  con_ranura       boolean not null default true,
  con_mueble       boolean not null default false,
  diametro         text,
  servicio_de_agua text,
  subida_m         numeric(6,2) not null default 0,
  espacio_id       uuid references espacio(id) on delete set null,
  autor_id         uuid references usuario(id) on delete set null,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  constraint ck_instalacion_gas_clave check (elemento_clave in ('SAL-GAS', 'REC-GAS')),
  constraint ck_instalacion_gas_forma check (
    (elemento_clave = 'SAL-GAS' and aparato is not null and diametro is null and servicio_de_agua is null and subida_m = 0)
    or (elemento_clave = 'REC-GAS' and diametro is not null and aparato is null and variante is null and not con_mueble)
  ),
  constraint ck_instalacion_gas_diametro check (diametro is null or (elemento_clave = 'REC-GAS' and diametro in ('3/8'))),
  constraint ck_instalacion_gas_servicio check (servicio_de_agua is null),
  constraint ck_instalacion_gas_subida check (subida_m between 0 and 30),
  constraint ck_instalacion_gas_variante check (variante is null or elemento_clave = 'SAL-GAS')
);
-- Un punto o una línea del plano mide UNA instalación.
create unique index if not exists ux_instalacion_gas_zona_trazo on instalacion_gas_zona (trazo_id);
create index if not exists ix_instalacion_gas_zona_zona on instalacion_gas_zona (org_id, zona_id, created_at);
create index if not exists ix_instalacion_gas_zona_espacio on instalacion_gas_zona (espacio_id) where espacio_id is not null;
select app.attach_touch('instalacion_gas_zona');

comment on table instalacion_gas_zona is
  'Salida de un aparato (punto) o recorrido de tubería de gas (línea) medido en el plano; los conceptos salen del catálogo y el exceso del recorrido se paga con EJ-880 propuesto (0155).';
comment on column instalacion_gas_zona.variante is 'Solo SAL-GAS: la clave exacta de la salida de gas del catálogo (IGAS-01xxx) cuando el aparato trae más de una (0155).';
comment on column instalacion_gas_zona.subida_m is 'Solo recorridos: el tubo que sube a Planta Alta y no se ve en la planta (0155).';

create table if not exists instalacion_gas_conexion (
  org_id       uuid not null references organizacion(id) on delete cascade,
  recorrido_id uuid not null references instalacion_gas_zona(id) on delete cascade,
  salida_id    uuid not null references instalacion_gas_zona(id) on delete cascade,
  created_at   timestamptz not null default now(),
  primary key (recorrido_id, salida_id)
);
-- Una salida alimenta a UN solo recorrido: su tubo se resta una sola vez.
create unique index if not exists ux_instalacion_gas_conexion_salida on instalacion_gas_conexion (salida_id);
create index if not exists ix_instalacion_gas_conexion_org on instalacion_gas_conexion (org_id);
comment on table instalacion_gas_conexion is 'Las salidas que alimenta un recorrido: su tubo ya incluido se resta del recorrido (0155).';

-- La conexión liga un recorrido de gas (REC-GAS) con una salida de gas (SAL-GAS), de la misma zona y la misma organización.
create or replace function app.instalacion_gas_conexion_valida()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
declare
  r record;
  s record;
begin
  select elemento_clave, zona_id, org_id into r from public.instalacion_gas_zona where id = new.recorrido_id;
  select elemento_clave, zona_id, org_id into s from public.instalacion_gas_zona where id = new.salida_id;
  if r is null or s is null then
    raise exception 'El recorrido o la salida no existen.' using errcode = '23503';
  end if;
  if r.elemento_clave <> 'REC-GAS' or s.elemento_clave <> 'SAL-GAS' then
    raise exception 'Un recorrido de gas se conecta con salidas de gas de aparato.' using errcode = '23514';
  end if;
  if r.zona_id <> s.zona_id or r.org_id <> s.org_id or new.org_id <> r.org_id then
    raise exception 'El recorrido y la salida son de otra zona u otra organización.' using errcode = '23514';
  end if;
  return new;
end;
$$;
drop trigger if exists trg_instalacion_gas_conexion_valida on instalacion_gas_conexion;
create trigger trg_instalacion_gas_conexion_valida before insert or update on instalacion_gas_conexion
  for each row execute function app.instalacion_gas_conexion_valida();

-- RLS: lo ve quien ve la obra del plano de la zona; solo Control de obra escribe.
alter table instalacion_gas_zona enable row level security;
drop policy if exists instalacion_gas_zona_lectura on instalacion_gas_zona;
create policy instalacion_gas_zona_lectura on instalacion_gas_zona
  for select
  using (
    org_id = app.current_org_id()
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
drop policy if exists instalacion_gas_zona_alta on instalacion_gas_zona;
create policy instalacion_gas_zona_alta on instalacion_gas_zona
  for insert
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
drop policy if exists instalacion_gas_zona_cambio on instalacion_gas_zona;
create policy instalacion_gas_zona_cambio on instalacion_gas_zona
  for update
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  )
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists instalacion_gas_zona_baja on instalacion_gas_zona;
create policy instalacion_gas_zona_baja on instalacion_gas_zona
  for delete
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
grant select, insert, update, delete on instalacion_gas_zona to authenticated, obractrl_api;

alter table instalacion_gas_conexion enable row level security;
drop policy if exists instalacion_gas_conexion_lectura on instalacion_gas_conexion;
create policy instalacion_gas_conexion_lectura on instalacion_gas_conexion
  for select
  using (
    org_id = app.current_org_id()
    and exists (
      select 1 from instalacion_gas_zona i join losa_zona z on z.id = i.zona_id join plano p on p.id = z.plano_id
       where i.id = recorrido_id and app.obra_visible(p.obra_id)
    )
  );
drop policy if exists instalacion_gas_conexion_alta on instalacion_gas_conexion;
create policy instalacion_gas_conexion_alta on instalacion_gas_conexion
  for insert
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (
      select 1 from instalacion_gas_zona i join losa_zona z on z.id = i.zona_id join plano p on p.id = z.plano_id
       where i.id = recorrido_id and app.obra_visible(p.obra_id)
    )
  );
drop policy if exists instalacion_gas_conexion_cambio on instalacion_gas_conexion;
create policy instalacion_gas_conexion_cambio on instalacion_gas_conexion
  for update
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra')
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists instalacion_gas_conexion_baja on instalacion_gas_conexion;
create policy instalacion_gas_conexion_baja on instalacion_gas_conexion
  for delete
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
grant select, insert, update, delete on instalacion_gas_conexion to authenticated, obractrl_api;
