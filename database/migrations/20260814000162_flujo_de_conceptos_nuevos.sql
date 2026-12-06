-- ============================================================
-- ObraCtrl · 0162 · Flujo único de conceptos nuevos (reordenamiento del Cuantificador, fase 1.4; modelo D-659 §9 y §16)
--
-- ESTA MIGRACIÓN BORRA DATOS DE EJEMPLO del Cuantificador: las propuestas de concepto nuevo (las 64 claves provisionales EJ y las demás) y las filas
-- «propuestas» de elemento que llevan una clave EJ. NUNCA toca el catálogo (conceptos, insumos, APU, precios), los prototipos y sus presupuestos base,
-- ni usuarios, roles y organización. Los conceptos que hagan falta se vuelven a proponer por el flujo nuevo.
--
-- Un solo camino: el Cuantificador propone (`propuesta_de_estructura`, clase `concepto_nuevo`) y Control de obra revisa en la bandeja de
-- autorización y autoriza o rechaza. Al autorizar, Control de obra da el concepto de alta en el catálogo con su CLAVE DEFINITIVA: la siguiente libre
-- del prefijo de su capítulo del catálogo (EST, BAP, ALB…), nunca EJ. La clave con que se propuso es provisional: sigue resolviendo al concepto dado de
-- alta (alias) mientras el código del elemento la cite.
--
--   · `prefijo`          el capítulo (prefijo de clave) que sugiere el Cuantificador; Control de obra lo confirma o lo cambia al autorizar.
--   · `clave_definitiva` la clave del catálogo; solo la lleva un concepto nuevo autorizado, y nunca es EJ.
--   · `concepto_id`      el concepto dado de alta.
--   · Una sola propuesta vigente (pendiente o autorizada) por clave provisional: la base lo garantiza aunque lleguen N a la vez.
--   · RLS: cualquiera de la organización ve; Costos y Control de obra proponen (siempre pendiente); SOLO Control de obra decide.
-- Reversible en forma (las columnas se quitan, las políticas vuelven a las de la 0131); lo borrado no regresa.
-- ============================================================

-- Datos de ejemplo.
delete from propuesta_de_estructura where clase = 'concepto_nuevo';
delete from elemento_concepto where concepto_id is null and estado = 'propuesto' and upper(clave_propuesta) like 'EJ-%';

alter table propuesta_de_estructura
  add column if not exists prefijo          text,
  add column if not exists clave_definitiva text,
  add column if not exists concepto_id      uuid references concepto(id) on delete set null;

alter table propuesta_de_estructura drop constraint if exists ck_propuesta_estructura_prefijo;
alter table propuesta_de_estructura add constraint ck_propuesta_estructura_prefijo
  check (prefijo is null or prefijo ~ '^[A-Z]{2,6}$');

alter table propuesta_de_estructura drop constraint if exists ck_propuesta_estructura_definitiva;
alter table propuesta_de_estructura add constraint ck_propuesta_estructura_definitiva
  check ((clase = 'concepto_nuevo' and estado = 'autorizada') = (clave_definitiva is not null)
         and (clave_definitiva is null or clave_definitiva !~* '^EJ-'));

create unique index if not exists ux_propuesta_estructura_definitiva
  on propuesta_de_estructura (org_id, upper(clave_definitiva)) where clave_definitiva is not null;

-- Una sola propuesta vigente por concepto nuevo, aunque lleguen varias a la vez.
create unique index if not exists ux_propuesta_estructura_concepto_nuevo_vigente
  on propuesta_de_estructura (org_id, upper(concepto_clave)) where clase = 'concepto_nuevo' and estado in ('pendiente', 'autorizada');

comment on column propuesta_de_estructura.prefijo is
  'Capítulo del catálogo (prefijo de clave: EST, BAP, ALB…) que sugiere quien propone; Control de obra lo confirma al autorizar (0162).';
comment on column propuesta_de_estructura.clave_definitiva is
  'Clave del catálogo que Control de obra asigna al autorizar un concepto nuevo: la siguiente libre del prefijo de su capítulo. Nunca EJ (0162).';
comment on column propuesta_de_estructura.concepto_id is
  'El concepto dado de alta en el catálogo al autorizar (0162).';

-- Las filas «propuestas» de un elemento que aún no tienen propuesta en el flujo único entran a la bandeja.
insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, estado, resumen, detalle, propuso_id, prefijo)
select distinct on (ec.org_id, upper(ec.clave_propuesta))
       ec.org_id, e.clave, ec.clave_propuesta, 'concepto_nuevo', 'pendiente',
       'Concepto nuevo ' || ec.clave_propuesta || ' propuesto en el elemento ' || e.clave || ': ' || coalesce(ec.descripcion, ''),
       jsonb_build_object('descripcion', ec.descripcion, 'unidad', ec.unidad, 'toma', ec.toma),
       ec.autor_id,
       case when upper(ec.clave_propuesta) ~ '^[A-Z]{2,6}-' then upper(split_part(ec.clave_propuesta, '-', 1)) end
  from elemento_concepto ec
  join elemento_parametrico e on e.id = ec.elemento_id
 where ec.concepto_id is null and ec.estado = 'propuesto'
 order by ec.org_id, upper(ec.clave_propuesta), ec.created_at
on conflict do nothing;

-- RLS: solo Control de obra decide. Quien propone (Costos o Control de obra) siempre deja la propuesta pendiente.
drop policy if exists propuesta_de_estructura_scope on propuesta_de_estructura;
drop policy if exists propuesta_de_estructura_select on propuesta_de_estructura;
drop policy if exists propuesta_de_estructura_insert on propuesta_de_estructura;
drop policy if exists propuesta_de_estructura_update on propuesta_de_estructura;
drop policy if exists propuesta_de_estructura_delete on propuesta_de_estructura;

create policy propuesta_de_estructura_select on propuesta_de_estructura
  for select using (org_id = app.current_org_id());
create policy propuesta_de_estructura_insert on propuesta_de_estructura
  for insert with check (
    org_id = app.current_org_id()
    and app.current_rol()::text in ('costos', 'control_obra')
    and estado = 'pendiente' and version is null and decidio_id is null and clave_definitiva is null
  );
create policy propuesta_de_estructura_update on propuesta_de_estructura
  for update using (org_id = app.current_org_id() and app.current_rol()::text = 'control_obra')
  with check (org_id = app.current_org_id() and app.current_rol()::text = 'control_obra');
create policy propuesta_de_estructura_delete on propuesta_de_estructura
  for delete using (org_id = app.current_org_id() and app.current_rol()::text = 'control_obra');
