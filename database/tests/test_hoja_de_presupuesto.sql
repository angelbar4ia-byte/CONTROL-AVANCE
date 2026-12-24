-- ============================================================
-- ObraCtrl · Hoja de presupuesto y solicitud de precio (migración 0225)
--
--   1. Proyectos arma hojas; el residente no las ve y el super intendente solo las lee.
--   2. Proyectos pide un precio a su nombre, pero no lo resuelve.
--   3. Un precio vigente deja atendida la solicitud de su concepto; uno retirado o de otro concepto, no.
--   4. Otra organización no ve nada.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_hoja_de_presupuesto.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'hoja-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'hoja-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Pro', 'hoja-pro@alfa.mx', 'proyectos'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res', 'hoja-res@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Sup', 'hoja-si@alfa.mx', 'super_intendente'),
  ('aaaaaaaa-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'Ctl', 'hoja-ctl@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Pro B', 'hoja-pro@beta.mx', 'proyectos');
insert into concepto (id, org_id, tipo, clave, descripcion) values
  ('c1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'concepto', 'HOJA-1', 'Uno'),
  ('c1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'concepto', 'HOJA-2', 'Dos');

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

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'proyectos');
insert into hoja_presupuesto (id, org_id, folio, nombre) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'PRE-0001', 'Casa');
insert into hoja_renglon (org_id, hoja_id, tipo, descripcion, cantidad, concepto_id) values
  ('11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001', 'concepto', 'Uno', 1, 'c1000000-0000-0000-0000-000000000001');
insert into solicitud_precio (org_id, concepto_id, descripcion, pedida_por) values
  ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 'Uno', 'aaaaaaaa-0000-0000-0000-000000000001'),
  ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000002', 'Dos', 'aaaaaaaa-0000-0000-0000-000000000001');
update solicitud_precio set estado = 'atendida', resuelta_en = now();
select pg_temp.esperar('proyectos no resuelve lo que pide', count(*), 2) from solicitud_precio where estado = 'pendiente';
do $$
begin
  insert into solicitud_precio (org_id, descripcion, pedida_por) values
    ('11111111-1111-1111-1111-111111111111', 'Ajena', 'aaaaaaaa-0000-0000-0000-000000000004');
  raise exception 'FALLA [a nombre de otro]: debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [a nombre de otro] -> rechazado por RLS';
end;
$$;

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
select pg_temp.esperar('residente no ve hojas', (select count(*) from hoja_presupuesto) + (select count(*) from hoja_renglon) + (select count(*) from solicitud_precio), 0);

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'super_intendente');
select pg_temp.esperar('super intendente lee', count(*), 1) from hoja_presupuesto;
update hoja_presupuesto set nombre = 'Cambiada';
delete from hoja_renglon;
select pg_temp.esperar('super intendente no cambia', (select count(*) from hoja_presupuesto where nombre = 'Casa') + (select count(*) from hoja_renglon), 2);

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra');
insert into cpu (org_id, concepto_id, version, precio_unitario, precio_destajo, vigente) values
  ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 1, 10, 0, true),
  ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000002', 1, 10, 0, false);
select pg_temp.esperar('el precio vigente atiende la suya', count(*), 1)
  from solicitud_precio where estado = 'atendida' and concepto_id = 'c1000000-0000-0000-0000-000000000001'
   and resuelta_por = 'aaaaaaaa-0000-0000-0000-000000000004';
select pg_temp.esperar('la otra sigue pendiente', count(*), 1) from solicitud_precio where estado = 'pendiente';

select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'proyectos');
select pg_temp.esperar('Beta no ve nada de Alfa', (select count(*) from hoja_presupuesto) + (select count(*) from hoja_renglon) + (select count(*) from solicitud_precio), 0);

rollback;
