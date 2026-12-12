-- ============================================================
-- ObraCtrl · Recintos descartados (migración 0176)
-- Se prueba: 1) quien ve la obra lee y escribe las firmas descartadas de su hoja; 2) otra organización no las ve, no las cambia ni escribe en una hoja ajena;
-- 3) una firma no se descarta dos veces en la misma hoja y versión.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_recinto_descartado.sql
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

set local role obractrl_api;

-- 1 · Control de obra descarta y lee
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into recinto_descartado (org_id, plano_id, version_plano, firma, autor_id) values
  ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'abc123', 'aaaaaaaa-0000-0000-0000-000000000001');
select pg_temp.esperar('Control de obra ve el recinto descartado', count(*), 1) from recinto_descartado;

-- 3 · No se descarta dos veces
do $$
begin
  insert into recinto_descartado (org_id, plano_id, version_plano, firma) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'abc123');
  raise exception 'FALLA [se descartó dos veces la misma firma]';
exception when unique_violation then
  raise notice 'OK  [una firma no se descarta dos veces]';
end $$;

-- 2 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve lo descartado por Alfa', count(*), 0) from recinto_descartado;
delete from recinto_descartado;
do $$
begin
  insert into recinto_descartado (org_id, plano_id, version_plano, firma) values
    ('22222222-2222-2222-2222-222222222222', 'a7000000-0000-0000-0000-000000000001', 1, 'zzz');
  raise exception 'FALLA [Beta descartó un recinto en la hoja de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no descarta recintos en una hoja de Alfa]';
end $$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no borró lo descartado por Alfa', count(*), 1) from recinto_descartado;

rollback;
