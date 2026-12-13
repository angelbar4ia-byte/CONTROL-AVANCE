-- ============================================================
-- ObraCtrl · Espacios por prototipo (migración 0149) con versiones de prototipo (migración 0185)
--
-- Lo que se prueba:
--   1. Control de obra crea el espacio base «vivo» de un prototipo y le asigna ramas: NO llega solo a las casas. Al publicar la versión, la copia queda inmutable; la casa la
--      toma solo cuando se actualiza a mano (la herencia ya no se propaga).
--   2. Los demás roles leen las plantillas y las versiones pero no las escriben ni publican; otra organización no las ve ni las toca.
--   3. Restricciones: la plantilla es de un prototipo base, sus ramas son de SU prototipo, una plantilla se copia una vez por obra, la herencia es coherente; la versión es inmutable.
--   4. Una casa queda en la versión que tomó: el prototipo cambia y la casa no; al actualizarla a mano la que hereda se actualiza y avisa, la desvinculada NO se toca, la omitida no
--      se vuelve a crear y un nombre repetido no pisa al de la obra. Publicar lo mismo dos veces se rechaza.
--   5. Volver a heredar vuelve a la versión de la casa; borrar la plantilla viva no toca a las casas (solo al actualizar a una versión que ya no la trae queda propia con su aviso);
--      una obra nueva toma la versión vigente (y sus cotas por nivel); si el prototipo tiene cambios sin publicar nace una versión con ellos.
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

-- 1 · Control de obra arma el espacio base «vivo»: no llega solo a la casa; al publicar la versión y actualizar la casa, sí
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('La casa nació con la versión 1 del prototipo', count(*), 1) from obra o join prototipo_version v on v.id = o.prototipo_version_id where o.id = 'a3000000-0000-0000-0000-000000000001' and v.numero = 1;
insert into espacio_prototipo (id, org_id, prototipo_id, nombre, tipo, nivel_id, area_m2) values
  ('e2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'Recámara 1', 'recamara', 'a6000000-0000-0000-0000-000000000001', 12.5),
  ('e2000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'Baño', 'bano', null, null);
select pg_temp.esperar('Control de obra ve sus espacios base', count(*), 2) from espacio_prototipo;
select pg_temp.esperar('El nivel conserva su número explícito (7), no el orden (3)', app.numero_de_nivel('a6000000-0000-0000-0000-000000000001')::bigint, 7);
insert into espacio_prototipo_nodo (org_id, prototipo_id, espacio_prototipo_id, prototipo_nodo_id) values
  ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'e2000000-0000-0000-0000-000000000001', 'a5000000-0000-0000-0000-000000000001');
select pg_temp.esperar('Control de obra asigna una rama del árbol del prototipo', count(*), 1) from espacio_prototipo_nodo;
select pg_temp.esperar('El espacio base vivo NO llega solo a la casa (ya no se propaga)', count(*), 0) from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Hay cambios sin publicar', app.prototipo_tiene_cambios_sin_publicar('a4000000-0000-0000-0000-000000000001')::int::bigint, 1);
select pg_temp.esperar('Publicar crea la versión 2 («1.1») con sus copias', (app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', 'Con espacios') ->> 'numero')::bigint, 2);
select pg_temp.esperar('La versión 2 copió los nodos, los espacios y las ramas', (select count(*) from prototipo_version_nodo n join prototipo_version v on v.id = n.version_id where v.numero = 2 and v.prototipo_id = 'a4000000-0000-0000-0000-000000000001')
  + (select count(*) from prototipo_version_espacio e join prototipo_version v on v.id = e.version_id where v.numero = 2 and v.prototipo_id = 'a4000000-0000-0000-0000-000000000001')
  + (select count(*) from prototipo_version_espacio_nodo e join prototipo_version v on v.id = e.version_id where v.numero = 2 and v.prototipo_id = 'a4000000-0000-0000-0000-000000000001'), 5);
select pg_temp.esperar('La etiqueta de la segunda es 1.1', count(*), 1) from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 2 and etiqueta = '1.1' and nota = 'Con espacios';
select pg_temp.esperar('Ya no hay cambios sin publicar', app.prototipo_tiene_cambios_sin_publicar('a4000000-0000-0000-0000-000000000001')::int::bigint, 0);
reset role;  -- la huella es una función interna: solo la lee quien las escribe
select pg_temp.esperar('La huella de la copia es la del prototipo vivo', count(*), 1) from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 2 and huella = app._prototipo_huella('a4000000-0000-0000-0000-000000000001', null);
select pg_temp.esperar('La huella se calcula igual desde la copia que desde el vivo', count(*), 1) from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 2 and huella = app._prototipo_huella('a4000000-0000-0000-0000-000000000001', id);
set local role obractrl_api;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  perform app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', 'otra vez');
  raise exception 'FALLA [publicó dos veces lo mismo]';
exception when invalid_parameter_value then
  raise notice 'OK  [publicar lo mismo dos veces se rechaza]';
end $$;
select pg_temp.esperar('La casa sigue en la versión 1: no heredó nada', count(*), 1) from obra o join prototipo_version v on v.id = o.prototipo_version_id where o.id = 'a3000000-0000-0000-0000-000000000001' and v.numero = 1;
select pg_temp.esperar('La casa no tiene espacios heredados todavía', count(*), 0) from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Actualizar a mano a la versión 2 crea las dos copias', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 2)) ->> 'creados')::bigint, 2);
select pg_temp.esperar('La casa quedó en la versión 2', count(*), 1) from obra o join prototipo_version v on v.id = o.prototipo_version_id where o.id = 'a3000000-0000-0000-0000-000000000001' and v.numero = 2;
select pg_temp.esperar('La casa hereda la recámara con sus m² y su versión', count(*), 1) from espacio where herencia = 'hereda' and origen_id = 'e2000000-0000-0000-0000-000000000001' and area_m2 = 12.5 and version_origen = 1;
select pg_temp.esperar('La copia hereda también la rama', count(*), 1) from espacio_nodo where prototipo_nodo_id = 'a5000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Actualizar otra vez a la misma versión no duplica', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select prototipo_version_id from obra where id = 'a3000000-0000-0000-0000-000000000001')) ->> 'creados')::bigint, 0);
select pg_temp.esperar('Hay un solo espacio heredado de la recámara', count(*), 1) from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('La diferencia entre la 1 y la 2 trae los dos espacios nuevos', jsonb_array_length(app.prototipo_version_diferencias('a4000000-0000-0000-0000-000000000001',
  (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 1), (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 2)) -> 'espacios'), 2);
