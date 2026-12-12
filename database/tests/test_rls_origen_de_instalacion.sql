-- ============================================================
-- ObraCtrl · El origen de cada servicio en una hoja y el trazado de los recorridos (migración 0175)
--
-- Lo que se prueba:
--   1. Control de obra marca el origen de un servicio en SU hoja (un punto) y lo cambia; el servicio es uno de electrica, hidraulica, sanitaria, gas.
--   2. Costos lo lee pero no escribe, ni cambia, ni borra.
--   3. Otra organización no lo ve, no lo cambia y no escribe a nombre de la primera.
--   4. Se valida: el origen es un PUNTO de la hoja (no una línea), la hoja es de la obra, un punto es el origen de un solo servicio, el nombre mide hasta 60.
--   5. `trazado` nace 'manual' en las tres tablas de instalaciones de zona y solo un recorrido (REC-…) puede ser 'auto'.
--   6. Borrar el trazo del origen se lleva el origen; borrar la hoja se lo lleva también.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_origen_de_instalacion.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'ie-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'ie-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'ie-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'ie-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'ie-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into plano (id, org_id, obra_id, nombre, archivo_url) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'P', 'r2://p');
insert into trazo (id, org_id, plano_id, version_plano, fuente, autor_id, geometria) values
  ('a8000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 0, 10 0)', 0)),
  ('a8000000-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 2, 10 2)', 0)),
  ('a8000000-0000-0000-0000-000000000005', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('POINT(1 1)', 0)),
  ('a8000000-0000-0000-0000-000000000006', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('POINT(2 1)', 0)),
  ('a8000000-0000-0000-0000-000000000007', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('POINT(3 1)', 0)),
  ('a8000000-0000-0000-0000-000000000008', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 4, 10 4)', 0));
-- Fase 1.2 (0159): la zona de losa cuelga del nivel de obra de su hoja; cada hoja de la prueba recibe su nivel.
insert into nivel (id, org_id, clave, descripcion, orden)
  select md5('nv:' || id::text)::uuid, org_id, 'NV-' || left(id::text, 8), 'Nivel de prueba', 0 from plano;
insert into nivel_de_obra (id, org_id, obra_id, nivel_id, tipo)
  select md5('n:' || id::text)::uuid, org_id, obra_id, md5('nv:' || id::text)::uuid, 'planta' from plano;
update plano set nivel_de_obra_id = md5('n:' || id::text)::uuid;
insert into losa_zona (id, org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m, uso_de_losa) values
  ('a9000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', md5('n:' || 'a7000000-0000-0000-0000-000000000001')::uuid, 'Planta baja', 3.00, 0.14, 'entrepiso');

insert into espacio (id, org_id, obra_id, nombre, tipo) values
  ('ac000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Sala', 'otro');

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

set local role obractrl_api;

-- Los trazos: 03 y 04 líneas, 05, 06 y 07 puntos, 08 línea.
-- 1 · Control de obra marca el origen
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into origen_de_instalacion (id, org_id, obra_id, plano_id, servicio, trazo_id, nombre, autor_id) values
  ('b1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000001', 'electrica',
   'a8000000-0000-0000-0000-000000000005', 'Centro de carga', 'aaaaaaaa-0000-0000-0000-000000000001'),
  ('b1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000001', 'gas',
   'a8000000-0000-0000-0000-000000000006', 'Tanque', 'aaaaaaaa-0000-0000-0000-000000000001');
select pg_temp.esperar('Control de obra ve sus orígenes', count(*), 2) from origen_de_instalacion;
update origen_de_instalacion set nombre = 'Tablero' where id = 'b1000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Control de obra cambia el nombre', count(*), 1) from origen_de_instalacion where nombre = 'Tablero';
update origen_de_instalacion set servicio = 'hidraulica' where id = 'b1000000-0000-0000-0000-000000000002';
select pg_temp.esperar('...y el servicio', count(*), 1) from origen_de_instalacion where servicio = 'hidraulica';

