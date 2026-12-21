-- ============================================================
-- ObraCtrl · Ingeniería para compras de una solicitud de cambio (migración 0208)
--
-- Lo que se prueba:
--   1. Control de obra y Costos ven la lista de insumos y las requisiciones de las obras de su alcance; el residente no ve nada.
--   2. Otra organización no ve ni cambia ni borra nada.
--   3. Solo Control de obra escribe (autoriza la solicitud de la que sale todo); Costos lee y no puede escribir.
--   4. El folio es único por obra, una requisición por proveedor y solicitud (sin distinguir la caja) y el estatus es borrador o anulada.
--   5. Una cantidad nunca es negativa; el delta congelado de una línea no es negativo.
--   6. Borrar la solicitud se lleva su lista y sus requisiciones; borrar el insumo del catálogo NO borra lo que ya se pidió (queda con su clave y descripción).
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_ingenieria_para_compras.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'ic-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'ic-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Res 1', 'ic-r1@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'ic-c@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'Costos', 'ic-k@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'ic-c@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into actividad (id, org_id, obra_id, descripcion, cant_base, cant_programada) values
  ('a6000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Muro', 100, 100);
insert into insumo (id, org_id, tipo, clave, descripcion, proveedor_sugerido) values
  ('a9000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'material', 'CEM-1', 'Cemento', 'Cementos del Norte');
insert into solicitud_cambio (id, org_id, obra_id, estatus, motivo, solicitado_por) values
  ('a8000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'solicitada', 'Más muro', 'aaaaaaaa-0000-0000-0000-000000000001');
insert into solicitud_cambio_linea (id, org_id, solicitud_cambio_id, tipo, actividad_id, cantidad, justificacion) values
  ('a8100000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a8000000-0000-0000-0000-000000000001', 'extra_catalogo', 'a6000000-0000-0000-0000-000000000001', 130, 'Falta el eje 3');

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

-- 3 · Control de obra escribe lo que sale de autorizar
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
update solicitud_cambio_linea set cantidad_adicional = 30 where id = 'a8100000-0000-0000-0000-000000000001';
insert into solicitud_insumo
  (id, org_id, obra_id, solicitud_cambio_id, linea_id, insumo_id, insumo_clave, descripcion, unidad, tipo, proveedor,
   cantidad_adicional, cantidad_por_unidad, cantidad, costo_unitario, importe)
values
  ('b1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001',
   'a8000000-0000-0000-0000-000000000001', 'a8100000-0000-0000-0000-000000000001', 'a9000000-0000-0000-0000-000000000001',
   'CEM-1', 'Cemento', 'kg', 'material', 'Cementos del Norte', 30, 0.7, 21, 200, 4200);
insert into requisicion (id, org_id, obra_id, solicitud_cambio_id, folio, proveedor, orden_cambio) values
  ('b2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001',
   'a8000000-0000-0000-0000-000000000001', 1, 'Cementos del Norte', 'OC-1');
insert into requisicion_linea (org_id, obra_id, requisicion_id, insumo_id, insumo_clave, descripcion, unidad, cantidad, costo_unitario, importe) values
  ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'b2000000-0000-0000-0000-000000000001',
   'a9000000-0000-0000-0000-000000000001', 'CEM-1', 'Cemento', 'kg', 21, 200, 4200);
select pg_temp.esperar('Control ve la lista de insumos', count(*), 1) from solicitud_insumo;
select pg_temp.esperar('Control ve las requisiciones', count(*), 1) from requisicion;
select pg_temp.esperar('Control ve sus renglones', count(*), 1) from requisicion_linea;

-- 1 · Costos lee, no escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'costos');
select pg_temp.esperar('Costos ve la lista de insumos', count(*), 1) from solicitud_insumo;
select pg_temp.esperar('Costos ve las requisiciones', count(*), 1) from requisicion;
select pg_temp.esperar('Costos ve sus renglones', count(*), 1) from requisicion_linea;
do $$ begin
  insert into requisicion (org_id, obra_id, solicitud_cambio_id, folio, proveedor) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a8000000-0000-0000-0000-000000000001', 2, 'Otro');
  raise exception 'FALLA [Costos abrió una requisición]';
