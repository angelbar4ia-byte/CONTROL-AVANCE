-- ============================================================
-- ObraCtrl · Volver a medir lo dibujado al calibrar (migración 0239)
-- Se prueba: un residente de la obra recalcula el contorno dibujado y la subzona sin ser Control de obra; otra organización y un residente sin esa obra no cambian nada;
-- el de m² ajustados conserva su area_m2 y su paño sigue a la escala; el cuarto de la red y el polígono no se tocan.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_reescalar_dibujados.sql
-- ============================================================
\set ON_ERROR_STOP on
\set QUIET on
begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'rd-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'rd-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Res', 'rd-res@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res dos', 'rd-res2@alfa.mx', 'residente'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'rd-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
-- La hoja ya trae la escala nueva: 1 unidad = 2 m.
insert into plano (id, org_id, obra_id, nombre, archivo_url, escala_m_por_unidad, escala_referencia) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'PB', 'r2://p', 2,
   '{"punto_a":[0,0],"punto_b":[1,0],"distancia_m":"2"}');
insert into espacio (id, org_id, obra_id, nombre, tipo, contorno_origen, plano_id, version_plano, geometria_pano, area_m2, area_pano_m2, area_ajustada) values
  ('e1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Dibujado', 'sala', 'dibujado',
   'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POLYGON((0 0, 4 0, 4 3, 0 3, 0 0))', 0), 12, 12, false),
  ('e1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Ajustado', 'sala', 'dibujado',
   'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POLYGON((10 0, 14 0, 14 3, 10 3, 10 0))', 0), 7.5, 12, true),
  ('e1000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'De la red', 'sala', 'red',
   'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POLYGON((20 0, 24 0, 24 3, 20 3, 20 0))', 0), 12, 12, false);
insert into espacio_subzona (org_id, obra_id, espacio_id, nombre, geometria, area_m2) values
  ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'e1000000-0000-0000-0000-000000000001', 'Charola',
   ST_GeomFromText('POLYGON((0 0, 2 0, 2 1, 0 1, 0 0))', 0), 2);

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

-- 1 · Otra organización y un residente sin esa obra no cambian nada
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no recalcula la hoja de Alfa', app.plano_reescalar_dibujados('a7000000-0000-0000-0000-000000000001'), 0);
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
select pg_temp.esperar('Un residente sin la obra no recalcula', app.plano_reescalar_dibujados('a7000000-0000-0000-0000-000000000001'), 0);
reset role;
select pg_temp.esperar('Nada cambió', (select count(*) from espacio where area_pano_m2 = 12) + (select count(*) from espacio_subzona where area_m2 = 2), 4);

-- 2 · El residente de la obra recalcula sin editar espacios
set local role obractrl_api;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.esperar('El residente de la obra recalcula los dos dibujados y la subzona', app.plano_reescalar_dibujados('a7000000-0000-0000-0000-000000000001'), 3);
select pg_temp.esperar('El dibujado mide 48 m²', count(*), 1) from espacio where nombre = 'Dibujado' and area_m2 = 48 and area_pano_m2 = 48
  and ST_Equals(geometria_pano, ST_GeomFromText('POLYGON((0 0, 4 0, 4 3, 0 3, 0 0))', 0));
select pg_temp.esperar('La subzona mide 8 m²', count(*), 1) from espacio_subzona where area_m2 = 8;
select pg_temp.esperar('El de m² ajustados los conserva y su paño mide 48 m²', count(*), 1) from espacio where nombre = 'Ajustado' and area_m2 = 7.5 and area_pano_m2 = 48;
select pg_temp.esperar('El de la red no se toca', count(*), 1) from espacio where nombre = 'De la red' and area_m2 = 12 and area_pano_m2 = 12;

rollback;
