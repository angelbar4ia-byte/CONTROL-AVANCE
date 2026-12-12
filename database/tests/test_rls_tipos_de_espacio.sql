-- ============================================================
-- ObraCtrl · Catálogo de tipos de espacio (migración 0177)
-- Se prueba: 1) la siembra deja los 13 tipos base de cada organización; 2) todos los roles leen y solo Control de obra escribe; 3) otra organización no ve ni cambia el
-- catálogo ajeno; 4) el ajuste de una obra solo lo ve quien ve la obra; 5) no se repite una clave.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_tipos_de_espacio.sql
-- ============================================================
\set ON_ERROR_STOP on
\set QUIET on
begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'rd-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'rd-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'rd-ctrl@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'rd-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into plano (id, org_id, obra_id, nombre, archivo_url) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'PB', 'r2://p');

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

insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res', 'rd-res@alfa.mx', 'residente');

select sembrar_tipos_de_espacio('11111111-1111-1111-1111-111111111111');
select sembrar_tipos_de_espacio('11111111-1111-1111-1111-111111111111');
select sembrar_tipos_de_espacio('22222222-2222-2222-2222-222222222222');

set local role obractrl_api;

-- 1 · La siembra es idempotente: 13 por organización
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Alfa tiene 13 tipos base', count(*), 13) from tipo_de_espacio;

-- 2 · Control de obra agrega; el residente lee pero no escribe
insert into tipo_de_espacio (org_id, clave, nombre) values ('11111111-1111-1111-1111-111111111111', 'lavado', 'Lavado');
select pg_temp.esperar('Control de obra agrega un tipo propio', count(*), 14) from tipo_de_espacio;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
select pg_temp.esperar('El residente lee el catálogo', count(*), 14) from tipo_de_espacio;
do $$
begin
  insert into tipo_de_espacio (org_id, clave, nombre) values ('11111111-1111-1111-1111-111111111111', 'x', 'X');
  raise exception 'FALLA [el residente agregó un tipo]';
exception when insufficient_privilege then
  raise notice 'OK  [el residente no agrega tipos]';
end $$;
update tipo_de_espacio set nombre = 'Hackeado' where clave = 'bano';
select pg_temp.esperar('El residente no cambia un tipo', count(*), 0) from tipo_de_espacio where nombre = 'Hackeado';

-- 5 · No se repite una clave
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into tipo_de_espacio (org_id, clave, nombre) values ('11111111-1111-1111-1111-111111111111', 'lavado', 'Otro nombre');
  raise exception 'FALLA [se repitió la clave]';
exception when unique_violation then
  raise notice 'OK  [una clave no se repite]';
end $$;

-- 4 · Ajuste por obra
insert into obra_tipo_de_espacio (org_id, obra_id, clave, azulejo_altura_m) values
  ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'bano', 2.40);
select pg_temp.esperar('Control de obra ve el ajuste', count(*), 1) from obra_tipo_de_espacio;

-- 3 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta ve solo sus 13 tipos', count(*), 13) from tipo_de_espacio;
select pg_temp.esperar('Beta no ve los ajustes de Alfa', count(*), 0) from obra_tipo_de_espacio;
update tipo_de_espacio set nombre = 'Robado' where clave = 'cocina';
delete from tipo_de_espacio where clave = 'lavado';
do $$
begin
  insert into obra_tipo_de_espacio (org_id, obra_id, clave, piso) values
    ('22222222-2222-2222-2222-222222222222', 'a3000000-0000-0000-0000-000000000001', 'bano', 'x');
  raise exception 'FALLA [Beta ajustó un tipo en una obra de Alfa]';
exception when insufficient_privilege or foreign_key_violation then
  raise notice 'OK  [Beta no ajusta tipos en una obra de Alfa]';
end $$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no tocó el catálogo de Alfa', count(*), 14) from tipo_de_espacio where nombre <> 'Robado';
select pg_temp.esperar('El tipo de Alfa sigue', count(*), 1) from tipo_de_espacio where clave = 'lavado';

rollback;
