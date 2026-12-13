-- ============================================================
-- ObraCtrl · Aislamiento RLS del diseño de prototipo (Escenario 5)
-- Migración 0187 (`diseno_de_prototipo`, `diseno_de_prototipo_nodo`) · fase 4.3 del reordenamiento del Cuantificador.
--
-- Lo que se prueba:
--   1. El alcance por rol se hereda de la obra (residente, supervisor, control de obra).
--   2. Nadie ve el diseño de otra organización.
--   3. Solo Control de obra escribe, y solo en su organización y en una obra que ve.
--   4. No se reescribe ni se borra (por privilegio).
--   5. Sin contexto (anónimo) no se ve nada.
--   6. Borrar la obra se lleva su diseño.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_diseno_de_prototipo.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'ac-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'ac-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Res Uno',  'ac-res1@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Res Dos',  'ac-res2@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Sup Uno',  'ac-sup1@alfa.mx', 'supervisor'),
  ('aaaaaaaa-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'Ctrl Uno', 'ac-ctrl1@alfa.mx', 'control_obra'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Res Beta', 'ac-res1@beta.mx', 'residente'),
  ('bbbbbbbb-0000-0000-0000-000000000004', '22222222-2222-2222-2222-222222222222', 'Ctrl Beta', 'ac-ctrl1@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values
  ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAGNOLIA', 'Magnolia'),
  ('b1000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'ENCINO', 'Encino');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRESNO', 'Fresno'),
  ('b2000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'b1000000-0000-0000-0000-000000000001', 'OLMO', 'Olmo');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'FRESNO 01', 'aaaaaaaa-0000-0000-0000-000000000001', true),
  ('a3000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'FRESNO 02', 'aaaaaaaa-0000-0000-0000-000000000002', true),
  ('b3000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'b2000000-0000-0000-0000-000000000001', 'OLMO 01', 'bbbbbbbb-0000-0000-0000-000000000001', true);
insert into supervisor_residente (org_id, supervisor_id, residente_id) values
  ('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'aaaaaaaa-0000-0000-0000-000000000001');

insert into prototipo (id, org_id, clave, nombre) values
  ('d1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'DP-A', 'Proto Alfa'),
  ('d1000000-0000-0000-0000-000000000002', '22222222-2222-2222-2222-222222222222', 'DP-B', 'Proto Beta');
insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre) values
  ('d2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001', 'agrupador', 'Muro'),
  ('d2000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'd1000000-0000-0000-0000-000000000001', 'agrupador', 'Losa'),
  ('d2000000-0000-0000-0000-000000000003', '22222222-2222-2222-2222-222222222222', 'd1000000-0000-0000-0000-000000000002', 'agrupador', 'Zapata');
insert into diseno_de_prototipo (id, org_id, obra_id, prototipo_origen_id, destino, clave_nuevo, nombre_nuevo) values
  ('d3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'd1000000-0000-0000-0000-000000000001', 'nuevo', 'DP-N', 'Nuevo'),
  ('d3000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000003', 'd1000000-0000-0000-0000-000000000001', 'version', null, null),
  ('d3000000-0000-0000-0000-000000000003', '22222222-2222-2222-2222-222222222222', 'b3000000-0000-0000-0000-000000000001', 'd1000000-0000-0000-0000-000000000002', 'version', null, null);
insert into diseno_de_prototipo_nodo (nodo_id, org_id, diseno_id, origen_id) values
  ('d2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'd3000000-0000-0000-0000-000000000001', gen_random_uuid()),
  ('d2000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'd3000000-0000-0000-0000-000000000002', gen_random_uuid()),
  ('d2000000-0000-0000-0000-000000000003', '22222222-2222-2222-2222-222222222222', 'd3000000-0000-0000-0000-000000000003', gen_random_uuid());

create or replace function pg_temp.esperar(p_caso text, p_obtenido bigint, p_esperado bigint)
returns void language plpgsql as $$
begin
  if p_obtenido is distinct from p_esperado then
    raise exception 'FALLA [%]: se esperaban % filas, se vieron %', p_caso, p_esperado, p_obtenido;
  end if;
  raise notice 'OK  [%] -> % filas', p_caso, p_obtenido;
end;
$$;
create or replace function pg_temp.como(p_org uuid, p_usuario uuid, p_rol text)
returns void language plpgsql as $$
begin
  perform set_config('app.org_id', p_org::text, true);
  perform set_config('app.usuario_id', p_usuario::text, true);
  perform set_config('app.rol', p_rol, true);
end;
$$;

set local role obractrl_api;

-- 1 · El alcance se hereda de la obra
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.esperar('residente ve el diseño de su obra', count(*), 1) from diseno_de_prototipo;
select pg_temp.esperar('residente ve los nodos de su obra', count(*), 1) from diseno_de_prototipo_nodo;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'supervisor');
select pg_temp.esperar('supervisor ve solo el de su residente', count(*), 1) from diseno_de_prototipo;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra');
select pg_temp.esperar('control ve los de toda su org', count(*), 2) from diseno_de_prototipo;
select pg_temp.esperar('control ve los nodos de toda su org', count(*), 2) from diseno_de_prototipo_nodo;

-- 2 · Beta no ve lo de Alfa
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000004', 'control_obra');
select pg_temp.esperar('Beta solo ve el suyo', count(*), 1) from diseno_de_prototipo;
select pg_temp.esperar('Beta solo ve sus nodos', count(*), 1) from diseno_de_prototipo_nodo;
select pg_temp.esperar('Beta no ve el de Alfa', count(*), 0) from diseno_de_prototipo where org_id = '11111111-1111-1111-1111-111111111111';

-- 3 · Solo Control de obra escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
do $$
begin
  insert into diseno_de_prototipo (org_id, obra_id, destino) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'version');
  raise exception 'FALLA [residente crea diseño]: el INSERT debió rechazarse';
exception when insufficient_privilege or unique_violation then
  raise notice 'OK  [residente crea diseño] -> rechazado';
end;
$$;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'control_obra');
do $$
begin
  insert into diseno_de_prototipo (org_id, obra_id, destino) values
    ('22222222-2222-2222-2222-222222222222', 'b3000000-0000-0000-0000-000000000001', 'version');
  raise exception 'FALLA [diseño a nombre de otra org]: el INSERT debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [diseño a nombre de otra org] -> rechazado por RLS';
end;
$$;

-- 4 · No se reescribe ni se borra
do $$
begin
  update diseno_de_prototipo set estado = 'publicado', publicado_en = now();
  raise exception 'FALLA [reescribir diseño]: el UPDATE debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [reescribir diseño] -> sin permiso';
end;
$$;
do $$
begin
  delete from diseno_de_prototipo;
  raise exception 'FALLA [borrar diseño]: el DELETE debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [borrar diseño] -> sin permiso';
end;
$$;
do $$
begin
  delete from diseno_de_prototipo_nodo;
  raise exception 'FALLA [borrar nodo de diseño]: el DELETE debió rechazarse';
exception when insufficient_privilege then
  raise notice 'OK  [borrar nodo de diseño] -> sin permiso';
end;
$$;

-- 5 · Sin contexto (anónimo) no se ve nada
select pg_temp.como('00000000-0000-0000-0000-000000000000', '00000000-0000-0000-0000-000000000000', 'anonimo');
select pg_temp.esperar('anónimo no ve diseños', count(*), 0) from diseno_de_prototipo;
select pg_temp.esperar('anónimo no ve nodos', count(*), 0) from diseno_de_prototipo_nodo;

-- 6 · Borrar la obra se lleva su diseño
reset role;
delete from obra where id = 'a3000000-0000-0000-0000-000000000003';
select pg_temp.esperar('el diseño sigue a su obra', count(*), 0) from diseno_de_prototipo where obra_id = 'a3000000-0000-0000-0000-000000000003';
select pg_temp.esperar('los nodos siguen a su diseño', count(*), 0) from diseno_de_prototipo_nodo where diseno_id = 'd3000000-0000-0000-0000-000000000002';

rollback;