select pg_temp.esperar('Las ramas nuevas aparecen en la diferencia de nodos', jsonb_array_length(app.prototipo_version_diferencias('a4000000-0000-0000-0000-000000000001',
  (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 1), (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 2)) -> 'nodos'), 2);
select pg_temp.esperar('Contra el vivo sin cambios no hay diferencias', jsonb_array_length(app.prototipo_version_diferencias('a4000000-0000-0000-0000-000000000001',
  (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 2), null) -> 'espacios'), 0);

-- 2 · Los demás roles leen pero no escriben ni publican
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos lee los espacios base', count(*), 2) from espacio_prototipo;
select pg_temp.esperar('Costos lee sus ramas', count(*), 1) from espacio_prototipo_nodo;
select pg_temp.esperar('Costos lee las versiones', count(*), 2) from prototipo_version;
select pg_temp.esperar('Costos lee los espacios de la versión', count(*), 2) from prototipo_version_espacio;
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
  perform app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', 'x');
  raise exception 'FALLA [un residente publicó una versión]';
exception when insufficient_privilege then
  raise notice 'OK  [el residente no publica versiones]';
end $$;
do $$
begin
  perform app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 1));
  raise exception 'FALLA [un residente actualizó la versión de una obra]';
exception when insufficient_privilege then
  raise notice 'OK  [el residente no actualiza la versión de una obra]';
end $$;
do $$
begin
  insert into prototipo_version (org_id, prototipo_id, numero, etiqueta, huella) values ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 9, '1.8', 'x');
  raise exception 'FALLA [escribió una versión a mano]';
