-- ============================================================
-- ObraCtrl · La instalación hidrosanitaria de las zonas de losa (migración 0153)
--
-- Lo que se prueba:
--   1. Control de obra agrega salidas (punto) y recorridos (línea) a SU zona y las cambia; las conecta (la salida alimenta un recorrido).
--   2. Costos las lee pero no escribe, ni cambia, ni borra, ni conecta.
--   3. Otra organización no las ve, no las cambia y no escribe a nombre de la primera.
--   4. Se validan el elemento, la forma (salida con aparato, recorrido con diámetro), el diámetro de cada servicio, el servicio fría/caliente, la variante y la subida; un trazo mide una sola cosa.
--   5. Una conexión solo liga un recorrido con salidas de su mismo servicio y zona; una salida alimenta un solo recorrido.
--   6. Borrar el espacio no borra la instalación; borrar el trazo se lleva su instalación y sus conexiones; borrar la zona los deja sin zona (no los borra).
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_instalacion_hidrosanitaria_zona.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'ih-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'ih-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'ih-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'ih-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'ih-ctrl@beta.mx', 'control_obra');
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
  ('ac000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Baño norte', 'otro');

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
-- 1 · Salidas, recorridos y conexiones
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into instalacion_hidrosanitaria_zona (id, org_id, zona_id, elemento_clave, trazo_id, aparato) values
  ('af000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-HID', 'a8000000-0000-0000-0000-000000000005', 'wc');
insert into instalacion_hidrosanitaria_zona (id, org_id, zona_id, elemento_clave, trazo_id, aparato, variante, con_ranura, con_mueble, espacio_id) values
  ('af000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-SAN', 'a8000000-0000-0000-0000-000000000006', 'wc', 'ISN-01041', false, false, 'ac000000-0000-0000-0000-000000000001');
insert into instalacion_hidrosanitaria_zona (id, org_id, zona_id, elemento_clave, trazo_id, diametro, servicio_de_agua, subida_m) values
  ('af000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-HID', 'a8000000-0000-0000-0000-000000000003', '3/4', 'fria', 2.8);
insert into instalacion_hidrosanitaria_zona (id, org_id, zona_id, elemento_clave, trazo_id, diametro) values
  ('af000000-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-SAN', 'a8000000-0000-0000-0000-000000000004', '4');
select pg_temp.esperar('Control de obra ve sus instalaciones', count(*), 4) from instalacion_hidrosanitaria_zona;
select pg_temp.esperar('Los parámetros nacen con su omisión', count(*), 1) from instalacion_hidrosanitaria_zona
  where id = 'af000000-0000-0000-0000-000000000001' and con_ranura and not con_mueble and variante is null and subida_m = 0;
insert into instalacion_hidrosanitaria_conexion (org_id, recorrido_id, salida_id) values
  ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000003', 'af000000-0000-0000-0000-000000000001'),
  ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000004', 'af000000-0000-0000-0000-000000000002');
select pg_temp.esperar('Control de obra conecta las salidas a su recorrido', count(*), 2) from instalacion_hidrosanitaria_conexion;
update instalacion_hidrosanitaria_zona set aparato = 'lavamanos' where id = 'af000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Control de obra cambia el aparato', count(*), 1) from instalacion_hidrosanitaria_zona where aparato = 'lavamanos';

-- 2 · Costos lee pero no escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos ve las instalaciones', count(*), 4) from instalacion_hidrosanitaria_zona;
select pg_temp.esperar('Costos ve las conexiones', count(*), 2) from instalacion_hidrosanitaria_conexion;
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, aparato) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-HID', 'a8000000-0000-0000-0000-000000000007', 'wc');
  raise exception 'FALLA [Costos agregó una salida]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no agrega instalaciones]';
end $$;
do $$
begin
  insert into instalacion_hidrosanitaria_conexion (org_id, recorrido_id, salida_id) values ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000004', 'af000000-0000-0000-0000-000000000002');
  raise exception 'FALLA [Costos agregó una conexión]';
exception when insufficient_privilege or unique_violation then
  raise notice 'OK  [Costos no agrega conexiones]';
