-- ============================================================
-- ObraCtrl · 0207 · Decisiones del usuario sobre el catálogo guía (Presupuesto como catálogo guía, fase P4; modelo D-659)
--
-- Cuatro decisiones del usuario que tocan la base:
--
-- 1. CLAVE DEL ARTEFACTO: SOLO CONTROL DE OBRA. Control de obra asigna las claves definitivas. Costos y los demás roles pueden PROPONER la clave
--    (`muro_plantilla.clave_propuesta`), pero no fijarla ni cambiarla (`muro_plantilla.clave`). Lo impone un disparador (además del caso de uso y el
--    403 de la API): una ruta directa a la base tampoco puede fijar una clave sin ser Control de obra. Una versión nueva de una plantilla puede
--    heredar la clave de su raíz (editar una plantilla validada no le quita la clave que Control de obra le dio).
--
-- 2. UNIDAD Y FAMILIA DEL ARTEFACTO: CATÁLOGOS PROPIOS CON ALTA. Dos tablas por organización, `artefacto_unidad` (m², ml, pza…) y `artefacto_familia`
--    (Muros…). Dan de alta y editan Control de obra y Costos; los demás roles solo leen (RLS). No se borran: un artefacto las referencia y lo medido
--    con él no se pierde. `muro_plantilla` las REFERENCIA (`unidad_id`, `familia_id`, con llave compuesta con la organización: una plantilla no puede
--    apuntar a la unidad de otra organización). Los textos libres que dejó la 0206 se migran sin perder ninguno: cada valor distinto que ya hay
--    (y «Muros» y «m²», que son lo que son hoy todas) se siembra en el catálogo de su organización y la plantilla pasa a apuntar a él. Después se
--    quitan las columnas de texto: dos fuentes de verdad se descuadran.
--
-- 3. VERSIONES DE CONCEPTO: sin cambios (parámetros y materiales).
--
-- 4. PARTIDA DE UNA SOLICITUD DE CONCEPTO RECHAZADA: queda «por reasignar» (derivado: sin concepto y con su solicitud rechazada). El residente o
--    Control de obra le pone el concepto correcto del catálogo SIN perder lo medido (la partida es la misma: sus trazos y enlaces no se tocan). Quién y
--    cuándo la reasignó queda en `actividad.reasignada_por` / `reasignada_en`.
--
-- 5 y 6 (quién pone un concepto en la obra, quién solicita) son de la API y de una política de inserción: aquí solo se ensancha la de la solicitud para
--    el supervisor y el super intendente.
--
-- RLS: las dos tablas nuevas con su política por organización (lectura de todos; alta y edición solo de Control de obra y Costos). Aditiva salvo
-- las dos columnas de texto que se quitan tras migrarlas; reversible (el down las repone desde el catálogo).
-- ============================================================

-- 1 · Catálogos de unidad y de familia de artefacto --------------------------------------------------------------------------------------------

