-- ============================================================
-- ObraCtrl · Castillos de la red de muros (migración 0166)
--
-- Lo que se prueba:
--   1. Quien traza en la obra (Control de obra, Costos) coloca castillos y reglas; ambos leen lo del otro dentro de la misma organización y obra visible.
--   2. Otra organización no ve, no cambia, no borra y no escribe castillos ni reglas a nombre de la primera.
--   3. Restricciones: un castillo cuelga de un nodo O de un tramo a una distancia (nunca de los dos ni de ninguno); el de regla trae clave y regla, el manual no; solo uno de
--      regla se mueve o se quita; la clave de regla no se repite en la hoja; el ancho es positivo; la separación máxima tiene un mínimo.
--   4. Borrar el tramo se lleva sus castillos; borrar el nodo se lleva los suyos; borrar el tramo de cargo deja el castillo sin cargo (no lo cuenta nadie hasta recalcular).
--   5. `app.cantidad_conversion` resta el ANCHO de los castillos cargados al tramo: del largo (largo, piezas) y del área o volumen (× la altura); un castillo quitado no resta.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_castillos_de_la_red.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'cs-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'cs-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'cs-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'cs-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'cs-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into plano (id, org_id, obra_id, nombre, archivo_url, escala_m_por_unidad, escala_referencia) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'PB', 'r2://p', 1,
   '{"punto_a":[0,0],"punto_b":[1,0],"distancia_m":"1"}');
-- Un muro de 10 m (0 0 → 10 0) con dos nodos, y otro de 8 m que llega a su fin.
insert into trazo (id, org_id, plano_id, version_plano, fuente, autor_id, geometria, grosor_m, alineacion) values
  ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 0, 10 0)', 0), 0.15, 'centro'),
  ('a8000000-0000-0000-0000-00000000000b', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(10 0, 10 8)', 0), 0.15, 'centro');
insert into muro_nodo (id, org_id, plano_id, version_plano, geometria) values
  ('b1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(0 0)', 0)),
  ('b1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(10 0)', 0)),
  ('b1000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(10 8)', 0));
insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id, recorte_fin_m) values
  ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001',
   'b1000000-0000-0000-0000-000000000001', 'b1000000-0000-0000-0000-000000000002', 0.075),
  ('a8000000-0000-0000-0000-00000000000b', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001',
   'b1000000-0000-0000-0000-000000000002', 'b1000000-0000-0000-0000-000000000003', 0);
set constraints all immediate;
set constraints all deferred;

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
create or replace function pg_temp.esperar_n(p_caso text, p_obtenido numeric, p_esperado numeric)
returns void language plpgsql as $$
begin
  if abs(p_obtenido - p_esperado) > 0.0001 then
    raise exception 'FALLA [%]: se esperaba %, se vio %', p_caso, p_esperado, p_obtenido;
  end if;
  raise notice 'OK  [%] -> %', p_caso, p_obtenido;
end;
$$;

set local role obractrl_api;

-- 1 · Quien traza coloca castillos y reglas
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into muro_castillo_reglas (plano_id, org_id, separacion_max_m) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 3.000);
-- De regla: dos en los nodos (la esquina se carga al tramo B, el que pasa) y uno a media pared; y uno manual a 4 m del tramo A.
insert into muro_castillo (id, org_id, plano_id, version_plano, nodo_id, cargo_tramo_id, elemento_ref, ancho_m, origen, regla, clave) values
  ('c1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1,
   'b1000000-0000-0000-0000-000000000001', 'a8000000-0000-0000-0000-00000000000a', 'K-1', 0.15, 'regla', 'extremo', 'nodo:b1000000-0000-0000-0000-000000000001'),
  ('c1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1,
   'b1000000-0000-0000-0000-000000000002', 'a8000000-0000-0000-0000-00000000000b', 'K-1', 0.15, 'regla', 'esquina', 'nodo:b1000000-0000-0000-0000-000000000002');
insert into muro_castillo (id, org_id, plano_id, version_plano, tramo_id, distancia_m, cargo_tramo_id, elemento_ref, ancho_m, origen, regla, clave) values
  ('c1000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1,
   'a8000000-0000-0000-0000-00000000000a', 5.000, 'a8000000-0000-0000-0000-00000000000a', 'K-1', 0.15, 'regla', 'separacion', 'sep:a8000000-0000-0000-0000-00000000000a:1');
insert into muro_castillo (id, org_id, plano_id, version_plano, tramo_id, distancia_m, cargo_tramo_id, elemento_ref, ancho_m, origen) values
  ('c1000000-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1,
   'a8000000-0000-0000-0000-00000000000a', 4.000, 'a8000000-0000-0000-0000-00000000000a', 'K-9', 0.20, 'manual');
select pg_temp.esperar('Control de obra ve sus cuatro castillos', count(*), 4) from muro_castillo;
select pg_temp.esperar('Control de obra ve las reglas de su hoja', count(*), 1) from muro_castillo_reglas;

