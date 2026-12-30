-- 0236 · Líneas principales: la regla «por largo», los metros que cubre cada concepto, la subida de cada tramo, y que sigan siendo de su organización.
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
  ('a2350000-0000-0000-0000-0000000000a1', 'Org A', 'lp-a'), ('a2350000-0000-0000-0000-0000000000b1', 'Org B', 'lp-b');
insert into concepto (id, org_id, clave, descripcion) values
  ('a2350000-0000-0000-0000-000000000009', 'a2350000-0000-0000-0000-0000000000a1', 'IHD-02003', 'Agua fría 48 m');

set local role obractrl_api;
select pg_temp.como('a2350000-0000-0000-0000-0000000000a1', gen_random_uuid(), 'costos');
insert into artefacto (id, org_id, raiz_id, nombre, forma) values
  ('a2350000-0000-0000-0000-000000000002', 'a2350000-0000-0000-0000-0000000000a1', 'a2350000-0000-0000-0000-000000000002', 'Línea', 'linea');
insert into artefacto_elemento (id, org_id, artefacto_id, uid, nombre, servicio, regla, cantidad, recibe_recorridos) values
  ('a2350000-0000-0000-0000-000000000003', 'a2350000-0000-0000-0000-0000000000a1', 'a2350000-0000-0000-0000-000000000002', 'e1', 'Línea', 'hidraulica',
   'por_largo', 1, true);
insert into artefacto_elemento_concepto (org_id, elemento_id, concepto_id, cubre_m) values
  ('a2350000-0000-0000-0000-0000000000a1', 'a2350000-0000-0000-0000-000000000003', 'a2350000-0000-0000-0000-000000000009', 48);
select pg_temp.esperar($q$update artefacto_elemento_concepto set cubre_m = 0$q$, '23514', 'lo que cubre es mayor que cero');
select pg_temp.esperar($q$update artefacto_elemento set regla = 'por_pieza'$q$, '23514', 'solo una línea por largo recibe recorridos');
select pg_temp.esperar($q$update artefacto_elemento set regla = 'por_nada', recibe_recorridos = false$q$, '23514', 'la regla que no existe');

select pg_temp.como('a2350000-0000-0000-0000-0000000000b1', gen_random_uuid(), 'control_obra');
do $$
declare n integer;
begin
  select count(*) into n from artefacto_elemento_concepto where cubre_m is not null;
  assert n = 0, 'otra organización no ve lo que cubre';
  update artefacto_elemento set recibe_recorridos = false;
  get diagnostics n = row_count;
  assert n = 0, 'ni lo cambia';
end $$;

-- Quien traza puede unir un recorrido automático con su salida (al poner o quitar una línea), y ningún otro.
do $$
begin
  assert (select count(*) from pg_policies where tablename = 'instalacion_hidrosanitaria_conexion' and policyname = 'instalacion_hidrosanitaria_conexion_auto_alta'
            and with_check like '%REC-%' and with_check like '%auto%') = 1, 'la unión automática, solo del recorrido automático';
end $$;

reset role;
do $$
begin
  assert (select data_type from information_schema.columns where table_name = 'artefacto_colocado' and column_name = 'subida_m') = 'numeric',
         'la subida de cada tramo';
  assert exists (select 1 from pg_constraint where conname = 'ck_artefacto_colocado_subida'), 'la subida va de 0 a 30';
end $$;

rollback;
\echo 'OK: líneas principales (0236)'
