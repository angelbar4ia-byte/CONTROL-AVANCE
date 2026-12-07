-- ============================================================
-- ObraCtrl · Red de muros por nodos (migración 0165)
--
-- Lo que se prueba:
--   1. Quien traza en la obra (Control de obra, Costos) arma nodos y tramos; ambos leen lo del otro dentro de la misma organización y obra visible.
--   2. Otra organización no ve, no cambia, no borra y no escribe nodos ni tramos a nombre de la primera.
--   3. Restricciones: un tramo va entre dos nodos distintos, no se repite entre los mismos dos nodos (en cualquier sentido), los recortes no son negativos,
--      un nodo con tramos no se borra (restrict), el nodo y el trazo son de la misma hoja y versión.
--   4. Coherencia (al cerrar la transacción): el trazo de un tramo es una línea de dos vértices con grosor que va de su nodo inicial a su nodo final;
--      mover un nodo sin ajustar el tramo, o mover el trazo solo, se rechaza.
--   5. Borrar el trazo se lleva su tramo; borrar la hoja o la obra se lleva sus nodos.
--   6. `app.cantidad_conversion` resta el recorte del tramo (y un trazo que no es tramo mide como siempre).
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_red_de_muros.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'rm-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'rm-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'rm-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'rm-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'rm-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into plano (id, org_id, obra_id, nombre, archivo_url, escala_m_por_unidad, escala_referencia) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'PB', 'r2://p', 1,
   '{"punto_a":[0,0],"punto_b":[1,0],"distancia_m":"1"}'),
  ('a7000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'PA', 'r2://q', 1,
   '{"punto_a":[0,0],"punto_b":[1,0],"distancia_m":"1"}');
-- Dos muros en L: A de (0,0) a (10,0) con 0.15 de grosor y B de (10,0) a (10,8) con 0.30; y un muro suelto C (no es tramo).
insert into trazo (id, org_id, plano_id, version_plano, fuente, autor_id, geometria, grosor_m, alineacion) values
  ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 0, 10 0)', 0), 0.15, 'centro'),
  ('a8000000-0000-0000-0000-00000000000b', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(10 0, 10 8)', 0), 0.30, 'centro'),
  ('a8000000-0000-0000-0000-00000000000c', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 20, 10 20)', 0), 0.15, 'centro'),
  ('a8000000-0000-0000-0000-00000000000d', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000002', 1, 'pdf',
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

-- 1 · Quien traza arma la red
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into muro_nodo (id, org_id, plano_id, version_plano, geometria) values
  ('b1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(0 0)', 0)),
  ('b1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(10 0)', 0)),
  ('b1000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(10 8)', 0));
insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id, recorte_fin_m) values
  ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001',
   'b1000000-0000-0000-0000-000000000001', 'b1000000-0000-0000-0000-000000000002', 0.15),
  ('a8000000-0000-0000-0000-00000000000b', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001',
   'b1000000-0000-0000-0000-000000000002', 'b1000000-0000-0000-0000-000000000003', 0);
set constraints all immediate;
set constraints all deferred;
select pg_temp.esperar('Control de obra ve sus tres nodos', count(*), 3) from muro_nodo;
select pg_temp.esperar('Control de obra ve sus dos tramos', count(*), 2) from muro_tramo;

