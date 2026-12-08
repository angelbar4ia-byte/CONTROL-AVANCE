-- ============================================================
-- ObraCtrl · Ventanas, domos y canceles (migración 0173, fase 2.6)
--
-- Lo que se prueba:
--   1. Un cancel de baño solo entra en un espacio de tipo baño de su obra, y un baño con cancel no cambia de tipo.
--   2. Un domo entra en su obra; su hueco (trazo con domo_id) solo existe como hueco de otro trazo y se va con el domo.
--   3. El tipo de pieza (vano_version) acepta ventanal, cancel de acceso, cancel de baño y domo, y guarda su matriz de subcontrato; el cancel de acceso sale del piso.
--   4. Otra organización no ve ni cambia lo de Alfa, y no escribe a su nombre.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_carpinteria.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;


insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'cp-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'cp-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'cp-ctrl@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'cp-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into plano (id, org_id, obra_id, nombre, archivo_url) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'P', 'r2://p');
insert into espacio (id, org_id, obra_id, nombre, tipo) values
  ('e1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Baño 1', 'bano'),
  ('e1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Cocina', 'cocina');
insert into trazo (id, org_id, plano_id, version_plano, fuente, autor_id, geometria) values
  ('a8000000-0000-0000-0000-000000000009', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))', 0));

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

