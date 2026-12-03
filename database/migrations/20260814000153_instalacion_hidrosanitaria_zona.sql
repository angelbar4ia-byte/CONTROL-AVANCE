-- ============================================================
-- ObraCtrl · 0153 · La instalación hidrosanitaria como elementos de la zona de losa
--
--   · `instalacion_hidrosanitaria_zona`: un elemento de la instalación (hidráulica y sanitaria SEPARADAS, D-453) medido en el plano. Cuatro elementos de la biblioteca:
--       - `SAL-HID` / `SAL-SAN`  : la SALIDA de un aparato, un PUNTO del plano (pza). `aparato` (wc, lavamanos, regadera…), `variante` (solo sanitaria: la clave exacta ISN-01xxx), `con_ranura`
--         (ranura y conexión en muro, IHD-02xxx / ISN-02xxx) y `con_mueble` (MSA-01xxx). Cada concepto sale del catálogo vigente y se mide en la partida del espacio donde esté en el árbol.
--       - `REC-HID` / `REC-SAN`  : el RECORRIDO de tubería, una LÍNEA del plano (ml). `diametro` (1/2, 3/4, 1 en CPVC; 2, 3, 4, 6 en PVC sanitario), `servicio_de_agua` (fría/caliente, solo
--         hidráulica) y `subida_m` (tubo que sube a Planta Alta, D-388). Solo cuenta el EXCESO sobre el tubo que ya trae cada salida conectada (concepto nuevo EJ-870…876, propuesto).
--     `trazo_id`: el punto o la línea; el largo se deriva al calcular (con la escala). Un trazo mide UNA instalación. `espacio_id` (0143): su cantidad se escribe en la partida de ese espacio.
--   · `instalacion_hidrosanitaria_conexion`: las salidas que un recorrido alimenta (su tubo se resta del recorrido). Una salida se conecta a UN solo recorrido (si no, su tubo se restaría
--     dos veces) y solo a uno de su mismo servicio y zona.
-- No toca el catálogo ni usa las claves en revisión (IHD-02050, ISN-02061, pares duplicados). Solo Control de obra escribe. Aditiva y reversible.
-- ============================================================

create table if not exists instalacion_hidrosanitaria_zona (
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
  constraint ck_instalacion_hidrosanitaria_clave check (elemento_clave in ('SAL-HID', 'SAL-SAN', 'REC-HID', 'REC-SAN')),
  constraint ck_instalacion_hidrosanitaria_forma check (
    (elemento_clave in ('SAL-HID', 'SAL-SAN') and aparato is not null and diametro is null and servicio_de_agua is null and subida_m = 0)
    or (elemento_clave in ('REC-HID', 'REC-SAN') and diametro is not null and aparato is null and variante is null and not con_mueble)
  ),
  constraint ck_instalacion_hidrosanitaria_diametro check (
    diametro is null
    or (elemento_clave = 'REC-HID' and diametro in ('1/2', '3/4', '1'))
    or (elemento_clave = 'REC-SAN' and diametro in ('2', '3', '4', '6'))
  ),
  constraint ck_instalacion_hidrosanitaria_servicio check (servicio_de_agua is null or (elemento_clave = 'REC-HID' and servicio_de_agua in ('fria', 'caliente'))),
  constraint ck_instalacion_hidrosanitaria_subida check (subida_m between 0 and 30),
  constraint ck_instalacion_hidrosanitaria_variante check (variante is null or elemento_clave = 'SAL-SAN')
);
-- Un punto o una línea del plano mide UNA instalación.
create unique index if not exists ux_instalacion_hidrosanitaria_zona_trazo on instalacion_hidrosanitaria_zona (trazo_id);
create index if not exists ix_instalacion_hidrosanitaria_zona_zona on instalacion_hidrosanitaria_zona (org_id, zona_id, created_at);
create index if not exists ix_instalacion_hidrosanitaria_zona_espacio on instalacion_hidrosanitaria_zona (espacio_id) where espacio_id is not null;
select app.attach_touch('instalacion_hidrosanitaria_zona');

comment on table instalacion_hidrosanitaria_zona is
  'Salida de un aparato (punto) o recorrido de tubería (línea) de la instalación hidráulica o sanitaria medido en el plano; los conceptos salen del catálogo y el exceso del recorrido se paga con EJ-870…876 propuestos (0153).';
comment on column instalacion_hidrosanitaria_zona.variante is 'Solo SAL-SAN: la clave exacta de la salida sanitaria del catálogo (ISN-01xxx) (0153).';
comment on column instalacion_hidrosanitaria_zona.subida_m is 'Solo recorridos: el tubo que sube a Planta Alta y no se ve en la planta (0153).';

