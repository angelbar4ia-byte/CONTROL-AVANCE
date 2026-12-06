-- ============================================================
-- ObraCtrl · La instalación eléctrica de las zonas de losa (migración 0156)
--
-- Lo que se prueba:
--   1. Control de obra agrega salidas (punto), recorridos de ducto y de cableado (línea) a SU zona y las cambia; las conecta (la salida alimenta un recorrido).
--   2. Costos las lee pero no escribe, ni cambia, ni borra, ni conecta.
--   3. Otra organización no las ve, no las cambia y no escribe a nombre de la primera.
--   4. Se validan el elemento, la forma (salida con aparato, variante y tipo; ducto con tipo y diámetro; cableado con calibre y conductores), el diámetro de cada tipo de ducto, el
--      calibre, los conductores, la clave de la variante y la subida; un trazo mide una sola cosa.
--   5. Una conexión solo liga un recorrido con salidas de su misma zona; la base pone la familia (ducto o cable); una salida alimenta un recorrido de ducto y uno de cableado, no dos de la misma.
--   6. Borrar el espacio no borra la instalación; borrar el trazo se lleva su instalación y sus conexiones; borrar la zona los deja sin zona (no los borra).
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_instalacion_electrica_zona.sql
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
-- 1 · Salidas, recorridos y conexiones
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into instalacion_electrica_zona (id, org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo) values
  ('af000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-ELE', 'a8000000-0000-0000-0000-000000000005', 'apagador', 'IEC-01050', 'sencillo');
insert into instalacion_electrica_zona (id, org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo, con_ranura, con_cableado, con_mecanismo, espacio_id) values
  ('af000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-ELE', 'a8000000-0000-0000-0000-000000000006', 'contacto', 'IEC-01011', 'duplex', false, true, false, 'ac000000-0000-0000-0000-000000000001');
insert into instalacion_electrica_zona (id, org_id, zona_id, elemento_clave, trazo_id, tipo_de_ducto, diametro, subida_m) values
  ('af000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-DUC', 'a8000000-0000-0000-0000-000000000003', 'poliflex', '1', 2.8);
insert into instalacion_electrica_zona (id, org_id, zona_id, elemento_clave, trazo_id, calibre, conductores) values
  ('af000000-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-CAB', 'a8000000-0000-0000-0000-000000000004', '12', 3);
select pg_temp.esperar('Control de obra ve sus instalaciones', count(*), 4) from instalacion_electrica_zona;
select pg_temp.esperar('Los parámetros nacen con su omisión', count(*), 1) from instalacion_electrica_zona
  where id = 'af000000-0000-0000-0000-000000000001' and con_ranura and con_cableado and con_mecanismo and subida_m = 0 and diametro is null;
insert into instalacion_electrica_conexion (org_id, recorrido_id, salida_id) values
  ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000003', 'af000000-0000-0000-0000-000000000001'),
  ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000004', 'af000000-0000-0000-0000-000000000001'),
  ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000004', 'af000000-0000-0000-0000-000000000002');
select pg_temp.esperar('Control de obra conecta las salidas a sus recorridos', count(*), 3) from instalacion_electrica_conexion;
select pg_temp.esperar('La base pone la familia según el recorrido', count(*), 1) from instalacion_electrica_conexion where recorrido_id = 'af000000-0000-0000-0000-000000000003' and familia = 'ducto';
select pg_temp.esperar('...y la de cableado es cable', count(*), 2) from instalacion_electrica_conexion where recorrido_id = 'af000000-0000-0000-0000-000000000004' and familia = 'cable';
update instalacion_electrica_zona set aparato = 'timbre' where id = 'af000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Control de obra cambia el aparato', count(*), 1) from instalacion_electrica_zona where aparato = 'timbre';

-- 2 · Costos lee pero no escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos ve las instalaciones', count(*), 4) from instalacion_electrica_zona;
select pg_temp.esperar('Costos ve las conexiones', count(*), 3) from instalacion_electrica_conexion;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-ELE', 'a8000000-0000-0000-0000-000000000007', 'contacto', 'IEC-01011', 'duplex');
  raise exception 'FALLA [Costos agregó una salida]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no agrega instalaciones]';
end $$;
do $$
begin
  insert into instalacion_electrica_conexion (org_id, recorrido_id, salida_id) values ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000003', 'af000000-0000-0000-0000-000000000002');
  raise exception 'FALLA [Costos agregó una conexión]';
exception when insufficient_privilege or unique_violation then
  raise notice 'OK  [Costos no agrega conexiones]';