exception when insufficient_privilege then
  raise notice 'OK  [nadie escribe una versión a mano: solo la publica la función]';
end $$;
do $$
begin
  insert into prototipo_nivel (org_id, prototipo_id, nivel_id, cota_piso_m) values ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000001', 0);
  raise exception 'FALLA [un residente puso cotas al prototipo]';
exception when insufficient_privilege then
  raise notice 'OK  [el residente no pone cotas al prototipo]';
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
select pg_temp.esperar('Beta no ve las versiones de Alfa', count(*), 0) from prototipo_version where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('Beta no ve los nodos de las versiones de Alfa', count(*), 0) from prototipo_version_nodo where org_id = '11111111-1111-1111-1111-111111111111';
select pg_temp.esperar('Beta no ve las cotas de las versiones de Alfa', count(*), 0) from prototipo_version_nivel where org_id = '11111111-1111-1111-1111-111111111111';
update espacio_prototipo set nombre = 'Hackeado';
delete from espacio_prototipo;
do $$
begin
  perform app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', 'de Beta');
  raise exception 'FALLA [Beta publicó una versión del prototipo de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no publica versiones de Alfa]';
end $$;
do $$
begin
  perform app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 1));
  raise exception 'FALLA [Beta actualizó una obra de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no actualiza obras de Alfa]';
end $$;
do $$
begin
  perform app.prototipo_version_diferencias('a4000000-0000-0000-0000-000000000001', null, null);
  raise exception 'FALLA [Beta leyó las diferencias de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no lee las diferencias de Alfa]';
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
  perform app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000003', 'del árbol propio');
  raise exception 'FALLA [publicó una versión del árbol propio de una obra]';
exception when invalid_parameter_value then
  raise notice 'OK  [las versiones son del prototipo base, no del árbol propio de una obra]';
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
do $$
begin
  perform app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000002' limit 1));
  raise exception 'FALLA [una obra tomó una versión de otro prototipo]';
exception when invalid_parameter_value or insufficient_privilege then
  raise notice 'OK  [la obra solo cambia de versión dentro de su prototipo]';
end $$;

-- 4 · Una casa queda en la versión que tomó: el prototipo cambia y la casa no
update espacio_prototipo set area_m2 = 14, version = version + 1 where id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('El cambio del prototipo NO llega a la casa', count(*), 1) from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001' and area_m2 = 12.5 and version_origen = 1;
select pg_temp.esperar('Hay cambios sin publicar', app.prototipo_tiene_cambios_sin_publicar('a4000000-0000-0000-0000-000000000001')::int::bigint, 1);
select pg_temp.esperar('La diferencia contra el vivo muestra la recámara cambiada', jsonb_array_length(app.prototipo_version_diferencias('a4000000-0000-0000-0000-000000000001',
  (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 2), null) -> 'espacios'), 1);
