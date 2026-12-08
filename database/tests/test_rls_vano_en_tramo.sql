-- ============================================================
-- ObraCtrl · Vanos solo sobre un tramo de la red de muros; puerta o ventana como concepto por pieza (migración 0171, fase 2.3)
--
-- Lo que se prueba:
--   1. Un vano (puerta, ventana…) solo entra sobre un tramo de la red y con su posición; un castillo sembrado sigue entrando en un muro suelto.
--   2. No se puede pasar un vano a un muro suelto con un UPDATE.
--   3. El tipo de vano (vano_version) guarda su concepto por pieza y sus jambas, y el vano su concepto y sus jambas propios, por organización.
--   4. Otra organización no ve ni cambia el concepto ni las jambas de Alfa.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_vano_en_tramo.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;


insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'vt-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'vt-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'vt-ctrl@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'vt-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into plano (id, org_id, obra_id, nombre, archivo_url) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'P', 'r2://p');
-- Un tramo de la red (a8…01) y un muro suelto (a8…02).
insert into trazo (id, org_id, plano_id, version_plano, fuente, autor_id, geometria, grosor_m, alineacion) values
  ('a8000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 0, 4 0)', 0), 0.15, 'centro'),
  ('a8000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, 'pdf',
   'aaaaaaaa-0000-0000-0000-000000000001', ST_GeomFromText('LINESTRING(0 5, 4 5)', 0), 0.15, 'centro');
insert into muro_nodo (id, org_id, plano_id, version_plano, geometria) values
  ('b1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(0 0)', 0)),
  ('b1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001', 1, ST_GeomFromText('POINT(4 0)', 0));
insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id) values
  ('a8000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a7000000-0000-0000-0000-000000000001',
   'b1000000-0000-0000-0000-000000000001', 'b1000000-0000-0000-0000-000000000002');
insert into concepto (id, org_id, clave, descripcion) values
  ('c1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'CAR-02010', 'Puerta de intercomunicación');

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

-- 1 · Alfa pone vanos sobre su tramo
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into vano (org_id, trazo_id, clave, tipo, ancho_m, alto_m, posicion_m) values
  ('11111111-1111-1111-1111-111111111111', 'a8000000-0000-0000-0000-000000000001', 'P-01', 'puerta', 0.9, 2.1, 1.5);
select pg_temp.esperar('Alfa pone una puerta sobre su tramo', count(*), 1) from vano where tipo = 'puerta';

do $$
begin
  insert into vano (org_id, trazo_id, clave, tipo, ancho_m, alto_m, posicion_m) values
    ('11111111-1111-1111-1111-111111111111', 'a8000000-0000-0000-0000-000000000002', 'P-02', 'puerta', 0.9, 2.1, 1.5);
  raise exception 'FALLA [una puerta en un muro suelto]';
exception when check_violation then
  raise notice 'OK  [un vano no entra en un muro que no es tramo]';
end $$;

do $$
begin
  insert into vano (org_id, trazo_id, clave, tipo, ancho_m, alto_m) values
    ('11111111-1111-1111-1111-111111111111', 'a8000000-0000-0000-0000-000000000001', 'P-03', 'puerta', 0.9, 2.1);
  raise exception 'FALLA [una puerta sin posición]';
exception when check_violation then
  raise notice 'OK  [un vano de tramo lleva su posición]';
end $$;

-- Un castillo sembrado a mano sigue entrando en un muro suelto (su retiro es otra fase).
insert into vano (org_id, trazo_id, clave, tipo, ancho_m, alto_m) values
  ('11111111-1111-1111-1111-111111111111', 'a8000000-0000-0000-0000-000000000002', 'K-01', 'castillo', 0.15, 3);
select pg_temp.esperar('el castillo sembrado entra en un muro suelto', count(*), 1) from vano where tipo = 'castillo';

-- 2 · No se muda un vano a un muro suelto
do $$
begin
  update vano set trazo_id = 'a8000000-0000-0000-0000-000000000002' where clave = 'P-01';
  raise exception 'FALLA [mudar un vano a un muro suelto]';
exception when check_violation then
  raise notice 'OK  [un vano no se muda a un muro suelto]';
end $$;

-- 3 · El tipo y el vano guardan su concepto y sus jambas
insert into vano_version (org_id, tipo, clave, ancho_m, alto_m, antepecho_m, concepto_id, jambas, propuesta_clave) values
  ('11111111-1111-1111-1111-111111111111', 'puerta', 'T-01', 0.9, 2.1, 0, 'c1000000-0000-0000-0000-000000000001', true, null),
  ('11111111-1111-1111-1111-111111111111', 'ventana', 'T-02', 1.2, 1.2, 0.9, null, false, 'NUEVO-T-02');
select pg_temp.esperar('el tipo guarda su concepto por pieza y sus jambas', count(*), 1) from vano_version where clave = 'T-01' and concepto_id is not null and jambas;
select pg_temp.esperar('el tipo guarda la propuesta de un concepto nuevo', count(*), 1) from vano_version where clave = 'T-02' and propuesta_clave = 'NUEVO-T-02';
update vano set version_id = (select id from vano_version where clave = 'T-01'), jambas = false, concepto_id = 'c1000000-0000-0000-0000-000000000001' where clave = 'P-01';
select pg_temp.esperar('el vano guarda su tipo, su concepto y sus jambas propios', count(*), 1) from vano where clave = 'P-01' and version_id is not null and concepto_id is not null and jambas is false;

-- 4 · Beta no ve ni cambia lo de Alfa
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los vanos de Alfa', count(*), 0) from vano;
select pg_temp.esperar('Beta no ve los tipos de Alfa', count(*), 0) from vano_version where clave in ('T-01', 'T-02');
update vano_version set jambas = false, concepto_id = null where clave = 'T-01';
update vano set jambas = true, concepto_id = null;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambió el tipo de Alfa', count(*), 1) from vano_version where clave = 'T-01' and concepto_id is not null and jambas;
select pg_temp.esperar('Beta no cambió el vano de Alfa', count(*), 1) from vano where clave = 'P-01' and concepto_id is not null and jambas is false;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into vano_version (org_id, tipo, clave, ancho_m, alto_m, antepecho_m, concepto_id) values
    ('11111111-1111-1111-1111-111111111111', 'puerta', 'T-09', 0.9, 2.1, 0, null);
  raise exception 'FALLA [Beta escribió un tipo a nombre de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe un tipo a nombre de Alfa]';
end $$;

rollback;
