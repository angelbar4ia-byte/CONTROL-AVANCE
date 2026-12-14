-- ============================================================
-- ObraCtrl · Solicitud de cambio, el SOV de obra (migración 0198)
--
-- Lo que se prueba:
--   1. El residente de la obra solicita (encabezado y líneas) y las ve.
--   2. Otro residente (otra obra) no las ve, no las cambia y no escribe en la obra ajena.
--   3. Control de obra (toda la organización) las ve y las resuelve.
--   4. Otra organización no ve, no cambia, no borra ni escribe a nombre de Alfa.
--   5. Se valida: autorizar pide causa, impacto y orden de cambio; rechazar pide la nota; la causa es una de las nueve;
--      cada tipo de línea pide lo suyo (más cantidad: actividad; catálogo: concepto; fuera de catálogo: descripción; sustitución: a quién);
--      cantidad positiva y justificación no vacía.
--   5b. Autorización parcial por línea (0202): una solicitud parcial lleva causa, impacto y orden; rechazar una línea pide su nota;
--      lo fuera de catálogo no se autoriza sin el precio de Control; una línea resuelta lleva fecha.
--   6. Borrar el encabezado se lleva sus líneas; borrar la solicitud no borra su control de cambio (queda sin vínculo).
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_solicitud_cambio.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'sc-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'sc-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Res 1', 'sc-r1@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res 2', 'sc-r2@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'sc-c@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'sc-c@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true),
  ('a3000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F2', 'aaaaaaaa-0000-0000-0000-000000000002', true);
