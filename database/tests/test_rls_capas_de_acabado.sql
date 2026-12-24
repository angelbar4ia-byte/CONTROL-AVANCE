-- ============================================================
-- ObraCtrl · Acabados del muro por capas (migración 0224)
--
-- Lo que se prueba:
--   1. Costos y Control de obra dan de alta capas con sus conceptos y eligen partidas de su obra; los demás roles solo leen.
--   2. Otra organización no ve las capas ni las partidas elegidas, no las cambia y no liga conceptos, obras ni partidas ajenos.
--   3. Dos obras no comparten la partida elegida; en una obra hay una sola elección por concepto y lugar.
--   4. Validaciones: banda, cara, dibujo y nombre; la fachada no tiene planta.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_capas_de_acabado.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'cp-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'cp-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctl', 'cp-ctl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'cp-cos@alfa.mx', 'costos'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Res', 'cp-res@alfa.mx', 'residente'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctl B', 'cp-ctl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values
  ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into prototipo (id, org_id, proyecto_id, clave, nombre) values
  ('a4000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'P-A', 'Prototipo A');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba, prototipo_id) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000003', false, 'a4000000-0000-0000-0000-000000000001'),
  ('a3000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F2', 'aaaaaaaa-0000-0000-0000-000000000003', false, 'a4000000-0000-0000-0000-000000000001');
insert into unidad (id, org_id, clave, nombre) values
  ('a9000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'm2', 'm2'),
  ('b9000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'm2', 'm2');
insert into concepto (id, org_id, clave, descripcion, unidad_id) values
  ('c0000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'ALB-01010', 'Repello', 'a9000000-0000-0000-0000-000000000001'),
  ('c0000000-0000-0000-0000-000000000002', '22222222-2222-2222-2222-222222222222', 'ALB-01010', 'Repello', 'b9000000-0000-0000-0000-000000000001');
insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre, clave) values
  ('a5000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'agrupador', 'Albañilería PB', 'PB');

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

-- 1 · Costos da de alta una capa con su concepto y Control de obra elige una partida
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
insert into capa_de_acabado (id, org_id, nombre, dibujo, sigue_bajo_azulejo) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Repello', 'repello', true);
insert into capa_de_acabado_concepto (org_id, capa_id, cara, concepto_id, desde_m, hasta_m) values
  ('11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001', 'interior', 'c0000000-0000-0000-0000-000000000001', 0, 3);
select pg_temp.esperar('Costos da de alta una capa con su concepto', count(*), 1) from capa_de_acabado_concepto;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into obra_partida_de_capa (org_id, obra_id, concepto_id, fachada, nodo_id) values
  ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'c0000000-0000-0000-0000-000000000001', true,
   'a5000000-0000-0000-0000-000000000001');
select pg_temp.esperar('Control de obra elige una partida', count(*), 1) from obra_partida_de_capa;

-- 3 · La otra obra no la hereda y en la misma no hay dos elecciones
select pg_temp.esperar('la otra obra no comparte la partida elegida', count(*), 0) from obra_partida_de_capa
  where obra_id = 'a3000000-0000-0000-0000-000000000002';
do $$
begin
  insert into obra_partida_de_capa (org_id, obra_id, concepto_id, fachada, nodo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'c0000000-0000-0000-0000-000000000001', true,
     'a5000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [dos elecciones para el mismo lugar]';
exception when unique_violation then
  raise notice 'OK  [una sola elección por obra, concepto y lugar]';
end $$;

-- El residente lee y no escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'residente');
select pg_temp.esperar('el residente lee las capas', count(*), 1) from capa_de_acabado;
select pg_temp.esperar('el residente lee las partidas elegidas de su obra', count(*), 1) from obra_partida_de_capa;
do $$
begin
  insert into capa_de_acabado (org_id, nombre) values ('11111111-1111-1111-1111-111111111111', 'Del residente');
  raise exception 'FALLA [el residente dio de alta una capa]';
exception when insufficient_privilege then
  raise notice 'OK  [el residente no da de alta capas]';
end $$;
update capa_de_acabado set nombre = 'Cambiada';
delete from capa_de_acabado_concepto;
delete from obra_partida_de_capa;
select pg_temp.esperar('el residente no cambia ni borra', count(*), 1) from capa_de_acabado where nombre = 'Repello';
select pg_temp.esperar('siguen los conceptos de la capa', count(*), 1) from capa_de_acabado_concepto;
select pg_temp.esperar('sigue la partida elegida', count(*), 1) from obra_partida_de_capa;

-- 2 · Beta no ve nada de Alfa ni liga cosas ajenas
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve las capas de Alfa', count(*), 0) from capa_de_acabado;
select pg_temp.esperar('Beta no ve los conceptos de las capas de Alfa', count(*), 0) from capa_de_acabado_concepto;
select pg_temp.esperar('Beta no ve las partidas elegidas de Alfa', count(*), 0) from obra_partida_de_capa;
update capa_de_acabado set nombre = 'De Beta';
delete from obra_partida_de_capa;
insert into capa_de_acabado (id, org_id, nombre) values ('d2000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Repello');
select pg_temp.esperar('Beta usa el mismo nombre en su organización', count(*), 1) from capa_de_acabado;
do $$
begin
  insert into capa_de_acabado_concepto (org_id, capa_id, cara, concepto_id) values
    ('22222222-2222-2222-2222-222222222222', 'd2000000-0000-0000-0000-000000000001', 'interior', 'c0000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [Beta ligó un concepto de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [no se liga un concepto de otra organización]';
end $$;
do $$
begin
  insert into obra_partida_de_capa (org_id, obra_id, concepto_id, fachada, nodo_id) values
    ('22222222-2222-2222-2222-222222222222', 'a3000000-0000-0000-0000-000000000002', 'c0000000-0000-0000-0000-000000000002', true,
     'a5000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [Beta eligió una partida en una obra de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [no se elige partida en una obra de otra organización]';
end $$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambió ni borró lo de Alfa', count(*), 1) from capa_de_acabado where nombre = 'Repello';
select pg_temp.esperar('la partida elegida sigue', count(*), 1) from obra_partida_de_capa;

-- 4 · Validaciones
do $$
begin
  insert into capa_de_acabado_concepto (org_id, capa_id, cara, concepto_id, desde_m, hasta_m) values
    ('11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001', 'interior', 'c0000000-0000-0000-0000-000000000001', 3, 3);
  raise exception 'FALLA [una banda vacía]';
exception when check_violation then
  raise notice 'OK  [la banda va de un alto a otro mayor]';
end $$;
do $$
begin
  insert into capa_de_acabado_concepto (org_id, capa_id, cara, concepto_id) values
    ('11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001', 'techo', 'c0000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [una cara inventada]';
exception when check_violation then
  raise notice 'OK  [la cara es interior o fachada]';
end $$;
do $$
begin
  insert into capa_de_acabado (org_id, nombre, dibujo) values ('11111111-1111-1111-1111-111111111111', 'Rara', 'mosaico');
  raise exception 'FALLA [un dibujo inventado]';
exception when check_violation then
  raise notice 'OK  [el dibujo es de la lista]';
end $$;
do $$
begin
  insert into obra_partida_de_capa (org_id, obra_id, concepto_id, planta_id, fachada, nodo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'c0000000-0000-0000-0000-000000000001',
     gen_random_uuid(), true, 'a5000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [una fachada con planta]';
exception when check_violation then
  raise notice 'OK  [la fachada no tiene planta]';
end $$;

rollback;
