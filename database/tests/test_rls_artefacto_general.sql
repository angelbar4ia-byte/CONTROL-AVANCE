-- 0231 · El artefacto general: cada organización ve lo suyo, quién edita y valida, la clave única entre muros y generales, y nada se cuenta dos veces.
\set ON_ERROR_STOP on
begin;

create or replace function pg_temp.como(p_org uuid, p_usuario uuid, p_rol text) returns void language plpgsql as $$
begin
  perform set_config('app.org_id', p_org::text, true);
  perform set_config('app.usuario_id', p_usuario::text, true);
  perform set_config('app.rol', p_rol, true);
end $$;

create or replace function pg_temp.esperar(p_sql text, p_estado text, p_que text) returns void language plpgsql as $$
begin
  execute p_sql;
  raise exception 'NO FALLÓ: %', p_que;
exception when others then
  if sqlstate <> p_estado then
    raise exception 'FALLÓ DISTINTO (% en vez de %): % · %', sqlstate, p_estado, p_que, sqlerrm;
  end if;
end $$;

insert into organizacion (id, nombre, slug) values
  ('a2000000-0000-0000-0000-0000000000a1', 'Org A', 'a2-a'), ('a2000000-0000-0000-0000-0000000000b1', 'Org B', 'a2-b');
insert into muro_plantilla (id, org_id, raiz_id, nombre, tipo, material, ubicacion, elementos, clave) values
  ('a2000000-0000-0000-0000-000000000001', 'a2000000-0000-0000-0000-0000000000a1', 'a2000000-0000-0000-0000-000000000001', 'Muro', 'tabique', 'BLOCK', 'interior', '[]', 'M1');

set local role obractrl_api;
select pg_temp.como('a2000000-0000-0000-0000-0000000000a1', gen_random_uuid(), 'costos');
insert into artefacto (id, org_id, raiz_id, nombre, forma) values
  ('a2000000-0000-0000-0000-000000000002', 'a2000000-0000-0000-0000-0000000000a1', 'a2000000-0000-0000-0000-000000000002', 'Asador', 'punto');
insert into artefacto_elemento (org_id, artefacto_id, uid, nombre, regla, cantidad) values
  ('a2000000-0000-0000-0000-0000000000a1', 'a2000000-0000-0000-0000-000000000002', 'e1', 'Firme', 'por_pieza', 1);
select pg_temp.esperar($q$update artefacto set clave = 'A1' where nombre = 'Asador'$q$, '42501', 'Costos no fija la clave');
select pg_temp.esperar($q$update artefacto set validacion = 'validada', validada_por = null where nombre = 'Asador'$q$, '42501', 'Costos no valida');

select pg_temp.como('a2000000-0000-0000-0000-0000000000a1', gen_random_uuid(), 'control_obra');
select pg_temp.esperar($q$update artefacto set clave = 'm1' where nombre = 'Asador'$q$, '23505', 'la clave del muro no se repite en el artefacto');
update artefacto set clave = 'A1' where nombre = 'Asador';
select pg_temp.esperar($q$update muro_plantilla set clave = 'a1' where nombre = 'Muro'$q$, '23505', 'la clave del artefacto no se repite en el muro');

select pg_temp.como('a2000000-0000-0000-0000-0000000000a1', gen_random_uuid(), 'residente');
do $$
declare n integer;
begin
  select count(*) into n from artefacto;
  assert n = 1, 'el residente de la organización lee los artefactos';
  update artefacto set nombre = 'Otro';
  get diagnostics n = row_count;
  assert n = 0, 'el residente no edita';
end $$;
select pg_temp.esperar(
  $q$insert into artefacto (org_id, raiz_id, nombre, forma) values ('a2000000-0000-0000-0000-0000000000a1', gen_random_uuid(), 'X', 'punto')$q$,
  '42501', 'el residente no crea');

select pg_temp.como('a2000000-0000-0000-0000-0000000000b1', gen_random_uuid(), 'control_obra');
do $$
declare n integer;
begin
  select count(*) into n from artefacto;
  assert n = 0, 'otra organización no ve el artefacto';
  select count(*) into n from artefacto_elemento;
  assert n = 0, 'ni lo que lleva';
end $$;
-- Otra organización sí puede usar la misma clave.
insert into artefacto (org_id, raiz_id, nombre, forma, clave) values
  ('a2000000-0000-0000-0000-0000000000b1', gen_random_uuid(), 'Asador', 'punto', 'M1');

rollback;
\echo 'OK: artefacto general (0231)'
