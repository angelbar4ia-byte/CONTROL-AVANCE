-- ============================================================
-- ObraCtrl · Aislamiento RLS de la aceptación por parte
-- Migración 0179 (`parte_aceptacion`, `parte_aceptacion_linea`) · Spec §12.4 · fase 4.1 del reordenamiento del Cuantificador.
--
-- Las dos tablas solo se agregan: lo que se aceptó no se reescribe ni se borra.
--
-- Lo que se prueba:
--   1. El alcance por rol se hereda de la obra (residente, supervisor, control de obra).
--   2. Nadie ve la aceptación de otra organización.
--   3. La escritura no es más ancha que la lectura (ni la cabecera ni sus líneas).
--   4. No se reescribe ni se borra (por privilegio).
--   5. Sin contexto (anónimo) no se ve nada.
--   6. Borrar la obra se lleva sus aceptaciones y sus líneas.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_aceptacion_por_parte.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'ac-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'ac-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Res Uno',  'ac-res1@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res Dos',  'ac-res2@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Sup Uno',  'ac-sup1@alfa.mx', 'supervisor'),
  ('aaaaaaaa-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'Ctrl Uno', 'ac-ctrl1@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Res Beta', 'ac-res1@beta.mx', 'residente'),
  ('bbbbbbbb-0000-0000-0000-000000000004', '22222222-2222-2222-2222-222222222222', 'Ctrl Beta', 'ac-ctrl1@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values
  ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAGNOLIA', 'Magnolia'),
  ('b1000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'ENCINO', 'Encino');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRESNO', 'Fresno'),
  ('b2000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'b1000000-0000-0000-0000-000000000001', 'OLMO', 'Olmo');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'FRESNO 01', 'aaaaaaaa-0000-0000-0000-000000000001', true),
  ('a3000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'FRESNO 02', 'aaaaaaaa-0000-0000-0000-000000000002', true),
  ('b3000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'b2000000-0000-0000-0000-000000000001', 'OLMO 01', 'bbbbbbbb-0000-0000-0000-000000000001', true);
insert into supervisor_residente (org_id, supervisor_id, residente_id) values
  ('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'aaaaaaaa-0000-0000-0000-000000000001');

insert into parte_aceptacion (id, org_id, obra_id, clave, usuario_id, rol, importe_antes, importe_despues, n_cambios) values
  ('c1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'sin_etapa:-', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra', 1000, 1250, 1),
  ('c1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000003', 'sin_etapa:-', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra', 500, 400, 1),
  ('c1000000-0000-0000-0000-000000000003', '22222222-2222-2222-2222-222222222222', 'b3000000-0000-0000-0000-000000000001', 'sin_etapa:-', 'bbbbbbbb-0000-0000-0000-000000000004', 'control_obra', 10, 20, 1);
insert into parte_aceptacion_linea (org_id, aceptacion_id, concepto_clave, descripcion, cant_antes, cant_despues, precio, delta_importe) values
  ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 'C-1', 'Muro', 10, 12.5, 100, 250),
  ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000002', 'C-1', 'Muro', 5, 4, 100, -100),
  ('22222222-2222-2222-2222-222222222222', 'c1000000-0000-0000-0000-000000000003', 'C-9', 'Losa', 1, 2, 10, 10);

create or replace function pg_temp.esperar(p_caso text, p_obtenido bigint, p_esperado bigint)
returns void language plpgsql as $$
begin
  if p_obtenido is distinct from p_esperado then
    raise exception 'FALLA [%]: se esperaban % filas, se vieron %', p_caso, p_esperado, p_obtenido;
  end if;
  raise notice 'OK  [%] -> % filas', p_caso, p_obtenido;
end;
$$;
create or replace function pg_temp.como(p_org uuid, p_usuario uuid, p_rol text)
returns void language plpgsql as $$
begin
  perform set_config('app.org_id', p_org::text, true);
  perform set_config('app.usuario_id', p_usuario::text, true);
  perform set_config('app.rol', p_rol, true);
end;
$$;

set local role obractrl_api;

-- 1 · El alcance se hereda de la obra
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.esperar('residente ve la aceptación de su obra', count(*), 1) from parte_aceptacion;
select pg_temp.esperar('residente ve las líneas de su obra', count(*), 1) from parte_aceptacion_linea;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'supervisor');
select pg_temp.esperar('supervisor ve solo la de su residente', count(*), 1) from parte_aceptacion;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra');
select pg_temp.esperar('control ve la de toda su org', count(*), 2) from parte_aceptacion;
select pg_temp.esperar('control ve las líneas de toda su org', count(*), 2) from parte_aceptacion_linea;

-- 2 · Beta no ve lo de Alfa
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000004', 'control_obra');
select pg_temp.esperar('Beta solo ve la suya', count(*), 1) from parte_aceptacion;
select pg_temp.esperar('Beta solo ve sus líneas', count(*), 1) from parte_aceptacion_linea;
select pg_temp.esperar('Beta no ve la de Alfa', count(*), 0) from parte_aceptacion where org_id = '11111111-1111-1111-1111-111111111111';

-- 3 · La escritura no es más ancha que la lectura
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
do $$
begin
  insert into parte_aceptacion (org_id, obra_id, clave, usuario_id, rol, importe_antes, importe_despues) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000003', 'etapa:x', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente', 0, 0);
  raise exception 'FALLA [aceptación en obra ajena]: el INSERT debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [aceptación en obra ajena] -> rechazado por RLS';
end;
$$;
do $$
begin
  insert into parte_aceptacion_linea (org_id, aceptacion_id, descripcion, cant_antes, cant_despues, delta_importe) values
    ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000002', 'x', 0, 1, 1);
  raise exception 'FALLA [línea en obra ajena]: el INSERT debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [línea en obra ajena] -> rechazado por RLS';
end;
$$;
do $$
begin
  insert into parte_aceptacion (org_id, obra_id, clave, usuario_id, rol, importe_antes, importe_despues) values
    ('22222222-2222-2222-2222-222222222222', 'b3000000-0000-0000-0000-000000000001', 'etapa:x', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente', 0, 0);
  raise exception 'FALLA [aceptación a nombre de otra org]: el INSERT debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [aceptación a nombre de otra org] -> rechazado por RLS';
end;
$$;
insert into parte_aceptacion (org_id, obra_id, clave, usuario_id, rol, importe_antes, importe_despues, n_cambios) values
  ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'etapa:y', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente', 1, 2, 0);
select pg_temp.esperar('en su obra sí escribe', count(*), 2) from parte_aceptacion;

-- 4 · No se reescribe ni se borra
do $$
begin
  update parte_aceptacion set nota = 'reescrita';
  raise exception 'FALLA [reescribir aceptación]: el UPDATE debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [reescribir aceptación] -> sin permiso';
end;
$$;
do $$
begin
  delete from parte_aceptacion;
  raise exception 'FALLA [borrar aceptación]: el DELETE debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [borrar aceptación] -> sin permiso';
end;
$$;
do $$
begin
  update parte_aceptacion_linea set cant_despues = 0;
  raise exception 'FALLA [reescribir línea]: el UPDATE debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [reescribir línea] -> sin permiso';
end;
$$;
do $$
begin
  delete from parte_aceptacion_linea;
  raise exception 'FALLA [borrar línea]: el DELETE debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [borrar línea] -> sin permiso';
end;
$$;

-- 5 · Sin contexto (anónimo) no se ve nada
select pg_temp.como('00000000-0000-0000-0000-000000000000', '00000000-0000-0000-0000-000000000000', 'anonimo');
select pg_temp.esperar('anónimo no ve aceptaciones', count(*), 0) from parte_aceptacion;
select pg_temp.esperar('anónimo no ve líneas', count(*), 0) from parte_aceptacion_linea;

-- 6 · Borrar la obra se lleva sus aceptaciones y sus líneas
reset role;
delete from obra where id = 'a3000000-0000-0000-0000-000000000003';
select pg_temp.esperar('la aceptación sigue a su obra', count(*), 0) from parte_aceptacion where obra_id = 'a3000000-0000-0000-0000-000000000003';
select pg_temp.esperar('las líneas siguen a su aceptación', count(*), 0) from parte_aceptacion_linea where aceptacion_id = 'c1000000-0000-0000-0000-000000000002';

rollback;
