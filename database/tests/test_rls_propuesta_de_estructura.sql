-- ============================================================
-- ObraCtrl · Propuestas de versión de concepto de los elementos de estructura (migración 0131)
--
-- Lo que se prueba:
--   1. Una organización ve y crea propuestas de SUS conceptos.
--   2. Otra organización no las ve, no las cambia y no puede crear una a nombre de la primera.
--   3. Un solo número de versión por concepto y clase, y una sola propuesta pendiente por concepto y clase.
--   4. (Fase 1.4, migración 0163) SOLO Control de obra decide: Costos propone (siempre pendiente) pero no autoriza ni rechaza ni borra; (0204) el residente también propone su solicitud de concepto, y nadie más;
--      una propuesta no nace ya autorizada; un concepto nuevo autorizado lleva su clave definitiva y nunca es EJ; una sola propuesta vigente por clave
--      provisional y una sola clave definitiva por organización.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_propuesta_de_estructura.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'pe-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'pe-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Cos', 'pe-cos@alfa.mx', 'costos'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Ctl', 'pe-ctl@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Cos B', 'pe-cos@beta.mx', 'costos'),
  ('aaaaaaaa-0000-0000-0000-000000000007', '11111111-1111-1111-1111-111111111111', 'Sup Int', 'pe-si@alfa.mx', 'super_intendente');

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

-- 1 · Costos propone (pendiente) y Control de obra decide
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'costos');
insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, resumen, propuso_id, propuso_rol) values
  ('11111111-1111-1111-1111-111111111111', 'EST-02170', 'EST-10071', 'version_de_concepto',
   'Nueva versión de EST-10071: ACE-00020 0.833333 → 1', 'aaaaaaaa-0000-0000-0000-000000000001', 'costos');
select pg_temp.esperar('Costos propone', count(*), 1) from propuesta_de_estructura where estado = 'pendiente';

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
update propuesta_de_estructura set estado = 'autorizada', version = 2, decidio_id = 'aaaaaaaa-0000-0000-0000-000000000003',
  decidio_rol = 'control_obra', decidido_en = now() where estado = 'pendiente';
select pg_temp.esperar('Control de obra autoriza y nace la versión 2', count(*), 1) from propuesta_de_estructura where estado = 'autorizada' and version = 2;

-- 2 · Otra organización no la ve, no la cambia y no escribe a nombre de la primera
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'costos');
select pg_temp.esperar('Beta no ve las propuestas de Alfa', count(*), 0) from propuesta_de_estructura;
update propuesta_de_estructura set resumen = 'x';
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
select pg_temp.esperar('Beta no cambia las propuestas de Alfa', count(*), 1) from propuesta_de_estructura where resumen <> 'x';
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'costos');
do $$
begin
  insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, resumen) values
    ('11111111-1111-1111-1111-111111111111', 'EST-02170', 'EST-10071', 'version_de_concepto', 'ajena');
  raise exception 'FALLA [Beta escribió una propuesta a nombre de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe a nombre de Alfa]';
end $$;

-- 3 · Un solo número de versión y una sola propuesta pendiente por concepto y clase
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, resumen) values
  ('11111111-1111-1111-1111-111111111111', 'EST-02170', 'EST-10071', 'version_de_concepto', 'otra propuesta');
do $$
begin
  update propuesta_de_estructura set estado = 'autorizada', version = 2, decidio_id = 'aaaaaaaa-0000-0000-0000-000000000003',
    decidio_rol = 'control_obra', decidido_en = now() where resumen = 'otra propuesta';
  raise exception 'FALLA [la versión 2 se repitió]';
exception when unique_violation then
  raise notice 'OK  [no se repite el número de versión]';
end $$;
do $$
begin
  insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, resumen) values
    ('11111111-1111-1111-1111-111111111111', 'EST-02170', 'EST-10071', 'version_de_concepto', 'encima');
  raise exception 'FALLA [dos propuestas pendientes del mismo concepto]';
exception when unique_violation then
  raise notice 'OK  [una sola propuesta pendiente por concepto y clase]';
end $$;

