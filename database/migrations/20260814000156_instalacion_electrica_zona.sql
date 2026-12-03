-- ============================================================
-- ObraCtrl · 0156 · La instalación eléctrica como elementos de la zona de losa
--
--   · `instalacion_electrica_zona`: un elemento de la instalación eléctrica medido en el plano. Tres elementos de la biblioteca:
--       - `SAL-ELE`  : la SALIDA (contacto, apagador, luminaria, TV, voz y datos, acometida, centro de carga…), un PUNTO del plano (pza). `aparato`, `variante` (la clave exacta de la
--         salida con su ducto, IEC-01xxx / 03010), `tipo` (el cableado y el mecanismo que lleva: duplex, sencillo, escalera…), y las tres partes que se pueden quitar: `con_ranura` (ranura y
--         conexión en muro, IEC-02xxx), `con_cableado` (IEC-10xxx) y `con_mecanismo` (placa, tapa o luminaria). Cada concepto sale del catálogo vigente y se mide en la partida del espacio.
--       - `REC-DUC`  : el RECORRIDO de ducto, una LÍNEA del plano (ml). `tipo_de_ducto` (poliducto o poliflex), `diametro` (1/2, 3/4 y, solo el poliflex, 1) y `subida_m`.
--       - `REC-CAB`  : el RECORRIDO de cableado (ml de conductor). `calibre` (14, 12, 10, 8), `conductores` (1 a 6) y `subida_m`.
--     Un recorrido solo cuenta el EXCESO sobre el ducto o el cable que ya trae cada salida conectada (conceptos nuevos EJ-890…898, propuestos). `trazo_id`: el punto o la línea; el
--     largo se deriva al calcular (con la escala). Un trazo mide UNA instalación. `espacio_id` (0143): su cantidad se escribe en la partida de ese espacio.
--   · `instalacion_electrica_conexion`: las salidas que un recorrido alimenta (su ducto o su cable se resta del recorrido). Una salida se conecta a UN recorrido de ducto y a UNO de cableado
--     (`familia`, que la base pone según el recorrido): si no, su ducto o su cable se restaría dos veces. Solo a uno de su misma zona.
-- No toca el catálogo ni usa las claves en revisión (IEC-02020, IEC-01070). Solo Control de obra escribe. Aditiva y reversible.
-- ============================================================

create table if not exists instalacion_electrica_zona (
  id             uuid primary key default gen_random_uuid(),
  org_id         uuid not null references organizacion(id) on delete cascade,
  zona_id        uuid not null references losa_zona(id) on delete cascade,
  elemento_clave text not null,
  trazo_id       uuid not null references trazo(id) on delete cascade,
  aparato        text,
  variante       text,
  tipo           text,
  con_ranura     boolean not null default true,
  con_cableado   boolean not null default true,
  con_mecanismo  boolean not null default true,
  tipo_de_ducto  text,
  diametro       text,
  calibre        text,
  conductores    integer,
  subida_m       numeric(6,2) not null default 0,
  espacio_id     uuid references espacio(id) on delete set null,
  autor_id       uuid references usuario(id) on delete set null,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  constraint ck_instalacion_electrica_clave check (elemento_clave in ('SAL-ELE', 'REC-DUC', 'REC-CAB')),
  constraint ck_instalacion_electrica_forma check (
    (elemento_clave = 'SAL-ELE' and aparato is not null and variante is not null and tipo is not null
       and tipo_de_ducto is null and diametro is null and calibre is null and conductores is null and subida_m = 0)
    or (elemento_clave = 'REC-DUC' and tipo_de_ducto is not null and diametro is not null
       and aparato is null and variante is null and tipo is null and calibre is null and conductores is null
       and con_ranura and con_cableado and con_mecanismo)
    or (elemento_clave = 'REC-CAB' and calibre is not null and conductores is not null
       and aparato is null and variante is null and tipo is null and tipo_de_ducto is null and diametro is null
       and con_ranura and con_cableado and con_mecanismo)
  ),
  constraint ck_instalacion_electrica_ducto check (
    tipo_de_ducto is null
    or (tipo_de_ducto = 'poliducto' and diametro in ('1/2', '3/4'))
    or (tipo_de_ducto = 'poliflex' and diametro in ('1/2', '3/4', '1'))
  ),
  constraint ck_instalacion_electrica_calibre check (calibre is null or calibre in ('14', '12', '10', '8')),
  constraint ck_instalacion_electrica_conductores check (conductores is null or conductores between 1 and 6),
  constraint ck_instalacion_electrica_variante check (variante is null or variante ~ '^IEC-[0-9]{5}$'),
  constraint ck_instalacion_electrica_subida check (subida_m between 0 and 30)
);
-- Un punto o una línea del plano mide UNA instalación.
create unique index if not exists ux_instalacion_electrica_zona_trazo on instalacion_electrica_zona (trazo_id);
create index if not exists ix_instalacion_electrica_zona_zona on instalacion_electrica_zona (org_id, zona_id, created_at);
create index if not exists ix_instalacion_electrica_zona_espacio on instalacion_electrica_zona (espacio_id) where espacio_id is not null;
select app.attach_touch('instalacion_electrica_zona');

comment on table instalacion_electrica_zona is
  'Salida (punto) o recorrido de ducto o cableado (línea) de la instalación eléctrica medido en el plano; los conceptos salen del catálogo y el exceso del recorrido se paga con EJ-890…898 propuestos (0156).';