exception when insufficient_privilege then raise notice 'OK  [Costos no escribe requisiciones]'; end $$;
update requisicion set proveedor = 'Cambiado';
update solicitud_insumo set cantidad = 999;
delete from requisicion_linea;
delete from solicitud_insumo;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
select pg_temp.esperar('Costos no cambió ni borró nada', (select count(*) from requisicion where proveedor = 'Cementos del Norte')
  + (select count(*) from solicitud_insumo where cantidad = 21) + (select count(*) from requisicion_linea), 3);

-- 1 · El residente no ve nada de esto
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.esperar('El residente no ve la lista de insumos', count(*), 0) from solicitud_insumo;
select pg_temp.esperar('El residente no ve las requisiciones', count(*), 0) from requisicion;
select pg_temp.esperar('El residente no ve los renglones', count(*), 0) from requisicion_linea;

-- 2 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve la lista de Alfa', count(*), 0) from solicitud_insumo;
select pg_temp.esperar('Beta no ve las requisiciones de Alfa', count(*), 0) from requisicion;
update requisicion set proveedor = 'Beta';
delete from requisicion;
delete from solicitud_insumo;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
select pg_temp.esperar('Beta no cambió ni borró nada de Alfa', (select count(*) from requisicion where proveedor = 'Cementos del Norte') + (select count(*) from solicitud_insumo), 2);

-- 4 · Lo que no vale
do $$ begin
  insert into requisicion (org_id, obra_id, solicitud_cambio_id, folio, proveedor) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a8000000-0000-0000-0000-000000000001', 1, 'Aceros');
  raise exception 'FALLA [el mismo folio dos veces en la obra]';
exception when unique_violation then raise notice 'OK  [el folio es único por obra]'; end $$;
do $$ begin
  insert into requisicion (org_id, obra_id, solicitud_cambio_id, folio, proveedor) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a8000000-0000-0000-0000-000000000001', 2, 'CEMENTOS DEL NORTE');
  raise exception 'FALLA [dos requisiciones del mismo proveedor en la solicitud]';
exception when unique_violation then raise notice 'OK  [una requisición por proveedor y solicitud, sin distinguir la caja]'; end $$;
do $$ begin
  insert into requisicion (org_id, obra_id, solicitud_cambio_id, folio, proveedor, estatus) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a8000000-0000-0000-0000-000000000001', 2, 'Aceros', 'enviada');
  raise exception 'FALLA [estatus inventado]';
exception when check_violation then raise notice 'OK  [el estatus es borrador o anulada]'; end $$;
do $$ begin
  insert into requisicion (org_id, obra_id, solicitud_cambio_id, folio, proveedor) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a8000000-0000-0000-0000-000000000001', 0, 'Aceros');
  raise exception 'FALLA [folio cero]';
exception when check_violation then raise notice 'OK  [el folio es positivo]'; end $$;
do $$ begin
  update solicitud_cambio_linea set cantidad_adicional = -1 where id = 'a8100000-0000-0000-0000-000000000001';
  raise exception 'FALLA [delta negativo]';
exception when check_violation then raise notice 'OK  [el delta de una línea no es negativo]'; end $$;
do $$ begin
  insert into requisicion_linea (org_id, obra_id, requisicion_id, insumo_clave, descripcion, cantidad) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'b2000000-0000-0000-0000-000000000001', 'ARE-1', 'Arena', -3);
  raise exception 'FALLA [cantidad negativa en la requisición]';
exception when check_violation then raise notice 'OK  [una requisición no pide cantidades negativas]'; end $$;
do $$ begin
  insert into requisicion_linea (org_id, obra_id, requisicion_id, insumo_clave, descripcion, cantidad) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'b2000000-0000-0000-0000-000000000001', 'CEM-1', 'Cemento', 1);
  raise exception 'FALLA [el mismo insumo dos veces en la requisición]';
exception when unique_violation then raise notice 'OK  [un renglón por insumo en cada requisición]'; end $$;

-- 6 · El catálogo no reescribe lo que ya se pidió
reset role;
delete from insumo where id = 'a9000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar el insumo no borra el renglón pedido', count(*), 1) from requisicion_linea where insumo_id is null and insumo_clave = 'CEM-1';
select pg_temp.esperar('Ni la lista de insumos de lo adicional', count(*), 1) from solicitud_insumo where insumo_id is null and descripcion = 'Cemento';

-- 6 · Cascada
delete from solicitud_cambio where id = 'a8000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la solicitud se lleva lista y requisiciones',
  (select count(*) from solicitud_insumo) + (select count(*) from requisicion) + (select count(*) from requisicion_linea), 0);

rollback;
