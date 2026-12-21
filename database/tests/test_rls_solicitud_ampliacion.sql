-- ============================================================
-- ObraCtrl · Ampliación de construcción en la solicitud de cambio (migración 0209)
--
-- Lo que se prueba:
--   1. La línea `ampliacion` guarda qué se amplía (nivel o etapa), su nombre y los m²; las reglas de la base la
--      exigen completa: tipo, nombre, una etapa cuelga de un nivel y un nivel nuevo no.
--   2. Un control de cambio nunca es una ampliación.
--   3. Lo que una ampliación dio de alta (nivel o etapa) pertenece a UNA línea: no se duplica.
--   4. La referencia de cotización va completa (precio y monto) y solo en una ampliación.
--   5. El precio por m² pactado de la obra: lo lee quien ve la obra; lo fijan Control de obra y Costos; el residente no;
--      otra organización no lo ve ni lo escribe; un precio en cero no vale.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_solicitud_ampliacion.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'sa-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'sa-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Res Uno', 'sa-res1@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res Dos', 'sa-res2@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'sa-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000005', '11111111-1111-1111-1111-111111111111', 'Cos', 'sa-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000004', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'sa-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values
  ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia'),
  ('b1000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'ENC', 'Encino');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno'),
  ('b2000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'b1000000-0000-0000-0000-000000000001', 'OLM', 'Olmo');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true),
  ('a3000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F2', 'aaaaaaaa-0000-0000-0000-000000000002', true),
  ('b3000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'b2000000-0000-0000-0000-000000000001', 'O1', null, true);
insert into nivel (id, org_id, clave, descripcion, orden) values
  ('a6000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'NIV-PB', 'Planta baja', 1),
  ('a6000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'AMP-F1-N1', 'Planta alta', 2);
insert into etapa_constructiva (id, org_id, nivel_id, clave, descripcion, orden) values
  ('a8000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a6000000-0000-0000-0000-000000000001', 'AMP-F1-E1', 'Cuarto de servicio', 1);
insert into solicitud_cambio (id, org_id, obra_id, motivo, causa_propuesta, solicitado_por) values
  ('a5000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001',
   'Ampliación', 'peticion_nueva_del_cliente', 'aaaaaaaa-0000-0000-0000-000000000001');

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
-- Corre una sentencia que DEBE fallar con el SQLSTATE dado.
create or replace function pg_temp.debe_fallar(p_caso text, p_sql text, p_sqlstate text)
returns void language plpgsql as $$
begin
  execute p_sql;
  raise exception 'FALLA [%]: debió rechazarse', p_caso;
exception when others then
  if sqlstate = p_sqlstate then
    raise notice 'OK  [%] -> rechazado (%)', p_caso, sqlstate;
  elsif sqlstate = 'P0001' and sqlerrm like 'FALLA [%' then
    raise;
  else
    raise exception 'FALLA [%]: se esperaba % y llegó % (%)', p_caso, p_sqlstate, sqlstate, sqlerrm;
  end if;
end;
$$;

-- ---------------------------------------------------------------
-- 1 · La línea de ampliación y sus reglas (como administrador: son CHECKs de la tabla)
-- ---------------------------------------------------------------
insert into solicitud_cambio_linea (id, org_id, solicitud_cambio_id, orden, tipo, descripcion, cantidad, justificacion, ampliacion_tipo)
values ('a9000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a5000000-0000-0000-0000-000000000001',
        0, 'ampliacion', 'Planta alta', 120, 'El cliente quiere una recámara más', 'nivel');
insert into solicitud_cambio_linea (id, org_id, solicitud_cambio_id, orden, tipo, descripcion, cantidad, justificacion, ampliacion_tipo, ampliacion_nivel_id)
values ('a9000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a5000000-0000-0000-0000-000000000001',
        1, 'ampliacion', 'Cuarto de servicio', 18.5, 'Se amplía la planta baja', 'etapa', 'a6000000-0000-0000-0000-000000000001');
select pg_temp.esperar('dos ampliaciones guardadas', count(*), 2) from solicitud_cambio_linea where tipo::text = 'ampliacion';

select pg_temp.debe_fallar('ampliación sin decir qué amplía',
  $q$insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, descripcion, cantidad, justificacion)
     values ('11111111-1111-1111-1111-111111111111', 'a5000000-0000-0000-0000-000000000001', 'ampliacion', 'X', 1, 'j')$q$, '23514');
select pg_temp.debe_fallar('un más-cantidad con tipo de ampliación',
  $q$insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, actividad_id, cantidad, justificacion, ampliacion_tipo)
     values ('11111111-1111-1111-1111-111111111111', 'a5000000-0000-0000-0000-000000000001', 'fuera_catalogo', null, 1, 'j', 'nivel')$q$, '23514');
select pg_temp.debe_fallar('ampliación sin nombre',
  $q$insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, descripcion, cantidad, justificacion, ampliacion_tipo)
     values ('11111111-1111-1111-1111-111111111111', 'a5000000-0000-0000-0000-000000000001', 'ampliacion', '  ', 1, 'j', 'nivel')$q$, '23514');
select pg_temp.debe_fallar('tipo de ampliación inventado',
  $q$insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, descripcion, cantidad, justificacion, ampliacion_tipo)
     values ('11111111-1111-1111-1111-111111111111', 'a5000000-0000-0000-0000-000000000001', 'ampliacion', 'X', 1, 'j', 'obra')$q$, '23514');
