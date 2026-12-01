-- ============================================================
-- ObraCtrl · Espacios por prototipo (migración 0149)
--
-- Lo que se prueba:
--   1. Control de obra crea el espacio base de un prototipo, le asigna ramas del árbol del prototipo y lo propaga: la obra del prototipo lo hereda (con sus ramas).
--   2. Los demás roles leen las plantillas pero no las escriben ni las propagan; otra organización no las ve ni las toca ni las propaga.
--   3. Restricciones: la plantilla es de un prototipo base, sus ramas son de SU prototipo, una plantilla se copia una vez por obra, la herencia es coherente.
--   4. Cambiar la plantilla actualiza la copia que hereda y avisa; la desvinculada NO se toca; la omitida no se vuelve a crear; un nombre repetido no pisa al de la obra.
--   5. Volver a heredar pone la copia al día; borrar la plantilla deja las copias como propias con su aviso; una obra nueva hereda por omisión.
--   6. Los avisos los lee quien ve la obra y solo marca «leído»; otra organización no los ve.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_espacios_prototipo.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'ep-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'ep-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'ep-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'ep-cos@alfa.mx', 'costos'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Res', 'ep-res@alfa.mx', 'residente'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'ep-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values
  ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia'),
  ('b1000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'ENC', 'Encino');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno'),
  ('b2000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'b1000000-0000-0000-0000-000000000001', 'OLM', 'Olmo');
insert into prototipo (id, org_id, proyecto_id, clave, nombre, de_una_obra) values
  ('a4000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'P-A', 'Prototipo A', false),
  ('a4000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'P-B', 'Prototipo B', false),
  ('a4000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'P-C', 'Árbol propio', true),
  ('b4000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'b1000000-0000-0000-0000-000000000001', 'P-Z', 'Prototipo Z', false);
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba, prototipo_id) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', false, 'a4000000-0000-0000-0000-000000000001'),
  ('b3000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'b2000000-0000-0000-0000-000000000001', 'O1', null, false, 'b4000000-0000-0000-0000-000000000001');
insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre, clave) values
  ('a5000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'agrupador', 'Rama A1', 'RA1'),
  ('a5000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'agrupador', 'Rama A2', 'RA2'),
  ('a5000000-0000-0000-0000-000000000009', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000002', 'agrupador', 'Rama de B', 'RB1');
insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values
  ('a6000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'NIV-9', 'Sótano', 3, 7);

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

set local role obractrl_api;

-- 1 · Control de obra arma el espacio base y lo propaga
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into espacio_prototipo (id, org_id, prototipo_id, nombre, tipo, nivel_id, area_m2) values
  ('e2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'Recámara 1', 'recamara', 'a6000000-0000-0000-0000-000000000001', 12.5),
  ('e2000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'Baño', 'bano', null, null);
select pg_temp.esperar('Control de obra ve sus espacios base', count(*), 2) from espacio_prototipo;
select pg_temp.esperar('El nivel conserva su número explícito (7), no el orden (3)', app.numero_de_nivel('a6000000-0000-0000-0000-000000000001')::bigint, 7);
insert into espacio_prototipo_nodo (org_id, prototipo_id, espacio_prototipo_id, prototipo_nodo_id) values
  ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'e2000000-0000-0000-0000-000000000001', 'a5000000-0000-0000-0000-000000000001');
select pg_temp.esperar('Control de obra asigna una rama del árbol del prototipo', count(*), 1) from espacio_prototipo_nodo;
select pg_temp.esperar('Propagar la recámara alcanza a una obra y crea una copia',
  (app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000001', true) ->> 'creados')::bigint, 1);
select pg_temp.esperar('La obra hereda la recámara', count(*), 1) from espacio where herencia = 'hereda' and origen_id = 'e2000000-0000-0000-0000-000000000001' and area_m2 = 12.5 and version_origen = 1;
select pg_temp.esperar('La copia hereda también la rama', count(*), 1) from espacio_nodo where prototipo_nodo_id = 'a5000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Propagar otra vez no duplica la copia', (app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000001', true) ->> 'creados')::bigint, 0);
select pg_temp.esperar('Hay un solo espacio heredado de la recámara', count(*), 1) from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001';

-- 2 · Los demás roles leen pero no escriben ni propagan
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos lee los espacios base', count(*), 2) from espacio_prototipo;
select pg_temp.esperar('Costos lee sus ramas', count(*), 1) from espacio_prototipo_nodo;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'residente');
select pg_temp.esperar('El residente lee los espacios base', count(*), 2) from espacio_prototipo;
do $$
begin
  insert into espacio_prototipo (org_id, prototipo_id, nombre) values ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'Cocina');
  raise exception 'FALLA [un residente creó un espacio base]';
exception when insufficient_privilege then
  raise notice 'OK  [el residente no crea espacios base]';
end $$;
do $$
begin
  perform app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000001', true);
  raise exception 'FALLA [un residente propagó]';
exception when insufficient_privilege then
  raise notice 'OK  [el residente no propaga]';
end $$;
update espacio_prototipo set nombre = 'Cambiada';
delete from espacio_prototipo;
delete from espacio_prototipo_nodo;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Un residente no cambia ni borra espacios base', count(*), 2) from espacio_prototipo where nombre in ('Recámara 1', 'Baño');
select pg_temp.esperar('Un residente no borra ramas', count(*), 1) from espacio_prototipo_nodo;

-- 3 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los espacios base de Alfa', count(*), 0) from espacio_prototipo;
select pg_temp.esperar('Beta no ve las ramas de Alfa', count(*), 0) from espacio_prototipo_nodo;
update espacio_prototipo set nombre = 'Hackeado';
delete from espacio_prototipo;
do $$
begin
  perform app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000001', true);
  raise exception 'FALLA [Beta propagó una plantilla de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no propaga plantillas de Alfa]';
end $$;
do $$
begin
  insert into espacio_prototipo (org_id, prototipo_id, nombre) values ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'De Beta a Alfa');
  raise exception 'FALLA [Beta escribió a nombre de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe a nombre de Alfa]';
end $$;
select pg_temp.esperar('Beta no ve avisos de Alfa', count(*), 0) from espacio_aviso;
select pg_temp.esperar('Beta no ve omisiones de Alfa', count(*), 0) from espacio_prototipo_omitido;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Los espacios base de Alfa siguen intactos', count(*), 2) from espacio_prototipo where nombre in ('Recámara 1', 'Baño');

-- 3b · Restricciones
do $$
begin
  insert into espacio_prototipo (org_id, prototipo_id, nombre) values ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000003', 'En árbol propio');
  raise exception 'FALLA [un espacio base en el árbol propio de una obra]';
exception when insufficient_privilege then
  raise notice 'OK  [el espacio base es del prototipo base, no del árbol propio de una obra]';
end $$;
do $$
begin
  insert into espacio_prototipo (org_id, prototipo_id, nombre) values ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'recámara 1 ');
  raise exception 'FALLA [nombre repetido]';
exception when unique_violation then
  raise notice 'OK  [el nombre del espacio base es único en el prototipo]';
end $$;
do $$
begin
  insert into espacio_prototipo_nodo (org_id, prototipo_id, espacio_prototipo_id, prototipo_nodo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'e2000000-0000-0000-0000-000000000002', 'a5000000-0000-0000-0000-000000000009');
  raise exception 'FALLA [una rama de otro prototipo]';
exception when insufficient_privilege then
  raise notice 'OK  [solo se asignan ramas del árbol del prototipo del espacio base]';
end $$;
do $$
begin
  insert into espacio_prototipo_nodo (org_id, prototipo_id, espacio_prototipo_id, prototipo_nodo_id) values
    ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'e2000000-0000-0000-0000-000000000002', 'a5000000-0000-0000-0000-000000000001');
  raise exception 'FALLA [una rama en dos espacios base]';
exception when unique_violation then
  raise notice 'OK  [una rama es de una sola plantilla]';
end $$;
do $$
begin
  update espacio set herencia = 'hereda', origen_id = null where origen_id = 'e2000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [herencia sin origen]';
exception when check_violation then
  raise notice 'OK  [una copia que hereda lleva su origen]';
end $$;
do $$
begin
  insert into espacio (org_id, obra_id, nombre, origen_id, herencia, version_origen) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Otra recámara', 'e2000000-0000-0000-0000-000000000001', 'desvinculado', 1);
  raise exception 'FALLA [dos copias de la misma plantilla en una obra]';
exception when unique_violation then
  raise notice 'OK  [una plantilla se copia una sola vez por obra]';
end $$;

-- 4 · Cambiar la plantilla: la copia que hereda se actualiza y avisa
update espacio_prototipo set area_m2 = 14, version = version + 1 where id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Propagar el cambio actualiza una copia', (app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000001', false) ->> 'actualizados')::bigint, 1);
select pg_temp.esperar('La copia que hereda tiene los m² nuevos y la versión al día', count(*), 1) from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001' and area_m2 = 14 and version_origen = 2;
select pg_temp.esperar('La obra recibió el aviso de actualización', count(*), 1) from espacio_aviso where tipo = 'actualizado' and obra_id = 'a3000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Sin cambio de versión no hay nada que actualizar', (app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000001', false) ->> 'actualizados')::bigint, 0);
update espacio set herencia = 'desvinculado', nombre = 'Mi recámara', area_m2 = 20 where origen_id = 'e2000000-0000-0000-0000-000000000001';
update espacio_prototipo set area_m2 = 15, version = version + 1 where id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Propagar no toca a la desvinculada', (app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000001', true) ->> 'actualizados')::bigint, 0);
select pg_temp.esperar('La desvinculada conserva su nombre, sus m² y su versión', count(*), 1) from espacio where nombre = 'Mi recámara' and area_m2 = 20 and version_origen = 2;
select pg_temp.esperar('Propagar con «crear» no la duplica', count(*), 1) from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Volver a heredar pone la copia al día', (app.espacio_volver_a_heredar((select id from espacio where nombre = 'Mi recámara')) ->> 'actualizados')::bigint, 1);
select pg_temp.esperar('Volvió a seguir al prototipo con sus m² y su nombre', count(*), 1) from espacio where nombre = 'Recámara 1' and area_m2 = 15 and herencia = 'hereda' and version_origen = 3;
update espacio set herencia = 'desvinculado' where origen_id = 'e2000000-0000-0000-0000-000000000001';
delete from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001';
insert into espacio_prototipo_omitido (org_id, obra_id, espacio_prototipo_id) values
  ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'e2000000-0000-0000-0000-000000000001');
select pg_temp.esperar('La plantilla que la obra omitió no se vuelve a crear', (app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000001', true) ->> 'creados')::bigint, 0);
select pg_temp.esperar('La obra heredó otra vez al decidirlo', (app.espacio_heredar_plantilla('a3000000-0000-0000-0000-000000000001', 'e2000000-0000-0000-0000-000000000001') ->> 'creados')::bigint, 1);
select pg_temp.esperar('Ya no está entre las omitidas', count(*), 0) from espacio_prototipo_omitido;
-- Un nombre repetido no pisa al espacio de la obra
select pg_temp.esperar('El baño hereda sin problema en una obra sin él', (app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000002', true) ->> 'creados')::bigint, 1);
insert into espacio (org_id, obra_id, nombre) values ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Cocina');
update espacio_prototipo set nombre = 'Cocina', version = version + 1 where id = 'e2000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Renombrar al prototipo no pisa el nombre de otro espacio de la obra', (app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000002', false) ->> 'actualizados')::bigint, 1);
select pg_temp.esperar('La copia conservó su nombre', count(*), 1) from espacio where nombre = 'Baño' and origen_id = 'e2000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Avisó del nombre repetido', count(*), 1) from espacio_aviso where tipo = 'nombre_repetido';
insert into espacio (org_id, obra_id, nombre) values ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Patio');
insert into espacio_prototipo (id, org_id, prototipo_id, nombre, tipo) values
  ('e2000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'Patio', 'patio');
select pg_temp.esperar('Una plantilla con nombre ya usado en la obra no se hereda', (app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000003', true) ->> 'omitidos')::bigint, 1);
select pg_temp.esperar('Queda anotada como omitida por nombre repetido', count(*), 1) from espacio_prototipo_omitido where motivo = 'nombre_repetido';

-- 5 · Una rama de otro espacio no se quita; borrar la plantilla deja la copia propia; una obra nueva hereda
insert into espacio_prototipo_nodo (org_id, prototipo_id, espacio_prototipo_id, prototipo_nodo_id) values
  ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'e2000000-0000-0000-0000-000000000002', 'a5000000-0000-0000-0000-000000000002');
insert into espacio_nodo (org_id, obra_id, espacio_id, prototipo_nodo_id)
  select org_id, obra_id, id, 'a5000000-0000-0000-0000-000000000002' from espacio where nombre = 'Cocina' and herencia = 'propio';
update espacio_prototipo set version = version + 1 where id = 'e2000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Propagar la rama ocupada actualiza la copia', (app.espacio_propagar_prototipo('e2000000-0000-0000-0000-000000000002', false) ->> 'actualizados')::bigint, 1);
select pg_temp.esperar('La rama sigue siendo del espacio propio (no hay doble conteo)', count(*), 1) from espacio_nodo n join espacio e on e.id = n.espacio_id where e.herencia = 'propio' and n.prototipo_nodo_id = 'a5000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Un nodo no está en dos espacios de la obra', count(*) - count(distinct prototipo_nodo_id), 0) from espacio_nodo;
select pg_temp.esperar('Avisó la rama en conflicto', count(*), 1) from espacio_aviso where tipo = 'rama_en_conflicto';
delete from espacio_prototipo where id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la plantilla deja la copia como espacio propio', count(*), 1) from espacio where nombre = 'Recámara 1' and herencia = 'propio' and origen_id is null and version_origen is null;
select pg_temp.esperar('Avisó que el prototipo ya no tiene el espacio', count(*), 1) from espacio_aviso where tipo = 'prototipo_borrado';
reset role;
insert into obra (id, org_id, cluster_id, clave, es_urba, prototipo_id) values
  ('a3000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F2', false, 'a4000000-0000-0000-0000-000000000001');
select pg_temp.esperar('Una obra nueva hereda las plantillas de su prototipo', count(*), 2) from espacio where obra_id = 'a3000000-0000-0000-0000-000000000002' and herencia = 'hereda';
insert into obra (id, org_id, cluster_id, clave, es_urba, prototipo_id) values
  ('a3000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F3', false, 'a4000000-0000-0000-0000-000000000002');
select pg_temp.esperar('Una obra de un prototipo sin plantillas queda como siempre', count(*), 0) from espacio where obra_id = 'a3000000-0000-0000-0000-000000000003';
select pg_temp.esperar('La obra nueva no recibe avisos (es su estado de partida)', count(*), 0) from espacio_aviso where obra_id = 'a3000000-0000-0000-0000-000000000002';

-- 6 · Avisos
set local role obractrl_api;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
update espacio_aviso set leido = true where obra_id = 'a3000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Marcó los avisos como leídos', count(*), 0) from espacio_aviso where not leido and obra_id = 'a3000000-0000-0000-0000-000000000001';
do $$
begin
  update espacio_aviso set mensaje = 'otro' where obra_id = 'a3000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [cambió el mensaje de un aviso]';
exception when insufficient_privilege then
  raise notice 'OK  [de un aviso solo se marca «leído»]';
end $$;
do $$
begin
  insert into espacio_aviso (org_id, obra_id, tipo, mensaje) values ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'heredado', 'falso');
  raise exception 'FALLA [creó un aviso a mano]';
exception when insufficient_privilege then
  raise notice 'OK  [los avisos los crea la propagación, no la interfaz]';
end $$;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los avisos de Alfa', count(*), 0) from espacio_aviso;

rollback;
