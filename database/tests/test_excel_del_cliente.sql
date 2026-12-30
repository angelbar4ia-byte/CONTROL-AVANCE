-- ============================================================
-- ObraCtrl · El Excel del cliente (migración 0235)
--
--   1. Proyectos guarda el que mandó el cliente y lo liga a la hoja; ya guardado nadie lo cambia ni lo borra.
--   2. Super intendente lo lee sin poder guardar otro; el residente y otra organización no lo ven.
--   3. Un archivo sin nombre o vacío, y una fila que no existe, no entran.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_excel_del_cliente.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'excel-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'excel-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Pro', 'excel-pro@alfa.mx', 'proyectos'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res', 'excel-res@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Sup', 'excel-si@alfa.mx', 'super_intendente'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Cos B', 'excel-cos@beta.mx', 'costos');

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
create or replace function pg_temp.rechazar(p_caso text, p_sql text)
returns void language plpgsql as $$
begin
  begin
    execute p_sql;
  exception when insufficient_privilege or check_violation then
    raise notice 'OK  [%] -> rechazado (%)', p_caso, sqlstate;
    return;
  end;
  raise exception 'FALLA [%]: debió rechazarse', p_caso;
end;
$$;

set local role obractrl_api;

-- 1. Proyectos --------------------------------------------------------------------------------------------------------

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'proyectos');
insert into archivo_del_cliente (id, org_id, nombre, hoja, contenido) values
  ('e1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Concurso.xlsx', 'Catálogo', '\x504b0304');
insert into hoja_presupuesto (id, org_id, folio, nombre, archivo_cliente_id) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'PRE-0001', 'Concurso', 'e1000000-0000-0000-0000-000000000001');
insert into hoja_renglon (id, org_id, hoja_id, tipo, descripcion, unidad, cantidad, fila_cliente) values
  ('d2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001', 'concepto', 'Banca', 'pza', 2, 7);
select pg_temp.esperar('Proyectos lo guarda con la fila de cada concepto', count(*), 1)
  from hoja_presupuesto h join archivo_del_cliente a on a.id = h.archivo_cliente_id join hoja_renglon r on r.hoja_id = h.id
 where a.contenido = '\x504b0304' and r.fila_cliente = 7;
select pg_temp.rechazar('nadie lo cambia', $$update archivo_del_cliente set contenido = '\x00'$$);
select pg_temp.rechazar('ni lo borra', $$delete from archivo_del_cliente$$);

-- 2. Los demás --------------------------------------------------------------------------------------------------------

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'super_intendente');
select pg_temp.esperar('Super intendente lo lee', count(*), 1) from archivo_del_cliente;
select pg_temp.rechazar('pero no guarda otro',
  $$insert into archivo_del_cliente (org_id, nombre, hoja, contenido) values ('11111111-1111-1111-1111-111111111111', 'x.xlsx', 'H', '\x50')$$);
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
select pg_temp.esperar('el residente no lo ve', count(*), 0) from archivo_del_cliente;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'costos');
select pg_temp.esperar('Beta no ve el de Alfa', count(*), 0) from archivo_del_cliente;
select pg_temp.rechazar('ni guarda a su nombre',
  $$insert into archivo_del_cliente (org_id, nombre, hoja, contenido) values ('11111111-1111-1111-1111-111111111111', 'x.xlsx', 'H', '\x50')$$);

-- 3. Lo que no tiene sentido ------------------------------------------------------------------------------------------

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'proyectos');
select pg_temp.rechazar('uno sin nombre',
  $$insert into archivo_del_cliente (org_id, nombre, hoja, contenido) values ('11111111-1111-1111-1111-111111111111', ' ', 'H', '\x50')$$);
select pg_temp.rechazar('uno vacío',
  $$insert into archivo_del_cliente (org_id, nombre, hoja, contenido) values ('11111111-1111-1111-1111-111111111111', 'x.xlsx', 'H', '')$$);
select pg_temp.rechazar('la fila cero', $$update hoja_renglon set fila_cliente = 0$$);

rollback;