select pg_temp.debe_fallar('una etapa sin nivel del que colgar',
  $q$insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, descripcion, cantidad, justificacion, ampliacion_tipo)
     values ('11111111-1111-1111-1111-111111111111', 'a5000000-0000-0000-0000-000000000001', 'ampliacion', 'X', 1, 'j', 'etapa')$q$, '23514');
select pg_temp.debe_fallar('un nivel nuevo no cuelga de otro',
  $q$insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, descripcion, cantidad, justificacion, ampliacion_tipo, ampliacion_nivel_id)
     values ('11111111-1111-1111-1111-111111111111', 'a5000000-0000-0000-0000-000000000001', 'ampliacion', 'X', 1, 'j', 'nivel', 'a6000000-0000-0000-0000-000000000001')$q$, '23514');

-- ---------------------------------------------------------------
-- 2 · Un control de cambio nunca es una ampliación
-- ---------------------------------------------------------------
select pg_temp.debe_fallar('control de cambio de ampliación',
  $q$insert into control_cambio (org_id, obra_id, tipo, motivo, solicitado_por)
     values ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'ampliacion', 'X', 'aaaaaaaa-0000-0000-0000-000000000001')$q$, '23514');

-- ---------------------------------------------------------------
-- 3 · Lo que una ampliación dio de alta pertenece a UNA línea
-- ---------------------------------------------------------------
update solicitud_cambio_linea set nivel_creado_id = 'a6000000-0000-0000-0000-000000000002'
 where id = 'a9000000-0000-0000-0000-000000000001';
update solicitud_cambio_linea set etapa_creada_id = 'a8000000-0000-0000-0000-000000000001'
 where id = 'a9000000-0000-0000-0000-000000000002';
insert into solicitud_cambio_linea (id, org_id, solicitud_cambio_id, orden, tipo, descripcion, cantidad, justificacion, ampliacion_tipo)
values ('a9000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a5000000-0000-0000-0000-000000000001',
        2, 'ampliacion', 'Otra planta', 50, 'Más', 'nivel');
select pg_temp.debe_fallar('el mismo nivel de dos líneas',
  $q$update solicitud_cambio_linea set nivel_creado_id = 'a6000000-0000-0000-0000-000000000002' where id = 'a9000000-0000-0000-0000-000000000003'$q$, '23505');
select pg_temp.debe_fallar('la misma etapa de dos líneas',
  $q$update solicitud_cambio_linea set etapa_creada_id = 'a8000000-0000-0000-0000-000000000001', ampliacion_tipo = 'etapa',
            ampliacion_nivel_id = 'a6000000-0000-0000-0000-000000000001' where id = 'a9000000-0000-0000-0000-000000000003'$q$, '23505');