-- 4 · Solo Control de obra decide (fase 1.4)
-- 4a · Costos no autoriza, no rechaza y no borra: la base no le deja cambiar la fila (0 filas afectadas, sin error).
insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, resumen, detalle, prefijo, propuso_id, propuso_rol) values
  ('11111111-1111-1111-1111-111111111111', 'LOSA-MACIZA', 'EJ-800', 'concepto_nuevo', 'Concepto nuevo EJ-800',
   '{"descripcion": "Losa maciza", "unidad": "m2"}', 'EST', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'costos');
update propuesta_de_estructura set estado = 'rechazada', decidio_id = 'aaaaaaaa-0000-0000-0000-000000000001', decidio_rol = 'costos', decidido_en = now()
 where concepto_clave = 'EJ-800';
select pg_temp.esperar('Costos no rechaza', count(*), 1) from propuesta_de_estructura where concepto_clave = 'EJ-800' and estado = 'pendiente';
update propuesta_de_estructura set estado = 'autorizada', version = 1, clave_definitiva = 'EST-00001', decidio_id = 'aaaaaaaa-0000-0000-0000-000000000001',
  decidio_rol = 'costos', decidido_en = now() where concepto_clave = 'EJ-800';
select pg_temp.esperar('Costos no autoriza', count(*), 1) from propuesta_de_estructura where concepto_clave = 'EJ-800' and estado = 'pendiente';
delete from propuesta_de_estructura where concepto_clave = 'EJ-800';
select pg_temp.esperar('Costos no borra', count(*), 1) from propuesta_de_estructura where concepto_clave = 'EJ-800';

-- 4b · Nadie propone ya decidida: ni Costos ni Control de obra insertan una propuesta autorizada o con clave definitiva.
do $$
begin
  insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, estado, version, clave_definitiva, resumen) values
    ('11111111-1111-1111-1111-111111111111', 'LOSA-NERVADA', 'EJ-801', 'concepto_nuevo', 'autorizada', 1, 'EST-00002', 'colada');
  raise exception 'FALLA [Costos insertó una propuesta ya autorizada]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no propone ya autorizada]';
end $$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
do $$
begin
  insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, estado, version, clave_definitiva, resumen) values
    ('11111111-1111-1111-1111-111111111111', 'LOSA-NERVADA', 'EJ-801', 'concepto_nuevo', 'autorizada', 1, 'EST-00002', 'colada');
  raise exception 'FALLA [Control de obra insertó una propuesta ya autorizada]';
exception when insufficient_privilege then
  raise notice 'OK  [Control de obra tampoco propone ya autorizada]';
end $$;

-- 4c · La solicitud de concepto (Presupuesto como catálogo guía, 0204): un residente propone, siempre pendiente; no la propone ya autorizada y
--      (0207, P4) el supervisor y el super intendente también proponen.
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000009', '11111111-1111-1111-1111-111111111111', 'Res', 'pe-res@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000008', '11111111-1111-1111-1111-111111111111', 'Sup', 'pe-sup@alfa.mx', 'supervisor');
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000009', 'residente');
savepoint solicitud_del_residente;
insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, resumen) values
  ('11111111-1111-1111-1111-111111111111', 'SOLICITUD', 'EJ-801', 'concepto_nuevo', 'del residente');
select pg_temp.esperar('Un residente propone su solicitud de concepto (pendiente)', count(*), 1)
  from propuesta_de_estructura where resumen = 'del residente' and estado = 'pendiente';
rollback to savepoint solicitud_del_residente;
do $$
begin
  insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, estado, version, clave_definitiva, resumen) values
    ('11111111-1111-1111-1111-111111111111', 'SOLICITUD', 'EJ-801', 'concepto_nuevo', 'autorizada', 1, 'EST-00002', 'colada del residente');
  raise exception 'FALLA [un residente propuso ya autorizada]';
exception when insufficient_privilege then
  raise notice 'OK  [un residente solo propone pendiente]';
end $$;
-- (0207, P4) El supervisor y el super intendente también piden conceptos: la solicitud nace pendiente; la decisión sigue siendo de Control de obra.
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000008', 'supervisor');
savepoint solicitud_del_supervisor;
insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, resumen) values
  ('11111111-1111-1111-1111-111111111111', 'SOLICITUD', 'EJ-802', 'concepto_nuevo', 'del supervisor');
select pg_temp.esperar('Un supervisor propone su solicitud de concepto (pendiente)', count(*), 1)
  from propuesta_de_estructura where resumen = 'del supervisor' and estado = 'pendiente';
