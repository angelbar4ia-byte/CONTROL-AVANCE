-- ============================================================
-- ObraCtrl · Los muros de concreto de las zonas de losa (migración 0151)
--
-- Lo que se prueba:
--   1. Control de obra agrega muros de concreto a SU zona (espesor, parrilla, espacio) y los cambia.
--   2. Costos los lee pero no escribe, ni cambia, ni borra ninguno.
--   3. Otra organización no los ve, no los cambia y no escribe uno a nombre de la primera.
--   4. Se validan el elemento, el espesor, las parrillas, las varillas y las separaciones; una línea mide un solo muro de concreto.
--   5. Borrar el espacio no borra el muro; borrar la línea se lleva su muro; borrar la zona los deja sin zona (no los borra).
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_muro_de_concreto_zona.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'mc-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'mc-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'mc-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'mc-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'mc-ctrl@beta.mx', 'control_obra');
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
  ('ac000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Muro norte', 'otro');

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


-- 1 · Los muros de concreto de la zona
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into muro_concreto_zona (id, org_id, zona_id, elemento_clave, trazo_id) values
  ('af000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'MUR-CONCRETO', 'a8000000-0000-0000-0000-000000000003');
insert into muro_concreto_zona (id, org_id, zona_id, elemento_clave, trazo_id, espesor_cm, parrillas, varilla_vertical, separacion_vertical_cm, varilla_horizontal, separacion_horizontal_cm, espacio_id) values
  ('af000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'MUR-CONCRETO', 'a8000000-0000-0000-0000-000000000004',
   20, 2, 4, 25, 3, 15, 'ac000000-0000-0000-0000-000000000001');
select pg_temp.esperar('Control de obra ve sus muros de concreto', count(*), 2) from muro_concreto_zona;
select pg_temp.esperar('Los parámetros nacen con su omisión', count(*), 1) from muro_concreto_zona
  where id = 'af000000-0000-0000-0000-000000000001' and espesor_cm = 12 and parrillas = 1 and varilla_vertical = 3 and separacion_vertical_cm = 20 and varilla_horizontal = 3 and separacion_horizontal_cm = 20;
update muro_concreto_zona set espesor_cm = 15 where id = 'af000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Control de obra cambia el espesor', count(*), 1) from muro_concreto_zona where espesor_cm = 15;

-- 2 · Costos lee pero no escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos ve los muros de concreto', count(*), 2) from muro_concreto_zona;
do $$
begin
  insert into muro_concreto_zona (org_id, zona_id, elemento_clave, trazo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'MUR-CONCRETO', 'a8000000-0000-0000-0000-000000000005');
  raise exception 'FALLA [Costos agregó un muro de concreto]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no agrega muros de concreto]';
end $$;
update muro_concreto_zona set espesor_cm = 99;
delete from muro_concreto_zona;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Costos no cambia ni borra muros de concreto', count(*), 1) from muro_concreto_zona where espesor_cm = 15;
select pg_temp.esperar('Costos no borró ninguno', count(*), 2) from muro_concreto_zona;

-- 3 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los muros de Alfa', count(*), 0) from muro_concreto_zona;
update muro_concreto_zona set espesor_cm = 99;
delete from muro_concreto_zona;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambia ni borra muros de Alfa', count(*), 1) from muro_concreto_zona where espesor_cm = 15;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into muro_concreto_zona (org_id, zona_id, elemento_clave, trazo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'MUR-CONCRETO', 'a8000000-0000-0000-0000-000000000005');
  raise exception 'FALLA [Beta escribió un muro a nombre de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe a nombre de Alfa]';
end $$;

-- 4 · Validaciones
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into muro_concreto_zona (org_id, zona_id, elemento_clave, trazo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'MUR-OTRO', 'a8000000-0000-0000-0000-000000000005');
  raise exception 'FALLA [un elemento que no existe]';
exception when check_violation then
  raise notice 'OK  [el elemento es MUR-CONCRETO]';
end $$;
do $$
begin
  insert into muro_concreto_zona (org_id, zona_id, elemento_clave, trazo_id, espesor_cm) values
    ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'MUR-CONCRETO', 'a8000000-0000-0000-0000-000000000005', 3);
  raise exception 'FALLA [espesor fuera de rango]';
exception when check_violation then
  raise notice 'OK  [el espesor va de 8 a 100 cm]';
end $$;
do $$
begin
  insert into muro_concreto_zona (org_id, zona_id, elemento_clave, trazo_id, parrillas) values
    ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'MUR-CONCRETO', 'a8000000-0000-0000-0000-000000000005', 3);
  raise exception 'FALLA [parrillas fuera de rango]';
exception when check_violation then
  raise notice 'OK  [las parrillas son 1 o 2]';
end $$;
do $$
begin
  insert into muro_concreto_zona (org_id, zona_id, elemento_clave, trazo_id, varilla_vertical) values
    ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'MUR-CONCRETO', 'a8000000-0000-0000-0000-000000000005', 9);
  raise exception 'FALLA [varilla fuera de rango]';
exception when check_violation then
  raise notice 'OK  [las varillas son del 3 al 6]';
end $$;
do $$
begin
  insert into muro_concreto_zona (org_id, zona_id, elemento_clave, trazo_id, separacion_horizontal_cm) values
    ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'MUR-CONCRETO', 'a8000000-0000-0000-0000-000000000005', 1);
  raise exception 'FALLA [separación fuera de rango]';
exception when check_violation then
  raise notice 'OK  [las separaciones van de 5 a 60 cm]';
end $$;
do $$
begin
  insert into muro_concreto_zona (org_id, zona_id, elemento_clave, trazo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a9000000-0000-0000-0000-000000000001', 'MUR-CONCRETO', 'a8000000-0000-0000-0000-000000000003');
  raise exception 'FALLA [la misma línea dos veces]';
exception when unique_violation then
  raise notice 'OK  [una línea mide un solo muro de concreto]';
end $$;

-- 5 · Borrar el espacio, la línea o la zona
reset role;
delete from espacio where id = 'ac000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar el espacio deja el muro sin espacio (no se borra)', count(*), 2) from muro_concreto_zona where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('Ninguno conserva el espacio', count(*), 0) from muro_concreto_zona where org_id = '11111111-1111-1111-1111-111111111111' and espacio_id is not null;
delete from trazo where id = 'a8000000-0000-0000-0000-000000000004';
select pg_temp.esperar('Borrar la línea se lleva su muro', count(*), 1) from muro_concreto_zona where org_id = '11111111-1111-1111-1111-111111111111';
delete from losa_zona where id = 'a9000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la zona deja sus elementos de muro_concreto_zona sin zona y con su nivel: no se borran (0159)', count(*) filter (where zona_id is null and nivel_de_obra_id is not null), count(*)) from muro_concreto_zona where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('Borrar la zona no borra los elementos de muro_concreto_zona (0159)', (count(*) > 0)::int::bigint, 1) from muro_concreto_zona where org_id = '11111111-1111-1111-1111-111111111111';

rollback;
