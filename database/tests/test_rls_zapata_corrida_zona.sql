-- ============================================================
-- ObraCtrl · Las zapatas corridas de las zonas de losa (migración 0152)
--
-- Lo que se prueba:
--   1. Control de obra agrega zapatas corridas a SU zona (sección, cota tecleada o punto de nivel, zanja, acero, espacio) y las cambia.
--   2. Costos las lee pero no escribe, ni cambia, ni borra ninguna.
--   3. Otra organización no las ve, no las cambia y no escribe una a nombre de la primera.
--   4. Se validan el elemento, la sección, las cotas, la zanja y el acero; una línea mide una sola zapata.
--   5. Una línea sirve a UN solo cimiento: una zapata corrida y un muro de cimentación no comparten línea (en ningún orden).
--   6. Borrar el punto de nivel o el espacio no borra la zapata; borrar la línea se lleva su zapata; borrar la zona los deja sin zona (no los borra).
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_zapata_corrida_zona.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'zc-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'zc-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'zc-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'zc-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'zc-ctrl@beta.mx', 'control_obra');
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
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('POINT(1 1)', 0));
-- Fase 1.2 (0159): la zona de losa cuelga del nivel de obra de su hoja; cada hoja de la prueba recibe su nivel.
insert into nivel (id, org_id, clave, descripcion, orden)
  select md5('nv:' || id::text)::uuid, org_id, 'NV-' || left(id::text, 8), 'Nivel de prueba', 0 from plano;
insert into nivel_de_obra (id, org_id, obra_id, nivel_id, tipo)
  select md5('n:' || id::text)::uuid, org_id, obra_id, md5('nv:' || id::text)::uuid, 'planta' from plano;
update plano set nivel_de_obra_id = md5('n:' || id::text)::uuid;
insert into losa_zona (id, org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m, uso_de_losa) values
  ('a9000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', md5('n:' || 'a7000000-0000-0000-0000-000000000001')::uuid, 'Planta baja', 3.00, 0.14, 'entrepiso');

insert into espacio (id, org_id, obra_id, nombre, tipo) values
  ('ac000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Zapata norte', 'otro');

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


-- 1 · Las zapatas corridas de la zona
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into zapata_corrida_zona (id, org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m) values
  ('af000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000003', -0.8);
insert into zapata_corrida_zona (id, org_id, zona_id, elemento_clave, trazo_id, ancho_cm, peralte_cm, punto_nivel_id, cota_terreno_m, holgura_zanja_cm, ancho_de_lo_que_desplanta_cm,
                  varilla_transversal, separacion_transversal_cm, varilla_longitudinal, separacion_longitudinal_cm, recubrimiento_cm, espacio_id) values
  ('af000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000004', 80, 25, 'a8000000-0000-0000-0000-000000000005', 0.1, 30, 15, 4, 20, 3, 25, 4, 'ac000000-0000-0000-0000-000000000001');
select pg_temp.esperar('Control de obra ve sus zapatas', count(*), 2) from zapata_corrida_zona;
select pg_temp.esperar('Los parámetros nacen con su omisión', count(*), 1) from zapata_corrida_zona
  where id = 'af000000-0000-0000-0000-000000000001' and ancho_cm = 60 and peralte_cm = 20 and holgura_zanja_cm = 20 and ancho_de_lo_que_desplanta_cm = 0 and cota_terreno_m is null
    and varilla_transversal = 3 and separacion_transversal_cm = 15 and varilla_longitudinal = 3 and separacion_longitudinal_cm = 15 and recubrimiento_cm = 5;
update zapata_corrida_zona set cota_desplante_m = -1.2 where id = 'af000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Control de obra cambia el desplante', count(*), 1) from zapata_corrida_zona where cota_desplante_m = -1.2;

-- 2 · Costos lee pero no escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos ve las zapatas', count(*), 2) from zapata_corrida_zona;
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000005', -1);
  raise exception 'FALLA [Costos agregó una zapata]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no agrega zapatas]';
end $$;
update zapata_corrida_zona set cota_desplante_m = -9;
delete from zapata_corrida_zona;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Costos no cambia ni borra zapatas', count(*), 1) from zapata_corrida_zona where cota_desplante_m = -1.2;
select pg_temp.esperar('Costos no borró ninguna', count(*), 2) from zapata_corrida_zona;

-- 3 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve las zapatas de Alfa', count(*), 0) from zapata_corrida_zona;
update zapata_corrida_zona set cota_desplante_m = -9;
delete from zapata_corrida_zona;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambia ni borra zapatas de Alfa', count(*), 1) from zapata_corrida_zona where cota_desplante_m = -1.2;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000005', -1);
  raise exception 'FALLA [Beta escribió una zapata a nombre de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe a nombre de Alfa]';
end $$;