-- 2 · Costos lee pero no escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos ve los orígenes', count(*), 2) from origen_de_instalacion;
do $$
begin
  insert into origen_de_instalacion (org_id, obra_id, plano_id, servicio, trazo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000001', 'sanitaria', 'a8000000-0000-0000-0000-000000000007');
  raise exception 'FALLA [Costos marcó un origen]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no marca orígenes]';
end $$;
update origen_de_instalacion set nombre = 'x';
delete from origen_de_instalacion;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Costos no cambia ni borra orígenes', count(*), 0) from origen_de_instalacion where nombre = 'x';
select pg_temp.esperar('Costos no borró ninguno', count(*), 2) from origen_de_instalacion;

-- 3 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los orígenes de Alfa', count(*), 0) from origen_de_instalacion;
update origen_de_instalacion set nombre = 'x';
delete from origen_de_instalacion;
do $$
begin
  insert into origen_de_instalacion (org_id, obra_id, plano_id, servicio, trazo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000001', 'sanitaria', 'a8000000-0000-0000-0000-000000000007');
  raise exception 'FALLA [Beta marcó un origen a nombre de Alfa]';
exception when insufficient_privilege or check_violation then
  raise notice 'OK  [Beta no escribe a nombre de Alfa]';
end $$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambia ni borra lo de Alfa', count(*), 2) from origen_de_instalacion where nombre <> 'x';

-- 4 · Lo que no vale
do $$
begin
  insert into origen_de_instalacion (org_id, obra_id, plano_id, servicio, trazo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000001', 'sanitaria', 'a8000000-0000-0000-0000-000000000003');
  raise exception 'FALLA [una línea como origen]';
exception when check_violation then
  raise notice 'OK  [el origen es un punto: una línea no vale]';
end $$;
do $$
begin
  insert into origen_de_instalacion (org_id, obra_id, plano_id, servicio, trazo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000001', 'agua', 'a8000000-0000-0000-0000-000000000007');
  raise exception 'FALLA [servicio inventado]';
exception when check_violation then
  raise notice 'OK  [el servicio es uno de los cuatro]';
end $$;
do $$
begin
  insert into origen_de_instalacion (org_id, obra_id, plano_id, servicio, trazo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000001', 'sanitaria', 'a8000000-0000-0000-0000-000000000005');
  raise exception 'FALLA [un punto, dos orígenes]';
exception when unique_violation then
  raise notice 'OK  [un punto es el origen de un solo servicio]';
end $$;
do $$
begin
  insert into origen_de_instalacion (org_id, obra_id, plano_id, servicio, trazo_id, nombre) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000001', 'sanitaria', 'a8000000-0000-0000-0000-000000000007', repeat('x', 61));
  raise exception 'FALLA [nombre de 61]';
exception when check_violation then
  raise notice 'OK  [el nombre mide hasta 60]';
end $$;

-- 5 · El trazado de los recorridos
insert into instalacion_electrica_zona (id, org_id, zona_id, elemento_clave, trazo_id, tipo_de_ducto, diametro) values
  ('af000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-DUC', 'a8000000-0000-0000-0000-000000000003', 'poliflex', '1');
select pg_temp.esperar('Un recorrido nace manual', count(*), 1) from instalacion_electrica_zona where trazado = 'manual';
update instalacion_electrica_zona set trazado = 'auto' where id = 'af000000-0000-0000-0000-000000000003';
select pg_temp.esperar('Un recorrido puede ser automático', count(*), 1) from instalacion_electrica_zona where trazado = 'auto';
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo, trazado) values
    ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-ELE', 'a8000000-0000-0000-0000-000000000007', 'contacto', 'IEC-01011', 'sencillo', 'auto');
  raise exception 'FALLA [una salida automática]';
exception when check_violation then
  raise notice 'OK  [una salida nunca es automática]';
end $$;
do $$
begin
  update instalacion_electrica_zona set trazado = 'a_medias' where id = 'af000000-0000-0000-0000-000000000003';
  raise exception 'FALLA [trazado inventado]';
exception when check_violation then
  raise notice 'OK  [el trazado es manual o auto]';
end $$;

-- 6 · Borrar el trazo o la hoja se lleva el origen
reset role;
delete from trazo where id = 'a8000000-0000-0000-0000-000000000006';
select pg_temp.esperar('Borrar el punto se lleva su origen', count(*), 1) from origen_de_instalacion;
delete from plano where id = 'a7000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la hoja se lleva sus orígenes', count(*), 0) from origen_de_instalacion;

rollback;
