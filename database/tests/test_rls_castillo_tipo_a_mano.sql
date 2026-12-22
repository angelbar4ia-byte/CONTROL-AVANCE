-- ============================================================
-- ObraCtrl · El tipo de un castillo puesto a mano (migración 0215)
--
-- Lo que se prueba:
--   1. Un castillo nace sin la marca; quien traza en la obra la pone en un castillo de regla (cambiar su tipo) y la quita (restaurar).
--   2. Un castillo manual no lleva la marca (su tipo ya es suyo): la base la rechaza.
--   3. Otra organización no ve ni cambia la marca de los castillos de la primera.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_castillo_tipo_a_mano.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'ta-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'ta-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'ta-ctrl@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'ta-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into plano (id, org_id, obra_id, nombre, archivo_url, escala_m_por_unidad, escala_referencia) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'PB', 'r2://p', 1,
   '{"punto_a":[0,0],"punto_b":[1,0],"distancia_m":"1"}');
insert into trazo (id, org_id, plano_id, version_plano, fuente, autor_id, geometria, grosor_m, alineacion) values
  ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 0, 9 0)', 0), 0.15, 'centro');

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
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into muro_nodo (id, org_id, plano_id, version_plano, geometria) values
  ('b1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(0 0)', 0)),
  ('b1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(9 0)', 0));
insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id) values
  ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001',
   'b1000000-0000-0000-0000-000000000001', 'b1000000-0000-0000-0000-000000000002');
set constraints all immediate;
set constraints all deferred;
insert into muro_castillo (id, org_id, plano_id, version_plano, nodo_id, elemento_ref, ancho_m, origen, regla, clave) values
  ('c1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1,
   'b1000000-0000-0000-0000-000000000001', 'K-2', 0.15, 'regla', 'extremo', 'nodo:1');

-- 1 · La marca nace apagada; se pone y se quita
select pg_temp.esperar('El castillo nace sin la marca', count(*), 1) from muro_castillo where not tipo_a_mano;
update muro_castillo set elemento_ref = 'K-1', tipo_a_mano = true where id = 'c1000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Cambiar el tipo pone la marca', count(*), 1) from muro_castillo where tipo_a_mano and elemento_ref = 'K-1';
update muro_castillo set elemento_ref = 'K-2', tipo_a_mano = false where id = 'c1000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Restaurar la apaga', count(*), 1) from muro_castillo where not tipo_a_mano and elemento_ref = 'K-2';

-- 2 · Un castillo manual no lleva la marca
do $$
begin
  insert into muro_castillo (org_id, plano_id, version_plano, nodo_id, elemento_ref, ancho_m, origen, tipo_a_mano) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000002', 'K-1', 0.15, 'manual', true);
  raise exception 'FALLA: un castillo manual aceptó la marca de tipo a mano';
exception when check_violation then
  raise notice 'OK  [un castillo manual no lleva la marca]';
end;
$$;
insert into muro_castillo (org_id, plano_id, version_plano, nodo_id, elemento_ref, ancho_m, origen) values
  ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000002', 'K-1', 0.15, 'manual');
select pg_temp.esperar('Un castillo manual sin marca sí entra', count(*), 2) from muro_castillo;

-- 3 · Otra organización no la ve ni la cambia
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los castillos de Alfa', count(*), 0) from muro_castillo;
update muro_castillo set tipo_a_mano = true;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambia la marca de Alfa', count(*), 0) from muro_castillo where tipo_a_mano;

rollback;
\echo 'OK: tipo a mano de los castillos (0215)'