select pg_temp.esperar('Publicar la 3 («1.2»)', (app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', null) ->> 'numero')::bigint, 3);
select pg_temp.esperar('Publicar no mueve a la casa', count(*), 1) from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001' and area_m2 = 12.5 and version_origen = 1;
select pg_temp.esperar('La versión 2 sigue teniendo los 12.5 m²: es inmutable', count(*), 1) from prototipo_version_espacio e join prototipo_version v on v.id = e.version_id where v.numero = 2 and e.nombre = 'Recámara 1' and e.area_m2 = 12.5;
select pg_temp.esperar('Actualizar a mano a la 3 actualiza la copia que hereda', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 3)) ->> 'actualizados')::bigint, 1);
select pg_temp.esperar('La copia que hereda tiene los m² nuevos y la versión al día', count(*), 1) from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001' and area_m2 = 14 and version_origen = 2;
select pg_temp.esperar('La obra recibió el aviso de actualización', count(*), 1) from espacio_aviso where tipo = 'actualizado' and obra_id = 'a3000000-0000-0000-0000-000000000001';
update espacio set herencia = 'desvinculado', nombre = 'Mi recámara', area_m2 = 20 where origen_id = 'e2000000-0000-0000-0000-000000000001';
update espacio_prototipo set area_m2 = 15, version = version + 1 where id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Publicar la 4', (app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', null) ->> 'numero')::bigint, 4);
select pg_temp.esperar('Actualizar no toca a la desvinculada', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 4)) ->> 'actualizados')::bigint, 0);
select pg_temp.esperar('La desvinculada conserva su nombre, sus m² y su versión', count(*), 1) from espacio where nombre = 'Mi recámara' and area_m2 = 20 and version_origen = 2;
select pg_temp.esperar('Actualizar con «crear» no la duplica', count(*), 1) from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Volver a heredar la pone al día con la versión de la casa', (app.espacio_volver_a_heredar((select id from espacio where nombre = 'Mi recámara')) ->> 'actualizados')::bigint, 1);
select pg_temp.esperar('Volvió a seguir al prototipo con sus m² y su nombre', count(*), 1) from espacio where nombre = 'Recámara 1' and area_m2 = 15 and herencia = 'hereda' and version_origen = 3;
-- Volver a una versión anterior también es una actualización a mano
select pg_temp.esperar('Se puede volver a la versión 2 (la recámara regresa a 12.5)', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 2)) ->> 'actualizados')::bigint, 0);
update espacio set herencia = 'desvinculado' where origen_id = 'e2000000-0000-0000-0000-000000000001';
delete from espacio where origen_id = 'e2000000-0000-0000-0000-000000000001';
insert into espacio_prototipo_omitido (org_id, obra_id, espacio_prototipo_id) values
  ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'e2000000-0000-0000-0000-000000000001');
select pg_temp.esperar('La plantilla que la obra omitió no se vuelve a crear al actualizar', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 4)) ->> 'creados')::bigint, 0);
select pg_temp.esperar('La obra heredó otra vez al decidirlo', (app.espacio_heredar_plantilla('a3000000-0000-0000-0000-000000000001', 'e2000000-0000-0000-0000-000000000001') ->> 'creados')::bigint, 1);
select pg_temp.esperar('Ya no está entre las omitidas', count(*), 0) from espacio_prototipo_omitido;
-- Un nombre repetido no pisa al espacio de la obra
insert into espacio (org_id, obra_id, nombre) values ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Cocina');
update espacio_prototipo set nombre = 'Cocina', version = version + 1 where id = 'e2000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Publicar la 5', (app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', null) ->> 'numero')::bigint, 5);
select pg_temp.esperar('Renombrar al prototipo no pisa el nombre de otro espacio de la obra', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 5)) ->> 'actualizados')::bigint, 1);
select pg_temp.esperar('La copia conservó su nombre', count(*), 1) from espacio where nombre = 'Baño' and origen_id = 'e2000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Avisó del nombre repetido', count(*), 1) from espacio_aviso where tipo = 'nombre_repetido';
insert into espacio (org_id, obra_id, nombre) values ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Patio');
insert into espacio_prototipo (id, org_id, prototipo_id, nombre, tipo) values
  ('e2000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'Patio', 'patio');
select pg_temp.esperar('Publicar la 6', (app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', null) ->> 'numero')::bigint, 6);
select pg_temp.esperar('Una plantilla con nombre ya usado en la obra no se hereda', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 6)) ->> 'omitidos')::bigint, 1);
select pg_temp.esperar('Queda anotada como omitida por nombre repetido', count(*), 1) from espacio_prototipo_omitido where motivo = 'nombre_repetido';

-- 5 · Una rama de otro espacio no se quita; borrar la plantilla viva no toca a la casa; una obra nueva toma la versión vigente y sus cotas
insert into espacio_prototipo_nodo (org_id, prototipo_id, espacio_prototipo_id, prototipo_nodo_id) values
  ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'e2000000-0000-0000-0000-000000000002', 'a5000000-0000-0000-0000-000000000002');
