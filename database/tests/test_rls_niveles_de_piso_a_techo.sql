-- ============================================================
-- ObraCtrl · Niveles por altura de piso a techo (migración 0214)
--
-- Lo que se prueba:
--   1. Control de obra da de alta un nivel (zona de losa) SIN hoja, le pone su arranque y su partida, y elige un nivel al trazar un muro.
--   2. Costos lee los niveles pero no los crea, cambia ni borra.
--   3. Otra organización no los ve ni los cambia.
--   4. Candados: el arranque es de la misma obra y de una planta de abajo (no de la misma ni de arriba); la partida es del prototipo de la obra; el nivel elegido al trazar es
--      de la misma planta que la hoja del muro.
--   5. Borrar el nivel donde arranca otro lo deja sin arranque; borrar la partida deja el nivel sin partida; los elementos de losa siguen la RLS por la obra del nivel.
--   6. La hoja que cambia de planta suelta el nivel elegido de sus muros.
--   7. El número de planta (app.numero_de_planta) es de cada obra.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_niveles_de_piso_a_techo.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'nl-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'nl-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'nl-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'nl-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'nl-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into prototipo (id, org_id, proyecto_id, clave, nombre) values
  ('a4000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'PR1', 'Prototipo uno'),
  ('a4000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'PR2', 'Prototipo dos');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba, prototipo_id) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true, 'a4000000-0000-0000-0000-000000000001'),
  ('a3000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F2', 'aaaaaaaa-0000-0000-0000-000000000001', true, 'a4000000-0000-0000-0000-000000000002');
insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre) values
  ('a5000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'agrupador', 'LOSA CIMENTACIÓN'),
  ('a5000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000002', 'agrupador', 'Rama de otro prototipo');
insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values
  ('a6000000-0000-0000-0000-000000000000', '11111111-1111-1111-1111-111111111111', 'CIM', 'Cimentación', 1, 0),
  ('a6000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'PB', 'Planta baja', 2, 1),
  ('a6000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'PA', 'Planta alta', 3, 2);
-- Las plantas (nivel de obra): cimentación, planta baja y planta alta de la obra uno; planta baja de la obra dos.
insert into nivel_de_obra (id, org_id, obra_id, nivel_id, tipo) values
  ('a7100000-0000-0000-0000-000000000000', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000000', 'cimentacion'),
  ('a7100000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000001', 'planta'),
  ('a7100000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000002', 'planta'),
  ('a7100000-0000-0000-0000-000000000009', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000001', 'planta');
insert into plano (id, org_id, obra_id, nombre, archivo_url, nivel_de_obra_id) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Planta baja', 'r2://p', 'a7100000-0000-0000-0000-000000000001'),
  ('a7000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Planta alta', 'r2://q', 'a7100000-0000-0000-0000-000000000002');
insert into trazo (id, org_id, plano_id, version_plano, fuente, autor_id, geometria, grosor_m, alineacion) values
  ('a8000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 0, 4 0)', 0), 0.15, 'centro');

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

-- 1 · Control de obra da de alta el nivel 0 (cimentación) y el 1 (planta baja) sin hoja, y el 3 (planta alta) sobre el 1, con su partida
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into losa_zona (id, org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m, uso_de_losa, nodo_id) values
  ('a9000000-0000-0000-0000-000000000000', '11111111-1111-1111-1111-111111111111', null, 'a7100000-0000-0000-0000-000000000000', 'Cimentación', null, 0.20, 'cimentacion', 'a5000000-0000-0000-0000-000000000001');
insert into losa_zona (id, org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m, arranca_en_id) values
  ('a9000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', null, 'a7100000-0000-0000-0000-000000000001', 'PB 3.00', 3.00, 0.25, 'a9000000-0000-0000-0000-000000000000');
select pg_temp.esperar('Control de obra da de alta niveles sin hoja', count(*), 2) from losa_zona where plano_id is null;
update losa_zona set plano_id = 'a7000000-0000-0000-0000-000000000001' where id = 'a9000000-0000-0000-0000-000000000001';
select pg_temp.esperar('El nivel recibe su hoja después', count(*), 1) from losa_zona where plano_id is not null;
insert into losa_zona (id, org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m, arranca_en_id) values
  ('a9000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000002', 'a7100000-0000-0000-0000-000000000002', 'PA 3.00', 3.00, 0.12, 'a9000000-0000-0000-0000-000000000001');
select pg_temp.esperar('El arranque queda en el nivel de abajo', count(*), 1) from losa_zona where arranca_en_id = 'a9000000-0000-0000-0000-000000000001';
update trazo set nivel_piso_techo_id = 'a9000000-0000-0000-0000-000000000001' where id = 'a8000000-0000-0000-0000-000000000001';
select pg_temp.esperar('El muro elige su nivel al trazar', count(*), 1) from trazo where nivel_piso_techo_id = 'a9000000-0000-0000-0000-000000000001';

-- 2 · Costos lee pero no escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos ve los niveles', count(*), 3) from losa_zona;
do $$
begin
  insert into losa_zona (org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m) values
    ('11111111-1111-1111-1111-111111111111', null, 'a7100000-0000-0000-0000-000000000001', 'De Costos', 4.20, 0.12);
  raise exception 'FALLA [Costos creó un nivel]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no crea niveles]';
end $$;
update losa_zona set altura_libre_m = 9, nodo_id = null;
delete from losa_zona;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Costos no cambia ni borra niveles', count(*), 1) from losa_zona where nodo_id = 'a5000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Costos no cambia las alturas', count(*), 2) from losa_zona where altura_libre_m = 3.00;

-- 3 · Otra organización no los ve ni los cambia
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los niveles de Alfa', count(*), 0) from losa_zona;
update losa_zona set nombre = 'x';
delete from losa_zona;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambia ni borra niveles de Alfa', count(*), 3) from losa_zona where nombre <> 'x';

-- 4 · Candados
do $$
begin
  update losa_zona set arranca_en_id = 'a9000000-0000-0000-0000-000000000003' where id = 'a9000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [un nivel arrancó sobre uno de arriba]';
exception when check_violation then
  raise notice 'OK  [no arranca sobre un nivel de una planta de arriba]';
end $$;
do $$
begin
  insert into losa_zona (org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m, arranca_en_id) values
    ('11111111-1111-1111-1111-111111111111', null, 'a7100000-0000-0000-0000-000000000001', 'PB 4.20', 4.20, 0.25, 'a9000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [un nivel arrancó sobre uno de su misma planta]';
exception when check_violation then
  raise notice 'OK  [no arranca sobre un nivel de su misma planta]';
end $$;
do $$
begin
  update losa_zona set arranca_en_id = 'a9000000-0000-0000-0000-000000000003' where id = 'a9000000-0000-0000-0000-000000000003';
  raise exception 'FALLA [un nivel arrancó sobre sí mismo]';
exception when check_violation then
  raise notice 'OK  [no arranca sobre sí mismo]';
end $$;
do $$
begin
  update losa_zona set nodo_id = 'a5000000-0000-0000-0000-000000000002' where id = 'a9000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [una partida de otro prototipo]';
exception when check_violation then
  raise notice 'OK  [la partida es del prototipo de la obra]';
end $$;
do $$
begin
  update trazo set nivel_piso_techo_id = 'a9000000-0000-0000-0000-000000000003' where id = 'a8000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [un nivel de otra planta en el muro]';
exception when check_violation then
  raise notice 'OK  [el nivel elegido es de la planta de la hoja]';
end $$;
do $$
begin
  update losa_zona set plano_id = 'a7000000-0000-0000-0000-000000000002' where id = 'a9000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [la hoja de otra planta]';
exception when check_violation then
  raise notice 'OK  [la hoja del nivel es de su planta]';
end $$;

-- 5 · Borrar el nivel de abajo suelta el arranque; borrar la partida suelta la partida
delete from losa_zona where id = 'a9000000-0000-0000-0000-000000000001';
select pg_temp.esperar('El nivel de arriba queda sin arranque', count(*), 1) from losa_zona where id = 'a9000000-0000-0000-0000-000000000003' and arranca_en_id is null;
select pg_temp.esperar('El muro queda sin nivel elegido', count(*), 1) from trazo where id = 'a8000000-0000-0000-0000-000000000001' and nivel_piso_techo_id is null;
reset role;
delete from prototipo_nodo where id = 'a5000000-0000-0000-0000-000000000001';
select pg_temp.esperar('La cimentación queda sin partida', count(*), 1) from losa_zona where id = 'a9000000-0000-0000-0000-000000000000' and nodo_id is null;

-- 6 · La hoja que cambia de planta suelta el nivel de sus muros
insert into losa_zona (id, org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m) values
  ('a9000000-0000-0000-0000-000000000010', '11111111-1111-1111-1111-111111111111', null, 'a7100000-0000-0000-0000-000000000001', 'PB 4.20', 4.20, 0.25);
update trazo set nivel_piso_techo_id = 'a9000000-0000-0000-0000-000000000010' where id = 'a8000000-0000-0000-0000-000000000001';
select pg_temp.esperar('El muro tiene su nivel elegido', count(*), 1) from trazo where id = 'a8000000-0000-0000-0000-000000000001' and nivel_piso_techo_id is not null;
update plano set nombre = 'Planta baja (renombrada)' where id = 'a7000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Renombrar la hoja no suelta el nivel', count(*), 1) from trazo where id = 'a8000000-0000-0000-0000-000000000001' and nivel_piso_techo_id is not null;
update plano set nivel_de_obra_id = 'a7100000-0000-0000-0000-000000000002' where id = 'a7000000-0000-0000-0000-000000000001';
select pg_temp.esperar('La hoja pasó a otra planta: el muro suelta el nivel', count(*), 1) from trazo where id = 'a8000000-0000-0000-0000-000000000001' and nivel_piso_techo_id is null;

-- 7 · El número de planta es de cada obra: una azotea compartida del catálogo no cambia de número en la otra obra
insert into nivel (id, org_id, clave, descripcion, orden) values
  ('a6000000-0000-0000-0000-000000000011', '11111111-1111-1111-1111-111111111111', 'NIV-00011', 'PLANTA DOS', 21),
  ('a6000000-0000-0000-0000-000000000012', '11111111-1111-1111-1111-111111111111', 'NIV-00012', 'PLANTA TRES', 22),
  ('a6000000-0000-0000-0000-000000000013', '11111111-1111-1111-1111-111111111111', 'NIV-00013', 'AZOTEA', 23);
insert into nivel_de_obra (id, org_id, obra_id, nivel_id, tipo) values
  ('a7100000-0000-0000-0000-000000000011', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000011', 'planta'),
  ('a7100000-0000-0000-0000-000000000012', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000012', 'planta'),
  ('a7100000-0000-0000-0000-000000000013', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000013', 'azotea'),
  ('a7100000-0000-0000-0000-000000000023', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000013', 'azotea');
select pg_temp.esperar('La cimentación es 0 sin que el catálogo lo diga', app.numero_de_planta('a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000000'), 0);
select pg_temp.esperar('La planta con número del catálogo lo conserva', app.numero_de_planta('a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000001'), 1);
select pg_temp.esperar('La planta sin número va por su lugar en la obra', app.numero_de_planta('a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000012'), 3);
select pg_temp.esperar('La azotea de la obra de tres plantas es la 4', app.numero_de_planta('a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000013'), 4);
select pg_temp.esperar('La misma azotea del catálogo en la obra de dos plantas es la 3', app.numero_de_planta('a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000013'), 3);

rollback;