rollback to savepoint solicitud_del_supervisor;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000007', 'super_intendente');
savepoint solicitud_del_super_intendente;
insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, resumen) values
  ('11111111-1111-1111-1111-111111111111', 'SOLICITUD', 'EJ-803', 'concepto_nuevo', 'del super intendente');
select pg_temp.esperar('Un super intendente propone su solicitud de concepto (pendiente)', count(*), 1)
  from propuesta_de_estructura where resumen = 'del super intendente' and estado = 'pendiente';
rollback to savepoint solicitud_del_super_intendente;
do $$
begin
  update propuesta_de_estructura set estado = 'rechazada', motivo = 'no' where concepto_clave = 'EJ-800';
  if found then raise exception 'FALLA [un super intendente decidió una propuesta]'; end if;
  raise notice 'OK  [quien pide el concepto no decide: solo Control de obra]';
end $$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000009', 'residente');
do $$
begin
  update propuesta_de_estructura set estado = 'rechazada', motivo = 'no' where concepto_clave = 'EJ-800';
  if found then raise exception 'FALLA [un residente decidió una propuesta]'; end if;
  raise notice 'OK  [un residente no decide: solo Control de obra]';
end $$;
select pg_temp.esperar('El residente ve la bandeja', count(*), 3) from propuesta_de_estructura;

-- 4d · Control de obra autoriza un concepto nuevo con su clave definitiva; una clave EJ no es definitiva; un concepto nuevo autorizado la lleva siempre.
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
do $$
begin
  update propuesta_de_estructura set estado = 'autorizada', version = 1, clave_definitiva = 'EJ-900', decidio_id = 'aaaaaaaa-0000-0000-0000-000000000003',
    decidio_rol = 'control_obra', decidido_en = now() where concepto_clave = 'EJ-800';
  raise exception 'FALLA [la clave definitiva era EJ]';
exception when check_violation then
  raise notice 'OK  [la clave definitiva nunca es EJ]';
end $$;
do $$
begin
  update propuesta_de_estructura set estado = 'autorizada', version = 1, decidio_id = 'aaaaaaaa-0000-0000-0000-000000000003',
    decidio_rol = 'control_obra', decidido_en = now() where concepto_clave = 'EJ-800';
  raise exception 'FALLA [un concepto nuevo se autorizó sin clave definitiva]';
exception when check_violation then
  raise notice 'OK  [un concepto nuevo autorizado lleva su clave definitiva]';
end $$;
update propuesta_de_estructura set estado = 'autorizada', version = 1, clave_definitiva = 'EST-00001', decidio_id = 'aaaaaaaa-0000-0000-0000-000000000003',
  decidio_rol = 'control_obra', decidido_en = now() where concepto_clave = 'EJ-800';
select pg_temp.esperar('Control de obra autoriza con su clave definitiva', count(*), 1)
  from propuesta_de_estructura where concepto_clave = 'EJ-800' and estado = 'autorizada' and clave_definitiva = 'EST-00001';

-- 4e · Una sola clave definitiva por organización y una sola propuesta vigente por clave provisional.
insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, resumen, detalle) values
  ('11111111-1111-1111-1111-111111111111', 'LOSA-NERVADA', 'EJ-801', 'concepto_nuevo', 'Concepto nuevo EJ-801', '{"descripcion": "Losa nervada", "unidad": "m2"}');
do $$
begin
  update propuesta_de_estructura set estado = 'autorizada', version = 1, clave_definitiva = 'est-00001', decidio_id = 'aaaaaaaa-0000-0000-0000-000000000003',
    decidio_rol = 'control_obra', decidido_en = now() where concepto_clave = 'EJ-801';
  raise exception 'FALLA [dos conceptos con la misma clave definitiva]';
exception when unique_violation then
  raise notice 'OK  [una sola clave definitiva por organización]';
end $$;
do $$
begin
  insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, resumen) values
    ('11111111-1111-1111-1111-111111111111', 'OTRO', 'ej-800', 'concepto_nuevo', 'repetida');
  raise exception 'FALLA [dos propuestas vigentes de la misma clave provisional]';
exception when unique_violation then
  raise notice 'OK  [una sola propuesta vigente por clave provisional]';
end $$;

rollback;
