-- ============================================================
-- ObraCtrl · Solicitud de cambio capturada sobre el plano (migraciones 0199 y 0200)
--
-- Lo que se prueba:
--   1. El residente de la obra abre su borrador, lo llena de líneas del plano y de marcas, y las ve.
--   2. Otro residente (otra obra) no ve ni cambia ni borra el borrador, sus líneas ni sus marcas, y no marca en la obra ajena.
--   3. Control de obra (toda la organización) lo ve. Otra organización, nada.
--   4. Se valida: solo un borrador puede ir sin motivo; una línea del plano puede ir sin justificación pero una tecleada no;
--      una línea del plano trae su cantidad medida y una tecleada no; un borrador por residente y obra; el factor de una marca es positivo.
--   5. Borrar la línea o el borrador se lleva sus marcas.
--   6. Una marca NO es un trazo: guardarla no crea trazo ni enlace de cuantificación (el proyecto no se mueve).
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_solicitud_marca.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'sm-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'sm-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Res 1', 'sm-r1@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res 2', 'sm-r2@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'sm-c@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'sm-c@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true),
  ('a3000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F2', 'aaaaaaaa-0000-0000-0000-000000000002', true);
insert into actividad (id, org_id, obra_id, descripcion, cant_base, cant_programada) values
  ('a6000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Muro', 100, 100);
insert into plano (id, org_id, obra_id, nombre, archivo_url, escala_m_por_unidad, escala_referencia) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'PB', 'planos/pb.dwg', 1,
   '{"punto_a":[0,0],"punto_b":[1,0],"distancia_m":"1"}');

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
create or replace function pg_temp.borrador(p_id uuid, p_obra uuid, p_usuario uuid, p_motivo text default '')
returns void language plpgsql as $$
begin
  insert into solicitud_cambio (id, org_id, obra_id, estatus, motivo, solicitado_por)
  values (p_id, '11111111-1111-1111-1111-111111111111', p_obra, 'borrador', p_motivo, p_usuario);
end;
$$;
create or replace function pg_temp.linea_plano(p_id uuid, p_solicitud uuid, p_medida numeric default 40)
returns void language plpgsql as $$
begin
  insert into solicitud_cambio_linea (id, org_id, solicitud_cambio_id, tipo, actividad_id, cantidad, justificacion, origen, cantidad_medida)
  values (p_id, '11111111-1111-1111-1111-111111111111', p_solicitud, 'extra_catalogo', 'a6000000-0000-0000-0000-000000000001', 100 + p_medida, '', 'plano', p_medida);
end;
$$;
create or replace function pg_temp.marca(p_id uuid, p_solicitud uuid, p_linea uuid, p_factor numeric default 1)
returns void language plpgsql as $$
begin
  insert into solicitud_marca (id, org_id, solicitud_cambio_id, linea_id, plano_id, version_plano, geometria, medida, factor)
  values (p_id, '11111111-1111-1111-1111-111111111111', p_solicitud, p_linea, 'a7000000-0000-0000-0000-000000000001', 1,
          ST_GeomFromText('POLYGON((0 0,10 0,10 4,0 4,0 0))', 0), 'area', p_factor);
end;
$$;

set local role obractrl_api;

-- 1 · El residente de la obra arma su borrador
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.borrador('a8000000-0000-0000-0000-000000000001', 'a3000000-0000-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000001');
select pg_temp.linea_plano('a8100000-0000-0000-0000-000000000001', 'a8000000-0000-0000-0000-000000000001');
select pg_temp.marca('a8200000-0000-0000-0000-000000000001', 'a8000000-0000-0000-0000-000000000001', 'a8100000-0000-0000-0000-000000000001');
select pg_temp.marca('a8200000-0000-0000-0000-000000000002', 'a8000000-0000-0000-0000-000000000001', 'a8100000-0000-0000-0000-000000000001');
select pg_temp.esperar('El residente ve su borrador (sin motivo)', count(*), 1) from solicitud_cambio where estatus = 'borrador';
select pg_temp.esperar('El residente ve su línea del plano sin justificación', count(*), 1) from solicitud_cambio_linea where origen = 'plano';
select pg_temp.esperar('El residente ve sus marcas', count(*), 2) from solicitud_marca;

-- 6 · Una marca no es un trazo: el proyecto no se mueve
reset role;
select pg_temp.esperar('Marcar no crea trazos', count(*), 0) from trazo;
select pg_temp.esperar('Marcar no crea enlaces de cuantificación', count(*), 0) from enlace_cuantificacion;
select pg_temp.esperar('Marcar no toca cant_base', count(*), 1) from actividad where cant_base = 100 and cant_autorizada is null;
set local role obractrl_api;

-- 2 · Otro residente
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
select pg_temp.esperar('Otro residente no ve el borrador', count(*), 0) from solicitud_cambio;
select pg_temp.esperar('Otro residente no ve las líneas', count(*), 0) from solicitud_cambio_linea;
select pg_temp.esperar('Otro residente no ve las marcas', count(*), 0) from solicitud_marca;
update solicitud_marca set factor = 9;
delete from solicitud_marca;
do $$
begin
  perform pg_temp.marca('a8200000-0000-0000-0000-000000000009', 'a8000000-0000-0000-0000-000000000001', 'a8100000-0000-0000-0000-000000000001');
  raise exception 'FALLA [un residente marcó en la solicitud de otro]';
