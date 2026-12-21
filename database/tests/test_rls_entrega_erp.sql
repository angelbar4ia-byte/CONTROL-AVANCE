-- ============================================================
-- ObraCtrl · Entrega al ERP externo (migraciones 0210 y 0212)
--
-- Lo que se prueba:
--   1. Control de obra y Costos registran una entrega, la leen y ven sus líneas.
--   2. Ni el residente (de la obra) ni el supervisor ven las entregas ni escriben una; el super intendente sí (0212).
--   3. Otra organización no ve, no cambia, no borra ni escribe a nombre de Alfa.
--   4. La bitácora solo se agrega: nadie con los roles de la aplicación la actualiza ni la borra (ni siquiera Control).
--   5. No se registra a nombre de otro usuario; el hash tiene 64 hex; `filas` cuadra con el contenido; las reexportadas no pasan de las filas.
--   6. El folio de la solicitud es único, continuo e inmutable por identidad; «ya exportada» se contesta por línea.
--   7. Borrar la obra se lleva sus entregas (cascada), y la línea de una entrega no se repite.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_entrega_erp.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'er-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'er-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Res 1', 'er-r1@alfa.mx', 'residente'),
  ('aaaaaaaa-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'er-c@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'Costos', 'er-k@alfa.mx', 'costos'),
  ('aaaaaaaa-0000-0000-0000-000000000005', '11111111-1111-1111-1111-111111111111', 'Sup', 'er-s@alfa.mx', 'supervisor'),
  ('aaaaaaaa-0000-0000-0000-000000000006', '11111111-1111-1111-1111-111111111111', 'SI', 'er-si@alfa.mx', 'super_intendente'),
  ('aaaaaaaa-0000-0000-0000-000000000007', '11111111-1111-1111-1111-111111111111', 'SI ajeno', 'er-si2@alfa.mx', 'super_intendente'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'er-c@beta.mx', 'control_obra');
-- El super intendente 6 tiene a su cargo al residente de la obra; el 7 no tiene a nadie (obra_visible, 0011).
insert into superintendente_usuario (org_id, superintendente_id, usuario_id) values
  ('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000006', 'aaaaaaaa-0000-0000-0000-000000000001');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into actividad (id, org_id, obra_id, descripcion, cant_base, cant_programada) values
  ('a6000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Muro', 100, 100);
