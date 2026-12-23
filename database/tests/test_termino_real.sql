-- ============================================================
-- ObraCtrl · Prueba · fecha real de término (migración 0214)
--
--   1. Se llena con el día de la bitácora en que se llegó al 100 %, aunque la
--      captura llegue después y en desorden (offline).
--   2. Un excedente posterior no la mueve.
--   3. Si el avance baja del 100 %, se limpia; al recuperarse, toma el día nuevo.
--   4. Cerrar (`concluida`) por debajo del 100 % toma el último día trabajado.
-- ============================================================
\set ON_ERROR_STOP on
\set QUIET on
begin;

insert into organizacion (id, nombre, slug) values
  ('d1111111-1111-1111-1111-111111111111', 'Org Real', 'test-termino-real');
insert into usuario (id, org_id, auth_user_id, nombre, email, rol) values
  ('dddddddd-0000-0000-0000-000000000001', 'd1111111-1111-1111-1111-111111111111',
   'dddddddd-1000-0000-0000-000000000001', 'Res', 'res@real.mx', 'residente');
insert into proyecto (id, org_id, clave, nombre) values
  ('d1000000-0000-0000-0000-000000000001', 'd1111111-1111-1111-1111-111111111111', 'P', 'P');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('d2000000-0000-0000-0000-000000000001', 'd1111111-1111-1111-1111-111111111111',
   'd1000000-0000-0000-0000-000000000001', 'P-A', 'P A');
insert into prototipo (id, org_id, proyecto_id, clave, nombre) values
  ('d6000000-0000-0000-0000-000000000001', 'd1111111-1111-1111-1111-111111111111',
   'd1000000-0000-0000-0000-000000000001', 'PRO', 'Pro');
insert into obra (id, org_id, cluster_id, prototipo_id, clave, residente_id) values
  ('d3000000-0000-0000-0000-000000000001', 'd1111111-1111-1111-1111-111111111111',
   'd2000000-0000-0000-0000-000000000001', 'd6000000-0000-0000-0000-000000000001',
   'P-A 01', 'dddddddd-0000-0000-0000-000000000001');
insert into actividad (id, org_id, obra_id, descripcion, cant_base, cant_programada) values
  ('d4000000-0000-0000-0000-000000000001', 'd1111111-1111-1111-1111-111111111111',
   'd3000000-0000-0000-0000-000000000001', 'Firme', 100, 100),
  ('d4000000-0000-0000-0000-000000000002', 'd1111111-1111-1111-1111-111111111111',
   'd3000000-0000-0000-0000-000000000001', 'Muro', 100, 100);

create or replace function pg_temp.anotar(p_act int, p_fecha date, p_delta numeric)
returns void language sql as $$
  insert into registro_avance (org_id, actividad_id, fecha, delta_ejecutado, usuario_id)
  values ('d1111111-1111-1111-1111-111111111111',
          ('d4000000-0000-0000-0000-00000000000' || p_act)::uuid, p_fecha, p_delta,
          'dddddddd-0000-0000-0000-000000000001');
$$;
create or replace function pg_temp.esperar(p_caso text, p_act int, p_fecha date)
returns void language plpgsql as $$
declare v date;
begin
  select fecha_real_termino into v from actividad
   where id = ('d4000000-0000-0000-0000-00000000000' || p_act)::uuid;
  if v is distinct from p_fecha then
    raise exception 'FALLA [%]: se esperaba %, se obtuvo %', p_caso, p_fecha, v;
  end if;
  raise notice 'OK  [%] -> %', p_caso, v;
end;
$$;

select pg_temp.anotar(1, '2026-03-10', 60);
select pg_temp.esperar('al 60 % no ha terminado', 1, null);
select pg_temp.anotar(1, '2026-03-05', 40);
select pg_temp.esperar('lo viejo llegó al final: terminó el 10', 1, '2026-03-10');
select pg_temp.anotar(1, '2026-03-20', 5);
select pg_temp.esperar('un excedente posterior no la mueve', 1, '2026-03-10');
select pg_temp.anotar(1, '2026-03-21', -15);
select pg_temp.esperar('una corrección a 90 % la limpia', 1, null);
select pg_temp.anotar(1, '2026-03-25', 10);
select pg_temp.esperar('al recuperarse toma el día nuevo', 1, '2026-03-25');

select pg_temp.anotar(2, '2026-04-02', 95);
select pg_temp.esperar('al 95 % sigue abierta', 2, null);
update actividad set estatus = 'concluida' where id = 'd4000000-0000-0000-0000-000000000002';
select pg_temp.esperar('cerrada al 95 %: el último día trabajado', 2, '2026-04-02');

rollback;