-- 3 · Los tipos nuevos del catálogo
insert into vano_version (id, org_id, tipo, clave, ancho_m, alto_m, antepecho_m, propuesta_clave, propuesta_subcontrato_clave) values
  ('f1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'ventanal', 'VT-09', 2.4, 1.5, 0.9, 'NUEVO-VT-09', 'NUEVO-SUB-VENTANAL'),
  ('f1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'cancel_acceso', 'CA-09', 2.4, 2.3, 0, null, null),
  ('f1000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'cancel_bano', 'CB-09', 1, 1.9, 0, null, null),
  ('f1000000-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'domo', 'D-09', 0.9, 0.9, 0, null, null);
select pg_temp.esperar('el catálogo acepta los tipos nuevos', count(*), 4) from vano_version where clave in ('VT-09', 'CA-09', 'CB-09', 'D-09');
select pg_temp.esperar('el tipo guarda la propuesta de su matriz de subcontrato', count(*), 1) from vano_version where clave = 'VT-09' and propuesta_subcontrato_clave = 'NUEVO-SUB-VENTANAL';
do $$
begin
  insert into vano_version (org_id, tipo, clave, ancho_m, alto_m, antepecho_m) values ('11111111-1111-1111-1111-111111111111', 'persiana', 'X-01', 1, 1, 0);
  raise exception 'FALLA [un tipo de pieza inventado]';
exception when check_violation then
  raise notice 'OK  [el tipo de pieza solo admite los de la lista]';
end $$;

-- 1 · Cancel de baño
insert into cancel_de_bano (id, org_id, obra_id, espacio_id, plano_id, version_plano, geometria, clave, version_id, alto_m) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'e1000000-0000-0000-0000-000000000001',
   'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('LINESTRING(1 1, 2 1)', 0), 'CB-09', 'f1000000-0000-0000-0000-000000000003', 1.9);
select pg_temp.esperar('Alfa pone un cancel en su baño', count(*), 1) from cancel_de_bano;
do $$
begin
  insert into cancel_de_bano (org_id, obra_id, espacio_id, plano_id, version_plano, geometria, clave, alto_m) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'e1000000-0000-0000-0000-000000000002',
     'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('LINESTRING(1 1, 2 1)', 0), 'CB-09', 1.9);
  raise exception 'FALLA [un cancel de baño en una cocina]';
exception when check_violation then
  raise notice 'OK  [el cancel de baño no entra en un espacio que no es baño]';
end $$;
do $$
begin
  insert into cancel_de_bano (org_id, obra_id, espacio_id, plano_id, version_plano, geometria, clave, alto_m) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'e1000000-0000-0000-0000-000000000001',
     'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('LINESTRING(1 1, 1 1, 2 1)', 0), 'CB-09', 1.9);
  raise exception 'FALLA [un cancel con tres puntos]';
exception when check_violation then
  raise notice 'OK  [el cancel de baño es una línea de dos puntos]';
end $$;
do $$
begin
  update espacio set tipo = 'cocina' where id = 'e1000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [un baño con cancel dejó de ser baño]';
exception when check_violation then
  raise notice 'OK  [un baño con cancel no cambia de tipo]';
end $$;

-- 2 · Domo y su hueco
insert into domo (id, org_id, obra_id, plano_id, version_plano, centro, ancho_m, largo_m, clave, version_id, losa_trazo_id) values
  ('d2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000001', 1,
   ST_GeomFromText('POINT(5 5)', 0), 0.9, 0.9, 'D-09', 'f1000000-0000-0000-0000-000000000004', 'a8000000-0000-0000-0000-000000000009');
select pg_temp.esperar('Alfa pone un domo', count(*), 1) from domo;
insert into trazo (id, org_id, plano_id, version_plano, fuente, autor_id, geometria, hueco_de, domo_id) values
  ('a8000000-0000-0000-0000-000000000010', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('POLYGON((4.55 4.55, 5.45 4.55, 5.45 5.45, 4.55 5.45, 4.55 4.55))', 0),
   'a8000000-0000-0000-0000-000000000009', 'd2000000-0000-0000-0000-000000000001');
select pg_temp.esperar('el domo deja su hueco en la losa', count(*), 1) from trazo where domo_id is not null and hueco_de is not null;
select pg_temp.esperar('la losa se mide sobre el área real (100 − 0.81)', count(*), 1)
  from trazo t where t.id = 'a8000000-0000-0000-0000-000000000009' and round(ST_Area(app.geometria_efectiva(t.id, t.geometria))::numeric, 2) = 99.19;
do $$
begin
  insert into trazo (org_id, plano_id, version_plano, fuente, autor_id, geometria, domo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf', 'aaaaaaaa-0000-0000-0000-000000000001',
     ST_GeomFromText('POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))', 0), 'd2000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [un trazo con domo_id que no es hueco]';
exception when check_violation then
  raise notice 'OK  [el marcador del domo solo va en un hueco]';
end $$;

-- 4 · Beta no ve ni cambia lo de Alfa
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los canceles de Alfa', count(*), 0) from cancel_de_bano;
select pg_temp.esperar('Beta no ve los domos de Alfa', count(*), 0) from domo;
select pg_temp.esperar('Beta no ve los tipos nuevos de Alfa', count(*), 0) from vano_version where clave in ('VT-09', 'CA-09', 'CB-09', 'D-09');
update domo set ancho_m = 3;
update cancel_de_bano set alto_m = 3;
delete from domo;
delete from cancel_de_bano;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambió ni borró el domo de Alfa', count(*), 1) from domo where ancho_m = 0.9;
select pg_temp.esperar('Beta no cambió ni borró el cancel de Alfa', count(*), 1) from cancel_de_bano where alto_m = 1.9;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into domo (org_id, obra_id, plano_id, version_plano, centro, ancho_m, largo_m, clave) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(1 1)', 0), 0.9, 0.9, 'D-08');
  raise exception 'FALLA [Beta escribió un domo a nombre de Alfa]';
exception when insufficient_privilege or check_violation then
  raise notice 'OK  [Beta no escribe un domo a nombre de Alfa]';
end $$;
do $$
begin
  insert into cancel_de_bano (org_id, obra_id, espacio_id, plano_id, version_plano, geometria, clave, alto_m) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'e1000000-0000-0000-0000-000000000001',
     'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('LINESTRING(1 1, 2 1)', 0), 'CB-08', 1.9);
  raise exception 'FALLA [Beta escribió un cancel a nombre de Alfa]';
exception when insufficient_privilege or check_violation then
  raise notice 'OK  [Beta no escribe un cancel a nombre de Alfa]';
end $$;

-- Quitar el domo se lleva su hueco.
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
delete from domo where id = 'd2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('el hueco se va con su domo', count(*), 0) from trazo where domo_id is not null;

rollback;