-- 4 · Validaciones
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-OTRA', 'a8000000-0000-0000-0000-000000000005', -1);
  raise exception 'FALLA [un elemento que no existe]';
exception when check_violation then
  raise notice 'OK  [el elemento es ZAP-CORRIDA]';
end $$;
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m, ancho_cm) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000005', -1, 5);
  raise exception 'FALLA [un ancho fuera de rango]';
exception when check_violation then
  raise notice 'OK  [la sección va de 20 a 300 cm de ancho y de 10 a 100 de peralte]';
end $$;
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m, peralte_cm) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000005', -1, 200);
  raise exception 'FALLA [un peralte fuera de rango]';
exception when check_violation then
  raise notice 'OK  [el peralte va de 10 a 100 cm]';
end $$;
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000005', -90);
  raise exception 'FALLA [una cota fuera de rango]';
exception when check_violation then
  raise notice 'OK  [las cotas van de -30 a 100 m]';
end $$;
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m, holgura_zanja_cm) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000005', -1, 500);
  raise exception 'FALLA [una holgura fuera de rango]';
exception when check_violation then
  raise notice 'OK  [la holgura va de 0 a 100 cm]';
end $$;
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m, varilla_transversal) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000005', -1, 9);
  raise exception 'FALLA [una varilla fuera de rango]';
exception when check_violation then
  raise notice 'OK  [las varillas son del 3 al 6]';
end $$;
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m, separacion_longitudinal_cm) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000005', -1, 1);
  raise exception 'FALLA [una separación fuera de rango]';
exception when check_violation then
  raise notice 'OK  [las separaciones van de 5 a 60 cm]';
end $$;
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m, recubrimiento_cm) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000005', -1, 40);
  raise exception 'FALLA [un recubrimiento fuera de rango]';
exception when check_violation then
  raise notice 'OK  [el recubrimiento va de 2 a 15 cm]';
end $$;
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000003', -1);
  raise exception 'FALLA [la misma línea dos veces]';
exception when unique_violation then
  raise notice 'OK  [una línea mide una sola zapata corrida]';
end $$;

-- 5 · Una línea sirve a un solo cimiento (en los dos sentidos)
insert into cimiento_zona (id, org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m) values
  ('b1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'CIM-01010', 'a8000000-0000-0000-0000-000000000005', -0.5);
do $$
begin
  insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'ZAP-CORRIDA', 'a8000000-0000-0000-0000-000000000005', -1);
  raise exception 'FALLA [una zapata sobre la línea de un muro de cimentación]';
exception when unique_violation then
  raise notice 'OK  [una línea con muro de cimentación no admite zapata corrida]';
end $$;
do $$
begin
  insert into cimiento_zona (org_id, zona_id, elemento_clave, trazo_id, cota_desplante_m) values ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'CIM-01010', 'a8000000-0000-0000-0000-000000000003', -1);
  raise exception 'FALLA [un muro de cimentación sobre la línea de una zapata corrida]';
exception when unique_violation then
  raise notice 'OK  [una línea con zapata corrida no admite muro de cimentación]';
end $$;
do $$
begin
  update cimiento_zona set trazo_id = 'a8000000-0000-0000-0000-000000000003' where id = 'b1000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [mover el muro de cimentación a la línea de una zapata]';
exception when unique_violation then
  raise notice 'OK  [mover un cimiento a una línea con zapata también se rechaza]';
end $$;
delete from cimiento_zona where id = 'b1000000-0000-0000-0000-000000000001';

-- 6 · Borrar el punto, el espacio, la línea o la zona
reset role;
delete from trazo where id = 'a8000000-0000-0000-0000-000000000005';
select pg_temp.esperar('Borrar el punto de nivel deja la zapata sin punto (no se borra)', count(*), 2) from zapata_corrida_zona where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('Ninguna conserva el punto', count(*), 0) from zapata_corrida_zona where org_id = '11111111-1111-1111-1111-111111111111' and punto_nivel_id is not null;
delete from espacio where id = 'ac000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar el espacio deja la zapata sin espacio', count(*), 0) from zapata_corrida_zona where org_id = '11111111-1111-1111-1111-111111111111' and espacio_id is not null;
delete from trazo where id = 'a8000000-0000-0000-0000-000000000004';
select pg_temp.esperar('Borrar la línea se lleva su zapata', count(*), 1) from zapata_corrida_zona where org_id = '11111111-1111-1111-1111-111111111111';
delete from losa_zona where id = 'a9000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la zona deja sus elementos de zapata_corrida_zona sin zona y con su nivel: no se borran (0159)', count(*) filter (where zona_id is null and nivel_de_obra_id is not null), count(*)) from zapata_corrida_zona where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('Borrar la zona no borra los elementos de zapata_corrida_zona (0159)', (count(*) > 0)::int::bigint, 1) from zapata_corrida_zona where org_id = '11111111-1111-1111-1111-111111111111';

rollback;