end $$;
update instalacion_hidrosanitaria_zona set aparato = 'tarja';
delete from instalacion_hidrosanitaria_zona;
delete from instalacion_hidrosanitaria_conexion;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Costos no cambia ni borra instalaciones', count(*), 1) from instalacion_hidrosanitaria_zona where aparato = 'lavamanos';
select pg_temp.esperar('Costos no borró ninguna', count(*), 4) from instalacion_hidrosanitaria_zona;
select pg_temp.esperar('Costos no borró ninguna conexión', count(*), 2) from instalacion_hidrosanitaria_conexion;

-- 3 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve las instalaciones de Alfa', count(*), 0) from instalacion_hidrosanitaria_zona;
select pg_temp.esperar('Beta no ve las conexiones de Alfa', count(*), 0) from instalacion_hidrosanitaria_conexion;
update instalacion_hidrosanitaria_zona set aparato = 'tarja';
delete from instalacion_hidrosanitaria_zona;
delete from instalacion_hidrosanitaria_conexion;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambia ni borra lo de Alfa', count(*), 1) from instalacion_hidrosanitaria_zona where aparato = 'lavamanos';
select pg_temp.esperar('Beta no borra conexiones de Alfa', count(*), 2) from instalacion_hidrosanitaria_conexion;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, aparato) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-HID', 'a8000000-0000-0000-0000-000000000007', 'wc');
  raise exception 'FALLA [Beta escribió a nombre de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe a nombre de Alfa]';
end $$;

-- 4 · Validaciones
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, aparato) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-OTRA', 'a8000000-0000-0000-0000-000000000007', 'wc');
  raise exception 'FALLA [un elemento que no existe]';
exception when check_violation then
  raise notice 'OK  [el elemento es uno de los cuatro de la instalación]';
end $$;
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-HID', 'a8000000-0000-0000-0000-000000000007');
  raise exception 'FALLA [una salida sin aparato]';
exception when check_violation then
  raise notice 'OK  [una salida trae su aparato]';
end $$;
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, diametro) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-HID', 'a8000000-0000-0000-0000-000000000007', 'wc', '3/4');
  raise exception 'FALLA [una salida con diámetro]';
exception when check_violation then
  raise notice 'OK  [una salida no trae diámetro de recorrido]';
end $$;
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-HID', 'a8000000-0000-0000-0000-000000000008');
  raise exception 'FALLA [un recorrido sin diámetro]';
exception when check_violation then
  raise notice 'OK  [un recorrido trae su diámetro]';
end $$;
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, diametro) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-HID', 'a8000000-0000-0000-0000-000000000008', '4');
  raise exception 'FALLA [un diámetro sanitario en la hidráulica]';
exception when check_violation then
  raise notice 'OK  [el diámetro es de su servicio]';
end $$;
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, diametro) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-SAN', 'a8000000-0000-0000-0000-000000000008', '1');
  raise exception 'FALLA [1 pulgada en la sanitaria]';
exception when check_violation then
  raise notice 'OK  [la sanitaria va en 1/2 y 3/4 (PVC HD) y de 2 a 6 pulgadas]';
end $$;
-- 0242: el condensado del mini split va en PVC HD de 1/2"; la de 3/4" queda disponible.
insert into instalacion_hidrosanitaria_zona (id, org_id, zona_id, elemento_clave, trazo_id, diametro) values
  ('af000000-0000-0000-0000-000000000008', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-SAN', 'a8000000-0000-0000-0000-000000000008', '1/2');
update instalacion_hidrosanitaria_zona set diametro = '3/4' where id = 'af000000-0000-0000-0000-000000000008';
select pg_temp.esperar('La sanitaria admite 1/2 y 3/4 de PVC HD', count(*), 1) from instalacion_hidrosanitaria_zona where id = 'af000000-0000-0000-0000-000000000008' and diametro = '3/4';
delete from instalacion_hidrosanitaria_zona where id = 'af000000-0000-0000-0000-000000000008';
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, diametro, servicio_de_agua) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-SAN', 'a8000000-0000-0000-0000-000000000008', '4', 'fria');
  raise exception 'FALLA [fría en la sanitaria]';
exception when check_violation then
  raise notice 'OK  [fría o caliente es solo de la hidráulica]';
end $$;
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, diametro, servicio_de_agua) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-HID', 'a8000000-0000-0000-0000-000000000008', '1/2', 'tibia');
  raise exception 'FALLA [un servicio que no existe]';
exception when check_violation then
  raise notice 'OK  [el servicio es fría o caliente]';
end $$;
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, diametro, subida_m) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-HID', 'a8000000-0000-0000-0000-000000000008', '1/2', 50);
  raise exception 'FALLA [una subida fuera de rango]';
