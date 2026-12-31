-- ============================================================
-- ObraCtrl · Ejes y norte de una hoja (migración 0241)
--
-- Lo que se prueba:
--   1. Control de obra guarda y ve los ejes de su hoja; Costos los lee.
--   2. Otra organización no los ve, no los cambia, no los borra y no escribe uno a nombre de la primera.
--   3. Sentido, rótulo y norte se validan; un rótulo por hoja.
--   4. Borrar el plano se lleva sus ejes.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_ejes_de_plano.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'ej-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'ej-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'ej-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'ej-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'ej-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into plano (id, org_id, obra_id, nombre, archivo_url) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'P', 'r2://p');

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
insert into eje_de_plano (org_id, plano_id, version_plano, sentido, rotulo, posicion) values
  ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'x', 'A', 0),
  ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'y', '1', 0);
update plano set norte_grados = 45 where id = 'a7000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Control de obra ve sus ejes', count(*), 2) from eje_de_plano;

do $$
begin
  begin
    insert into eje_de_plano (org_id, plano_id, version_plano, sentido, rotulo, posicion) values
      ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'x', 'a', 5);
    raise exception 'FALLA: se repitió un rótulo';
  exception when unique_violation then raise notice 'OK  [un rótulo por hoja]';
  end;
  begin
    insert into eje_de_plano (org_id, plano_id, version_plano, sentido, rotulo, posicion) values
      ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'z', 'B', 5);
    raise exception 'FALLA: se aceptó un sentido desconocido';
  exception when check_violation then raise notice 'OK  [sentido x o y]';
  end;
  begin
    update plano set norte_grados = 360 where id = 'a7000000-0000-0000-0000-000000000001';
    raise exception 'FALLA: se aceptó un norte de 360';
  exception when check_violation then raise notice 'OK  [norte de 0 a 359.9]';
  end;
end;
$$;

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos lee los ejes', count(*), 2) from eje_de_plano;

select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los ejes de Alfa', count(*), 0) from eje_de_plano;
update eje_de_plano set posicion = 99;
delete from eje_de_plano;
do $$
begin
  begin
    insert into eje_de_plano (org_id, plano_id, version_plano, sentido, rotulo, posicion) values
      ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'x', 'Z', 1);
    raise exception 'FALLA: Beta escribió a nombre de Alfa';
  exception when insufficient_privilege then raise notice 'OK  [Beta no escribe en Alfa]';
  end;
end;
$$;

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambió ni borró', count(*), 2) from eje_de_plano where posicion = 0;

reset role;
delete from plano where id = 'a7000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar el plano se lleva sus ejes', count(*), 0) from eje_de_plano;

rollback;
