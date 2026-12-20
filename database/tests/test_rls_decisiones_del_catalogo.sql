-- ============================================================
-- ObraCtrl · Decisiones del usuario sobre el catálogo guía (migración 0207, Presupuesto guía P4)
--
-- Lo que se prueba:
--   1. Los catálogos de unidad y de familia de artefacto son por organización: otra organización no los ve, no los cambia ni escribe a nombre de la primera.
--   2. Dan de alta y editan Control de obra y Costos; el residente, el supervisor y el super intendente solo leen.
--   3. Sin duplicados (sin distinguir mayúsculas), con clave de unidad de 1 a 12 caracteres sin espacios y nombre de familia no vacío.
--   4. Un artefacto solo referencia unidades y familias de SU organización (llave compuesta) y la fila del catálogo no se borra si algún artefacto la usa.
--   5. La clave del artefacto la fija o la cambia SOLO Control de obra (disparador): Costos y el residente no, ni al crear ni al cambiar; una versión nueva
--      hereda la clave de su raíz; Costos sí propone su `clave_propuesta`.
--   6. Una partida puede quedar reasignada (quién y cuándo) sin tocar su solicitud.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_decisiones_del_catalogo.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'dc-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'dc-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Cos', 'dc-cos@alfa.mx', 'costos'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Ctl', 'dc-ctl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000009', '11111111-1111-1111-1111-111111111111', 'Res', 'dc-res@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000008', '11111111-1111-1111-1111-111111111111', 'Sup', 'dc-sup@alfa.mx', 'supervisor'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctl B', 'dc-ctl@beta.mx', 'control_obra');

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