-- 5 · La cantidad: el tramo A lleva tres castillos cargados (0.15 + 0.15 + 0.20 = 0.50 m); el B, uno (0.15).
select pg_temp.esperar_n('Largo: 10 − recorte 0.075 − castillos 0.50', (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000a', '{"modo":"largo"}'::jsonb)->>'valor')::numeric, 9.425);
select pg_temp.esperar_n('Largo del tramo que pasa: 8 − 0.15', (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000b', '{"modo":"largo"}'::jsonb)->>'valor')::numeric, 7.85);
select pg_temp.esperar_n('Área a eje: (9.925 − 0.50) × 3', (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000a', '{"modo":"area","mide":"eje","alt":3}'::jsonb)->>'valor')::numeric, 28.275);
select pg_temp.esperar_n('Área a dos caras: (largo de cada cara × 3 − 0.50 × 3 × 2 caras)', (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000a', '{"modo":"area","mide":"cara2","alt":3}'::jsonb)->>'valor')::numeric,
  (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000a', '{"modo":"area","mide":"cara2","alt":3}'::jsonb)->>'base')::numeric * 3 - 0.50 * 3 * 2);
select pg_temp.esperar_n('Volumen: (9.925 × 3 − 0.50 × 3) × 0.15', (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000a', '{"modo":"vol","alt":3,"gro":0.15}'::jsonb)->>'valor')::numeric, 4.24125);
-- En tramos lógicos de altura el castillo cae donde está su centro (a 4 m y a 5 m: ambos en el segundo tramo, de 3 a 10 m, de 2.60 m).
select pg_temp.esperar_n('Por tramos de altura: cada castillo resta en SU tramo',
  (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000a',
    '{"modo":"area","mide":"eje","tramos":[{"desde_m":0,"hasta_m":3,"alt":3.0},{"desde_m":3,"hasta_m":10,"alt":2.6}]}'::jsonb)->>'valor')::numeric,
  -- lutil 9.925: 3/10 × 9.925 × 3.0 + 7/10 × 9.925 × 2.6 = 8.9325 + 18.0635 = 26.996 ; − 0.15 (en el nodo, a 0 m) × 3.0 − (0.15 + 0.20) (a 5 m y a 4 m) × 2.6
  26.996 - 0.15 * 3.0 - 0.35 * 2.6);
-- Un castillo quitado no resta.
update muro_castillo set suprimido = true where id = 'c1000000-0000-0000-0000-000000000003';
select pg_temp.esperar_n('Un castillo quitado no resta', (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000a', '{"modo":"largo"}'::jsonb)->>'valor')::numeric, 9.575);
update muro_castillo set suprimido = false where id = 'c1000000-0000-0000-0000-000000000003';
-- Un muro sin castillos mide como siempre.
update muro_castillo set cargo_tramo_id = null;
select pg_temp.esperar_n('Sin castillos cargados mide como siempre', (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000a', '{"modo":"largo"}'::jsonb)->>'valor')::numeric, 9.925);
update muro_castillo set cargo_tramo_id = 'a8000000-0000-0000-0000-00000000000a' where id in ('c1000000-0000-0000-0000-000000000001', 'c1000000-0000-0000-0000-000000000003', 'c1000000-0000-0000-0000-000000000004');
update muro_castillo set cargo_tramo_id = 'a8000000-0000-0000-0000-00000000000b' where id = 'c1000000-0000-0000-0000-000000000002';

-- 2 · Costos también lo lee
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos ve los castillos', count(*), 4) from muro_castillo;
select pg_temp.esperar('Costos ve las reglas', count(*), 1) from muro_castillo_reglas;

-- 2 · Otra organización no ve, no cambia, no borra y no escribe a nombre de Alfa
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los castillos de Alfa', count(*), 0) from muro_castillo;
select pg_temp.esperar('Beta no ve las reglas de Alfa', count(*), 0) from muro_castillo_reglas;
update muro_castillo set ancho_m = 9;
update muro_castillo_reglas set jambas = true;
delete from muro_castillo;
delete from muro_castillo_reglas;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambia ni borra castillos de Alfa', count(*), 4) from muro_castillo where ancho_m < 9;
select pg_temp.esperar('Beta no cambia ni borra reglas de Alfa', count(*), 1) from muro_castillo_reglas where not jambas;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into muro_castillo (org_id, plano_id, version_plano, nodo_id, elemento_ref, ancho_m, origen) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000001', 'K-1', 0.15, 'manual');
  raise exception 'FALLA [Beta escribió un castillo a nombre de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe castillos a nombre de Alfa]';
end $$;
do $$
begin
  insert into muro_castillo (org_id, plano_id, version_plano, nodo_id, elemento_ref, ancho_m, origen) values
    ('22222222-2222-2222-2222-222222222222', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000001', 'K-1', 0.15, 'manual');
  raise exception 'FALLA [Beta escribió un castillo en la hoja de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe castillos en una hoja de Alfa]';
end $$;
do $$
begin
  insert into muro_castillo_reglas (plano_id, org_id) values ('a7000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222');
  raise exception 'FALLA [Beta escribió reglas en la hoja de Alfa]';
exception when insufficient_privilege or unique_violation then
  raise notice 'OK  [Beta no escribe reglas en una hoja de Alfa]';
end $$;

-- 3 · Restricciones
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into muro_castillo (org_id, plano_id, version_plano, nodo_id, tramo_id, distancia_m, elemento_ref, ancho_m, origen) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000001',
     'a8000000-0000-0000-0000-00000000000a', 1, 'K-1', 0.15, 'manual');
  raise exception 'FALLA [un castillo de un nodo y de un tramo a la vez]';
exception when check_violation then
  raise notice 'OK  [un castillo cuelga de un nodo o de un tramo, no de los dos]';
end $$;
do $$
begin
  insert into muro_castillo (org_id, plano_id, version_plano, elemento_ref, ancho_m, origen) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'K-1', 0.15, 'manual');
  raise exception 'FALLA [un castillo sin dónde]';
exception when check_violation then
  raise notice 'OK  [un castillo cuelga de algo]';
end $$;
do $$
begin
  insert into muro_castillo (org_id, plano_id, version_plano, tramo_id, elemento_ref, ancho_m, origen) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'a8000000-0000-0000-0000-00000000000a', 'K-1', 0.15, 'manual');
  raise exception 'FALLA [un castillo de tramo sin distancia]';
exception when check_violation then
  raise notice 'OK  [un castillo de tramo lleva su distancia]';
end $$;
do $$
begin
  insert into muro_castillo (org_id, plano_id, version_plano, nodo_id, elemento_ref, ancho_m, origen) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000001', 'K-1', 0, 'manual');
  raise exception 'FALLA [ancho cero]';
exception when check_violation then
  raise notice 'OK  [el ancho es positivo]';
end $$;
do $$
begin
  insert into muro_castillo (org_id, plano_id, version_plano, nodo_id, elemento_ref, ancho_m, origen, clave) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000001', 'K-1', 0.15, 'manual', 'x');
  raise exception 'FALLA [un manual con clave]';
exception when check_violation then
  raise notice 'OK  [un castillo manual no trae clave de regla]';
end $$;
do $$
begin
  insert into muro_castillo (org_id, plano_id, version_plano, nodo_id, elemento_ref, ancho_m, origen) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000001', 'K-1', 0.15, 'regla');
  raise exception 'FALLA [uno de regla sin clave]';
exception when check_violation then
  raise notice 'OK  [uno de regla trae clave y regla]';
end $$;
do $$
begin
  update muro_castillo set suprimido = true where id = 'c1000000-0000-0000-0000-000000000004';
  raise exception 'FALLA [se quitó uno manual]';
exception when check_violation then
  raise notice 'OK  [solo uno de regla se quita o se mueve: el manual se borra]';
end $$;
do $$
begin
  insert into muro_castillo (org_id, plano_id, version_plano, nodo_id, elemento_ref, ancho_m, origen, regla, clave) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000003', 'K-1', 0.15, 'regla', 'extremo',
     'nodo:b1000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [clave repetida]';
exception when unique_violation then
  raise notice 'OK  [la clave de regla no se repite en la hoja]';
end $$;
do $$
begin
  update muro_castillo_reglas set separacion_max_m = 0.1;
  raise exception 'FALLA [separación menor al mínimo]';
exception when check_violation then
  raise notice 'OK  [la separación máxima tiene un mínimo de 0.30 m]';
end $$;
do $$
begin
  insert into muro_castillo (org_id, plano_id, version_plano, nodo_id, elemento_ref, ancho_m, origen, regla, clave) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000003', 'K-1', 0.15, 'regla', 'invento', 'otra');
  raise exception 'FALLA [regla inventada]';
exception when check_violation then
  raise notice 'OK  [la regla es una de las conocidas]';
end $$;

-- 4 · Borrar el tramo se lleva sus castillos; borrar el nodo, los suyos; borrar el tramo de cargo deja el castillo sin cargo
reset role;
delete from trazo where id = 'a8000000-0000-0000-0000-00000000000b';
select pg_temp.esperar('Borrar el tramo B no borra los castillos de nodo', count(*), 4) from muro_castillo;
select pg_temp.esperar('Un castillo cuyo tramo de cargo se borró queda sin cargo', count(*), 1) from muro_castillo where id = 'c1000000-0000-0000-0000-000000000002' and cargo_tramo_id is null;
delete from trazo where id = 'a8000000-0000-0000-0000-00000000000a';
select pg_temp.esperar('Borrar el tramo se lleva sus castillos colgados de él', count(*), 2) from muro_castillo;
select pg_temp.esperar('Los castillos de nodo se quedan hasta que la aplicación borra el nodo', count(*), 2) from muro_castillo where nodo_id is not null;
delete from muro_nodo where id = 'b1000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Borrar el nodo se lleva su castillo', count(*), 1) from muro_castillo;
delete from obra where id = 'a3000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la obra se lleva sus castillos', count(*), 0) from muro_castillo;
select pg_temp.esperar('Borrar la obra se lleva sus reglas', count(*), 0) from muro_castillo_reglas;

rollback;
