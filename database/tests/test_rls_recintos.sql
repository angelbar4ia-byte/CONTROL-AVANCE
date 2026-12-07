-- ============================================================
-- ObraCtrl · Recintos y línea divisoria (migración 0167)
-- Se prueba: 1) quien traza lee y escribe líneas divisorias; 2) otra organización no las ve, no las cambia ni escribe a nombre de la primera;
-- 3) solo Control de obra escribe subzonas y otros roles las leen; 4) `app.espacio_fijar_recinto` recalcula un espacio `red` sin ser Control de obra y no toca
-- espacios de otra organización ni los `manual`; 5) la divisoria sigue al nodo que se mueve; 6) un espacio borrado suelta las caras.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_recintos.sql
-- ============================================================
\set ON_ERROR_STOP on
\set QUIET on
begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'rc-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'rc-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'rc-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'rc-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'rc-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into plano (id, org_id, obra_id, nombre, archivo_url, escala_m_por_unidad, escala_referencia) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'PB', 'r2://p', 1,
   '{"punto_a":[0,0],"punto_b":[1,0],"distancia_m":"1"}');
insert into muro_nodo (id, org_id, plano_id, version_plano, geometria) values
  ('b1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(0 0)', 0));
insert into espacio (id, org_id, obra_id, nombre, tipo, contorno_origen, plano_id, version_plano, firma_recinto) values
  ('e1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Sala', 'sala', 'red',
   'a7000000-0000-0000-0000-000000000001', 1, 'abc'),
  ('e1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Manual', 'otro', 'manual', null, null, null);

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

-- 1 · Costos (traza) escribe una divisoria enganchada al nodo; Control de obra la lee
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
insert into linea_divisoria (id, org_id, plano_id, version_plano, geometria, nodo_ini_id) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1,
   ST_GeomFromText('LINESTRING(0 0, 5 0)', 0), 'b1000000-0000-0000-0000-000000000001');
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Control de obra ve la divisoria', count(*), 1) from linea_divisoria;

-- 5 · La divisoria sigue al nodo
update muro_nodo set geometria = ST_GeomFromText('POINT(1 1)', 0) where id = 'b1000000-0000-0000-0000-000000000001';
select pg_temp.esperar('La divisoria sigue al nodo movido', count(*), 1) from linea_divisoria where ST_Equals(ST_StartPoint(geometria), ST_GeomFromText('POINT(1 1)', 0));

-- 2 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve las divisorias de Alfa', count(*), 0) from linea_divisoria;
delete from linea_divisoria;
update linea_divisoria set geometria = ST_GeomFromText('LINESTRING(9 9, 8 8)', 0);
do $$
begin
  insert into linea_divisoria (org_id, plano_id, version_plano, geometria) values
    ('22222222-2222-2222-2222-222222222222', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('LINESTRING(0 0, 1 1)', 0));
  raise exception 'FALLA [Beta escribió una divisoria en la hoja de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe divisorias en una hoja de Alfa]';
end $$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no borra ni cambia las divisorias de Alfa', count(*), 1) from linea_divisoria where ST_X(ST_EndPoint(geometria)) = 5;

-- 4 · Recalcular un espacio `red` sin ser Control de obra; no toca el manual ni el de otra organización
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos recalcula el contorno de un espacio red', case when app.espacio_fijar_recinto('e1000000-0000-0000-0000-000000000001',
  'POLYGON((0 0, 4 0, 4 3, 0 3, 0 0))', 'POLYGON((0.075 0.075, 3.925 0.075, 3.925 2.925, 0.075 2.925, 0.075 0.075))', 'POINT(2 1.5)', 12, 10.97, 'xyz', true) then 1 else 0 end, 1);
select pg_temp.esperar('No toca un espacio manual', case when app.espacio_fijar_recinto('e1000000-0000-0000-0000-000000000002', null, null, null, 1, 1, null, true) then 1 else 0 end, 0);
select pg_temp.esperar('El espacio quedó con su área a paño', count(*), 1) from espacio where id = 'e1000000-0000-0000-0000-000000000001' and area_m2 = 10.97 and firma_recinto = 'xyz';
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no recalcula un espacio de Alfa', case when app.espacio_fijar_recinto('e1000000-0000-0000-0000-000000000001', null, null, null, 1, 1, 'mal', true) then 1 else 0 end, 0);

-- 3 · Subzonas: solo Control de obra escribe; Costos lee; Beta no ve
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into espacio_subzona (org_id, obra_id, espacio_id, nombre, geometria, area_m2) values
  ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'e1000000-0000-0000-0000-000000000001', 'Charola',
   ST_GeomFromText('POLYGON((1 1, 2 1, 2 2, 1 2, 1 1))', 0), 1);
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos lee las subzonas', count(*), 1) from espacio_subzona;
do $$
begin
  insert into espacio_subzona (org_id, obra_id, espacio_id, nombre, geometria, area_m2) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'e1000000-0000-0000-0000-000000000001', 'Otra',
     ST_GeomFromText('POLYGON((1 1, 2 1, 2 2, 1 2, 1 1))', 0), 1);
  raise exception 'FALLA [Costos escribió una subzona]';
exception when insufficient_privilege then
  raise notice 'OK  [solo Control de obra escribe subzonas]';
end $$;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve las subzonas de Alfa', count(*), 0) from espacio_subzona;

-- 6 · Borrar el espacio suelta las caras y se lleva sus subzonas
reset role;
insert into trazo (id, org_id, plano_id, version_plano, fuente, autor_id, geometria, grosor_m, alineacion) values
  ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(1 1, 6 1)', 0), 0.15, 'centro');
insert into muro_nodo (id, org_id, plano_id, version_plano, geometria) values
  ('b1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(6 1)', 0));
insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id, espacio_izq_id) values
  ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001',
   'b1000000-0000-0000-0000-000000000001', 'b1000000-0000-0000-0000-000000000002', 'e1000000-0000-0000-0000-000000000001');
set constraints all immediate;
set constraints all deferred;
delete from espacio where id = 'e1000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar el espacio suelta la cara del muro', count(*), 1) from muro_tramo where espacio_izq_id is null;
select pg_temp.esperar('Borrar el espacio se lleva sus subzonas', count(*), 0) from espacio_subzona;

rollback;