exception when check_violation then
  raise notice 'OK  [la subida va de 0 a 30 m]';
end $$;
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, variante) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-HID', 'a8000000-0000-0000-0000-000000000007', 'wc', 'ISN-01040');
  raise exception 'FALLA [variante en la hidráulica]';
exception when check_violation then
  raise notice 'OK  [la variante es solo de la salida sanitaria]';
end $$;
do $$
begin
  insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, aparato) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-HID', 'a8000000-0000-0000-0000-000000000005', 'wc');
  raise exception 'FALLA [el mismo trazo dos veces]';
exception when unique_violation then
  raise notice 'OK  [un trazo mide una sola instalación]';
end $$;

-- 5 · Las conexiones
insert into instalacion_hidrosanitaria_zona (id, org_id, zona_id, elemento_clave, trazo_id, aparato) values
  ('af000000-0000-0000-0000-000000000005', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-HID', 'a8000000-0000-0000-0000-000000000007', 'regadera');
do $$
begin
  insert into instalacion_hidrosanitaria_conexion (org_id, recorrido_id, salida_id) values ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000004', 'af000000-0000-0000-0000-000000000005');
  raise exception 'FALLA [una salida hidráulica en un recorrido sanitario]';
exception when check_violation then
  raise notice 'OK  [el recorrido y la salida son del mismo servicio]';
end $$;
do $$
begin
  insert into instalacion_hidrosanitaria_conexion (org_id, recorrido_id, salida_id) values ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000005', 'af000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [una salida como recorrido]';
exception when check_violation then
  raise notice 'OK  [un recorrido se conecta con salidas, no al revés]';
end $$;
insert into instalacion_hidrosanitaria_conexion (org_id, recorrido_id, salida_id) values ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000003', 'af000000-0000-0000-0000-000000000005');
select pg_temp.esperar('Un recorrido alimenta a varias salidas', count(*), 2) from instalacion_hidrosanitaria_conexion where recorrido_id = 'af000000-0000-0000-0000-000000000003';
insert into instalacion_hidrosanitaria_zona (id, org_id, zona_id, elemento_clave, trazo_id, diametro) values
  ('af000000-0000-0000-0000-000000000006', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-HID', 'a8000000-0000-0000-0000-000000000008', '1/2');
do $$
begin
  insert into instalacion_hidrosanitaria_conexion (org_id, recorrido_id, salida_id) values ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000006', 'af000000-0000-0000-0000-000000000005');
  raise exception 'FALLA [una salida en dos recorridos]';
exception when unique_violation then
  raise notice 'OK  [una salida alimenta un solo recorrido]';
end $$;

-- 6 · Borrar el espacio, el trazo o la zona
reset role;
delete from espacio where id = 'ac000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar el espacio deja la instalación sin espacio (no se borra)', count(*), 0) from instalacion_hidrosanitaria_zona where org_id = '11111111-1111-1111-1111-111111111111' and espacio_id is not null;
select pg_temp.esperar('Ninguna se borró con el espacio', count(*), 6) from instalacion_hidrosanitaria_zona where org_id = '11111111-1111-1111-1111-111111111111';
delete from trazo where id = 'a8000000-0000-0000-0000-000000000003';
select pg_temp.esperar('Borrar la línea del recorrido se lleva su recorrido', count(*), 5) from instalacion_hidrosanitaria_zona where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('...y sus conexiones, pero no las salidas', count(*), 1) from instalacion_hidrosanitaria_conexion;
select pg_temp.esperar('Las salidas siguen', count(*), 3) from instalacion_hidrosanitaria_zona where org_id = '11111111-1111-1111-1111-111111111111' and elemento_clave like 'SAL-%';
delete from losa_zona where id = 'a9000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la zona deja sus elementos de instalacion_hidrosanitaria_zona sin zona y con su nivel: no se borran (0159)', count(*) filter (where zona_id is null and nivel_de_obra_id is not null), count(*)) from instalacion_hidrosanitaria_zona where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('Borrar la zona no borra los elementos de instalacion_hidrosanitaria_zona (0159)', (count(*) > 0)::int::bigint, 1) from instalacion_hidrosanitaria_zona where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('Y sus conexiones se quedan con ellos', (count(*) > 0)::int::bigint, 1) from instalacion_hidrosanitaria_conexion;

rollback;
