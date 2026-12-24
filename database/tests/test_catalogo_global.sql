-- ============================================================
-- ObraCtrl · Catálogo global y rol Proyectos (migraciones 0222 y 0223)
--
-- Lo que se prueba:
--   1. Todo precio que entra en vigor tiene su versión activa, una por juego de parámetros; revertirlo la retira.
--   2. Costos prepara versiones sin autorizar, pero no activa ninguna ni toca una activa.
--   3. Proyectos ve el catálogo, no lo escribe y no ve obras. Otra organización no ve nada.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_catalogo_global.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'cg-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'cg-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Cos', 'cg-cos@alfa.mx', 'costos'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Pro', 'cg-pro@alfa.mx', 'proyectos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Cos B', 'cg-cos@beta.mx', 'costos');
insert into proyecto (id, org_id, clave, nombre) values
  ('d0000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'P', 'P');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'd0000000-0000-0000-0000-000000000001', 'C', 'C');
insert into obra (id, org_id, cluster_id, clave, es_urba) values
  ('d2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001', 'O', true);
insert into concepto (id, org_id, tipo, clave, descripcion) values
  ('c1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'concepto', 'MURO', 'Muro');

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

-- 1 · La unión de precio y versión
insert into cpu (id, org_id, concepto_id, version, precio_unitario, precio_destajo) values
  ('c2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 1, 100, 40);
select pg_temp.esperar('el primer precio estrena la versión 1', count(*), 1)
  from version_concepto where version = 1 and estado = 'activa' and pu = 100 and precio_destajo = 40;
update version_concepto set huella = 'h15' where version = 1;
insert into version_concepto (org_id, concepto_id, version, pu, huella, estado)
  values ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 2, 100, 'h20', 'precio_por_actualizar');
update cpu set vigente = false;
insert into cpu (id, org_id, concepto_id, version, precio_unitario) values
  ('c2000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 2, 110);
select pg_temp.esperar('el precio nuevo retira a la de los mismos parámetros', count(*), 1)
  from version_concepto where version = 1 and estado = 'retirada';
select pg_temp.esperar('y no da por revisada a la de otros', count(*), 1)
  from version_concepto where version = 2 and estado = 'precio_por_actualizar';
select pg_temp.esperar('hereda los parámetros de la que reemplaza', count(*), 1)
  from version_concepto where version = 3 and estado = 'activa' and huella = 'h15' and pu = 110;
delete from cpu where version = 2;
update cpu set vigente = true where version = 1;
select pg_temp.esperar('revertir el precio reactiva a la anterior', count(*), 1)
  from version_concepto where version = 1 and estado = 'activa';
select pg_temp.esperar('y retira a la suya', count(*), 1) from version_concepto where version = 3 and estado = 'retirada' and cpu_id is null;

set local role obractrl_api;

-- 2 · Costos prepara y no autoriza
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'costos');
update version_concepto set estado = 'por_autorizar', pu = 130 where version = 2;
select pg_temp.esperar('costos manda una versión a autorizar', count(*), 1) from version_concepto where estado = 'por_autorizar';
update version_concepto set pu = 999 where version = 1;
select pg_temp.esperar('costos no cambia una activa', count(*), 0) from version_concepto where pu = 999;
do $$
begin
  update version_concepto set estado = 'activa' where version = 2;
  raise exception 'FALLA [activar]: debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [activar] -> rechazado por RLS';
end;
$$;
do $$
begin
  insert into version_concepto (org_id, concepto_id, version, pu, estado)
    values ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 9, 1, 'activa');
  raise exception 'FALLA [alta activa]: debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [alta activa] -> rechazado por RLS';
end;
$$;

-- 3 · Proyectos
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'proyectos');
select pg_temp.esperar('proyectos ve las versiones', count(*), 3) from version_concepto;
select pg_temp.esperar('proyectos no ve obras', count(*), 0) from obra;
update version_concepto set pu = 1;
select pg_temp.esperar('proyectos no cambia precios', count(*), 0) from version_concepto where pu = 1;
do $$
begin
  insert into cpu (org_id, concepto_id, version, precio_unitario, vigente)
    values ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 5, 1, false);
  raise exception 'FALLA [precio de proyectos]: debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [precio de proyectos] -> rechazado por RLS';
end;
$$;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'costos');
select pg_temp.esperar('Beta no ve versiones de Alfa', count(*), 0) from version_concepto;

rollback;
