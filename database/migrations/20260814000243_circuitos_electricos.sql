-- ============================================================
-- ObraCtrl · 0243 · La eléctrica por circuitos (reglas aprobadas el 2027-01-01)
--
--   · `circuito_electrico`: los circuitos de una hoja (de su versión): número en toda la obra, clase, pastilla, cable y tierra. `a_mano`: alguien de Control de obra lo cambió y ya no se rearma solo.
--   · `circuito_salida`: qué salidas van en cada circuito: una salida suelta (`salida_id`) o el elemento de un mueble puesto (`colocado_id` + `elemento_uid`). Cada salida, en un solo circuito.
--   · `instalacion_electrica_zona.tierra`: el calibre del conductor de tierra de un recorrido de cableado (uno). Vacío = lo de hoy, así que ninguna cantidad guardada cambia.
--   · Los circuitos que se arman solos los escribe quien ve la obra (salen con el mueble que puso); una fila `a_mano` solo Control de obra. Quien ve la obra conecta también una salida suelta con un
--     recorrido AUTOMÁTICO: al poner un contacto, otra salida puede empezar a necesitar el suyo.
--
-- No crea circuitos para lo ya guardado: las hojas viejas se quedan como están. Aditiva y reversible.
-- ============================================================

create table if not exists circuito_electrico (
  id            uuid primary key default gen_random_uuid(),
  org_id        uuid not null references organizacion(id) on delete cascade,
  obra_id       uuid not null references obra(id) on delete cascade,
  plano_id      uuid not null references plano(id) on delete cascade,
  version_plano integer not null,
  numero        integer not null,
  clase         text not null,
  polos         smallint not null,
  amperes       smallint not null,
  calibre       text,
  tierra        text,
  a_mano        boolean not null default false,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  constraint ck_circuito_electrico_numero check (numero >= 1),
  constraint ck_circuito_electrico_clase check (clase in ('alumbrado', 'contactos', 'cocina', 'fuerza', 'mini_split')),
  constraint ck_circuito_electrico_polos check (polos in (1, 2)),
  constraint ck_circuito_electrico_amperes check (amperes in (15, 20, 30, 40, 50)),
  constraint ck_circuito_electrico_calibre check (calibre is null or calibre in ('14', '12', '10', '8')),
  constraint ck_circuito_electrico_tierra check (tierra is null or tierra in ('14', '12', '10', '8')),
  -- Diferible: al volver a armar, los números se intercambian dentro de la misma transacción.
  constraint ux_circuito_electrico_numero unique (obra_id, numero) deferrable initially deferred
);
create index if not exists ix_circuito_electrico_plano on circuito_electrico (org_id, plano_id, version_plano);
select app.attach_touch('circuito_electrico');
comment on table circuito_electrico is 'Los circuitos eléctricos de una hoja: número en toda la obra, clase, pastilla y cable; `a_mano` ya no se rearma solo (0243).';

create table if not exists circuito_salida (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references organizacion(id) on delete cascade,
  circuito_id  uuid not null references circuito_electrico(id) on delete cascade,
  salida_id    uuid references instalacion_electrica_zona(id) on delete cascade,
  colocado_id  uuid references artefacto_colocado(id) on delete cascade,
  elemento_uid text,
  created_at   timestamptz not null default now(),
  constraint ck_circuito_salida_una check (
    (salida_id is not null and colocado_id is null and elemento_uid is null) or (salida_id is null and colocado_id is not null and elemento_uid is not null)
  )
);
create unique index if not exists ux_circuito_salida_suelta on circuito_salida (salida_id) where salida_id is not null;
create unique index if not exists ux_circuito_salida_de_mueble on circuito_salida (colocado_id, elemento_uid) where colocado_id is not null;
create index if not exists ix_circuito_salida_circuito on circuito_salida (circuito_id);
create index if not exists ix_circuito_salida_org on circuito_salida (org_id);
comment on table circuito_salida is 'Las salidas de cada circuito: una suelta o el elemento de un mueble puesto; cada salida en un solo circuito (0243).';

