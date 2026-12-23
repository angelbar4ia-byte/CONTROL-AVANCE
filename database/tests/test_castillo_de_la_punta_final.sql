-- ============================================================
-- ObraCtrl · El castillo de la punta final descuenta su ancho (migración 0216)
--
-- Lo que se prueba, con un muro de 9 m medido por dos tramos lógicos (0 a 4.5 m a 3.00 y 4.5 a 9 m a 4.20) y castillos de 15 cm en cada punta:
--   1. El castillo del nodo inicial descuenta 0.15 × 3.00 y el del nodo final 0.15 × 4.20 (antes el final no descontaba).
--   2. Un muro sin tramos lógicos da lo mismo que siempre.
--   3. `desde_m` y `hasta_m` con más de 3 decimales no cambian a qué tramo pertenece un castillo.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_castillo_de_la_punta_final.sql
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


create or replace function pg_temp.valor(p_conv jsonb) returns numeric language sql as $$
  select round((app.cantidad_conversion('a8000000-0000-0000-0000-00000000000a', p_conv)->>'valor')::numeric, 4)
$$;
create or replace function pg_temp.igual(p_caso text, p_obtenido numeric, p_esperado numeric)
returns void language plpgsql as $$
begin
  if p_obtenido is distinct from p_esperado then
    raise exception 'FALLA [%]: se esperaba %, se obtuvo %', p_caso, p_esperado, p_obtenido;
  end if;
  raise notice 'OK  [%] -> %', p_caso, p_obtenido;
end;
$$;

insert into muro_castillo (org_id, plano_id, version_plano, nodo_id, cargo_tramo_id, elemento_ref, ancho_m, origen, regla, clave) values
  ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000001', 'a8000000-0000-0000-0000-00000000000a', 'K-1', 0.15, 'regla', 'extremo', 'nodo:ini'),
  ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'b1000000-0000-0000-0000-000000000002', 'a8000000-0000-0000-0000-00000000000a', 'K-1', 0.15, 'regla', 'extremo', 'nodo:fin');
set constraints all immediate;

-- 1 · Con tramos lógicos descuentan los dos
select pg_temp.igual('Cada castillo de punta descuenta su ancho con la altura de su tramo',
  pg_temp.valor('{"modo":"area","mide":"eje","alt":4.2,"tramos":[{"desde_m":0,"hasta_m":4.5,"alt":3.0},{"desde_m":4.5,"hasta_m":9,"alt":4.2}]}'),
  4.5 * 3.0 + 4.5 * 4.2 - 0.15 * 3.0 - 0.15 * 4.2);

-- 2 · Sin tramos lógicos: lo de siempre (largo × alto menos el ancho de los dos castillos × alto)
select pg_temp.igual('Sin tramos lógicos nada cambia', pg_temp.valor('{"modo":"area","mide":"eje","alt":3.0}'), 9 * 3.0 - 2 * 0.15 * 3.0);

-- 3 · Los límites con más de 3 decimales no cambian a qué tramo pertenece cada punta
select pg_temp.igual('Límites con decimales de sobra',
  pg_temp.valor('{"modo":"area","mide":"eje","alt":4.2,"tramos":[{"desde_m":0.0000004,"hasta_m":4.5000003,"alt":3.0},{"desde_m":4.5000003,"hasta_m":8.9999996,"alt":4.2}]}'),
  4.5 * 3.0 + 4.5 * 4.2 - 0.15 * 3.0 - 0.15 * 4.2);

rollback;
\echo 'OK: el castillo de la punta final descuenta (0216)'
