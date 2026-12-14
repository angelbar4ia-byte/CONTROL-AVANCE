-- ============================================================
-- ObraCtrl · La alineación declarada de dos hojas del mismo nivel (migración 0197)
--
-- Lo que se prueba:
--   1. Control de obra confirma la alineación de SU hoja con otra hoja base de su obra y su nivel, y la cambia.
--   2. Costos la lee pero no escribe, ni cambia, ni borra.
--   3. Otra organización no la ve, no la cambia, no la borra y no escribe a nombre de la primera.
--   4. Se valida: la hoja base es otra hoja (no la misma), de la misma obra y del mismo nivel, ambas con nivel; una hoja tiene una sola alineación; los topes de tolerancia
--      (escala ≤ 2 %, residuo ≤ 15 cm) y la distancia mínima de 1 m se cumplen; la escala y las versiones son positivas.
--   5. Borrar la hoja de instalaciones o la hoja base se lleva la alineación.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_plano_alineacion.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'pa-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'pa-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'pa-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'pa-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'pa-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true),
  ('a3000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F2', 'aaaaaaaa-0000-0000-0000-000000000001', true);
-- Hojas: 01 y 02 (instalaciones y arquitectura) y 03 (otro nivel) de la obra F1; 04 de la obra F2 (con su propio nivel).
insert into plano (id, org_id, obra_id, nombre, archivo_url) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Instalaciones PB', 'r2://i'),
  ('a7000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Arquitectura PB', 'r2://a'),
  ('a7000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Arquitectura PA', 'r2://a2'),
  ('a7000000-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'Otra obra', 'r2://o'),
  ('a7000000-0000-0000-0000-000000000005', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Sin nivel', 'r2://s');
insert into nivel (id, org_id, clave, descripcion, orden) values
  ('c1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'NV-PB', 'Planta baja', 0),
  ('c1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'NV-PA', 'Planta alta', 1),
  ('c1000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'NV-O', 'Otra obra', 0);
insert into nivel_de_obra (id, org_id, obra_id, nivel_id, tipo) values
  ('c2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'c1000000-0000-0000-0000-000000000001', 'planta'),
  ('c2000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'c1000000-0000-0000-0000-000000000002', 'planta'),
  ('c2000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'c1000000-0000-0000-0000-000000000003', 'planta');
update plano set nivel_de_obra_id = 'c2000000-0000-0000-0000-000000000001' where id in ('a7000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000002');
update plano set nivel_de_obra_id = 'c2000000-0000-0000-0000-000000000002' where id = 'a7000000-0000-0000-0000-000000000003';
update plano set nivel_de_obra_id = 'c2000000-0000-0000-0000-000000000003' where id = 'a7000000-0000-0000-0000-000000000004';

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
-- Un alta con los valores buenos por omisión; cada caso malo cambia solo lo suyo.
create or replace function pg_temp.alta(p_plano uuid, p_base uuid, p_obra uuid default 'a3000000-0000-0000-0000-000000000001', p_org uuid default '11111111-1111-1111-1111-111111111111',
                                        p_residuo double precision default 0.05, p_disc double precision default 0.01, p_dist double precision default 10,
                                        p_escala double precision default 1, p_vplano int default 1)
returns void language plpgsql as $$
begin
  insert into plano_alineacion (org_id, obra_id, plano_id, plano_base_id, a1_x, a1_y, a2_x, a2_y, b1_x, b1_y, b2_x, b2_y, escala, giro_rad, tx, ty,
                                distancia_hoja_m, distancia_base_m, residuo_m, discrepancia_de_escala, version_plano, version_base, escala_plano_m_por_unidad, escala_base_m_por_unidad, confirmada_por)
  values (p_org, p_obra, p_plano, p_base, 0, 0, 1000, 0, 0, 0, 1000, 0, p_escala, 0, 0, 0, p_dist, p_dist, p_residuo, p_disc, p_vplano, 1, 0.01, 0.01, 'aaaaaaaa-0000-0000-0000-000000000001');
end;
$$;

set local role obractrl_api;

-- 1 · Control de obra confirma
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.alta('a7000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000002');
select pg_temp.esperar('Control de obra ve su alineación', count(*), 1) from plano_alineacion;
update plano_alineacion set residuo_m = 0.1 where plano_id = 'a7000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Control de obra cambia su alineación', count(*), 1) from plano_alineacion where residuo_m = 0.1;

-- 2 · Costos lee pero no escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos ve la alineación', count(*), 1) from plano_alineacion;
do $$
begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000002', 'a7000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [Costos confirmó una alineación]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no confirma alineaciones]';
end $$;
update plano_alineacion set residuo_m = 0.14;
delete from plano_alineacion;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Costos no cambia ni borra la alineación', count(*), 1) from plano_alineacion where residuo_m = 0.1;

-- 3 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve la alineación de Alfa', count(*), 0) from plano_alineacion;
update plano_alineacion set residuo_m = 0.14;
delete from plano_alineacion;
do $$
begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000002', 'a7000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [Beta confirmó una alineación a nombre de Alfa]';
exception when insufficient_privilege or check_violation then
  raise notice 'OK  [Beta no escribe a nombre de Alfa]';
end $$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambió ni borró lo de Alfa', count(*), 1) from plano_alineacion where residuo_m = 0.1;

-- 4 · Lo que no vale
do $$ begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000002', 'a7000000-0000-0000-0000-000000000002');
  raise exception 'FALLA [una hoja alineada consigo misma]';
exception when check_violation then raise notice 'OK  [la hoja base es otra hoja]'; end $$;
do $$ begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000002', 'a7000000-0000-0000-0000-000000000003');
  raise exception 'FALLA [hojas de otro nivel]';
exception when check_violation then raise notice 'OK  [las dos hojas son del mismo nivel]'; end $$;
do $$ begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000002', 'a7000000-0000-0000-0000-000000000004');
  raise exception 'FALLA [hoja de otra obra]';
exception when check_violation then raise notice 'OK  [las dos hojas son de la obra]'; end $$;
do $$ begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000005', 'a7000000-0000-0000-0000-000000000002');
  raise exception 'FALLA [hoja sin nivel]';
exception when check_violation then raise notice 'OK  [las dos hojas tienen nivel]'; end $$;
do $$ begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000002');
  raise exception 'FALLA [dos alineaciones de una hoja]';
exception when unique_violation then raise notice 'OK  [una hoja tiene una sola alineación]'; end $$;
-- La hoja base también puede ser la de instalaciones de otra (02 con 01 como base): es otra fila, de otra hoja.
do $$ begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000002', 'a7000000-0000-0000-0000-000000000001', p_residuo => 0.16);
  raise exception 'FALLA [residuo de 16 cm]';
exception when check_violation then raise notice 'OK  [el residuo pasa de 15 cm: no se confirma]'; end $$;
do $$ begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000002', 'a7000000-0000-0000-0000-000000000001', p_disc => 0.021);
  raise exception 'FALLA [escala 2.1 por ciento]';
exception when check_violation then raise notice 'OK  [la escala pasa de 2 por ciento: no se confirma]'; end $$;
do $$ begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000002', 'a7000000-0000-0000-0000-000000000001', p_dist => 0.9);
  raise exception 'FALLA [puntos a 90 cm]';
exception when check_violation then raise notice 'OK  [los puntos están a más de 1 m]'; end $$;
do $$ begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000002', 'a7000000-0000-0000-0000-000000000001', p_escala => 0);
  raise exception 'FALLA [escala 0]';
exception when check_violation then raise notice 'OK  [la escala del ajuste es positiva]'; end $$;
do $$ begin
  perform pg_temp.alta('a7000000-0000-0000-0000-000000000002', 'a7000000-0000-0000-0000-000000000001', p_vplano => 0);
  raise exception 'FALLA [versión 0]';
exception when check_violation then raise notice 'OK  [las versiones son positivas]'; end $$;

-- 5 · Borrar una de las hojas se lleva la alineación
reset role;
delete from plano where id = 'a7000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Borrar la hoja base se lleva la alineación', count(*), 0) from plano_alineacion;
insert into plano (id, org_id, obra_id, nombre, archivo_url, nivel_de_obra_id) values
  ('a7000000-0000-0000-0000-000000000006', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Arq 2', 'r2://a3', 'c2000000-0000-0000-0000-000000000001');
select pg_temp.alta('a7000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000006');
select pg_temp.esperar('Se vuelve a confirmar', count(*), 1) from plano_alineacion;
delete from plano where id = 'a7000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la hoja de instalaciones se lleva la alineación', count(*), 0) from plano_alineacion;

rollback;
