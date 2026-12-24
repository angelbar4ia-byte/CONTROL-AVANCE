-- 0232 · Los recorridos automáticos los escribe quien puede poner el mueble; las salidas, los recorridos a mano y pasar uno a mano siguen siendo de Control de obra.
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

create or replace function pg_temp.filas(p_sql text, p_esperadas integer, p_que text) returns void language plpgsql as $$
declare n integer;
begin
  execute p_sql;
  get diagnostics n = row_count;
  if n <> p_esperadas then
    raise exception 'FALLÓ: % (% filas en vez de %)', p_que, n, p_esperadas;
  end if;
end $$;

insert into organizacion (id, nombre, slug) values
  ('b3200000-0000-0000-0000-0000000000a1', 'Org A', 'i1-a'), ('b3200000-0000-0000-0000-0000000000b1', 'Org B', 'i1-b');
insert into usuario (id, org_id, nombre, email, rol) values
  ('b3200000-0000-0000-0000-000000000011', 'b3200000-0000-0000-0000-0000000000a1', 'Residente con obra', 'r1@i1.test', 'residente'),
  ('b3200000-0000-0000-0000-000000000012', 'b3200000-0000-0000-0000-0000000000a1', 'Residente sin obra', 'r2@i1.test', 'residente'),
  ('b3200000-0000-0000-0000-000000000013', 'b3200000-0000-0000-0000-0000000000a1', 'Costos', 'c@i1.test', 'costos');
insert into proyecto (id, org_id, clave, nombre) values ('b3200000-0000-0000-0000-000000000021', 'b3200000-0000-0000-0000-0000000000a1', 'P', 'P');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('b3200000-0000-0000-0000-000000000022', 'b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000021', 'C', 'C');
insert into prototipo (id, org_id, clave, nombre) values ('b3200000-0000-0000-0000-000000000023', 'b3200000-0000-0000-0000-0000000000a1', 'M', 'M');
insert into obra (id, org_id, cluster_id, prototipo_id, clave, residente_id) values
  ('b3200000-0000-0000-0000-000000000024', 'b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000022',
   'b3200000-0000-0000-0000-000000000023', 'O1', 'b3200000-0000-0000-0000-000000000011');
insert into nivel (id, org_id, clave, descripcion, orden) values ('b3200000-0000-0000-0000-000000000025', 'b3200000-0000-0000-0000-0000000000a1', 'N1', 'Nivel', 1);
insert into nivel_de_obra (id, org_id, obra_id, nivel_id, tipo) values
  ('b3200000-0000-0000-0000-000000000026', 'b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000024', 'b3200000-0000-0000-0000-000000000025', 'planta');
insert into plano (id, org_id, obra_id, nombre, archivo_url, version, nivel_de_obra_id) values
  ('b3200000-0000-0000-0000-000000000027', 'b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000024', 'Hoja', 'x', 1, 'b3200000-0000-0000-0000-000000000026');
insert into losa_zona (id, org_id, plano_id, nombre, altura_libre_m, espesor_m, nivel_de_obra_id) values
  ('b3200000-0000-0000-0000-000000000028', 'b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000027', 'Zona', 2.5, 0.12, 'b3200000-0000-0000-0000-000000000026');
insert into trazo (id, org_id, plano_id, version_plano, fuente, geometria)
  select ('b3200000-0000-0000-0000-0000000001' || lpad(n::text, 2, '0'))::uuid, 'b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000027', 1, 'pdf',
         ST_GeomFromText('LINESTRING(0 0, 1 1)', 0)
    from generate_series(1, 9) n;
insert into instalacion_electrica_zona (id, org_id, zona_id, obra_id, elemento_clave, trazo_id, aparato, variante, tipo, tipo_de_ducto, diametro, trazado) values
  ('b3200000-0000-0000-0000-000000000031', 'b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000028', 'b3200000-0000-0000-0000-000000000024',
   'SAL-ELE', 'b3200000-0000-0000-0000-000000000101', 'contacto', 'IEC-01010', 'duplex', null, null, 'manual'),
  ('b3200000-0000-0000-0000-000000000032', 'b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000028', 'b3200000-0000-0000-0000-000000000024',
   'REC-DUC', 'b3200000-0000-0000-0000-000000000102', null, null, null, 'poliflex', '1/2', 'manual');

set local role obractrl_api;

do $$
declare
  quien record;