select pg_temp.debe_fallar('una línea de nivel que da de alta una etapa',
  $q$update solicitud_cambio_linea set etapa_creada_id = 'a8000000-0000-0000-0000-000000000001' where id = 'a9000000-0000-0000-0000-000000000001'$q$, '23514');

-- ---------------------------------------------------------------
-- 4 · La referencia de cotización va completa y solo en una ampliación
-- ---------------------------------------------------------------
update solicitud_cambio_linea set precio_m2_referencia = 17000, cotizacion_referencia = 2040000
 where id = 'a9000000-0000-0000-0000-000000000001';
select pg_temp.debe_fallar('precio sin monto',
  $q$update solicitud_cambio_linea set precio_m2_referencia = 17000 where id = 'a9000000-0000-0000-0000-000000000003'$q$, '23514');
select pg_temp.debe_fallar('precio en cero',
  $q$update solicitud_cambio_linea set precio_m2_referencia = 0, cotizacion_referencia = 0 where id = 'a9000000-0000-0000-0000-000000000003'$q$, '23514');

-- ---------------------------------------------------------------
-- 5 · El precio por m² pactado de la obra
-- ---------------------------------------------------------------
insert into obra_precio_m2 (obra_id, org_id, precio_m2, fijado_por) values
  ('a3000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 15500, 'aaaaaaaa-0000-0000-0000-000000000004');

set local role obractrl_api;

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.esperar('el residente no ve el precio de la obra de otro', count(*), 0) from obra_precio_m2;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
select pg_temp.esperar('el residente ve el de su obra', count(*), 1) from obra_precio_m2;
with u as (update obra_precio_m2 set precio_m2 = 1 where obra_id = 'a3000000-0000-0000-0000-000000000003' returning 1)
  select pg_temp.esperar('el residente no cambia el precio', count(*), 0) from u;
select pg_temp.debe_fallar('el residente no fija un precio nuevo',
  $q$insert into obra_precio_m2 (obra_id, org_id, precio_m2) values ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 16000)$q$, '42501');

-- Control de obra y Costos lo fijan.
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra');
insert into obra_precio_m2 (obra_id, org_id, precio_m2, fijado_por)
values ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 16000, 'aaaaaaaa-0000-0000-0000-000000000004');
select pg_temp.esperar('control ve los precios de la org', count(*), 2) from obra_precio_m2;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000005', 'costos');
with u as (update obra_precio_m2 set precio_m2 = 15000 where obra_id = 'a3000000-0000-0000-0000-000000000003' returning 1)
  select pg_temp.esperar('costos cambia el precio', count(*), 1) from u;
select pg_temp.debe_fallar('un precio en cero no vale',
  $q$update obra_precio_m2 set precio_m2 = 0 where obra_id = 'a3000000-0000-0000-0000-000000000003'$q$, '23514');

-- Otra organización no lo ve ni lo escribe a nombre de la primera.
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000004', 'control_obra');
select pg_temp.esperar('Beta no ve el precio de Alfa', count(*), 0) from obra_precio_m2;
select pg_temp.debe_fallar('Beta no escribe en la obra de Alfa',
  $q$insert into obra_precio_m2 (obra_id, org_id, precio_m2) values ('a3000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 1)$q$, '42501');

-- Quitar el pactado: lo hacen Control de obra y Costos.
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra');
with d as (delete from obra_precio_m2 where obra_id = 'a3000000-0000-0000-0000-000000000003' returning 1)
  select pg_temp.esperar('control quita el pactado', count(*), 1) from d;

-- La ampliación se lee con la solicitud: el residente de su obra ve sus líneas; el de otra obra no.
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.esperar('el residente ve las líneas de ampliación de su obra', count(*), 3) from solicitud_cambio_linea where tipo::text = 'ampliacion';
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
select pg_temp.esperar('el de otra obra no las ve', count(*), 0) from solicitud_cambio_linea where tipo::text = 'ampliacion';

rollback;