insert into solicitud_cambio (id, org_id, obra_id, motivo, solicitado_por) values
  ('a8000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'm1', 'aaaaaaaa-0000-0000-0000-000000000001'),
  ('a8000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'm2', 'aaaaaaaa-0000-0000-0000-000000000001');
insert into solicitud_cambio_linea (id, org_id, solicitud_cambio_id, tipo, actividad_id, cantidad, justificacion) values
  ('a9000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a8000000-0000-0000-0000-000000000001', 'extra_catalogo', 'a6000000-0000-0000-0000-000000000001', 130, 'j'),
  ('a9000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a8000000-0000-0000-0000-000000000002', 'extra_catalogo', 'a6000000-0000-0000-0000-000000000001', 150, 'j');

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
create or replace function pg_temp.entregar(
  p_id uuid, p_usuario uuid, p_org uuid default '11111111-1111-1111-1111-111111111111',
  p_hash text default repeat('a', 64), p_filas int default 1, p_reexportadas int default 0,
  p_contenido jsonb default '[{"id_linea":"x"}]'::jsonb)
returns void language plpgsql as $$
begin
  insert into entrega_erp (id, org_id, obra_id, esquema_version, formato, filas, hash_contenido, filas_reexportadas, contenido, generado_por)
  values (p_id, p_org, 'a3000000-0000-0000-0000-000000000001', '1.0', 'csv', p_filas, p_hash, p_reexportadas, p_contenido, p_usuario);
end;
$$;
create or replace function pg_temp.fallar(p_caso text, p_sql text)
returns void language plpgsql as $$
begin
  execute p_sql;
  raise exception 'FALLA [%]: la sentencia no debió proceder', p_caso;
exception when insufficient_privilege or check_violation or foreign_key_violation or unique_violation then
  if sqlerrm like 'FALLA [%' then raise; end if;
  raise notice 'OK  [%] -> %', p_caso, sqlstate;
end;
$$;

-- 6 · Folio (sin RLS: el dueño)
select pg_temp.esperar('Cada solicitud tiene folio', count(folio), 2) from solicitud_cambio;
select pg_temp.esperar('Los folios son distintos', count(distinct folio), 2) from solicitud_cambio;

set local role obractrl_api;

-- 1 · Control de obra registra y lee
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
select pg_temp.entregar('b1000000-0000-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000003');
insert into entrega_erp_linea (entrega_id, solicitud_linea_id, org_id)
values ('b1000000-0000-0000-0000-000000000001', 'a9000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111');
select pg_temp.esperar('Control ve su entrega', count(*), 1) from entrega_erp;
select pg_temp.esperar('Control ve sus líneas entregadas', count(*), 1) from entrega_erp_linea;
select pg_temp.esperar('«Ya exportada» se contesta por línea', count(*), 1) from entrega_erp_linea where solicitud_linea_id = 'a9000000-0000-0000-0000-000000000001';
select pg_temp.esperar('La otra línea no se ha entregado', count(*), 0) from entrega_erp_linea where solicitud_linea_id = 'a9000000-0000-0000-0000-000000000002';
select pg_temp.fallar('Una línea no viaja dos veces en la misma entrega',
  $q$insert into entrega_erp_linea (entrega_id, solicitud_linea_id, org_id) values ('b1000000-0000-0000-0000-000000000001', 'a9000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111')$q$);

-- Costos también
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000004', 'costos');
select pg_temp.esperar('Costos ve la entrega de Control', count(*), 1) from entrega_erp;
select pg_temp.entregar('b1000000-0000-0000-0000-000000000002', 'aaaaaaaa-0000-0000-0000-000000000004');
select pg_temp.esperar('Costos registra la suya', count(*), 2) from entrega_erp;

-- 2 · Los demás roles no ven ni escriben
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'residente');
select pg_temp.esperar('El residente de la obra no ve entregas', count(*), 0) from entrega_erp;
select pg_temp.esperar('El residente no ve líneas entregadas', count(*), 0) from entrega_erp_linea;
select pg_temp.fallar('El residente no registra una entrega', $q$select pg_temp.entregar('b1000000-0000-0000-0000-000000000009', 'aaaaaaaa-0000-0000-0000-000000000001')$q$);
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000005', 'supervisor');
select pg_temp.esperar('El supervisor no ve entregas', count(*), 0) from entrega_erp;
select pg_temp.fallar('El supervisor no registra una entrega', $q$select pg_temp.entregar('b1000000-0000-0000-0000-000000000009', 'aaaaaaaa-0000-0000-0000-000000000005')$q$);

-- El super intendente (0212) las ve y registra la suya en las obras a su cargo, pero no puede cambiarlas
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000006', 'super_intendente');
select pg_temp.esperar('El super intendente ve las entregas', count(*), 2) from entrega_erp;
select pg_temp.esperar('El super intendente ve las líneas entregadas', count(*), 1) from entrega_erp_linea;
select pg_temp.entregar('b1000000-0000-0000-0000-000000000003', 'aaaaaaaa-0000-0000-0000-000000000006');
insert into entrega_erp_linea (entrega_id, solicitud_linea_id, org_id)
values ('b1000000-0000-0000-0000-000000000003', 'a9000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111');
select pg_temp.esperar('El super intendente registra la suya', count(*), 3) from entrega_erp;
select pg_temp.fallar('El super intendente no registra a nombre de otro', $q$select pg_temp.entregar('b1000000-0000-0000-0000-000000000009', 'aaaaaaaa-0000-0000-0000-000000000003')$q$);
select pg_temp.fallar('El super intendente no actualiza una entrega', $q$update entrega_erp set nota = 'reescrita'$q$);
select pg_temp.fallar('El super intendente no borra una entrega', $q$delete from entrega_erp$q$);
-- Solo de las obras a su cargo: el super intendente sin residentes en la obra no ve ni registra
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000007', 'super_intendente');
select pg_temp.esperar('Un super intendente sin la obra a su cargo no ve entregas', count(*), 0) from entrega_erp;
select pg_temp.esperar('Ni las líneas entregadas', count(*), 0) from entrega_erp_linea;
select pg_temp.fallar('Ni registra una entrega en esa obra', $q$select pg_temp.entregar('b1000000-0000-0000-0000-000000000009', 'aaaaaaaa-0000-0000-0000-000000000007')$q$);

-- 3 · Otra organización
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve las entregas de Alfa', count(*), 0) from entrega_erp;
select pg_temp.esperar('Beta no ve las líneas entregadas de Alfa', count(*), 0) from entrega_erp_linea;
select pg_temp.fallar('Beta no registra una entrega en la obra de Alfa',
  $q$select pg_temp.entregar('b1000000-0000-0000-0000-000000000009', 'bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222')$q$);

-- 4 · Solo se agrega
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000003', 'control_obra');
select pg_temp.fallar('Control no actualiza una entrega', $q$update entrega_erp set nota = 'reescrita'$q$);
select pg_temp.fallar('Control no borra una entrega', $q$delete from entrega_erp$q$);
select pg_temp.fallar('Control no cambia las líneas entregadas', $q$update entrega_erp_linea set solicitud_linea_id = 'a9000000-0000-0000-0000-000000000002'$q$);
select pg_temp.fallar('Control no borra las líneas entregadas', $q$delete from entrega_erp_linea$q$);
select pg_temp.esperar('Nada se perdió', count(*), 3) from entrega_erp;

-- 5 · Lo que no vale
select pg_temp.fallar('No se registra a nombre de otro usuario', $q$select pg_temp.entregar('b1000000-0000-0000-0000-000000000009', 'aaaaaaaa-0000-0000-0000-000000000004')$q$);
select pg_temp.fallar('El hash tiene 64 caracteres hex', $q$select pg_temp.entregar('b1000000-0000-0000-0000-000000000009', 'aaaaaaaa-0000-0000-0000-000000000003', p_hash => 'corto')$q$);
select pg_temp.fallar('Las filas cuadran con el contenido', $q$select pg_temp.entregar('b1000000-0000-0000-0000-000000000009', 'aaaaaaaa-0000-0000-0000-000000000003', p_filas => 5)$q$);
select pg_temp.fallar('Las reexportadas no pasan de las filas', $q$select pg_temp.entregar('b1000000-0000-0000-0000-000000000009', 'aaaaaaaa-0000-0000-0000-000000000003', p_reexportadas => 3)$q$);
select pg_temp.fallar('El contenido es una lista', $q$select pg_temp.entregar('b1000000-0000-0000-0000-000000000009', 'aaaaaaaa-0000-0000-0000-000000000003', p_filas => 0, p_contenido => '{}'::jsonb)$q$);
select pg_temp.fallar('Las hojas adicionales son un objeto por hoja',
  $q$insert into entrega_erp (org_id, obra_id, esquema_version, formato, filas, hash_contenido, contenido, hojas_adicionales, generado_por) values ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', '1.0', 'csv', 0, repeat('a', 64), '[]', '[]'::jsonb, 'aaaaaaaa-0000-0000-0000-000000000003')$q$);
select pg_temp.fallar('El formato es csv, json o xlsx',
  $q$insert into entrega_erp (org_id, obra_id, esquema_version, formato, filas, hash_contenido, contenido, generado_por) values ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', '1.0', 'pdf', 0, repeat('a', 64), '[]', 'aaaaaaaa-0000-0000-0000-000000000003')$q$);

-- 7 · Cascada
reset role;
delete from obra where id = 'a3000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la obra se lleva sus entregas', count(*), 0) from entrega_erp;
select pg_temp.esperar('Y las líneas entregadas', count(*), 0) from entrega_erp_linea;

rollback;