-- La salida (o el mueble) es de la misma obra y organización que su circuito.
create or replace function app.circuito_salida_valida()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
declare
  c record;
begin
  select obra_id, org_id into c from public.circuito_electrico where id = new.circuito_id;
  if c is null or c.org_id <> new.org_id then
    raise exception 'El circuito no existe.' using errcode = '23503';
  end if;
  if new.salida_id is not null then
    if not exists (select 1 from public.instalacion_electrica_zona i
                    where i.id = new.salida_id and i.obra_id = c.obra_id and i.org_id = c.org_id and i.elemento_clave = 'SAL-ELE') then
      raise exception 'En un circuito solo van salidas eléctricas de su obra.' using errcode = '23514';
    end if;
  elsif not exists (select 1 from public.artefacto_colocado a where a.id = new.colocado_id and a.obra_id = c.obra_id and a.org_id = c.org_id) then
    raise exception 'El mueble es de otra obra.' using errcode = '23514';
  end if;
  return new;
end;
$$;
drop trigger if exists trg_circuito_salida_valida on circuito_salida;
create trigger trg_circuito_salida_valida before insert or update on circuito_salida
  for each row execute function app.circuito_salida_valida();

alter table instalacion_electrica_zona add column if not exists tierra text;
alter table instalacion_electrica_zona drop constraint if exists ck_instalacion_electrica_tierra;
alter table instalacion_electrica_zona add constraint ck_instalacion_electrica_tierra check (
  tierra is null or (elemento_clave = 'REC-CAB' and tierra in ('14', '12', '10', '8'))
);
comment on column instalacion_electrica_zona.tierra is 'Solo REC-CAB: el calibre del conductor de tierra que corre con la línea (uno); vacío, sin tierra (0243).';

-- RLS ------------------------------------------------------------------------------------------------------------------------------------------
alter table circuito_electrico enable row level security;
alter table circuito_salida enable row level security;

drop policy if exists circuito_electrico_lectura on circuito_electrico;
create policy circuito_electrico_lectura on circuito_electrico
  for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
drop policy if exists circuito_electrico_alta on circuito_electrico;
create policy circuito_electrico_alta on circuito_electrico
  for insert with check (org_id = app.current_org_id() and app.obra_visible(obra_id) and (not a_mano or app.current_rol() = 'control_obra'));
drop policy if exists circuito_electrico_cambio on circuito_electrico;
create policy circuito_electrico_cambio on circuito_electrico
  for update using (org_id = app.current_org_id() and app.obra_visible(obra_id) and (not a_mano or app.current_rol() = 'control_obra'))
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id) and (not a_mano or app.current_rol() = 'control_obra'));
drop policy if exists circuito_electrico_baja on circuito_electrico;
create policy circuito_electrico_baja on circuito_electrico
  for delete using (org_id = app.current_org_id() and app.obra_visible(obra_id) and (not a_mano or app.current_rol() = 'control_obra'));

drop policy if exists circuito_salida_de_la_obra on circuito_salida;
create policy circuito_salida_de_la_obra on circuito_salida
  using (org_id = app.current_org_id() and exists (select 1 from circuito_electrico c where c.id = circuito_id and app.obra_visible(c.obra_id)))
  with check (org_id = app.current_org_id() and exists (select 1 from circuito_electrico c where c.id = circuito_id and app.obra_visible(c.obra_id)));

grant select, insert, update, delete on circuito_electrico, circuito_salida to authenticated, obractrl_api;

-- Se suma a la de Control de obra y solo alcanza a un recorrido que traza el sistema.
drop policy if exists instalacion_electrica_conexion_auto_alta on instalacion_electrica_conexion;
create policy instalacion_electrica_conexion_auto_alta on instalacion_electrica_conexion
  for insert with check (
    org_id = app.current_org_id()
    and exists (select 1 from instalacion_electrica_zona i where i.id = recorrido_id and i.trazado = 'auto' and app.obra_visible(i.obra_id))
  );
