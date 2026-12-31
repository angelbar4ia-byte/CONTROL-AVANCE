-- 0240 · Cómo abre un tipo de vano: solo las cinco formas o vacío, y cada organización cambia solo lo suyo.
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
  ('24000000-0000-0000-0000-0000000000a1', 'Org A', 'ca-a'), ('24000000-0000-0000-0000-0000000000b1', 'Org B', 'ca-b');

set local role obractrl_api;
select pg_temp.como('24000000-0000-0000-0000-0000000000a1', gen_random_uuid(), 'control_obra');
insert into vano_version (id, org_id, tipo, clave, ancho_m, alto_m, antepecho_m) values
  ('24000000-0000-0000-0000-000000000001', '24000000-0000-0000-0000-0000000000a1', 'puerta', 'P-01', 0.9, 2.1, 0);
do $$
begin
  assert (select como_abre from vano_version where id = '24000000-0000-0000-0000-000000000001') is null, 'nace sin elegir';
end $$;
update vano_version set como_abre = 'dos_hojas' where id = '24000000-0000-0000-0000-000000000001';
select pg_temp.esperar($q$update vano_version set como_abre = 'guillotina' where clave = 'P-01'$q$, '23514', 'solo las cinco formas');

select pg_temp.como('24000000-0000-0000-0000-0000000000b1', gen_random_uuid(), 'control_obra');
update vano_version set como_abre = 'corrediza' where id = '24000000-0000-0000-0000-000000000001';
do $$
begin
  assert (select count(*) from vano_version where id = '24000000-0000-0000-0000-000000000001') = 0, 'otra organización no lo ve';
end $$;

select pg_temp.como('24000000-0000-0000-0000-0000000000a1', gen_random_uuid(), 'control_obra');
do $$
begin
  assert (select como_abre from vano_version where id = '24000000-0000-0000-0000-000000000001') = 'dos_hojas', 'otra organización no lo cambió';
end $$;

rollback;
