-- ============================================================
-- ObraCtrl · Costos fija el precio por m² de la organización (migración 0213)
--
-- Lo que se prueba sobre `configuracion` (clave `cotizacion_precio_m2`):
--   1. Costos da de alta y cambia ESA clave (global); no cambia ninguna otra, ni la de otro ámbito, ni borra.
--   2. Control de obra y Super intendente siguen escribiendo configuración como antes.
--   3. El residente y el supervisor no la escriben; la leen (RLS por organización).
--   4. Costos no escribe en la configuración de otra organización.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_precio_m2_de_la_organizacion.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'pmo-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'pmo-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Res', 'pmo-res@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Sup', 'pmo-sup@alfa.mx', 'supervisor'),
  ('aaaaaaaa-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'pmo-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000005', '11111111-1111-1111-1111-111111111111', 'Cos', 'pmo-cos@alfa.mx', 'costos'),
  ('aaaaaaaa-0000-0000-0000-000000000006', '11111111-1111-1111-1111-111111111111', 'Sup Int', 'pmo-si@alfa.mx', 'super_intendente'),
  ('bbbbbbbb-0000-0000-0000-000000000005', '22222222-2222-2222-2222-222222222222', 'Cos B', 'pmo-cos@beta.mx', 'costos');
insert into configuracion (org_id, clave, valor) values
  ('11111111-1111-1111-1111-111111111111', 'iva_tasa', '0.16');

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
-- Corre una sentencia que DEBE fallar con el SQLSTATE dado.
create or replace function pg_temp.debe_fallar(p_caso text, p_sql text, p_sqlstate text)
returns void language plpgsql as $$
begin
  execute p_sql;
  raise exception 'FALLA [%]: debió rechazarse', p_caso;
exception when others then
  if sqlstate = p_sqlstate then
    raise notice 'OK  [%] -> rechazado (%)', p_caso, sqlstate;
  elsif sqlstate = 'P0001' and sqlerrm like 'FALLA [%' then
    raise;
  else
    raise exception 'FALLA [%]: se esperaba % y llegó % (%)', p_caso, p_sqlstate, sqlstate, sqlerrm;
  end if;
end;
$$;

-- ---------------------------------------------------------------
-- 1 · Costos
-- ---------------------------------------------------------------
set local role obractrl_api;

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000005', 'costos');
insert into configuracion (org_id, clave, valor)
values ('11111111-1111-1111-1111-111111111111', 'cotizacion_precio_m2', '16500.5');
select pg_temp.esperar('costos da de alta el precio de la organización', count(*), 1)
  from configuracion where clave = 'cotizacion_precio_m2';
with u as (update configuracion set valor = '15000' where clave = 'cotizacion_precio_m2' returning 1)
  select pg_temp.esperar('costos cambia el precio de la organización', count(*), 1) from u;

select pg_temp.debe_fallar('costos no da de alta otra clave',
  $q$insert into configuracion (org_id, clave, valor) values ('11111111-1111-1111-1111-111111111111', 'cotizacion_factor', '1.2')$q$, '42501');
select pg_temp.debe_fallar('costos no da de alta el precio de un ámbito',
  $q$insert into configuracion (org_id, clave, valor, ambito, ambito_id)
     values ('11111111-1111-1111-1111-111111111111', 'cotizacion_precio_m2', '1', 'concepto', 'aaaaaaaa-0000-0000-0000-000000000001')$q$, '42501');
with u as (update configuracion set valor = '0.5' where clave = 'iva_tasa' returning 1)
  select pg_temp.esperar('costos no cambia otra configuración', count(*), 0) from u;
with d as (delete from configuracion where clave = 'cotizacion_precio_m2' returning 1)
  select pg_temp.esperar('costos no borra el precio', count(*), 0) from d;
select pg_temp.esperar('costos lee la configuración de su organización', count(*), 2) from configuracion;

-- ---------------------------------------------------------------
-- 2 · Control de obra y Super intendente, como antes
-- ---------------------------------------------------------------
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra');
with u as (update configuracion set valor = '16000' where clave = 'cotizacion_precio_m2' returning 1)
  select pg_temp.esperar('control cambia el precio de la organización', count(*), 1) from u;
with u as (update configuracion set valor = '0.08' where clave = 'iva_tasa' returning 1)
  select pg_temp.esperar('control sigue cambiando otra configuración', count(*), 1) from u;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000006', 'super_intendente');
with u as (update configuracion set valor = '0.16' where clave = 'iva_tasa' returning 1)
  select pg_temp.esperar('el super intendente sigue cambiando configuración', count(*), 1) from u;

-- ---------------------------------------------------------------
-- 3 · Residente y supervisor: leen, no escriben
-- ---------------------------------------------------------------
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.esperar('el residente lee la configuración', count(*), 2) from configuracion;
with u as (update configuracion set valor = '1' where clave = 'cotizacion_precio_m2' returning 1)
  select pg_temp.esperar('el residente no cambia el precio', count(*), 0) from u;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'supervisor');
with u as (update configuracion set valor = '1' where clave = 'cotizacion_precio_m2' returning 1)
  select pg_temp.esperar('el supervisor no cambia el precio', count(*), 0) from u;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.debe_fallar('el residente no da de alta otra fila de precio',
  $q$insert into configuracion (org_id, clave, valor, ambito) values ('11111111-1111-1111-1111-111111111111', 'cotizacion_precio_m2', '1', 'familia')$q$, '42501');

-- ---------------------------------------------------------------
-- 4 · Otra organización
-- ---------------------------------------------------------------
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000005', 'costos');
select pg_temp.esperar('Beta no ve la configuración de Alfa', count(*), 0) from configuracion;
select pg_temp.debe_fallar('costos de Beta no escribe en Alfa',
  $q$insert into configuracion (org_id, clave, valor) values ('11111111-1111-1111-1111-111111111111', 'cotizacion_precio_m2', '1')$q$, '42501');
with u as (update configuracion set valor = '1' where clave = 'cotizacion_precio_m2' returning 1)
  select pg_temp.esperar('costos de Beta no cambia el precio de Alfa', count(*), 0) from u;

rollback;