insert into espacio_nodo (org_id, obra_id, espacio_id, prototipo_nodo_id)
  select org_id, obra_id, id, 'a5000000-0000-0000-0000-000000000002' from espacio where nombre = 'Cocina' and herencia = 'propio';
update espacio_prototipo set version = version + 1 where id = 'e2000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Publicar la 7', (app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', null) ->> 'numero')::bigint, 7);
select pg_temp.esperar('Actualizar con la rama ocupada actualiza la copia', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 7)) ->> 'actualizados')::bigint, 1);
select pg_temp.esperar('La rama sigue siendo del espacio propio (no hay doble conteo)', count(*), 1) from espacio_nodo n join espacio e on e.id = n.espacio_id where e.herencia = 'propio' and n.prototipo_nodo_id = 'a5000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Un nodo no está en dos espacios de la obra', count(*) - count(distinct prototipo_nodo_id), 0) from espacio_nodo;
select pg_temp.esperar('Avisó la rama en conflicto', count(*), 1) from espacio_aviso where tipo = 'rama_en_conflicto';
delete from espacio_prototipo where id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la plantilla viva NO toca a la casa: sigue heredando', count(*), 1) from espacio where nombre = 'Recámara 1' and herencia = 'hereda' and origen_id = 'e2000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Sin aviso de prototipo borrado todavía', count(*), 0) from espacio_aviso where tipo = 'prototipo_borrado';
select pg_temp.esperar('Publicar la 8 sin la recámara', (app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', null) ->> 'numero')::bigint, 8);
select pg_temp.esperar('Las versiones anteriores conservan la recámara', count(*), 6) from prototipo_version_espacio where nombre = 'Recámara 1';
select pg_temp.esperar('Actualizar a la 8 deja la copia como espacio propio', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 8)) ->> 'propios')::bigint, 1);
select pg_temp.esperar('La recámara quedó propia con todo lo asignado', count(*), 1) from espacio where nombre = 'Recámara 1' and herencia = 'propio' and origen_id is null and version_origen is null;
select pg_temp.esperar('Avisó que el prototipo ya no tiene el espacio', count(*), 1) from espacio_aviso where tipo = 'prototipo_borrado';
-- Cotas por nivel del prototipo
insert into prototipo_nivel (org_id, prototipo_id, nivel_id, tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m) values
  ('11111111-1111-1111-1111-111111111111', 'a4000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000001', 'planta', 0, 2.8, 0.12);
