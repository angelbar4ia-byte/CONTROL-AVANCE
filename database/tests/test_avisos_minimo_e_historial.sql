-- ============================================================
-- ObraCtrl · Avisos de precio, sobrecosto mínimo e historial de costos (migraciones 0228 a 0230)
--
--   1. Lo que se avisa de un precio resuelto se toma una vez, y cada organización toma lo suyo.
--   2. Solo Control de obra autoriza bajar del sobrecosto mínimo.
--   3. Cada costo de un insumo se anota solo; nadie escribe la historia ni ve la de otra organización.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_avisos_minimo_e_historial.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'aviso-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'aviso-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Pro', 'aviso-pro@alfa.mx', 'proyectos'),
  ('aaaaaaaa-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'Ctl', 'aviso-ctl@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctl B', 'aviso-ctl@beta.mx', 'control_obra');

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

-- 1. Avisos -------------------------------------------------------------------------------------------------------

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'proyectos');
insert into solicitud_precio (org_id, descripcion, pedida_por) values
  ('11111111-1111-1111-1111-111111111111', 'Uno', 'aaaaaaaa-0000-0000-0000-000000000001'),
  ('11111111-1111-1111-1111-111111111111', 'Dos', 'aaaaaaaa-0000-0000-0000-000000000001');
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra');
update solicitud_precio set estado = 'rechazada', respuesta = 'No va', resuelta_por = 'aaaaaaaa-0000-0000-0000-000000000004', resuelta_en = now()
 where descripcion = 'Uno';
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no toma los avisos de Alfa', count(*), 0) from app.tomar_precios_por_avisar();
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra');
select pg_temp.esperar('se avisa de lo resuelto y se dice cuánto falta', count(*), 1)
  from app.tomar_precios_por_avisar() where descripcion = 'Uno' and respuesta = 'No va' and le_faltan = 1;
select pg_temp.esperar('una sola vez', count(*), 0) from app.tomar_precios_por_avisar();
select pg_temp.esperar('solo la API lo toma', has_function_privilege('authenticated', 'app.tomar_precios_por_avisar()', 'execute')::int, 0);

-- 2. Sobrecosto mínimo ----------------------------------------------------------------------------------------------

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'proyectos');
insert into hoja_presupuesto (id, org_id, folio, nombre) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'PRE-0001', 'Casa');
do $$
begin
  begin
    update hoja_presupuesto set minimo_autorizado_pct = 5, minimo_autorizado_en = now();
    raise exception 'FALLA [autorizarse solo]: debió rechazarse';
  exception when insufficient_privilege then
    raise notice 'OK  [autorizarse solo] -> rechazado';
  end;
  begin
    insert into hoja_presupuesto (org_id, folio, nombre, minimo_autorizado_pct, minimo_autorizado_en) values
      ('11111111-1111-1111-1111-111111111111', 'PRE-0002', 'Nace autorizada', 5, now());
    raise exception 'FALLA [nacer autorizada]: debió rechazarse';
  exception when insufficient_privilege then
    raise notice 'OK  [nacer autorizada] -> rechazado';
  end;
end;
$$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra');
update hoja_presupuesto set minimo_autorizado_pct = 5, minimo_autorizado_en = now();
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'proyectos');
update hoja_presupuesto set nombre = 'Casa 2';
select pg_temp.esperar('Control de obra autoriza y lo demás se sigue editando', count(*), 1) from hoja_presupuesto where minimo_autorizado_pct = 5 and nombre = 'Casa 2';

-- 3. Historial ------------------------------------------------------------------------------------------------------

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra');
insert into insumo (id, org_id, tipo, clave, descripcion, costo_base) values
  ('e1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'material', 'HIST-1', 'Con costo', 10),
  ('e1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'material', 'HIST-2', 'Sin costo', 0);
update insumo set costo_base = 12 where clave = 'HIST-1';
select pg_temp.esperar('en una misma carga cuenta el último costo, y lo que no tiene costo no se anota', count(*), 1) from insumo_costo;
select pg_temp.esperar('con quién lo puso', count(*), 1) from insumo_costo where costo = 12 and usuario_id = 'aaaaaaaa-0000-0000-0000-000000000004';
reset role;
update insumo_costo set desde = desde - interval '1 day';
set local role obractrl_api;
update insumo set descripcion = 'Mismo costo', costo_base = 12 where clave = 'HIST-1';
select pg_temp.esperar('el mismo costo no es un cambio', count(*), 1) from insumo_costo;
update insumo set costo_base_actualizado = 15, origen = 'almacen' where clave = 'HIST-1';
select pg_temp.esperar('manda el actualizado', count(*), 1) from insumo_costo where costo = 15 and origen = 'almacen';
do $$
begin
  begin
    insert into insumo_costo (org_id, insumo_id, costo) values
      ('11111111-1111-1111-1111-111111111111', 'e1000000-0000-0000-0000-000000000001', 1);
    raise exception 'FALLA [escribir la historia]: debió rechazarse';
  exception when insufficient_privilege then
    raise notice 'OK  [escribir la historia] -> rechazado';
  end;
  begin
    update insumo_costo set costo = 1;
    raise exception 'FALLA [corregir la historia]: debió rechazarse';
  exception when insufficient_privilege then
    raise notice 'OK  [corregir la historia] -> rechazado';
  end;
end;
$$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'proyectos');
select pg_temp.esperar('Proyectos la consulta', count(*), 2) from insumo_costo;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve la historia de Alfa', count(*), 0) from insumo_costo;

rollback;