comment on column instalacion_electrica_zona.variante is 'Solo SAL-ELE: la clave exacta de la salida con su ducto del catálogo (IEC-01xxx o 03010) (0156).';
comment on column instalacion_electrica_zona.tipo is 'Solo SAL-ELE: el tipo del aparato que fija su cableado y su mecanismo (duplex, sencillo, escalera…) (0156).';
comment on column instalacion_electrica_zona.conductores is 'Solo REC-CAB: cuántos conductores corren por la línea; los metros de conductor son largo × conductores (0156).';
comment on column instalacion_electrica_zona.subida_m is 'Solo recorridos: lo que sube a Planta Alta y no se ve en la planta (0156).';

create table if not exists instalacion_electrica_conexion (
  org_id       uuid not null references organizacion(id) on delete cascade,
  recorrido_id uuid not null references instalacion_electrica_zona(id) on delete cascade,
  salida_id    uuid not null references instalacion_electrica_zona(id) on delete cascade,
  familia      text not null,
  created_at   timestamptz not null default now(),
  primary key (recorrido_id, salida_id),
  constraint ck_instalacion_electrica_conexion_familia check (familia in ('ducto', 'cable'))
);
-- Una salida alimenta a UN recorrido de ducto y a UNO de cableado: lo que ya trae se resta una sola vez.
create unique index if not exists ux_instalacion_electrica_conexion_salida on instalacion_electrica_conexion (salida_id, familia);
create index if not exists ix_instalacion_electrica_conexion_org on instalacion_electrica_conexion (org_id);
comment on table instalacion_electrica_conexion is 'Las salidas que alimenta un recorrido: su ducto o su cable ya incluido se resta del recorrido; `familia` la pone la base según el recorrido (0156).';

-- La conexión liga un recorrido (REC-DUC o REC-CAB) con una salida (SAL-ELE) de la misma zona y la misma organización, y pone la familia del recorrido.
create or replace function app.instalacion_electrica_conexion_valida()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
declare
  r record;
  s record;
begin
  select elemento_clave, zona_id, org_id into r from public.instalacion_electrica_zona where id = new.recorrido_id;
  select elemento_clave, zona_id, org_id into s from public.instalacion_electrica_zona where id = new.salida_id;
  if r is null or s is null then
    raise exception 'El recorrido o la salida no existen.' using errcode = '23503';
  end if;
  if r.elemento_clave not in ('REC-DUC', 'REC-CAB') or s.elemento_clave <> 'SAL-ELE' then
    raise exception 'Un recorrido se conecta con salidas.' using errcode = '23514';
  end if;
  if r.zona_id <> s.zona_id or r.org_id <> s.org_id or new.org_id <> r.org_id then
    raise exception 'El recorrido y la salida son de otra zona u otra organización.' using errcode = '23514';
  end if;
  new.familia := case r.elemento_clave when 'REC-DUC' then 'ducto' else 'cable' end;
  return new;
end;
$$;
drop trigger if exists trg_instalacion_electrica_conexion_valida on instalacion_electrica_conexion;
create trigger trg_instalacion_electrica_conexion_valida before insert or update on instalacion_electrica_conexion
  for each row execute function app.instalacion_electrica_conexion_valida();

-- RLS: lo ve quien ve la obra del plano de la zona; solo Control de obra escribe.
alter table instalacion_electrica_zona enable row level security;
drop policy if exists instalacion_electrica_zona_lectura on instalacion_electrica_zona;
create policy instalacion_electrica_zona_lectura on instalacion_electrica_zona
  for select
  using (
    org_id = app.current_org_id()
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
drop policy if exists instalacion_electrica_zona_alta on instalacion_electrica_zona;
create policy instalacion_electrica_zona_alta on instalacion_electrica_zona
  for insert
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
drop policy if exists instalacion_electrica_zona_cambio on instalacion_electrica_zona;
create policy instalacion_electrica_zona_cambio on instalacion_electrica_zona
  for update
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  )
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists instalacion_electrica_zona_baja on instalacion_electrica_zona;
create policy instalacion_electrica_zona_baja on instalacion_electrica_zona
  for delete
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
grant select, insert, update, delete on instalacion_electrica_zona to authenticated, obractrl_api;

alter table instalacion_electrica_conexion enable row level security;
drop policy if exists instalacion_electrica_conexion_lectura on instalacion_electrica_conexion;
create policy instalacion_electrica_conexion_lectura on instalacion_electrica_conexion
  for select
  using (
    org_id = app.current_org_id()
    and exists (
      select 1 from instalacion_electrica_zona i join losa_zona z on z.id = i.zona_id join plano p on p.id = z.plano_id
       where i.id = recorrido_id and app.obra_visible(p.obra_id)
    )
  );
drop policy if exists instalacion_electrica_conexion_alta on instalacion_electrica_conexion;
create policy instalacion_electrica_conexion_alta on instalacion_electrica_conexion
  for insert
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (
      select 1 from instalacion_electrica_zona i join losa_zona z on z.id = i.zona_id join plano p on p.id = z.plano_id
       where i.id = recorrido_id and app.obra_visible(p.obra_id)
    )
  );
drop policy if exists instalacion_electrica_conexion_cambio on instalacion_electrica_conexion;
create policy instalacion_electrica_conexion_cambio on instalacion_electrica_conexion
  for update
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra')
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists instalacion_electrica_conexion_baja on instalacion_electrica_conexion;
create policy instalacion_electrica_conexion_baja on instalacion_electrica_conexion
  for delete
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
grant select, insert, update, delete on instalacion_electrica_conexion to authenticated, obractrl_api;