create table if not exists instalacion_hidrosanitaria_conexion (
  org_id       uuid not null references organizacion(id) on delete cascade,
  recorrido_id uuid not null references instalacion_hidrosanitaria_zona(id) on delete cascade,
  salida_id    uuid not null references instalacion_hidrosanitaria_zona(id) on delete cascade,
  created_at   timestamptz not null default now(),
  primary key (recorrido_id, salida_id)
);
-- Una salida alimenta a UN solo recorrido: su tubo se resta una sola vez.
create unique index if not exists ux_instalacion_hidrosanitaria_conexion_salida on instalacion_hidrosanitaria_conexion (salida_id);
create index if not exists ix_instalacion_hidrosanitaria_conexion_org on instalacion_hidrosanitaria_conexion (org_id);
comment on table instalacion_hidrosanitaria_conexion is 'Las salidas que alimenta un recorrido: su tubo ya incluido se resta del recorrido (0153).';

-- La conexión liga un recorrido con una salida de su mismo servicio (REC-HID con SAL-HID, REC-SAN con SAL-SAN), de la misma zona y la misma organización.
create or replace function app.instalacion_hidrosanitaria_conexion_valida()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
declare
  r record;
  s record;
begin
  select elemento_clave, zona_id, org_id into r from public.instalacion_hidrosanitaria_zona where id = new.recorrido_id;
  select elemento_clave, zona_id, org_id into s from public.instalacion_hidrosanitaria_zona where id = new.salida_id;
  if r is null or s is null then
    raise exception 'El recorrido o la salida no existen.' using errcode = '23503';
  end if;
  if r.elemento_clave not in ('REC-HID', 'REC-SAN') or s.elemento_clave not in ('SAL-HID', 'SAL-SAN') then
    raise exception 'Un recorrido se conecta con salidas de aparato.' using errcode = '23514';
  end if;
  if substr(r.elemento_clave, 5) <> substr(s.elemento_clave, 5) then
    raise exception 'El recorrido y la salida son de instalaciones distintas (hidráulica o sanitaria).' using errcode = '23514';
  end if;
  if r.zona_id <> s.zona_id or r.org_id <> s.org_id or new.org_id <> r.org_id then
    raise exception 'El recorrido y la salida son de otra zona u otra organización.' using errcode = '23514';
  end if;
  return new;
end;
$$;
drop trigger if exists trg_instalacion_hidrosanitaria_conexion_valida on instalacion_hidrosanitaria_conexion;
create trigger trg_instalacion_hidrosanitaria_conexion_valida before insert or update on instalacion_hidrosanitaria_conexion
  for each row execute function app.instalacion_hidrosanitaria_conexion_valida();

-- RLS: lo ve quien ve la obra del plano de la zona; solo Control de obra escribe.
alter table instalacion_hidrosanitaria_zona enable row level security;
drop policy if exists instalacion_hidrosanitaria_zona_lectura on instalacion_hidrosanitaria_zona;
create policy instalacion_hidrosanitaria_zona_lectura on instalacion_hidrosanitaria_zona
  for select
  using (
    org_id = app.current_org_id()
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
drop policy if exists instalacion_hidrosanitaria_zona_alta on instalacion_hidrosanitaria_zona;
create policy instalacion_hidrosanitaria_zona_alta on instalacion_hidrosanitaria_zona
  for insert
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
drop policy if exists instalacion_hidrosanitaria_zona_cambio on instalacion_hidrosanitaria_zona;
create policy instalacion_hidrosanitaria_zona_cambio on instalacion_hidrosanitaria_zona
  for update
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  )
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists instalacion_hidrosanitaria_zona_baja on instalacion_hidrosanitaria_zona;
create policy instalacion_hidrosanitaria_zona_baja on instalacion_hidrosanitaria_zona
  for delete
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
grant select, insert, update, delete on instalacion_hidrosanitaria_zona to authenticated, obractrl_api;

alter table instalacion_hidrosanitaria_conexion enable row level security;
drop policy if exists instalacion_hidrosanitaria_conexion_lectura on instalacion_hidrosanitaria_conexion;
create policy instalacion_hidrosanitaria_conexion_lectura on instalacion_hidrosanitaria_conexion
  for select
  using (
    org_id = app.current_org_id()
    and exists (
      select 1 from instalacion_hidrosanitaria_zona i join losa_zona z on z.id = i.zona_id join plano p on p.id = z.plano_id
       where i.id = recorrido_id and app.obra_visible(p.obra_id)
    )
  );
drop policy if exists instalacion_hidrosanitaria_conexion_alta on instalacion_hidrosanitaria_conexion;
create policy instalacion_hidrosanitaria_conexion_alta on instalacion_hidrosanitaria_conexion
  for insert
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (
      select 1 from instalacion_hidrosanitaria_zona i join losa_zona z on z.id = i.zona_id join plano p on p.id = z.plano_id
       where i.id = recorrido_id and app.obra_visible(p.obra_id)
    )
  );
drop policy if exists instalacion_hidrosanitaria_conexion_cambio on instalacion_hidrosanitaria_conexion;
create policy instalacion_hidrosanitaria_conexion_cambio on instalacion_hidrosanitaria_conexion
  for update
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra')
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists instalacion_hidrosanitaria_conexion_baja on instalacion_hidrosanitaria_conexion;
create policy instalacion_hidrosanitaria_conexion_baja on instalacion_hidrosanitaria_conexion
  for delete
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
grant select, insert, update, delete on instalacion_hidrosanitaria_conexion to authenticated, obractrl_api;