-- 6 · La cantidad: el tramo A recorta lo que dice su nodo; el muro C (que no es tramo) mide como siempre.
select pg_temp.esperar_n('El tramo recorta 0.15 de sus 10 m', (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000a', '{"modo":"largo"}'::jsonb)->>'valor')::numeric, 9.85);
select pg_temp.esperar_n('El tramo que pasa no recorta', (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000b', '{"modo":"largo"}'::jsonb)->>'valor')::numeric, 8);
select pg_temp.esperar_n('En área a eje el tramo recorta × la altura', (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000a', '{"modo":"area","mide":"eje","alt":3}'::jsonb)->>'valor')::numeric, 29.55);
select pg_temp.esperar_n('Un muro que no es tramo mide como siempre', (app.cantidad_conversion('a8000000-0000-0000-0000-00000000000c', '{"modo":"largo"}'::jsonb)->>'valor')::numeric, 10);

-- 2 · Costos (cuantifica) también la lee
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos ve los nodos', count(*), 3) from muro_nodo;
select pg_temp.esperar('Costos ve los tramos', count(*), 2) from muro_tramo;

-- 2 · Otra organización no ve, no cambia, no borra y no escribe a nombre de Alfa
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los nodos de Alfa', count(*), 0) from muro_nodo;
select pg_temp.esperar('Beta no ve los tramos de Alfa', count(*), 0) from muro_tramo;
update muro_nodo set geometria = ST_GeomFromText('POINT(99 99)', 0);
update muro_tramo set recorte_ini_m = 9;
delete from muro_tramo;
delete from muro_nodo;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambia ni borra nodos de Alfa', count(*), 3) from muro_nodo where ST_X(geometria) < 99;
select pg_temp.esperar('Beta no cambia ni borra tramos de Alfa', count(*), 2) from muro_tramo where recorte_ini_m < 9;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into muro_nodo (org_id, plano_id, version_plano, geometria) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(1 1)', 0));
  raise exception 'FALLA [Beta escribió un nodo a nombre de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe nodos a nombre de Alfa]';
end $$;
do $$
begin
  insert into muro_nodo (org_id, plano_id, version_plano, geometria) values
    ('22222222-2222-2222-2222-222222222222', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(1 1)', 0));
  raise exception 'FALLA [Beta escribió un nodo en la hoja de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe nodos en una hoja de Alfa]';
end $$;

-- 3 · Restricciones
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id) values
    ('a8000000-0000-0000-0000-00000000000c', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001',
     'b1000000-0000-0000-0000-000000000001', 'b1000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [un tramo de un nodo a sí mismo]';
exception when check_violation then
  raise notice 'OK  [un tramo va entre dos nodos distintos]';
end $$;
do $$
begin
  insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id) values
    ('a8000000-0000-0000-0000-00000000000c', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001',
     'b1000000-0000-0000-0000-000000000002', 'b1000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [dos tramos entre los mismos dos nodos]';
exception when unique_violation then
  raise notice 'OK  [no hay dos tramos entre los mismos dos nodos, en ningún sentido]';
end $$;
do $$
begin
  update muro_tramo set recorte_ini_m = -0.1 where trazo_id = 'a8000000-0000-0000-0000-00000000000a';
  raise exception 'FALLA [recorte negativo]';
exception when check_violation then
  raise notice 'OK  [el recorte no es negativo]';
end $$;
do $$
begin
  delete from muro_nodo where id = 'b1000000-0000-0000-0000-000000000002';
  raise exception 'FALLA [se borró un nodo con tramos]';
exception when foreign_key_violation then
  raise notice 'OK  [un nodo con tramos no se borra]';
end $$;
select pg_temp.esperar('El orden de trazo crece sin repetirse', count(distinct orden), 2) from muro_tramo;

-- 4 · Coherencia (se revisa al cerrar la transacción: aquí se fuerza con `set constraints ... immediate`)
do $$
begin
  update muro_nodo set geometria = ST_GeomFromText('POINT(11 0)', 0) where id = 'b1000000-0000-0000-0000-000000000002';
  set constraints all immediate;
  raise exception 'FALLA [se movió un nodo sin ajustar sus tramos]';
exception when check_violation then
  raise notice 'OK  [mover un nodo sin ajustar sus tramos se rechaza]';
end $$;
set constraints all deferred;
do $$
begin
  update trazo set geometria = ST_Translate(geometria, 1, 0) where id = 'a8000000-0000-0000-0000-00000000000a';
  set constraints all immediate;
  raise exception 'FALLA [se movió un tramo sin mover sus nodos]';
exception when check_violation then
  raise notice 'OK  [mover el tramo solo, sin sus nodos, se rechaza]';
end $$;
set constraints all deferred;
-- Mover el nodo Y ajustar sus tramos sí cierra bien.
update muro_nodo set geometria = ST_GeomFromText('POINT(12 0)', 0) where id = 'b1000000-0000-0000-0000-000000000002';
update trazo set geometria = ST_GeomFromText('LINESTRING(0 0, 12 0)', 0) where id = 'a8000000-0000-0000-0000-00000000000a';
update trazo set geometria = ST_GeomFromText('LINESTRING(12 0, 10 8)', 0) where id = 'a8000000-0000-0000-0000-00000000000b';
set constraints all immediate;
set constraints all deferred;
select pg_temp.esperar('Mover el nodo y ajustar sus dos tramos es coherente', count(*), 2) from muro_tramo where app.muro_tramo_es_coherente(trazo_id);

-- Una hoja de otra versión o un trazo de otra hoja no se mezclan con los nodos
do $$
begin
  insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id) values
    ('a8000000-0000-0000-0000-00000000000d', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000002',
     'b1000000-0000-0000-0000-000000000001', 'b1000000-0000-0000-0000-000000000003');
  set constraints all immediate;
  raise exception 'FALLA [un tramo de una hoja con nodos de otra]';
exception when check_violation then
  raise notice 'OK  [un tramo y sus nodos son de la misma hoja]';
end $$;
set constraints all deferred;

-- 5 · Borrar el trazo se lleva su tramo; borrar la hoja o la obra se lleva sus nodos
delete from trazo where id = 'a8000000-0000-0000-0000-00000000000b';
select pg_temp.esperar('Borrar el trazo se lleva su tramo', count(*), 1) from muro_tramo;
select pg_temp.esperar('Los nodos sobreviven a su tramo (la aplicación borra los huérfanos)', count(*), 3) from muro_nodo;
reset role;
delete from obra where id = 'a3000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la obra se lleva sus nodos', count(*), 0) from muro_nodo;
select pg_temp.esperar('Borrar la obra se lleva sus tramos', count(*), 0) from muro_tramo;

rollback;
