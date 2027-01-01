-- 0243 · Los circuitos que se arman solos los escribe quien ve la obra; lo hecho a mano es de Control de obra. Otra organización no ve nada.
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
  ('c2430000-0000-0000-0000-0000000000a1', 'Org A', 'cir-a'), ('c2430000-0000-0000-0000-0000000000b1', 'Org B', 'cir-b');
insert into usuario (id, org_id, nombre, email, rol) values
  ('c2430000-0000-0000-0000-000000000011', 'c2430000-0000-0000-0000-0000000000a1', 'Residente con obra', 'r1@cir.test', 'residente'),
  ('c2430000-0000-0000-0000-000000000012', 'c2430000-0000-0000-0000-0000000000a1', 'Residente sin obra', 'r2@cir.test', 'residente'),
  ('c2430000-0000-0000-0000-000000000013', 'c2430000-0000-0000-0000-0000000000a1', 'Costos', 'c@cir.test', 'costos');
insert into proyecto (id, org_id, clave, nombre) values ('c2430000-0000-0000-0000-000000000021', 'c2430000-0000-0000-0000-0000000000a1', 'P', 'P');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('c2430000-0000-0000-0000-000000000022', 'c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000021', 'C', 'C');
insert into prototipo (id, org_id, clave, nombre) values ('c2430000-0000-0000-0000-000000000023', 'c2430000-0000-0000-0000-0000000000a1', 'M', 'M');
insert into obra (id, org_id, cluster_id, prototipo_id, clave, residente_id) values
  ('c2430000-0000-0000-0000-000000000024', 'c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000022',
   'c2430000-0000-0000-0000-000000000023', 'O1', 'c2430000-0000-0000-0000-000000000011');
insert into nivel (id, org_id, clave, descripcion, orden) values ('c2430000-0000-0000-0000-000000000025', 'c2430000-0000-0000-0000-0000000000a1', 'N1', 'Nivel', 1);
insert into nivel_de_obra (id, org_id, obra_id, nivel_id, tipo) values
  ('c2430000-0000-0000-0000-000000000026', 'c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000024', 'c2430000-0000-0000-0000-000000000025', 'planta');
insert into plano (id, org_id, obra_id, nombre, archivo_url, version, nivel_de_obra_id) values
  ('c2430000-0000-0000-0000-000000000027', 'c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000024', 'Hoja', 'x', 1, 'c2430000-0000-0000-0000-000000000026');
insert into losa_zona (id, org_id, plano_id, nombre, altura_libre_m, espesor_m, nivel_de_obra_id) values
  ('c2430000-0000-0000-0000-000000000028', 'c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000027', 'Zona', 2.5, 0.12, 'c2430000-0000-0000-0000-000000000026');
insert into trazo (id, org_id, plano_id, version_plano, fuente, geometria)
  select ('c2430000-0000-0000-0000-0000000001' || lpad(n::text, 2, '0'))::uuid, 'c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000027', 1, 'pdf',
         ST_GeomFromText('LINESTRING(0 0, 1 1)', 0)
    from generate_series(1, 9) n;
insert into instalacion_electrica_zona (id, org_id, zona_id, obra_id, elemento_clave, trazo_id, aparato, variante, tipo, tipo_de_ducto, diametro, trazado) values
  ('c2430000-0000-0000-0000-000000000031', 'c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000028', 'c2430000-0000-0000-0000-000000000024',
   'SAL-ELE', 'c2430000-0000-0000-0000-000000000101', 'contacto', 'IEC-01010', 'duplex', null, null, 'manual'),
  ('c2430000-0000-0000-0000-000000000032', 'c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000028', 'c2430000-0000-0000-0000-000000000024',
   'REC-DUC', 'c2430000-0000-0000-0000-000000000102', null, null, null, 'poliflex', '1/2', 'manual');

-- Un circuito hecho a mano, sembrado como Control de obra.
insert into circuito_electrico (id, org_id, obra_id, plano_id, version_plano, numero, clase, polos, amperes, calibre, tierra, a_mano) values
  ('c2430000-0000-0000-0000-000000000041', 'c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000024', 'c2430000-0000-0000-0000-000000000027', 1, 1, 'contactos', 1, 20, '12', '14', true);

set local role obractrl_api;

do $$
declare
  quien record;
