-- ============================================================
-- ObraCtrl · Catálogo de artefactos: clave, unidad y familia de la plantilla de muro (migración 0206, Presupuesto guía P3)
--
-- Lo que se prueba:
--   1. Costos da de alta un artefacto con unidad y familia del catálogo (0207) y su clave PROPUESTA; Control de obra fija la clave definitiva.
--   2. La clave es única por organización (sin distinguir mayúsculas) entre las versiones VIGENTES: la versión vieja de una plantilla conserva la suya
--      y la nueva puede llevar la misma; otra organización puede usar la misma clave.
--   3. Otra organización no ve las claves de la primera ni las cambia.
--   4. La clave no lleva espacios ni pasa de 40 caracteres; la unidad y la familia son filas del catálogo.
--   5. Una plantilla sin clave es válida (las que ya existían) y varias sin clave no chocan entre sí.
-- (Actualizada en la 0207: la unidad y la familia ya no son texto libre; la clave solo la fija Control de obra. Eso se prueba aparte en
-- test_rls_decisiones_del_catalogo.sql.)
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_catalogo_de_artefactos.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'ca-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'ca-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Cos', 'ca-cos@alfa.mx', 'costos'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Ctl', 'ca-ctl@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctl B', 'ca-cos@beta.mx', 'control_obra');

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

insert into artefacto_unidad (id, org_id, clave, nombre) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'm²', 'Metro cuadrado'),
  ('d2000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'm²', 'Metro cuadrado');
insert into artefacto_familia (id, org_id, nombre) values
  ('d1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Muros'),
  ('d2000000-0000-0000-0000-000000000002', '22222222-2222-2222-2222-222222222222', 'Muros');

set local role obractrl_api;

-- 1 · Costos da de alta un artefacto con su clave PROPUESTA, unidad y familia; Control de obra fija la clave definitiva
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'costos');
insert into muro_plantilla (id, org_id, raiz_id, nombre, tipo, material, ubicacion, propuso_id, propuso_rol, clave_propuesta, unidad_id, familia_id) values
  ('c1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001',
   'Muro confinado tipo I', 'confinado', 'tabique_rojo', 'interior', 'aaaaaaaa-0000-0000-0000-000000000001', 'costos', 'MURO-CONF-01',
   'd1000000-0000-0000-0000-000000000001', 'd1000000-0000-0000-0000-000000000002');
select pg_temp.esperar('Costos da de alta un artefacto con clave propuesta, unidad y familia', count(*), 1)
  from muro_plantilla where clave is null and clave_propuesta = 'MURO-CONF-01' and unidad_id is not null and familia_id is not null;

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
update muro_plantilla set clave = 'MUR-00010' where id = 'c1000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Control de obra da la clave definitiva', count(*), 1) from muro_plantilla where clave = 'MUR-00010';

-- 2 · Única por organización, sin distinguir mayúsculas, solo entre las vigentes
do $$
begin
  insert into muro_plantilla (org_id, raiz_id, nombre, tipo, material, ubicacion, clave) values
    ('11111111-1111-1111-1111-111111111111', gen_random_uuid(), 'Otro muro', 'tabique', 'tabique_rojo', 'interior', 'mur-00010');
  raise exception 'FALLA [dos artefactos vigentes con la misma clave]';
exception when unique_violation then
  raise notice 'OK  [la clave es única por organización, sin distinguir mayúsculas]';
end $$;

-- La versión 1 se retira y nace la 2 con la misma clave: no choca.
update muro_plantilla set vigente = false where id = 'c1000000-0000-0000-0000-000000000001';
insert into muro_plantilla (id, org_id, raiz_id, version, nombre, tipo, material, ubicacion, clave, unidad_id, familia_id) values
  ('c1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001', 2,
   'Muro confinado tipo I', 'confinado', 'tabique_rojo', 'interior', 'MUR-00010',
   'd1000000-0000-0000-0000-000000000001', 'd1000000-0000-0000-0000-000000000002');
select pg_temp.esperar('la versión nueva conserva la clave de la anterior', count(*), 2) from muro_plantilla where clave = 'MUR-00010';
select pg_temp.esperar('solo una versión vigente lleva la clave', count(*), 1) from muro_plantilla where clave = 'MUR-00010' and vigente;

-- 3 · Beta no ve las claves de Alfa, no las cambia y puede usar la misma
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve las claves de Alfa', count(*), 0) from muro_plantilla where clave is not null;
update muro_plantilla set clave = 'X-1';
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
insert into muro_plantilla (org_id, raiz_id, nombre, tipo, material, ubicacion, clave, unidad_id, familia_id) values
  ('22222222-2222-2222-2222-222222222222', gen_random_uuid(), 'Muro de Beta', 'tabique', 'tabique_rojo', 'interior', 'MUR-00010',
   'd2000000-0000-0000-0000-000000000001', 'd2000000-0000-0000-0000-000000000002');
select pg_temp.esperar('Beta puede usar la misma clave en su organización', count(*), 1) from muro_plantilla where clave = 'MUR-00010';
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
select pg_temp.esperar('Beta no cambió las claves de Alfa', count(*), 2) from muro_plantilla where clave = 'MUR-00010';

-- 4 · La clave no lleva espacios ni pasa de 40; la unidad y la familia no quedan vacías
do $$
begin
  insert into muro_plantilla (org_id, raiz_id, nombre, tipo, material, ubicacion, clave) values
    ('11111111-1111-1111-1111-111111111111', gen_random_uuid(), 'Con espacio', 'tabique', 'tabique_rojo', 'interior', 'MURO 02');
  raise exception 'FALLA [una clave con espacios]';
exception when check_violation then
  raise notice 'OK  [la clave no lleva espacios]';
end $$;
do $$
begin
  insert into muro_plantilla (org_id, raiz_id, nombre, tipo, material, ubicacion, clave) values
    ('11111111-1111-1111-1111-111111111111', gen_random_uuid(), 'Larga', 'tabique', 'tabique_rojo', 'interior', repeat('A', 41));
  raise exception 'FALLA [una clave de 41 caracteres]';
exception when check_violation then
  raise notice 'OK  [la clave no pasa de 40 caracteres]';
end $$;
do $$
begin
  insert into artefacto_unidad (org_id, clave, nombre) values ('11111111-1111-1111-1111-111111111111', '  ', 'x');
  raise exception 'FALLA [una unidad vacía en el catálogo]';
exception when check_violation then
  raise notice 'OK  [la unidad del catálogo no queda vacía]';
end $$;
do $$
begin
  insert into artefacto_familia (org_id, nombre) values ('11111111-1111-1111-1111-111111111111', '');
  raise exception 'FALLA [una familia vacía en el catálogo]';
exception when check_violation then
  raise notice 'OK  [la familia del catálogo no queda vacía]';
end $$;

-- 5 · Sin clave es válido y varias sin clave no chocan
insert into muro_plantilla (org_id, raiz_id, nombre, tipo, material, ubicacion) values
  ('11111111-1111-1111-1111-111111111111', gen_random_uuid(), 'Sin clave 1', 'tabique', 'tabique_rojo', 'interior'),
  ('11111111-1111-1111-1111-111111111111', gen_random_uuid(), 'Sin clave 2', 'tabique', 'tabique_rojo', 'interior');
select pg_temp.esperar('varios artefactos sin clave conviven', count(*), 2) from muro_plantilla where clave is null and nombre like 'Sin clave%';

rollback;
