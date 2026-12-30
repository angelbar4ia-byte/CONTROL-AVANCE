-- 0238 · El vano completo: la cara del elemento, el artefacto del tipo de vano (de la misma organización) y que borrar el artefacto no borra el tipo.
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
  ('a3000000-0000-0000-0000-0000000000a1', 'Org A', 'a3-a'), ('a3000000-0000-0000-0000-0000000000b1', 'Org B', 'a3-b');

set local role obractrl_api;
select pg_temp.como('a3000000-0000-0000-0000-0000000000b1', gen_random_uuid(), 'control_obra');
insert into artefacto (id, org_id, raiz_id, nombre, forma) values
  ('a3000000-0000-0000-0000-0000000000b2', 'a3000000-0000-0000-0000-0000000000b1', 'a3000000-0000-0000-0000-0000000000b2', 'De B', 'vano');

select pg_temp.como('a3000000-0000-0000-0000-0000000000a1', gen_random_uuid(), 'control_obra');
insert into artefacto (id, org_id, raiz_id, nombre, forma) values
  ('a3000000-0000-0000-0000-000000000002', 'a3000000-0000-0000-0000-0000000000a1', 'a3000000-0000-0000-0000-000000000002', 'Boquillas', 'vano');
insert into artefacto_elemento (org_id, artefacto_id, uid, nombre, regla, cantidad, cara) values
  ('a3000000-0000-0000-0000-0000000000a1', 'a3000000-0000-0000-0000-000000000002', 'e1', 'Boquilla', 'por_metro_de_perimetro', 1, 'interior'),
  ('a3000000-0000-0000-0000-0000000000a1', 'a3000000-0000-0000-0000-000000000002', 'e2', 'Marco', 'por_metro_de_perimetro', 1, null);
select pg_temp.esperar(
  $q$update artefacto_elemento set cara = 'calle' where uid = 'e1'$q$, '23514', 'la cara es interior o fachada');
insert into vano_version (id, org_id, tipo, clave, ancho_m, alto_m, antepecho_m, artefacto_raiz_id) values
  ('a3000000-0000-0000-0000-000000000003', 'a3000000-0000-0000-0000-0000000000a1', 'puerta', 'P-01', 0.9, 2.1, 0, 'a3000000-0000-0000-0000-000000000002');
select pg_temp.esperar(
  $q$update vano_version set artefacto_raiz_id = 'a3000000-0000-0000-0000-0000000000b2' where clave = 'P-01'$q$,
  '23503', 'el tipo de vano no lleva el artefacto de otra organización');

delete from artefacto where id = 'a3000000-0000-0000-0000-000000000002';
do $$
declare
  n integer;
  r uuid;
begin
  select count(*) into n from vano_version where id = 'a3000000-0000-0000-0000-000000000003';
  assert n = 1, 'borrar el artefacto no borra el tipo de vano';
  select artefacto_raiz_id into r from vano_version where id = 'a3000000-0000-0000-0000-000000000003';
  assert r is null, 'el tipo se queda sin artefacto';
end $$;

rollback;