insert into unidad (id, org_id, clave, nombre) values ('a4000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'm2', 'Metro cuadrado');
insert into concepto (id, org_id, clave, descripcion, unidad_id) values
  ('a5000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'ACA-1', 'Aplanado', 'a4000000-0000-0000-0000-000000000001');
insert into actividad (id, org_id, obra_id, descripcion, cant_base, cant_programada) values
  ('a6000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Muro', 100, 100);

create or replace function pg_temp.como(p_org uuid, p_usuario uuid, p_rol text)
returns void language plpgsql as $$
begin
  perform set_config('app.org_id', p_org::text, true);
  perform set_config('app.usuario_id', p_usuario::text, true);
  perform set_config('app.rol', p_rol, true);
end;
$$;
create or replace function pg_temp.esperar(p_caso text, p_obtenido bigint, p_esperado bigint)
returns void language plpgsql as $$
begin
  if p_obtenido is distinct from p_esperado then
    raise exception 'FALLA [%]: se esperaban % filas, se vieron %', p_caso, p_esperado, p_obtenido;
  end if;
  raise notice 'OK  [%] -> % filas', p_caso, p_obtenido;
end;
$$;
create or replace function pg_temp.pedir(p_id uuid, p_obra uuid, p_usuario uuid, p_org uuid default '11111111-1111-1111-1111-111111111111')
returns void language plpgsql as $$
begin
  insert into solicitud_cambio (id, org_id, obra_id, motivo, causa_propuesta, solicitado_por)
  values (p_id, p_org, p_obra, 'Falta el eje 3', 'omision_de_proyecto', p_usuario);
end;
$$;
create or replace function pg_temp.linea(p_solicitud uuid, p_tipo tipo_control_cambio, p_cantidad numeric default 5, p_just text default 'porque sí',
                                         p_actividad uuid default null, p_concepto uuid default null, p_desc text default null, p_sustituye uuid default null,
                                         p_org uuid default '11111111-1111-1111-1111-111111111111')
returns void language plpgsql as $$
begin
  insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, actividad_id, concepto_id, descripcion, cantidad, justificacion, sustituye_a)
  values (p_org, p_solicitud, p_tipo, p_actividad, p_concepto, p_desc, p_cantidad, p_just, p_sustituye);
end;
$$;

set local role obractrl_api;

-- 1 · El residente de la obra solicita
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.pedir('a8000000-0000-0000-0000-000000000001', 'a3000000-0000-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000001');
select pg_temp.linea('a8000000-0000-0000-0000-000000000001', 'extra_catalogo', 130, p_actividad => 'a6000000-0000-0000-0000-000000000001');
select pg_temp.linea('a8000000-0000-0000-0000-000000000001', 'alta_catalogo', p_concepto => 'a5000000-0000-0000-0000-000000000001');
select pg_temp.linea('a8000000-0000-0000-0000-000000000001', 'fuera_catalogo', p_desc => 'Demoler muro');
select pg_temp.esperar('El residente ve su solicitud', count(*), 1) from solicitud_cambio;
select pg_temp.esperar('El residente ve sus líneas', count(*), 3) from solicitud_cambio_linea;

-- 2 · Otro residente
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
select pg_temp.esperar('Otro residente no ve la solicitud', count(*), 0) from solicitud_cambio;
select pg_temp.esperar('Otro residente no ve las líneas', count(*), 0) from solicitud_cambio_linea;
update solicitud_cambio set motivo = 'robada';
delete from solicitud_cambio;
do $$
begin
  perform pg_temp.pedir('a8000000-0000-0000-0000-000000000009', 'a3000000-0000-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000002');
  raise exception 'FALLA [un residente pidió en la obra de otro]';
exception when insufficient_privilege or check_violation then
  raise notice 'OK  [un residente no pide en la obra de otro]';
end $$;
do $$
begin
  perform pg_temp.linea('a8000000-0000-0000-0000-000000000001', 'fuera_catalogo', p_desc => 'colada');
  raise exception 'FALLA [un residente agregó una línea a la solicitud de otro]';
exception when insufficient_privilege or check_violation then
  raise notice 'OK  [no se agregan líneas a la solicitud de otro]';
end $$;

-- 3 · Control de obra ve y resuelve
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
select pg_temp.esperar('Control ve la solicitud', count(*), 1) from solicitud_cambio where motivo = 'Falta el eje 3';
select pg_temp.esperar('Control ve las líneas', count(*), 3) from solicitud_cambio_linea;

-- 5 · Lo que no vale (con Control, que es quien resuelve)
do $$ begin
  update solicitud_cambio set estatus = 'autorizada' where id = 'a8000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [autorizada sin causa, impacto ni orden]';
exception when check_violation then raise notice 'OK  [autorizar pide causa, impacto y orden de cambio]'; end $$;
do $$ begin
  update solicitud_cambio set estatus = 'autorizada', causa = 'omision_de_proyecto', impacto = 'x'
   where id = 'a8000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [autorizada sin orden de cambio]';
exception when check_violation then raise notice 'OK  [autorizar sin orden de cambio no autoriza]'; end $$;
do $$ begin
  update solicitud_cambio set estatus = 'rechazada' where id = 'a8000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [rechazada sin nota]';
exception when check_violation then raise notice 'OK  [rechazar pide la nota]'; end $$;
-- 5b · Autorización parcial por línea (migración 0202)
do $$ begin
  update solicitud_cambio set estatus = 'parcial' where id = 'a8000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [parcial sin causa, impacto ni orden]';
exception when check_violation then raise notice 'OK  [una solicitud parcial también pide causa, impacto y orden de cambio]'; end $$;
do $$ begin
  update solicitud_cambio_linea set estatus = 'rechazada', resuelto_en = now()
   where solicitud_cambio_id = 'a8000000-0000-0000-0000-000000000001' and tipo = 'extra_catalogo';
  raise exception 'FALLA [línea rechazada sin nota]';
exception when check_violation then raise notice 'OK  [rechazar una línea pide su nota]'; end $$;
do $$ begin
  update solicitud_cambio_linea set estatus = 'autorizada', resuelto_en = now()
   where solicitud_cambio_id = 'a8000000-0000-0000-0000-000000000001' and tipo = 'fuera_catalogo';
  raise exception 'FALLA [fuera de catálogo autorizado sin el precio de Control]';
exception when check_violation then raise notice 'OK  [lo fuera de catálogo no se autoriza sin el precio de Control]'; end $$;
do $$ begin
  update solicitud_cambio_linea set estatus = 'autorizada'
   where solicitud_cambio_id = 'a8000000-0000-0000-0000-000000000001' and tipo = 'extra_catalogo';
  raise exception 'FALLA [línea resuelta sin fecha]';
exception when check_violation then raise notice 'OK  [una línea resuelta lleva su fecha]'; end $$;
do $$ begin
  update solicitud_cambio_linea set estatus = 'quizá' where solicitud_cambio_id = 'a8000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [estatus de línea inventado]';
exception when check_violation then raise notice 'OK  [el estatus de la línea es uno de tres]'; end $$;
do $$ begin
  update solicitud_cambio set causa = 'porque_si' where id = 'a8000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [causa inventada]';
exception when check_violation then raise notice 'OK  [la causa es una de las nueve]'; end $$;
do $$ begin
  perform pg_temp.linea('a8000000-0000-0000-0000-000000000001', 'extra_catalogo');
  raise exception 'FALLA [más cantidad sin actividad]';
exception when check_violation then raise notice 'OK  [más cantidad pide la actividad]'; end $$;
do $$ begin
  perform pg_temp.linea('a8000000-0000-0000-0000-000000000001', 'alta_catalogo');
  raise exception 'FALLA [alta sin concepto]';
exception when check_violation then raise notice 'OK  [traer del catálogo pide el concepto]'; end $$;
do $$ begin
  perform pg_temp.linea('a8000000-0000-0000-0000-000000000001', 'fuera_catalogo', p_desc => '  ');
  raise exception 'FALLA [fuera de catálogo sin descripción]';
exception when check_violation then raise notice 'OK  [fuera de catálogo pide descripción]'; end $$;
do $$ begin
  perform pg_temp.linea('a8000000-0000-0000-0000-000000000001', 'sustitucion', p_desc => 'Muro de block');
  raise exception 'FALLA [sustitución sin origen]';
exception when check_violation then raise notice 'OK  [una sustitución dice a quién reemplaza]'; end $$;
do $$ begin
  perform pg_temp.linea('a8000000-0000-0000-0000-000000000001', 'fuera_catalogo', 0, p_desc => 'x');
  raise exception 'FALLA [cantidad cero]';
exception when check_violation then raise notice 'OK  [la cantidad es positiva]'; end $$;
do $$ begin
  perform pg_temp.linea('a8000000-0000-0000-0000-000000000001', 'fuera_catalogo', p_just => ' ', p_desc => 'x');
  raise exception 'FALLA [línea sin justificación]';
exception when check_violation then raise notice 'OK  [cada línea lleva su justificación]'; end $$;

-- Rechazar con rastro
update solicitud_cambio set estatus = 'rechazada', nota_resolucion = 'Ya estaba en el alcance', autorizado_por = 'aaaaaaaa-0000-0000-0000-000000000003', resuelto_en = now()
 where id = 'a8000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Control rechaza con nota', count(*), 1) from solicitud_cambio where estatus = 'rechazada';
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.esperar('El residente lee el motivo del rechazo', count(*), 1) from solicitud_cambio where nota_resolucion = 'Ya estaba en el alcance';