begin
  for quien in select * from (values ('c2430000-0000-0000-0000-000000000013'::uuid, 'costos', 103, 2), ('c2430000-0000-0000-0000-000000000011'::uuid, 'residente', 104, 3)) v(id, rol, trazo, numero) loop
    perform pg_temp.como('c2430000-0000-0000-0000-0000000000a1', quien.id, quien.rol);
    perform pg_temp.filas($q$select 1 from circuito_electrico where a_mano$q$, 1, quien.rol || ' lee los circuitos');
    perform pg_temp.filas(format(
      $q$insert into circuito_electrico (org_id, obra_id, plano_id, version_plano, numero, clase, polos, amperes, calibre)
         values ('c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000024', 'c2430000-0000-0000-0000-000000000027', 1, %s, 'alumbrado', 1, 15, '14')$q$, quien.numero), 1, quien.rol || ' arma un circuito');
    perform pg_temp.filas(format($q$update circuito_electrico set amperes = 20 where numero = %s$q$, quien.numero), 1, quien.rol || ' lo rearma');
    perform pg_temp.esperar(format($q$update circuito_electrico set a_mano = true where numero = %s$q$, quien.numero), '42501', quien.rol || ' no lo pasa a mano');
    perform pg_temp.filas($q$update circuito_electrico set amperes = 30 where numero = 1$q$, 0, quien.rol || ' no cambia uno a mano');
    perform pg_temp.filas($q$delete from circuito_electrico where numero = 1$q$, 0, quien.rol || ' no borra uno a mano');
    perform pg_temp.esperar(
      $q$insert into circuito_electrico (org_id, obra_id, plano_id, version_plano, numero, clase, polos, amperes, a_mano)
         values ('c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000024', 'c2430000-0000-0000-0000-000000000027', 1, 9, 'contactos', 1, 20, true)$q$, '42501', quien.rol || ' no crea uno a mano');
    -- La salida suelta entra al circuito, aunque sea uno a mano: la pone quien pone el mueble.
    perform pg_temp.filas($q$insert into circuito_salida (org_id, circuito_id, salida_id)
      values ('c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000041', 'c2430000-0000-0000-0000-000000000031')$q$, 1, quien.rol || ' mete una salida a un circuito a mano');
    perform pg_temp.esperar($q$insert into circuito_salida (org_id, circuito_id, salida_id)
      values ('c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000041', 'c2430000-0000-0000-0000-000000000031')$q$, '23505', 'una salida va en un solo circuito');
    perform pg_temp.filas($q$delete from circuito_salida$q$, 1, quien.rol || ' la saca');
    perform pg_temp.filas(format($q$delete from circuito_electrico where numero = %s$q$, quien.numero), 1, quien.rol || ' quita un circuito vacío');
    -- Conecta una salida suelta con un recorrido automático, no con uno hecho a mano.
    perform pg_temp.filas(format(
      $q$insert into instalacion_electrica_zona (id, org_id, zona_id, obra_id, elemento_clave, trazo_id, tipo_de_ducto, diametro, trazado)
         values ('c2430000-0000-0000-0000-0000000005%s', 'c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000028', 'c2430000-0000-0000-0000-000000000024', 'REC-DUC', 'c2430000-0000-0000-0000-000000000%s', 'poliducto', '1/2', 'auto')$q$,
      quien.numero * 10, quien.trazo), 1, quien.rol || ' traza un recorrido automático');
    perform pg_temp.filas(format($q$insert into instalacion_electrica_conexion (org_id, recorrido_id, salida_id, familia)
      values ('c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-0000000005%s', 'c2430000-0000-0000-0000-000000000031', 'ducto')$q$, quien.numero * 10), 1, quien.rol || ' conecta la salida');
    perform pg_temp.esperar($q$insert into instalacion_electrica_conexion (org_id, recorrido_id, salida_id, familia)
      values ('c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000032', 'c2430000-0000-0000-0000-000000000031', 'ducto')$q$, '42501', quien.rol || ' no conecta a un recorrido hecho a mano');
    perform pg_temp.filas(format($q$delete from instalacion_electrica_zona where id = 'c2430000-0000-0000-0000-0000000005%s'$q$, quien.numero * 10), 1, quien.rol || ' quita el suyo');
  end loop;

  -- Un recorrido de ducto no lleva tierra.
  perform pg_temp.como('c2430000-0000-0000-0000-0000000000a1', gen_random_uuid(), 'control_obra');
  perform pg_temp.esperar($q$update instalacion_electrica_zona set tierra = '14' where id = 'c2430000-0000-0000-0000-000000000032'$q$, '23514', 'la tierra es solo del cableado');
  perform pg_temp.filas($q$update circuito_electrico set amperes = 30 where numero = 1$q$, 1, 'Control de obra cambia uno a mano');
  -- El número es único en la obra.
  insert into circuito_electrico (org_id, obra_id, plano_id, version_plano, numero, clase, polos, amperes)
    values ('c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000024', 'c2430000-0000-0000-0000-000000000027', 1, 1, 'mini_split', 2, 15);
  perform pg_temp.esperar($q$set constraints ux_circuito_electrico_numero immediate$q$, '23505', 'dos circuitos no comparten número');
  delete from circuito_electrico where clase = 'mini_split';

  -- Fuera de su alcance: otra obra u otra organización.
  perform pg_temp.como('c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000012', 'residente');
  perform pg_temp.filas($q$select 1 from circuito_electrico$q$, 0, 'un residente sin esa obra no ve sus circuitos');
  perform pg_temp.como('c2430000-0000-0000-0000-0000000000b1', gen_random_uuid(), 'control_obra');
  perform pg_temp.filas($q$select 1 from circuito_electrico$q$, 0, 'otra organización no ve los circuitos');
  perform pg_temp.filas($q$delete from circuito_electrico$q$, 0, 'ni los borra');
  perform pg_temp.esperar(
    $q$insert into circuito_electrico (org_id, obra_id, plano_id, version_plano, numero, clase, polos, amperes)
       values ('c2430000-0000-0000-0000-0000000000a1', 'c2430000-0000-0000-0000-000000000024', 'c2430000-0000-0000-0000-000000000027', 1, 5, 'contactos', 1, 20)$q$, '42501', 'ni los crea');
end $$;

rollback;
\echo OK
