-- ============================================================
-- ObraCtrl · Versiones de concepto por cambio de parámetro del elemento (migración 0205, Presupuesto guía P2)
--
-- Lo que se prueba:
--   1. Control de obra y Costos dan de alta la versión que nace de un cambio de parámetros, con el elemento, la fotografía de parámetros y el motivo.
--   2. El residente y el supervisor no escriben versiones; ninguno cambia el PU ni los parámetros de una versión ya creada (se congelan).
--   3. Otra organización no ve esas versiones ni sus parámetros.
--   4. Borrar el elemento no borra la versión: solo pierde la liga (`elemento_id` queda nulo).
--   5. Las dos columnas guía del trazo (partida y concepto) no bloquean borrar la partida ni el concepto: son `on delete set null`.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_version_concepto_por_parametro.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'vcp-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'vcp-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Cos', 'vcp-cos@alfa.mx', 'costos'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res', 'vcp-res@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Ctl', 'vcp-ctl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'Sup', 'vcp-sup@alfa.mx', 'supervisor'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Cos B', 'vcp-cos@beta.mx', 'costos');
insert into concepto (id, org_id, tipo, clave, descripcion) values
  ('c1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'matriz', 'EST-02310', 'Castillo K-1');
insert into elemento_parametrico (id, org_id, clave, nombre, tipo, parametros, categoria, subcategoria) values
  ('e1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'K-1', 'Castillo K-1', 'castillo', '{"seccion_b_cm": 15}', 'castillos', 'muro');
insert into version_concepto (id, org_id, concepto_id, version, pu) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 1, 100.00);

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

-- 1 · Control de obra da de alta la versión 2: cambió la sección del castillo
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
insert into version_concepto (org_id, concepto_id, version, pu, huella, elemento_id, parametros, motivo) values
  ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 2, 100.00, 'h2',
   'e1000000-0000-0000-0000-000000000001', '{"seccion_b_cm": 20}', 'seccion_b_cm: 15 → 20');
select pg_temp.esperar('control de obra da de alta una versión por parámetro', count(*), 1)
  from version_concepto where version = 2 and elemento_id = 'e1000000-0000-0000-0000-000000000001' and parametros->>'seccion_b_cm' = '20';

-- 1b · Costos también, con su precio por actualizar: activarla es de Control de obra (0223)
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'costos');
insert into version_concepto (org_id, concepto_id, version, pu, huella, elemento_id, parametros, motivo, estado) values
  ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 3, 100.00, 'h3',
   'e1000000-0000-0000-0000-000000000001', '{"seccion_b_cm": 25}', 'seccion_b_cm: 20 → 25', 'precio_por_actualizar');
select pg_temp.esperar('costos da de alta una versión por parámetro', count(*), 1) from version_concepto where version = 3;

-- 2 · Lo ya creado se congela: ni el PU ni los parámetros cambian
update version_concepto set pu = 999, parametros = '{}' where version = 2;
select pg_temp.esperar('costos no cambia PU ni parámetros de una versión', count(*), 1)
  from version_concepto where version = 2 and pu = 100.0000 and parametros->>'seccion_b_cm' = '20';

-- 2b · El residente y el supervisor no escriben
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
do $$
begin
  insert into version_concepto (org_id, concepto_id, version, pu, elemento_id, parametros) values
    ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 9, 1, 'e1000000-0000-0000-0000-000000000001', '{}');
  raise exception 'FALLA [residente]: debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [residente] -> rechazado por RLS';
end;
$$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'supervisor');
do $$
begin
  insert into version_concepto (org_id, concepto_id, version, pu) values
    ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 9, 1);
  raise exception 'FALLA [supervisor]: debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [supervisor] -> rechazado por RLS';
end;
$$;

-- 3 · Otra organización no las ve
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'costos');
select pg_temp.esperar('Beta no ve versiones de Alfa', count(*), 0) from version_concepto;

-- 4 · Borrar el elemento deja la versión, sin la liga
reset role;
delete from elemento_parametrico where id = 'e1000000-0000-0000-0000-000000000001';
select pg_temp.esperar('al borrar el elemento la versión se queda', count(*), 3) from version_concepto where concepto_id = 'c1000000-0000-0000-0000-000000000001';
select pg_temp.esperar('...y pierde solo la liga', count(*), 2)
  from version_concepto where concepto_id = 'c1000000-0000-0000-0000-000000000001' and elemento_id is null and parametros is not null and version >= 2;

-- 5 · Las columnas guía del trazo no bloquean borrar la partida ni el concepto
select pg_temp.esperar(
  'trazo.actividad_guia_id y concepto_guia_id son on delete set null', count(*), 2)
  from pg_constraint c
  join pg_attribute a on a.attrelid = c.conrelid and a.attnum = any (c.conkey)
 where c.conrelid = 'trazo'::regclass and c.contype = 'f' and c.confdeltype = 'n'
   and a.attname in ('actividad_guia_id', 'concepto_guia_id');

rollback;