select pg_temp.esperar('Las cotas nuevas del prototipo cuentan como cambio sin publicar', app.prototipo_tiene_cambios_sin_publicar('a4000000-0000-0000-0000-000000000001')::int::bigint, 1);
select pg_temp.esperar('Publicar la 9 con cotas', (app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', 'cotas') ->> 'niveles')::bigint, 1);
select pg_temp.esperar('La casa no recibe las cotas sola', count(*), 0) from nivel_de_obra where obra_id = 'a3000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Al actualizar la casa recibe las cotas del nivel', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 9)) ->> 'niveles')::bigint, 1);
select pg_temp.esperar('Quedaron con las cotas del prototipo', count(*), 1) from nivel_de_obra where obra_id = 'a3000000-0000-0000-0000-000000000001' and cota_piso_m = 0 and altura_entrepiso_m = 2.8 and espesor_losa_m = 0.12;
update nivel_de_obra set altura_entrepiso_m = 3.2 where obra_id = 'a3000000-0000-0000-0000-000000000001';
update prototipo_nivel set altura_entrepiso_m = 3.0;
select pg_temp.esperar('Publicar la 10 con otra cota', (app.prototipo_publicar_version('a4000000-0000-0000-0000-000000000001', null) ->> 'numero')::bigint, 10);
select pg_temp.esperar('Actualizar no pisa las cotas que la obra ya tenía', (app.obra_actualizar_version('a3000000-0000-0000-0000-000000000001', (select id from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001' and numero = 10)) ->> 'niveles')::bigint, 0);
select pg_temp.esperar('La cota de la obra sigue en 3.2', count(*), 1) from nivel_de_obra where obra_id = 'a3000000-0000-0000-0000-000000000001' and altura_entrepiso_m = 3.2;
reset role;
-- La versión es inmutable (el rol de la app ni siquiera puede intentarlo; el dueño de la tabla topa con el disparador)
do $$
begin
  update prototipo_version_nodo set cantidad = 99;
  raise exception 'FALLA [se cambió una copia de la versión]';
exception when others then
  if sqlstate <> '55000' then raise; end if;
  raise notice 'OK  [una versión de prototipo es inmutable]';
end $$;
do $$
begin
  update prototipo_version set nota = 'cambiada';
  raise exception 'FALLA [se cambió una versión]';
exception when others then
  if sqlstate <> '55000' then raise; end if;
  raise notice 'OK  [la versión misma es inmutable]';
end $$;
-- Una obra nueva toma la versión vigente (la 10: no hay cambios sin publicar) con sus espacios y sus cotas
insert into obra (id, org_id, cluster_id, clave, es_urba, prototipo_id) values
  ('a3000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F2', false, 'a4000000-0000-0000-0000-000000000001');
select pg_temp.esperar('La obra nueva toma la versión vigente (10) sin crear otra', count(*), 1) from obra o join prototipo_version v on v.id = o.prototipo_version_id where o.id = 'a3000000-0000-0000-0000-000000000002' and v.numero = 10;
select pg_temp.esperar('No nació una versión de más', count(*), 10) from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Una obra nueva hereda los espacios de su versión', count(*), 2) from espacio where obra_id = 'a3000000-0000-0000-0000-000000000002' and herencia = 'hereda';
select pg_temp.esperar('Una obra nueva recibe las cotas de la versión', count(*), 1) from nivel_de_obra where obra_id = 'a3000000-0000-0000-0000-000000000002' and altura_entrepiso_m = 3.0;
-- Con cambios sin publicar, la obra nueva deja registrado exactamente lo que va a generar
update espacio_prototipo set area_m2 = 30 where id = 'e2000000-0000-0000-0000-000000000003';
insert into obra (id, org_id, cluster_id, clave, es_urba, prototipo_id) values
  ('a3000000-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F4', false, 'a4000000-0000-0000-0000-000000000001');
select pg_temp.esperar('Con cambios sin publicar nace la versión 11 al crear la obra', count(*), 1) from obra o join prototipo_version v on v.id = o.prototipo_version_id where o.id = 'a3000000-0000-0000-0000-000000000004' and v.numero = 11 and v.nota like 'Tomada al crear una obra%';
insert into obra (id, org_id, cluster_id, clave, es_urba, prototipo_id) values
  ('a3000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F3', false, 'a4000000-0000-0000-0000-000000000002');
select pg_temp.esperar('Una obra de un prototipo sin plantillas queda como siempre', count(*), 0) from espacio where obra_id = 'a3000000-0000-0000-0000-000000000003';
select pg_temp.esperar('La obra nueva no recibe avisos (es su estado de partida)', count(*), 0) from espacio_aviso where obra_id = 'a3000000-0000-0000-0000-000000000002';
-- El árbol propio (mismo prototipo base) no cambia la versión de la obra
update obra set prototipo_origen_id = prototipo_id, prototipo_id = 'a4000000-0000-0000-0000-000000000003' where id = 'a3000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Pasar al árbol propio deja a la obra en su versión', count(*), 1) from obra o join prototipo_version v on v.id = o.prototipo_version_id where o.id = 'a3000000-0000-0000-0000-000000000002' and v.numero = 10;
-- Borrar el prototipo se lleva sus versiones
delete from obra where prototipo_id = 'a4000000-0000-0000-0000-000000000002';
delete from prototipo where id = 'a4000000-0000-0000-0000-000000000002';
select pg_temp.esperar('Borrar un prototipo borra sus versiones', count(*), 0) from prototipo_version where prototipo_id = 'a4000000-0000-0000-0000-000000000002';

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
  raise notice 'OK  [los avisos los crea la actualización de versión, no la interfaz]';
end $$;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los avisos de Alfa', count(*), 0) from espacio_aviso;

rollback;