exception when insufficient_privilege or check_violation then
  raise notice 'OK  [no se marca en la solicitud de otro]';
end $$;

-- 3 · Control de obra lo ve; otra organización, nada
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
select pg_temp.esperar('Control ve las marcas', count(*), 2) from solicitud_marca;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve el borrador de Alfa', count(*), 0) from solicitud_cambio;
select pg_temp.esperar('Beta no ve las marcas de Alfa', count(*), 0) from solicitud_marca;
update solicitud_marca set factor = 9;
delete from solicitud_marca;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.esperar('Beta no cambió ni borró las marcas de Alfa', count(*), 2) from solicitud_marca where factor = 1;

-- 4 · Lo que no vale
do $$ begin
  perform pg_temp.borrador('a8000000-0000-0000-0000-000000000002', 'a3000000-0000-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000001');
  raise exception 'FALLA [dos borradores del mismo residente en la misma obra]';
exception when unique_violation then raise notice 'OK  [un borrador por residente y obra]'; end $$;
do $$ begin
  insert into solicitud_cambio (org_id, obra_id, estatus, motivo, solicitado_por)
  values ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'solicitada', ' ', 'aaaaaaaa-0000-0000-0000-000000000001');
  raise exception 'FALLA [una solicitud enviada sin motivo]';
exception when check_violation then raise notice 'OK  [solo un borrador puede ir sin motivo]'; end $$;
do $$ begin
  insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, actividad_id, cantidad, justificacion)
  values ('11111111-1111-1111-1111-111111111111', 'a8000000-0000-0000-0000-000000000001', 'extra_catalogo', 'a6000000-0000-0000-0000-000000000001', 5, ' ');
  raise exception 'FALLA [línea tecleada sin justificación]';
exception when check_violation then raise notice 'OK  [una línea tecleada sí lleva justificación]'; end $$;
do $$ begin
  insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, actividad_id, cantidad, justificacion, origen)
  values ('11111111-1111-1111-1111-111111111111', 'a8000000-0000-0000-0000-000000000001', 'extra_catalogo', 'a6000000-0000-0000-0000-000000000001', 5, 'x', 'plano');
  raise exception 'FALLA [línea del plano sin cantidad medida]';
exception when check_violation then raise notice 'OK  [una línea del plano trae su cantidad medida]'; end $$;
do $$ begin
  insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, actividad_id, cantidad, justificacion, cantidad_medida)
  values ('11111111-1111-1111-1111-111111111111', 'a8000000-0000-0000-0000-000000000001', 'extra_catalogo', 'a6000000-0000-0000-0000-000000000001', 5, 'x', 3);
  raise exception 'FALLA [línea tecleada con cantidad medida]';
exception when check_violation then raise notice 'OK  [una línea tecleada no trae cantidad medida]'; end $$;
do $$ begin
  insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, actividad_id, cantidad, justificacion, origen)
  values ('11111111-1111-1111-1111-111111111111', 'a8000000-0000-0000-0000-000000000001', 'extra_catalogo', 'a6000000-0000-0000-0000-000000000001', 5, 'x', 'dibujada');
  raise exception 'FALLA [origen inventado]';
exception when check_violation then raise notice 'OK  [el origen es tecleada o plano]'; end $$;
do $$ begin
  perform pg_temp.marca('a8200000-0000-0000-0000-000000000008', 'a8000000-0000-0000-0000-000000000001', 'a8100000-0000-0000-0000-000000000001', 0);
  raise exception 'FALLA [marca con factor cero]';
exception when check_violation then raise notice 'OK  [el factor de una marca es positivo]'; end $$;

-- Un borrador se envía: pasa a «solicitada» y desde ahí pide motivo
do $$ begin
  update solicitud_cambio set estatus = 'solicitada' where id = 'a8000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [se envió un borrador sin motivo]';
exception when check_violation then raise notice 'OK  [enviar sin motivo no se puede]'; end $$;
update solicitud_cambio set estatus = 'solicitada', motivo = 'Faltó el eje 3' where id = 'a8000000-0000-0000-0000-000000000001';
select pg_temp.esperar('El borrador enviado ya es una solicitud', count(*), 1) from solicitud_cambio where estatus = 'solicitada';

-- 5 · Cascada
delete from solicitud_cambio_linea where id = 'a8100000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la línea se lleva sus marcas', count(*), 0) from solicitud_marca;
select pg_temp.linea_plano('a8100000-0000-0000-0000-000000000002', 'a8000000-0000-0000-0000-000000000001');
select pg_temp.marca('a8200000-0000-0000-0000-000000000003', 'a8000000-0000-0000-0000-000000000001', 'a8100000-0000-0000-0000-000000000002');
delete from solicitud_cambio where id = 'a8000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la solicitud se lleva sus líneas y marcas', (select count(*) from solicitud_marca) + (select count(*) from solicitud_cambio_linea), 0);

rollback;
