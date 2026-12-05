-- ============================================================
-- ObraCtrl · Nivel de obra (migración 0157)
--
-- Lo que se prueba:
--   1. Control de obra da de alta los niveles de su obra (cimentación = 0, plantas, azotea = última + 1) con sus cotas, y asigna una hoja de plano a un nivel.
--   2. Costos lee los niveles pero no escribe, cambia ni borra ninguno (ni asigna hojas con un nivel que no ve).
--   3. Otra organización no los ve, no los cambia, no los borra y no escribe uno a nombre de la primera.
--   4. Restricciones: tipo, rangos de las cotas, altura libre positiva, un nivel del catálogo por obra, una sola cimentación y una sola azotea, número de nivel 0 a 100.
--   5. Una hoja solo apunta a un nivel de SU obra; borrar el nivel suelta la hoja (no la borra); borrar la obra se lleva sus niveles.
-- Uso:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/test_rls_nivel_de_obra.sql
-- ============================================================

\set ON_ERROR_STOP on
\set QUIET on

begin;

insert into organizacion (id, nombre, slug) values
  ('11111111-1111-1111-1111-111111111111', 'Org Alfa', 'no-alfa'),
  ('22222222-2222-2222-2222-222222222222', 'Org Beta', 'no-beta');
insert into usuario (id, org_id, nombre, email, rol) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Ctrl', 'no-ctrl@alfa.mx', 'control_obra'),
  ('aaaaaaaa-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'Cos', 'no-cos@alfa.mx', 'costos'),
  ('bbbbbbbb-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', 'Ctrl B', 'no-ctrl@beta.mx', 'control_obra');
insert into proyecto (id, org_id, clave, nombre) values ('a1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'MAG', 'Magnolia');
insert into cluster (id, org_id, proyecto_id, clave, nombre) values
  ('a2000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a1000000-0000-0000-0000-000000000001', 'FRE', 'Fresno');
insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba) values
  ('a3000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F1', 'aaaaaaaa-0000-0000-0000-000000000001', true),
  ('a3000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a2000000-0000-0000-0000-000000000001', 'F2', 'aaaaaaaa-0000-0000-0000-000000000001', true);
insert into plano (id, org_id, obra_id, nombre, archivo_url) values
  ('a7000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'Arq PB', 'r2://p'),
  ('a7000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'Arq F2', 'r2://q');
insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values
  ('a6000000-0000-0000-0000-000000000000', '11111111-1111-1111-1111-111111111111', 'NIV-0', 'Cimentación', 1, 0),
  ('a6000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'NIV-1', 'Planta baja', 2, 1),
  ('a6000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'NIV-2', 'Planta alta', 3, 2),
  ('a6000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'NIV-3', 'Azotea', 4, 3),
  ('a6000000-0000-0000-0000-000000000004', '11111111-1111-1111-1111-111111111111', 'NIV-4', 'Otra azotea', 5, 100);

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

-- 1 · Control de obra arma los niveles de su obra y asigna la hoja
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
insert into nivel_de_obra (id, org_id, obra_id, nivel_id, tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m) values
  ('b1000000-0000-0000-0000-000000000000', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000000', 'cimentacion', -1.20, null, null),
  ('b1000000-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000001', 'planta', 0, 3.00, 0.15),
  ('b1000000-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000002', 'planta', 3.00, 2.70, 0.12),
  ('b1000000-0000-0000-0000-000000000003', '11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000003', 'azotea', 5.70, null, 0.10);
select pg_temp.esperar('Control de obra ve los cuatro niveles de su obra', count(*), 4) from nivel_de_obra;
select pg_temp.esperar('La cimentación queda bajo el cero', count(*), 1) from nivel_de_obra where tipo = 'cimentacion' and cota_piso_m < 0;
select pg_temp.esperar('El nivel 0 y el 100 del catálogo se leen', count(*), 2) from nivel where numero_de_nivel in (0, 100);
update plano set nivel_de_obra_id = 'b1000000-0000-0000-0000-000000000001' where id = 'a7000000-0000-0000-0000-000000000001';
select pg_temp.esperar('La hoja apunta a su nivel', count(*), 1) from plano where nivel_de_obra_id = 'b1000000-0000-0000-0000-000000000001';
update nivel_de_obra set altura_entrepiso_m = 3.20 where id = 'b1000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Control de obra edita las cotas', count(*), 1) from nivel_de_obra where altura_entrepiso_m = 3.20;

-- 2 · Costos lee pero no escribe
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000002', 'costos');
select pg_temp.esperar('Costos ve los niveles', count(*), 4) from nivel_de_obra;
do $$
begin
  insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000001', 'planta');
  raise exception 'FALLA [Costos creó un nivel]';
exception when insufficient_privilege then
  raise notice 'OK  [Costos no crea niveles]';
end $$;
update nivel_de_obra set altura_entrepiso_m = 9;
delete from nivel_de_obra;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Costos no cambia ni borra niveles', count(*), 4) from nivel_de_obra where altura_entrepiso_m is distinct from 9;

-- 3 · Otra organización no los ve, no los cambia y no escribe a nombre de Alfa
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no ve los niveles de Alfa', count(*), 0) from nivel_de_obra;
update nivel_de_obra set tipo = 'planta';
delete from nivel_de_obra;
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
select pg_temp.esperar('Beta no cambia ni borra niveles de Alfa', count(*), 4) from nivel_de_obra;
select pg_temp.como('22222222-2222-2222-2222-222222222222', 'bbbbbbbb-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000001', 'planta');
  raise exception 'FALLA [Beta escribió un nivel a nombre de Alfa]';
exception when insufficient_privilege then
  raise notice 'OK  [Beta no escribe a nombre de Alfa]';
end $$;

-- 4 · Restricciones
select pg_temp.como('11111111-1111-1111-1111-111111111111', 'aaaaaaaa-0000-0000-0000-000000000001', 'control_obra');
do $$
begin
  insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000001', 'planta');
  raise exception 'FALLA [el nivel se repitió en la obra]';
exception when unique_violation then
  raise notice 'OK  [un solo registro por nivel del catálogo y obra]';
end $$;
do $$
begin
  insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000001', 'a6000000-0000-0000-0000-000000000004', 'azotea');
  raise exception 'FALLA [dos azoteas en la misma obra]';
exception when unique_violation then
  raise notice 'OK  [una sola azotea por obra]';
end $$;
do $$
begin
  insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000001', 'sotano');
  raise exception 'FALLA [tipo desconocido]';
exception when check_violation then
  raise notice 'OK  [el tipo es cimentación, planta o azotea]';
end $$;
do $$
begin
  insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo, altura_entrepiso_m, espesor_losa_m) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000001', 'planta', 0.10, 0.12);
  raise exception 'FALLA [espesor mayor que el entrepiso]';
exception when check_violation then
  raise notice 'OK  [la altura libre es positiva]';
end $$;
do $$
begin
  insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo, altura_entrepiso_m) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000001', 'planta', 0);
  raise exception 'FALLA [entrepiso cero]';
exception when check_violation then
  raise notice 'OK  [el entrepiso es positivo]';
end $$;
do $$
begin
  insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo, cota_piso_m) values
    ('11111111-1111-1111-1111-111111111111', 'a3000000-0000-0000-0000-000000000002', 'a6000000-0000-0000-0000-000000000001', 'planta', 101);
  raise exception 'FALLA [cota fuera de rango]';
exception when check_violation then
  raise notice 'OK  [la cota está entre -30 y 100]';
end $$;
do $$
begin
  update nivel set numero_de_nivel = 101 where id = 'a6000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [número de nivel 101]';
exception when check_violation then
  raise notice 'OK  [el número de nivel va de 0 a 100]';
end $$;
do $$
begin
  update nivel set numero_de_nivel = -1 where id = 'a6000000-0000-0000-0000-000000000001';
  raise exception 'FALLA [número de nivel -1]';
exception when check_violation then
  raise notice 'OK  [el número de nivel no es negativo]';
end $$;

-- 5 · La hoja solo apunta a un nivel de SU obra; borrar el nivel suelta la hoja; borrar la obra se lleva sus niveles
do $$
begin
  update plano set nivel_de_obra_id = 'b1000000-0000-0000-0000-000000000002' where id = 'a7000000-0000-0000-0000-000000000002';
  raise exception 'FALLA [una hoja apuntó a un nivel de otra obra]';
exception when foreign_key_violation then
  raise notice 'OK  [una hoja solo apunta a un nivel de su obra]';
end $$;
delete from nivel_de_obra where id = 'b1000000-0000-0000-0000-000000000001';
select pg_temp.esperar('La hoja sobrevive a su nivel y queda sin nivel', count(*), 1) from plano where id = 'a7000000-0000-0000-0000-000000000001' and nivel_de_obra_id is null;
select pg_temp.esperar('La hoja conserva su obra al soltar el nivel', count(*), 1) from plano where id = 'a7000000-0000-0000-0000-000000000001' and obra_id = 'a3000000-0000-0000-0000-000000000001';
reset role;
delete from obra where id = 'a3000000-0000-0000-0000-000000000001';
select pg_temp.esperar('Borrar la obra se lleva sus niveles', count(*), 0) from nivel_de_obra;

rollback;
