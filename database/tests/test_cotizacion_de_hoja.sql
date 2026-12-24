-- ============================================================
-- ObraCtrl · Cotización de una hoja de presupuesto (migración 0227)
--
--   1. Proyectos emite y registra la respuesta; Super intendente solo lee; el residente y otra organización no ven nada.
--   2. Lo emitido no se reescribe, ni se cambia la respuesta ya dada.
--   3. Una hoja tiene a lo más una enviada y una aceptada; solo la aceptada lleva obra.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_cotizacion_de_hoja.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'cot-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'cot-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Pro', 'cot-pro@alfa.mx', 'proyectos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Pro B', 'cot-pro@beta.mx', 'proyectos');

create or replace function pg_temp.como(p_org uuid, p_usuario uuid, p_rol text) returns void language plpgsql as $$
begin
  perform set_config('app.org_id', p_org::text, true);
  perform set_config('app.usuario_id', p_usuario::text, true);
  perform set_config('app.rol', p_rol, true);
end;
$$;
create or replace function pg_temp.esperar(p_caso text, p_obtenido bigint, p_esperado bigint) returns void language plpgsql as $$
begin
  if p_obtenido is distinct from p_esperado then
    raise exception 'FALLA [%]: se esperaban % filas, se vieron %', p_caso, p_esperado, p_obtenido;
  end if;
  raise notice 'OK  [%] -> % filas', p_caso, p_obtenido;
end;
$$;
-- Lo que debe rebotar: por política, por restricción o por disparador.
create or replace function pg_temp.rechaza(p_caso text, p_sql text) returns void language plpgsql as $$
begin
  begin
    execute p_sql;
  exception when insufficient_privilege or check_violation or unique_violation then
    raise notice 'OK  [%] -> %', p_caso, sqlerrm;
    return;
  end;
  raise exception 'FALLA [%]: se aceptó', p_caso;
end;
$$;

set local role obractrl_api;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'proyectos');
insert into hoja_presupuesto (id, org_id, folio, nombre) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'PRE-9001', 'Casa');
insert into cotizacion_de_hoja (id, org_id, hoja_id, folio, nombre, cliente, renglones, costo_directo, subtotal, total) values
  ('e1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001',
   'COT-9001', 'Casa', 'Ana', '[]', 70, 100, 100);

select pg_temp.rechaza('no se reescribe el total', $$update cotizacion_de_hoja set subtotal = 90, total = 90$$);
select pg_temp.rechaza('no se reescribe el cliente', $$update cotizacion_de_hoja set cliente = 'Otro'$$);
select pg_temp.rechaza('la enviada no lleva respuesta a medias', $$update cotizacion_de_hoja set respondida_en = now()$$);
select pg_temp.rechaza('dos enviadas de la misma hoja', $$
  insert into cotizacion_de_hoja (org_id, hoja_id, folio, nombre, cliente, renglones, costo_directo, subtotal, total)
  values ('11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001', 'COT-9002', 'Casa', 'Ana', '[]', 70, 100, 100)$$);
select pg_temp.rechaza('no se borra', $$delete from cotizacion_de_hoja$$);

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'super_intendente');
select pg_temp.esperar('super intendente lee', (select count(*) from cotizacion_de_hoja), 1);
with x as (update cotizacion_de_hoja set estado = 'reemplazada' returning 1)
select pg_temp.esperar('super intendente no responde', (select count(*) from x), 0);
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.esperar('residente no ve', (select count(*) from cotizacion_de_hoja), 0);
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'proyectos');
select pg_temp.esperar('otra organización no ve', (select count(*) from cotizacion_de_hoja), 0);

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'proyectos');
with x as (update cotizacion_de_hoja set estado = 'aceptada', respondida_en = now() returning 1)
select pg_temp.esperar('proyectos registra la respuesta', (select count(*) from x), 1);
select pg_temp.rechaza('la respuesta no se cambia', $$update cotizacion_de_hoja set estado = 'rechazada'$$);

rollback;
\echo 'Cotización de hoja: OK'