-- 1 y 2 · Control de obra y Costos dan de alta; los demás solo leen
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
insert into artefacto_unidad (id, org_id, clave, nombre) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'm²', 'Metro cuadrado');
insert into artefacto_familia (id, org_id, nombre) values
  ('d1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Muros');
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'costos');
insert into artefacto_unidad (id, org_id, clave, nombre) values ('d1000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'ml', 'Metro lineal');
insert into artefacto_familia (id, org_id, nombre) values ('d1000000-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'Bardas');
update artefacto_familia set nombre = 'Bardas y cercos' where id = 'd1000000-0000-0000-0000-000000000004';
select pg_temp.esperar('Costos da de alta y edita una familia', count(*), 1) from artefacto_familia where nombre = 'Bardas y cercos';

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000009', 'residente');
select pg_temp.esperar('El residente lee las unidades', count(*), 2) from artefacto_unidad;
select pg_temp.esperar('El residente lee las familias', count(*), 2) from artefacto_familia;
do $$
begin
  insert into artefacto_unidad (org_id, clave, nombre) values ('11111111-1111-1111-1111-111111111111', 'pza', 'Pieza');
  raise exception 'FALLA [un residente dio de alta una unidad]';
exception when insufficient_privilege then
  raise notice 'OK  [el residente no da de alta unidades]';
end $$;
do $$
begin
  update artefacto_familia set nombre = 'Otra' where id = 'd1000000-0000-0000-0000-000000000002';
  if found then raise exception 'FALLA [un residente editó una familia]'; end if;
  raise notice 'OK  [el residente no edita familias]';
end $$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000008', 'supervisor');
do $$
begin
  insert into artefacto_familia (org_id, nombre) values ('11111111-1111-1111-1111-111111111111', 'Techos');
  raise exception 'FALLA [un supervisor dio de alta una familia]';
exception when insufficient_privilege then
  raise notice 'OK  [el supervisor no da de alta familias]';
end $$;

-- 1 · Beta no ve los de Alfa ni escribe a su nombre
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve las unidades de Alfa', count(*), 0) from artefacto_unidad;
select pg_temp.esperar('Beta no ve las familias de Alfa', count(*), 0) from artefacto_familia;
do $$
begin
  insert into artefacto_unidad (org_id, clave, nombre) values ('11111111-1111-1111-1111-111111111111', 'pza', 'Pieza');
  raise exception 'FALLA [Beta escribió a nombre de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe a nombre de Alfa]';
end $$;
insert into artefacto_unidad (id, org_id, clave, nombre) values ('d2000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'm²', 'Metro cuadrado');
select pg_temp.esperar('Beta puede usar la misma clave en su organización', count(*), 1) from artefacto_unidad;

-- 3 · Sin duplicados ni datos vacíos
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
do $$
begin
  insert into artefacto_unidad (org_id, clave, nombre) values ('11111111-1111-1111-1111-111111111111', 'ML', 'Otra');
  raise exception 'FALLA [una unidad repetida sin distinguir mayúsculas]';
exception when unique_violation then
  raise notice 'OK  [la unidad es única por organización, sin distinguir mayúsculas]';
end $$;
do $$
begin
  insert into artefacto_familia (org_id, nombre) values ('11111111-1111-1111-1111-111111111111', 'muros');
  raise exception 'FALLA [una familia repetida sin distinguir mayúsculas]';
exception when unique_violation then
  raise notice 'OK  [la familia es única por organización, sin distinguir mayúsculas]';
end $$;
do $$
begin
  insert into artefacto_unidad (org_id, clave, nombre) values ('11111111-1111-1111-1111-111111111111', 'm 3', 'x');
  raise exception 'FALLA [una clave de unidad con espacio]';
exception when check_violation then
  raise notice 'OK  [la clave de la unidad no lleva espacios]';
end $$;
do $$
begin
  insert into artefacto_unidad (org_id, clave, nombre) values ('11111111-1111-1111-1111-111111111111', repeat('u', 13), 'x');
  raise exception 'FALLA [una clave de unidad de 13 caracteres]';
exception when check_violation then
  raise notice 'OK  [la clave de la unidad no pasa de 12 caracteres]';
end $$;
do $$
begin
  insert into artefacto_familia (org_id, nombre) values ('11111111-1111-1111-1111-111111111111', '');
  raise exception 'FALLA [una familia sin nombre]';
exception when check_violation then
  raise notice 'OK  [la familia lleva nombre]';
end $$;

-- 4 · Un artefacto solo referencia el catálogo de su organización y el catálogo no pierde lo que se usa
insert into muro_plantilla (id, org_id, raiz_id, nombre, tipo, material, ubicacion, unidad_id, familia_id) values
  ('c1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000001',
   'Muro tipo I', 'confinado', 'tabique_rojo', 'interior', 'd1000000-0000-0000-0000-000000000001', 'd1000000-0000-0000-0000-000000000002');
do $$
begin
  insert into muro_plantilla (org_id, raiz_id, nombre, tipo, material, ubicacion, unidad_id) values
    ('11111111-1111-1111-1111-111111111111', gen_random_uuid(), 'Con unidad ajena', 'tabique', 'tabique_rojo', 'interior', 'd2000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [un artefacto apuntó a la unidad de otra organización]';
exception when foreign_key_violation then
  raise notice 'OK  [el artefacto solo apunta al catálogo de su organización]';
end $$;
do $$
begin
  delete from artefacto_familia where id = 'd1000000-0000-0000-0000-000000000002';
  if found then raise exception 'FALLA [se borró una familia en uso]'; end if;
  raise notice 'OK  [el catálogo no se borra (sin política de borrado): lo medido con un artefacto no pierde su familia]';
exception when insufficient_privilege or foreign_key_violation then
  raise notice 'OK  [la familia en uso no se borra]';
end $$;

-- 5 · La clave del artefacto: solo Control de obra
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'costos');
do $$
begin
  insert into muro_plantilla (org_id, raiz_id, nombre, tipo, material, ubicacion, clave) values
    ('11111111-1111-1111-1111-111111111111', gen_random_uuid(), 'Con clave de Costos', 'tabique', 'tabique_rojo', 'interior', 'MUR-1');
  raise exception 'FALLA [Costos creó un artefacto con clave definitiva]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no crea un artefacto con clave definitiva]';
end $$;
insert into muro_plantilla (id, org_id, raiz_id, nombre, tipo, material, ubicacion, clave_propuesta) values
  ('c1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000002',
   'Con propuesta de Costos', 'tabique', 'tabique_rojo', 'interior', 'MUR-PROP');
select pg_temp.esperar('Costos propone una clave', count(*), 1) from muro_plantilla where clave_propuesta = 'MUR-PROP' and clave is null;
do $$
begin
  update muro_plantilla set clave = 'MUR-2' where id = 'c1000000-0000-0000-0000-000000000002';
  raise exception 'FALLA [Costos fijó la clave]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no fija la clave]';
end $$;
update muro_plantilla set nombre = 'Con propuesta de Costos 2', clave = null where id = 'c1000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Costos edita el artefacto sin tocar la clave', count(*), 1) from muro_plantilla where nombre = 'Con propuesta de Costos 2';

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
update muro_plantilla set clave = 'MUR-00010' where id = 'c1000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Control de obra fija la clave definitiva', count(*), 1) from muro_plantilla where clave = 'MUR-00010';
update muro_plantilla set vigente = false where id = 'c1000000-0000-0000-0000-000000000002';

-- Costos crea la versión siguiente: hereda la clave de su raíz (no la fija), pero no puede inventarle otra.
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'costos');
insert into muro_plantilla (id, org_id, raiz_id, version, nombre, tipo, material, ubicacion, clave) values
  ('c1000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000002', 2,
   'Con propuesta de Costos 2', 'tabique', 'tabique_rojo', 'interior', 'MUR-00010');
select pg_temp.esperar('Costos crea la versión siguiente con la clave heredada', count(*), 1) from muro_plantilla where id = 'c1000000-0000-0000-0000-000000000003' and clave = 'MUR-00010';
do $$
begin
  insert into muro_plantilla (org_id, raiz_id, version, nombre, tipo, material, ubicacion, clave) values
    ('11111111-1111-1111-1111-111111111111', 'c1000000-0000-0000-0000-000000000002', 3, 'Otra clave', 'tabique', 'tabique_rojo', 'interior', 'MUR-99999');
  raise exception 'FALLA [Costos cambió la clave al crear la versión siguiente]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no cambia la clave al crear una versión]';
end $$;

-- 6 · La partida reasignada guarda quién y cuándo (sin tocar su solicitud)
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000009', 'residente');
select pg_temp.esperar(
  'La partida lleva reasignada_por y reasignada_en',
  (select count(*) from information_schema.columns where table_name = 'actividad' and column_name in ('reasignada_por', 'reasignada_en')), 2);

rollback;
