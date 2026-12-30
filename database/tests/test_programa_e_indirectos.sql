-- ============================================================
-- ObraCtrl · Programa, indirectos y financiamiento de la hoja de presupuesto (migración 0234)
--
--   1. Proyectos programa la hoja y captura los gastos de campo; los de la oficina central y cuánto construye la empresa al año, no.
--   2. Costos captura los de la oficina central y ese único configurable.
--   3. Super intendente los ve sin tocarlos; el residente y otra organización no ven nada.
--   4. Un renglón lleva las dos cosas de su programa o ninguna, y un gasto se mide como corresponde a su lugar.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_programa_e_indirectos.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'programa-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'programa-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Pro', 'programa-pro@alfa.mx', 'proyectos'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res', 'programa-res@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Sup', 'programa-si@alfa.mx', 'super_intendente'),
  ('aaaaaaaa-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'Cos', 'programa-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Cos B', 'programa-cos@beta.mx', 'costos');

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
insert into hoja_presupuesto (id, org_id, folio, nombre) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'PRE-0001', 'Casa');
insert into hoja_renglon (id, org_id, hoja_id, tipo, descripcion) values
  ('d2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001', 'partida', 'Muros');
update hoja_presupuesto set semanas = 16, arranque = '2027-01-04', anticipo_pct = 30, estimaciones_cada = 'mes', dias_de_cobro = 30, tasa_anual_pct = 14.5;
update hoja_renglon set semana = 3, semanas = 4;
insert into gasto_indirecto (org_id, hoja_id, descripcion, importe, cada) values
  ('11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001', 'Residente', 25000, 'mes');
select pg_temp.esperar('Proyectos programa y captura lo de campo', count(*), 1)
  from hoja_presupuesto h join hoja_renglon r on r.hoja_id = h.id join gasto_indirecto g on g.hoja_id = h.id where h.semanas = 16 and r.semana = 3;
select pg_temp.rechazar('Proyectos no captura lo de la oficina central',
  $$insert into gasto_indirecto (org_id, descripcion, importe, cada) values ('11111111-1111-1111-1111-111111111111', 'Renta', 15000, 'mes')$$);
select pg_temp.rechazar('Proyectos no lo pasa a la oficina central', $$update gasto_indirecto set hoja_id = null$$);
select pg_temp.rechazar('Proyectos no dice cuánto construye la empresa',
  $$insert into configuracion (org_id, clave, valor, ambito) values ('11111111-1111-1111-1111-111111111111', 'costo_directo_anual', '60000000', 'global')$$);

-- 2. Costos -----------------------------------------------------------------------------------------------------------

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'costos');
insert into gasto_indirecto (org_id, descripcion, importe, cada) values ('11111111-1111-1111-1111-111111111111', 'Renta', 15000, 'mes');
insert into configuracion (org_id, clave, valor, ambito) values ('11111111-1111-1111-1111-111111111111', 'costo_directo_anual', '60000000', 'global');
update configuracion set valor = '80000000' where clave = 'costo_directo_anual';
select pg_temp.esperar('Costos captura lo de la empresa', count(*), 1)
  from gasto_indirecto g, configuracion c where g.hoja_id is null and c.clave = 'costo_directo_anual' and c.valor = '80000000';
select pg_temp.rechazar('Costos no toca otro configurable',
  $$insert into configuracion (org_id, clave, valor, ambito) values ('11111111-1111-1111-1111-111111111111', 'sobrecosto_minimo_pct', '0', 'global')$$);
select pg_temp.rechazar('ni cambia la clave del suyo', $$update configuracion set clave = 'sobrecosto_minimo_pct' where clave = 'costo_directo_anual'$$);

-- 3. Los demás --------------------------------------------------------------------------------------------------------

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'super_intendente');
select pg_temp.esperar('Super intendente los ve', count(*), 2) from gasto_indirecto;
update gasto_indirecto set importe = 1;
delete from gasto_indirecto;
select pg_temp.esperar('y no los toca', count(*), 2) from gasto_indirecto where importe > 1;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'residente');
select pg_temp.esperar('el residente no los ve', count(*), 0) from gasto_indirecto;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'costos');
select pg_temp.esperar('Beta no ve lo de Alfa', count(*), 0) from gasto_indirecto;
select pg_temp.rechazar('ni escribe a su nombre',
  $$insert into gasto_indirecto (org_id, descripcion, importe, cada) values ('11111111-1111-1111-1111-111111111111', 'Ajena', 1, 'mes')$$);

-- 4. Lo que no tiene sentido ------------------------------------------------------------------------------------------

select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'costos');
select pg_temp.rechazar('empezar sin decir cuánto dura', $$update hoja_renglon set semanas = null$$);
select pg_temp.rechazar('una semana cero', $$update hoja_renglon set semana = 0$$);
select pg_temp.rechazar('una obra de seis años', $$update hoja_presupuesto set semanas = 312$$);
select pg_temp.rechazar('un gasto de campo por año', $$update gasto_indirecto set cada = 'anio' where hoja_id is not null$$);
select pg_temp.rechazar('uno de la oficina por obra', $$update gasto_indirecto set cada = 'obra' where hoja_id is null$$);
select pg_temp.rechazar('uno de la oficina por unos meses', $$update gasto_indirecto set veces = 3 where hoja_id is null$$);
select pg_temp.rechazar('un gasto en cero', $$update gasto_indirecto set importe = 0$$);

rollback;