end $$;
update instalacion_electrica_zona set aparato = 'zumbador';
delete from instalacion_electrica_zona;
delete from instalacion_electrica_conexion;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Costos no cambia ni borra instalaciones', count(*), 1) from instalacion_electrica_zona where aparato = 'timbre';
select pg_temp.esperar('Costos no borró ninguna', count(*), 4) from instalacion_electrica_zona;
select pg_temp.esperar('Costos no borró ninguna conexión', count(*), 3) from instalacion_electrica_conexion;

-- 3 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve las instalaciones de Alfa', count(*), 0) from instalacion_electrica_zona;
select pg_temp.esperar('Beta no ve las conexiones de Alfa', count(*), 0) from instalacion_electrica_conexion;
update instalacion_electrica_zona set aparato = 'zumbador';
delete from instalacion_electrica_zona;
delete from instalacion_electrica_conexion;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambia ni borra lo de Alfa', count(*), 1) from instalacion_electrica_zona where aparato = 'timbre';
select pg_temp.esperar('Beta no borra conexiones de Alfa', count(*), 3) from instalacion_electrica_conexion;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-ELE', 'a8000000-0000-0000-0000-000000000007', 'contacto', 'IEC-01011', 'duplex');
  raise exception 'FALLA [Beta escribió a nombre de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe a nombre de Alfa]';
end $$;

-- 4 · Validaciones
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-OTRA', 'a8000000-0000-0000-0000-000000000007', 'contacto', 'IEC-01011', 'duplex');
  raise exception 'FALLA [un elemento que no existe]';
exception when check_violation then
  raise notice 'OK  [el elemento es uno de los tres de la instalación]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-ELE', 'a8000000-0000-0000-0000-000000000007');
  raise exception 'FALLA [una salida sin aparato]';
exception when check_violation then
  raise notice 'OK  [una salida trae su aparato, su variante y su tipo]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo, calibre, conductores) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-ELE', 'a8000000-0000-0000-0000-000000000007', 'contacto', 'IEC-01011', 'duplex', '14', 2);
  raise exception 'FALLA [una salida con calibre]';
exception when check_violation then
  raise notice 'OK  [una salida no trae datos de recorrido]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo, subida_m) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-ELE', 'a8000000-0000-0000-0000-000000000007', 'contacto', 'IEC-01011', 'duplex', 2);
  raise exception 'FALLA [una salida con subida]';
exception when check_violation then
  raise notice 'OK  [la subida es solo de los recorridos]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-ELE', 'a8000000-0000-0000-0000-000000000007', 'contacto', 'salida', 'duplex');
  raise exception 'FALLA [una variante sin forma de clave]';
exception when check_violation then
  raise notice 'OK  [la variante es una clave IEC-xxxxx]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-DUC', 'a8000000-0000-0000-0000-000000000008');
  raise exception 'FALLA [un ducto sin tipo ni diámetro]';
exception when check_violation then
  raise notice 'OK  [un recorrido de ducto trae su tipo y su diámetro]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, tipo_de_ducto, diametro) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-DUC', 'a8000000-0000-0000-0000-000000000008', 'poliducto', '1');
  raise exception 'FALLA [poliducto de 1 pulgada]';
exception when check_violation then
  raise notice 'OK  [el poliducto es de 1/2 o 3/4 (el catálogo no trae el de 1 pulgada)]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, tipo_de_ducto, diametro) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-DUC', 'a8000000-0000-0000-0000-000000000008', 'pvc', '1/2');
  raise exception 'FALLA [un tipo de ducto que no existe]';
exception when check_violation then
  raise notice 'OK  [el tipo de ducto es poliducto o poliflex]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, tipo_de_ducto, diametro, calibre, conductores) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-DUC', 'a8000000-0000-0000-0000-000000000008', 'poliflex', '1/2', '14', 2);
  raise exception 'FALLA [un ducto con calibre]';
exception when check_violation then
  raise notice 'OK  [el calibre es solo del cableado]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-CAB', 'a8000000-0000-0000-0000-000000000008');
  raise exception 'FALLA [un cableado sin calibre]';
exception when check_violation then
  raise notice 'OK  [un recorrido de cableado trae su calibre y sus conductores]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, calibre, conductores) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-CAB', 'a8000000-0000-0000-0000-000000000008', '16', 2);
  raise exception 'FALLA [calibre 16]';
exception when check_violation then
  raise notice 'OK  [el calibre es 14, 12, 10 u 8]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, calibre, conductores) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-CAB', 'a8000000-0000-0000-0000-000000000008', '14', 7);
  raise exception 'FALLA [siete conductores]';
