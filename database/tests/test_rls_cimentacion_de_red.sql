-- ============================================================
-- ObraCtrl · Cimentación como red por nodos (migración 0171)
--
-- Lo que se prueba:
--   1. Control de obra tipa los tramos de cimentación; quien solo traza (Residente) los lee y NO puede tipar, cambiar ni borrar.
--   2. Otra organización no ve, no cambia, no borra y no escribe tipos a nombre de la primera.
--   3. Restricciones: el tipo es de la lista; la clave del elemento no va vacía; un tramo SOLO se tipa en una hoja del nivel de cimentación (no en una de planta) y la fila debe
--      decir el nivel de su hoja.
--   4. Borrar el tramo se lleva su tipo; borrar la obra se lleva todo.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_cimentacion_de_red.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'cm-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'cm-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'cm-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res', 'cm-res@alfa.mx', 'residente'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'cm-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000002', true);
insert into nivel (id, org_id, clave, descripcion, orden) values
  ('a4000000-0000-0000-0000-000000000000', '11111111-1111-1111-1111-111111111111', 'CM-0', 'Cimentación', 0),
  ('a4000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'CM-1', 'Planta baja', 1);
insert into nivel_de_obra (id, org_id, obra_id, nivel_id, tipo, cota_piso_m) values
  ('a5000000-0000-0000-0000-000000000000', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a4000000-0000-0000-0000-000000000000', 'cimentacion', -0.6),
  ('a5000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a4000000-0000-0000-0000-000000000001', 'planta', 0);
insert into plano (id, org_id, obra_id, nombre, archivo_url, nivel_de_obra_id) values
  ('a7000000-0000-0000-0000-000000000000', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'CIM', 'r2://c', 'a5000000-0000-0000-0000-000000000000'),
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'PB', 'r2://p', 'a5000000-0000-0000-0000-000000000001');
-- Dos tramos en la hoja de cimentación (0 0 → 6 0 → 6 4) y uno en la de planta.
insert into trazo (id, org_id, plano_id, version_plano, fuente, autor_id, geometria, grosor_m, alineacion) values
  ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000000', 1, 'pdf', 'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 0, 6 0)', 0), 0.4, 'centro'),
  ('a8000000-0000-0000-0000-00000000000b', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000000', 1, 'pdf', 'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(6 0, 6 4)', 0), 0.4, 'centro'),
  ('a8000000-0000-0000-0000-00000000000c', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf', 'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 0, 6 0)', 0), 0.15, 'centro');
insert into muro_nodo (id, org_id, plano_id, version_plano, geometria) values
  ('b1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000000', 1, ST_GeomFromText('POINT(0 0)', 0)),
  ('b1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000000', 1, ST_GeomFromText('POINT(6 0)', 0)),
  ('b1000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000000', 1, ST_GeomFromText('POINT(6 4)', 0)),
  ('b1000000-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(0 0)', 0)),
  ('b1000000-0000-0000-0000-000000000005', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(6 0)', 0));
insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id) values
  ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000000', 'b1000000-0000-0000-0000-000000000001', 'b1000000-0000-0000-0000-000000000002'),
  ('a8000000-0000-0000-0000-00000000000b', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000000', 'b1000000-0000-0000-0000-000000000002', 'b1000000-0000-0000-0000-000000000003'),
  ('a8000000-0000-0000-0000-00000000000c', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 'b1000000-0000-0000-0000-000000000004', 'b1000000-0000-0000-0000-000000000005');
set constraints all immediate;
set constraints all deferred;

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

-- 1 · Control de obra tipa los tramos de cimentación
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into cimentacion_tramo (trazo_id, org_id, obra_id, nivel_de_obra_id, tipo, elemento_clave) values
  ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a5000000-0000-0000-0000-000000000000', 'cimiento_mamposteria', 'CIM-01010'),
  ('a8000000-0000-0000-0000-00000000000b', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a5000000-0000-0000-0000-000000000000', 'zapata_corrida', 'ZAP-CORRIDA');
select pg_temp.esperar('Control de obra ve sus dos tipos', count(*), 2) from cimentacion_tramo;
update cimentacion_tramo set tipo = 'cadena_desplante', elemento_clave = 'BAP-03010' where trazo_id = 'a8000000-0000-0000-0000-00000000000b';
select pg_temp.esperar('Control de obra cambia el tipo', count(*), 1) from cimentacion_tramo where tipo = 'cadena_desplante';

-- 3 · Restricciones
do $$
begin
  insert into cimentacion_tramo (trazo_id, org_id, obra_id, nivel_de_obra_id, tipo) values
    ('a8000000-0000-0000-0000-00000000000c', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a5000000-0000-0000-0000-000000000001', 'zapata_corrida');
  raise exception 'FALLA [se tipó un tramo de una hoja de planta]';
exception when check_violation then
  raise notice 'OK  [un tramo de una hoja de planta no se tipa como cimentación]';
end $$;
do $$
begin
  update cimentacion_tramo set nivel_de_obra_id = 'a5000000-0000-0000-0000-000000000001' where trazo_id = 'a8000000-0000-0000-0000-00000000000a';
  raise exception 'FALLA [la fila dijo otro nivel que el de su hoja]';
exception when check_violation then
  raise notice 'OK  [la fila debe decir el nivel de su hoja]';
end $$;
do $$
begin
  update cimentacion_tramo set tipo = 'columpio' where trazo_id = 'a8000000-0000-0000-0000-00000000000a';
  raise exception 'FALLA [un tipo fuera de la lista]';
exception when check_violation then
  raise notice 'OK  [el tipo es de la lista]';
end $$;
do $$
begin
  update cimentacion_tramo set elemento_clave = '   ' where trazo_id = 'a8000000-0000-0000-0000-00000000000a';
  raise exception 'FALLA [una clave vacía]';
exception when check_violation then
  raise notice 'OK  [la clave del elemento no va vacía]';
end $$;

-- 1 · El Residente lee pero no escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
select pg_temp.esperar('El Residente ve los tipos de su obra', count(*), 2) from cimentacion_tramo;
update cimentacion_tramo set tipo = 'contratrabe';
delete from cimentacion_tramo;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('El Residente no cambia ni borra tipos', count(*), 2) from cimentacion_tramo where tipo <> 'contratrabe';
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
do $$
begin
  insert into cimentacion_tramo (trazo_id, org_id, obra_id, nivel_de_obra_id, tipo) values
    ('a8000000-0000-0000-0000-00000000000a', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a5000000-0000-0000-0000-000000000000', 'zapata_corrida')
  on conflict (trazo_id) do nothing;
  raise exception 'FALLA [el Residente tipó un tramo]';
exception when insufficient_privilege then
  raise notice 'OK  [el Residente no tipa tramos]';
end $$;

-- 2 · Otra organización no ve, no cambia, no borra y no escribe a nombre de Alfa
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los tipos de Alfa', count(*), 0) from cimentacion_tramo;
update cimentacion_tramo set tipo = 'contratrabe';
delete from cimentacion_tramo;
do $$
begin
  insert into cimentacion_tramo (trazo_id, org_id, obra_id, nivel_de_obra_id, tipo) values
    ('a8000000-0000-0000-0000-00000000000b', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a5000000-0000-0000-0000-000000000000', 'zapata_corrida');
  raise exception 'FALLA [Beta tipó un tramo a nombre de Alfa]';
exception when insufficient_privilege or unique_violation then
  raise notice 'OK  [Beta no tipa tramos de Alfa]';
end $$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambia ni borra tipos de Alfa', count(*), 2) from cimentacion_tramo where tipo in ('cimiento_mamposteria', 'cadena_desplante');

-- 4 · Cascadas
delete from muro_tramo where trazo_id = 'a8000000-0000-0000-0000-00000000000a';
select pg_temp.esperar('Borrar el tramo se lleva su tipo', count(*), 1) from cimentacion_tramo;
delete from obra where id = 'a3000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la obra se lleva sus tipos', count(*), 0) from cimentacion_tramo;

rollback;