-- 4 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve la solicitud de Alfa', count(*), 0) from solicitud_cambio;
select pg_temp.esperar('Beta no ve las líneas de Alfa', count(*), 0) from solicitud_cambio_linea;
update solicitud_cambio set motivo = 'robada';
delete from solicitud_cambio;
do $$
begin
  perform pg_temp.pedir('a8000000-0000-0000-0000-000000000008', 'a3000000-0000-0000-0000-000000000001', 'bbbbbbbb-0000-0000-0000-000000000001');
  raise exception 'FALLA [Beta pidió a nombre de Alfa]';
exception when insufficient_privilege or check_violation then
  raise notice 'OK  [Beta no escribe a nombre de Alfa]';
end $$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
select pg_temp.esperar('Beta no cambió ni borró lo de Alfa', count(*), 1) from solicitud_cambio where motivo = 'Falta el eje 3';

-- 6 · Cascada y vínculo con el control de cambio
reset role;
insert into control_cambio (id, org_id, obra_id, tipo, motivo, solicitado_por, solicitud_cambio_id) values
  ('a9000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'extra_catalogo', 'm', 'aaaaaaaa-0000-0000-0000-000000000001', 'a8000000-0000-0000-0000-000000000001');
do $$
begin
  delete from solicitud_cambio where id = 'a8000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [se borró una solicitud con un control de cambio nacido de ella]';
exception when foreign_key_violation then
  raise notice 'OK  [una solicitud con control de cambio no se borra: el rastro queda]';
end $$;
update control_cambio set solicitud_cambio_id = null;
delete from solicitud_cambio where id = 'a8000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la solicitud se lleva sus líneas', count(*), 0) from solicitud_cambio_linea where solicitud_cambio_id = 'a8000000-0000-0000-0000-000000000001';

rollback;