exception when check_violation then
  raise notice 'OK  [los conductores van de 1 a 6]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, tipo_de_ducto, diametro, subida_m) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-DUC', 'a8000000-0000-0000-0000-000000000008', 'poliducto', '1/2', 50);
  raise exception 'FALLA [una subida fuera de rango]';
exception when check_violation then
  raise notice 'OK  [la subida va de 0 a 30 m]';
end $$;
do $$
begin
  insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-ELE', 'a8000000-0000-0000-0000-000000000005', 'contacto', 'IEC-01011', 'duplex');
  raise exception 'FALLA [el mismo trazo dos veces]';
exception when unique_violation then
  raise notice 'OK  [un trazo mide una sola instalación]';
end $$;

-- 5 · Las conexiones
insert into instalacion_electrica_zona (id, org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo) values
  ('af000000-0000-0000-0000-000000000005', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'SAL-ELE', 'a8000000-0000-0000-0000-000000000007', 'spot_plafon', 'IEC-01260', 'estandar');
do $$
begin
  insert into instalacion_electrica_conexion (org_id, recorrido_id, salida_id) values ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000005', 'af000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [una salida como recorrido]';
exception when check_violation then
  raise notice 'OK  [un recorrido se conecta con salidas, no al revés]';
end $$;
do $$
begin
  insert into instalacion_electrica_conexion (org_id, recorrido_id, salida_id) values ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000003', 'af000000-0000-0000-0000-000000000004');
  raise exception 'FALLA [un recorrido como salida]';
exception when check_violation then
  raise notice 'OK  [una salida es una salida]';
end $$;
insert into instalacion_electrica_conexion (org_id, recorrido_id, salida_id) values ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000003', 'af000000-0000-0000-0000-000000000005');
select pg_temp.esperar('Un recorrido alimenta a varias salidas', count(*), 2) from instalacion_electrica_conexion where recorrido_id = 'af000000-0000-0000-0000-000000000003';
insert into instalacion_electrica_zona (id, org_id, zona_id, elemento_clave, trazo_id, tipo_de_ducto, diametro) values
  ('af000000-0000-0000-0000-000000000006', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'REC-DUC', 'a8000000-0000-0000-0000-000000000008', 'poliducto', '3/4');
do $$
begin
  insert into instalacion_electrica_conexion (org_id, recorrido_id, salida_id) values ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000006', 'af000000-0000-0000-0000-000000000005');
  raise exception 'FALLA [una salida en dos recorridos de ducto]';
exception when unique_violation then
  raise notice 'OK  [una salida alimenta un solo recorrido de ducto]';
end $$;
do $$
begin
  insert into instalacion_electrica_conexion (org_id, recorrido_id, salida_id) values ('11111111-1111-1111-1111-111111111111', 'af000000-0000-0000-0000-000000000004', 'af000000-0000-0000-0000-000000000002');
  raise exception 'FALLA [una salida dos veces al mismo cableado]';
exception when unique_violation then
  raise notice 'OK  [y un solo recorrido de cableado]';
end $$;

-- 6 · Borrar el espacio, el trazo o la zona
reset role;
delete from espacio where id = 'ac000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar el espacio deja la instalación sin espacio (no se borra)', count(*), 0) from instalacion_electrica_zona where org_id = '11111111-1111-1111-1111-111111111111' and espacio_id is not null;
select pg_temp.esperar('Ninguna se borró con el espacio', count(*), 6) from instalacion_electrica_zona where org_id = '11111111-1111-1111-1111-111111111111';
delete from trazo where id = 'a8000000-0000-0000-0000-000000000003';
select pg_temp.esperar('Borrar la línea del recorrido se lleva su recorrido', count(*), 5) from instalacion_electrica_zona where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('...y sus conexiones, pero no las salidas', count(*), 2) from instalacion_electrica_conexion;
select pg_temp.esperar('Las salidas siguen', count(*), 3) from instalacion_electrica_zona where org_id = '11111111-1111-1111-1111-111111111111' and elemento_clave = 'SAL-ELE';
delete from losa_zona where id = 'a9000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la zona deja sus elementos de instalacion_electrica_zona sin zona y con su nivel: no se borran (0159)', count(*) filter (where zona_id is null and nivel_de_obra_id is not null), count(*)) from instalacion_electrica_zona where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('Borrar la zona no borra los elementos de instalacion_electrica_zona (0159)', (count(*) > 0)::int::bigint, 1) from instalacion_electrica_zona where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('Y sus conexiones se quedan con ellos', (count(*) > 0)::int::bigint, 1) from instalacion_electrica_conexion;

rollback;