begin
  for quien in select * from (values ('b3200000-0000-0000-0000-000000000013'::uuid, 'costos', 103), ('b3200000-0000-0000-0000-000000000011'::uuid, 'residente', 104)) v(id, rol, trazo) loop
    perform pg_temp.como('b3200000-0000-0000-0000-0000000000a1', quien.id, quien.rol);
    perform pg_temp.filas(format(
      $q$insert into instalacion_electrica_zona (org_id, zona_id, obra_id, elemento_clave, trazo_id, tipo_de_ducto, diametro, trazado)
         values ('b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000028', 'b3200000-0000-0000-0000-000000000024', 'REC-DUC',
                 'b3200000-0000-0000-0000-000000000%s', 'poliflex', '1/2', 'auto')$q$, quien.trazo), 1, quien.rol || ' traza un recorrido automático');
    perform pg_temp.filas(format($q$update instalacion_electrica_zona set diametro = '3/4' where trazo_id = 'b3200000-0000-0000-0000-000000000%s'$q$, quien.trazo), 1,
                          quien.rol || ' rehace un recorrido automático');
    perform pg_temp.esperar(format($q$update instalacion_electrica_zona set trazado = 'manual' where trazo_id = 'b3200000-0000-0000-0000-000000000%s'$q$, quien.trazo), '42501',
                            quien.rol || ' no pasa un recorrido a mano');
    perform pg_temp.filas($q$update instalacion_electrica_zona set diametro = '3/4' where id = 'b3200000-0000-0000-0000-000000000032'$q$, 0, quien.rol || ' no cambia uno hecho a mano');
    perform pg_temp.filas($q$delete from instalacion_electrica_zona where id in ('b3200000-0000-0000-0000-000000000031', 'b3200000-0000-0000-0000-000000000032')$q$, 0,
                          quien.rol || ' no borra salidas ni recorridos a mano');
    perform pg_temp.esperar(
      $q$insert into instalacion_electrica_zona (org_id, zona_id, obra_id, elemento_clave, trazo_id, aparato, variante, tipo)
         values ('b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000028', 'b3200000-0000-0000-0000-000000000024', 'SAL-ELE',
                 'b3200000-0000-0000-0000-000000000105', 'contacto', 'IEC-01010', 'duplex')$q$, '42501', quien.rol || ' no da de alta salidas');
    perform pg_temp.filas(format($q$delete from instalacion_electrica_zona where trazo_id = 'b3200000-0000-0000-0000-000000000%s'$q$, quien.trazo), 1,
                          quien.rol || ' quita un recorrido automático');
  end loop;

  -- Fuera de su alcance: otra obra u otra organización.
  perform pg_temp.como('b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000012', 'residente');
  perform pg_temp.esperar(
    $q$insert into instalacion_electrica_zona (org_id, zona_id, obra_id, elemento_clave, trazo_id, tipo_de_ducto, diametro, trazado)
       values ('b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000028', 'b3200000-0000-0000-0000-000000000024', 'REC-DUC',
               'b3200000-0000-0000-0000-000000000106', 'poliflex', '1/2', 'auto')$q$, '42501', 'un residente sin esa obra no traza en ella');
  perform pg_temp.como('b3200000-0000-0000-0000-0000000000b1', gen_random_uuid(), 'control_obra');
  perform pg_temp.esperar(
    $q$insert into instalacion_electrica_zona (org_id, zona_id, obra_id, elemento_clave, trazo_id, tipo_de_ducto, diametro, trazado)
       values ('b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000028', 'b3200000-0000-0000-0000-000000000024', 'REC-DUC',
               'b3200000-0000-0000-0000-000000000106', 'poliflex', '1/2', 'auto')$q$, '42501', 'otra organización no traza');

  -- Los juegos: Costos los arma; el residente los lee y no los cambia.
  perform pg_temp.como('b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000013', 'costos');
  insert into juego_de_muebles (org_id, nombre) values ('b3200000-0000-0000-0000-0000000000a1', 'Baño');
  perform pg_temp.como('b3200000-0000-0000-0000-0000000000a1', 'b3200000-0000-0000-0000-000000000011', 'residente');
  perform pg_temp.filas($q$select 1 from juego_de_muebles$q$, 1, 'el residente lee los juegos');
  perform pg_temp.filas($q$delete from juego_de_muebles$q$, 0, 'el residente no los borra');
  perform pg_temp.como('b3200000-0000-0000-0000-0000000000b1', gen_random_uuid(), 'control_obra');
  perform pg_temp.filas($q$select 1 from juego_de_muebles$q$, 0, 'otra organización no ve los juegos');
end $$;

rollback;
\echo OK