create table artefacto_unidad (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references organizacion(id) on delete cascade,
  clave      text not null,
  nombre     text not null,
  creada_por uuid references usuario(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint ck_artefacto_unidad_clave check (length(clave) between 1 and 12 and clave = btrim(clave) and clave !~ '\s'),
  constraint ck_artefacto_unidad_nombre check (length(btrim(nombre)) between 1 and 60),
  constraint uq_artefacto_unidad_org unique (org_id, id)
);
create unique index ux_artefacto_unidad_clave on artefacto_unidad (org_id, lower(clave));
select app.attach_touch('artefacto_unidad');

create table artefacto_familia (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references organizacion(id) on delete cascade,
  nombre     text not null,
  creada_por uuid references usuario(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint ck_artefacto_familia_nombre check (length(nombre) between 1 and 40 and nombre = btrim(nombre)),
  constraint uq_artefacto_familia_org unique (org_id, id)
);
create unique index ux_artefacto_familia_nombre on artefacto_familia (org_id, lower(nombre));
select app.attach_touch('artefacto_familia');

comment on table artefacto_unidad is 'Catálogo de unidades de los artefactos de una organización (0207): m², ml, pza… Alta y edición: Control de obra y Costos. No se borra.';
comment on table artefacto_familia is 'Catálogo de familias de artefacto de una organización (0207): Muros… Alta y edición: Control de obra y Costos. No se borra.';

-- Semillas: lo que son hoy todas las plantillas (Muros, m²) en cada organización, y cada texto distinto que ya usan.
insert into artefacto_unidad (org_id, clave, nombre)
select o.id, 'm²', 'Metro cuadrado' from organizacion o;
insert into artefacto_familia (org_id, nombre)
select o.id, 'Muros' from organizacion o;

insert into artefacto_unidad (org_id, clave, nombre)
select distinct on (p.org_id, lower(btrim(p.unidad))) p.org_id, btrim(p.unidad), btrim(p.unidad)
  from muro_plantilla p
 where p.unidad is not null and btrim(p.unidad) <> ''
   and not exists (select 1 from artefacto_unidad u where u.org_id = p.org_id and lower(u.clave) = lower(btrim(p.unidad)))
 order by p.org_id, lower(btrim(p.unidad)), p.created_at;
insert into artefacto_familia (org_id, nombre)
select distinct on (p.org_id, lower(btrim(p.familia))) p.org_id, btrim(p.familia)
  from muro_plantilla p
 where p.familia is not null and btrim(p.familia) <> ''
   and not exists (select 1 from artefacto_familia f where f.org_id = p.org_id and lower(f.nombre) = lower(btrim(p.familia)))
 order by p.org_id, lower(btrim(p.familia)), p.created_at;

alter table artefacto_unidad enable row level security;
alter table artefacto_familia enable row level security;
drop policy if exists artefacto_unidad_lectura on artefacto_unidad;
create policy artefacto_unidad_lectura on artefacto_unidad for select using (org_id = app.current_org_id());
drop policy if exists artefacto_unidad_alta on artefacto_unidad;
create policy artefacto_unidad_alta on artefacto_unidad
  for insert with check (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos'));
drop policy if exists artefacto_unidad_cambio on artefacto_unidad;
create policy artefacto_unidad_cambio on artefacto_unidad
  for update using (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos'))
  with check (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos'));
drop policy if exists artefacto_familia_lectura on artefacto_familia;
create policy artefacto_familia_lectura on artefacto_familia for select using (org_id = app.current_org_id());
drop policy if exists artefacto_familia_alta on artefacto_familia;
create policy artefacto_familia_alta on artefacto_familia
  for insert with check (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos'));
drop policy if exists artefacto_familia_cambio on artefacto_familia;
create policy artefacto_familia_cambio on artefacto_familia
  for update using (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos'))
  with check (org_id = app.current_org_id() and app.current_rol()::text in ('control_obra', 'costos'));
grant select, insert, update on artefacto_unidad, artefacto_familia to authenticated, obractrl_api;

-- 2 · La plantilla de muro referencia los catálogos (sin perder los textos que ya tenía) -------------------------------------------------------

alter table muro_plantilla
  add column unidad_id  uuid,
  add column familia_id uuid,
  add column clave_propuesta text;

update muro_plantilla p set unidad_id = u.id
  from artefacto_unidad u
 where u.org_id = p.org_id and p.unidad is not null and lower(u.clave) = lower(btrim(p.unidad));
update muro_plantilla p set familia_id = f.id
  from artefacto_familia f
 where f.org_id = p.org_id and p.familia is not null and lower(f.nombre) = lower(btrim(p.familia));

-- Nada se pierde: si algún texto no encontró su catálogo, la migración se detiene en vez de dejarlo sin dato.
do $$
begin
  if exists (select 1 from muro_plantilla where (unidad is not null and unidad_id is null) or (familia is not null and familia_id is null)) then
    raise exception '0207: hay plantillas de muro cuya unidad o familia no se pudo ligar al catálogo; revisa muro_plantilla antes de migrar.';
  end if;
end $$;

alter table muro_plantilla
  add constraint fk_muro_plantilla_unidad  foreign key (org_id, unidad_id)  references artefacto_unidad (org_id, id) on delete restrict,
  add constraint fk_muro_plantilla_familia foreign key (org_id, familia_id) references artefacto_familia (org_id, id) on delete restrict,
  add constraint ck_muro_plantilla_clave_propuesta
    check (clave_propuesta is null or (length(clave_propuesta) between 1 and 40 and clave_propuesta = btrim(clave_propuesta) and clave_propuesta !~ '\s'));

drop index if exists ix_muro_plantilla_familia;
alter table muro_plantilla
  drop constraint if exists ck_muro_plantilla_unidad,
  drop constraint if exists ck_muro_plantilla_familia,
  drop column unidad,
  drop column familia;
create index ix_muro_plantilla_familia on muro_plantilla (org_id, familia_id) where vigente and familia_id is not null;

comment on column muro_plantilla.unidad_id is 'La unidad del artefacto, del catálogo artefacto_unidad (0207; antes texto libre, 0206).';
comment on column muro_plantilla.familia_id is 'La familia del artefacto, del catálogo artefacto_familia (0207; antes texto libre, 0206).';
comment on column muro_plantilla.clave_propuesta is
  'La clave que propone quien no es Control de obra (0207). Solo Control de obra fija `clave`; esta es la sugerencia que él ve al asignar la definitiva.';

-- La clave solo la fija o cambia Control de obra. Sin rol en la sesión (cargas y semillas con el dueño de la base) no se estorba.
create or replace function app.guardar_clave_de_artefacto() returns trigger
language plpgsql security invoker as $$
declare
  v_rol text := app.current_rol()::text;
begin
  if v_rol is null or v_rol = 'control_obra' then
    return new;
  end if;
  if tg_op = 'UPDATE' then
    if new.clave is distinct from old.clave then
      raise exception 'Solo Control de obra fija o cambia la clave de un artefacto; propón la tuya en la clave propuesta.' using errcode = '42501';
    end if;
  elsif new.clave is not null and not exists (select 1 from muro_plantilla p where p.raiz_id = new.raiz_id and p.clave = new.clave) then
    -- Una versión nueva hereda la clave de su raíz; una plantilla nueva no puede nacer con clave si quien la crea no es Control de obra.
    raise exception 'Solo Control de obra fija o cambia la clave de un artefacto; propón la tuya en la clave propuesta.' using errcode = '42501';
  end if;
  return new;
end;
$$;
drop trigger if exists trg_muro_plantilla_clave on muro_plantilla;
create trigger trg_muro_plantilla_clave before insert or update of clave on muro_plantilla
  for each row execute function app.guardar_clave_de_artefacto();

-- 3 · Partida por reasignar --------------------------------------------------------------------------------------------------------------------

alter table actividad
  add column reasignada_por uuid references usuario(id) on delete set null,
  add column reasignada_en  timestamptz;
comment on column actividad.reasignada_por is 'Quién puso el concepto del catálogo a una partida cuya solicitud de concepto se rechazó (0207).';
comment on column actividad.reasignada_en is 'Cuándo se reasignó esa partida (0207).';

-- 4 · Solicitar un concepto: también el supervisor y el super intendente ---------------------------------------------------------------------

drop policy if exists propuesta_de_estructura_insert on propuesta_de_estructura;
create policy propuesta_de_estructura_insert on propuesta_de_estructura
  for insert with check (
    org_id = app.current_org_id()
    and app.current_rol()::text in ('costos', 'control_obra', 'residente', 'supervisor', 'super_intendente')
    and estado = 'pendiente' and version is null and decidio_id is null and clave_definitiva is null
  );
