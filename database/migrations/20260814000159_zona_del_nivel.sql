-- ============================================================
-- ObraCtrl · 0159 · La zona es subdivisión del nivel de obra (fase 1.2 del reordenamiento del Cuantificador, D-659 §10)
--
-- Hasta hoy la zona de losa (`losa_zona`, 0137) colgaba solo del plano, traía su nivel como TEXTO libre y capturaba por su cuenta las tres cotas (piso, altura libre,
-- espesor). Con el nivel de obra (0157) el nivel manda y la zona resuelve los DESNIVELES dentro de él:
--   · `losa_zona.nivel_de_obra_id` (obligatorio): el nivel del que la zona es subdivisión. Debe ser el nivel de la hoja donde se dibuja (`plano.nivel_de_obra_id`).
--   · Las tres cotas de la zona pasan a ser AJUSTES opcionales (`cota_piso_m`, `altura_libre_m`, `espesor_m` nulos): lo que la zona no ajusta lo hereda del nivel
--     (cota de piso, altura libre = entrepiso − espesor de losa, espesor). El texto libre `nivel` se retira (contract): lo reemplaza la relación con el nivel.
--   · Un nivel borrado se lleva a sus zonas (son su subdivisión); los POLÍGONOS de la zona (`trazo.losa_zona_id`) no se borran: quedan sin zona.
--   · Escaleras, rellenos, cimientos, muros de concreto, zapatas e instalaciones (hidrosanitaria, gas, eléctrica) cuelgan ahora del NIVEL y del ESPACIO además de la
--     zona, y SIN borrado en cascada: al borrar la zona o el nivel quedan sin él, no se borran (`zona_id` y `nivel_de_obra_id` pasan a anulables con `on delete set null`;
--     `obra_id` los ancla a la obra, de donde sale su RLS). Se borra con la obra.
--
-- DATOS DE EJEMPLO (decisión del usuario): las zonas de una hoja que todavía no tiene nivel no se pueden anclar a ninguno; se borran con sus elementos. Las que están en
-- una hoja con nivel se conservan y toman ese nivel. Nada del catálogo, de los prototipos ni de los usuarios se toca. Las cantidades que esas zonas hubieran escrito en las
-- partidas se rehacen con la siguiente sincronización de tomas de la obra.
--
-- Solo Control de obra escribe. La migración se puede volver a correr.
-- ============================================================

-- ── 1. La zona cuelga del nivel de obra ──────────────────────────────────────────────────────────────────────
alter table losa_zona add column if not exists nivel_de_obra_id uuid;

update losa_zona z set nivel_de_obra_id = p.nivel_de_obra_id
  from plano p where p.id = z.plano_id and p.nivel_de_obra_id is not null and z.nivel_de_obra_id is null;

-- Una subzona no significa nada sin su zona: se suelta con ella (como hace la API al borrar una zona).
update trazo set losa_espesor_m = null
 where losa_zona_id in (select id from losa_zona where nivel_de_obra_id is null) and losa_espesor_m is not null;
delete from losa_zona where nivel_de_obra_id is null;

alter table losa_zona alter column nivel_de_obra_id set not null;
alter table losa_zona drop constraint if exists losa_zona_nivel_de_obra_id_fkey;
alter table losa_zona
  add constraint losa_zona_nivel_de_obra_id_fkey foreign key (nivel_de_obra_id) references nivel_de_obra(id) on delete cascade;
create index if not exists ix_losa_zona_nivel_de_obra on losa_zona (nivel_de_obra_id);

-- Las tres cotas son ajustes opcionales: nulas = las del nivel.
alter table losa_zona alter column cota_piso_m drop not null;
alter table losa_zona alter column cota_piso_m drop default;
alter table losa_zona alter column altura_libre_m drop not null;
alter table losa_zona alter column espesor_m drop not null;

-- El texto libre del nivel se retira: la relación con el nivel de obra lo reemplaza.
alter table losa_zona drop constraint if exists ck_losa_zona_nivel;
alter table losa_zona drop column if exists nivel;

-- Los nombres de zona son únicos dentro del nivel (antes, dentro del plano).
drop index if exists ux_losa_zona_nombre;
create unique index ux_losa_zona_nombre on losa_zona (nivel_de_obra_id, lower(btrim(nombre)));

-- La zona se dibuja en una hoja del MISMO nivel: se comprueba al escribirla (el nivel de una zona no cambia).
-- SECURITY DEFINER: la comprobación ve la hoja aunque quien escribe no (la RLS de la zona es la que decide si puede escribir).
create or replace function app.losa_zona_en_su_nivel() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
declare
  v_nivel uuid;
begin
  select nivel_de_obra_id into v_nivel from plano where id = new.plano_id;
  if v_nivel is distinct from new.nivel_de_obra_id then
    raise exception 'La zona de losa debe ser del nivel de su hoja' using errcode = '23514';
  end if;
  if tg_op = 'UPDATE' and old.nivel_de_obra_id is distinct from new.nivel_de_obra_id then
    raise exception 'Una zona no cambia de nivel' using errcode = '23514';
  end if;
  return new;
end $$;
drop trigger if exists trg_losa_zona_en_su_nivel on losa_zona;
create trigger trg_losa_zona_en_su_nivel before insert or update of plano_id, nivel_de_obra_id on losa_zona
  for each row execute function app.losa_zona_en_su_nivel();

comment on table losa_zona is
  'Zona de un nivel de obra: subdivisión del nivel que resuelve un desnivel (un entrepiso de 4.20 junto a uno de 3.00). Hereda las cotas del nivel y puede ajustarlas; sus polígonos son trazos con losa_zona_id (0137, 0159).';
comment on column losa_zona.nivel_de_obra_id is 'El nivel del que la zona es subdivisión; debe ser el nivel de la hoja (plano_id) donde se dibuja y no cambia (0159).';
comment on column losa_zona.cota_piso_m is 'Ajuste de la cota del piso terminado de la zona (PB = 0); nulo = la del nivel (0137, 0159).';
comment on column losa_zona.altura_libre_m is 'Ajuste de la altura libre (del piso al lecho bajo de la losa) de la zona; nulo = la del nivel (entrepiso − espesor de losa) (0137, 0159).';
comment on column losa_zona.espesor_m is 'Ajuste del espesor de la losa de la zona; nulo = el del nivel (0137, 0159).';

-- ── 2. Los elementos de la zona cuelgan del nivel y del espacio, sin cascada ───────────────────────────────
do $$
declare
  t text;
begin
  foreach t in array array[
    'relleno_zona', 'escalera_zona', 'cimiento_zona', 'muro_concreto_zona', 'zapata_corrida_zona',
    'instalacion_hidrosanitaria_zona', 'instalacion_gas_zona', 'instalacion_electrica_zona'
  ] loop
    execute format('alter table %I add column if not exists obra_id uuid, add column if not exists nivel_de_obra_id uuid', t);
    execute format(
      'update %I e set obra_id = n.obra_id, nivel_de_obra_id = z.nivel_de_obra_id
         from losa_zona z join nivel_de_obra n on n.id = z.nivel_de_obra_id
        where z.id = e.zona_id and e.obra_id is null', t);
    execute format('alter table %I alter column obra_id set not null', t);
    execute format('alter table %I drop constraint if exists %I', t, t || '_obra_id_fkey');
    execute format('alter table %I add constraint %I foreign key (obra_id) references obra(id) on delete cascade', t, t || '_obra_id_fkey');
    -- El nivel debe ser de la misma obra del elemento (llave compuesta); al borrar el nivel el elemento queda sin él (no se borra).
    execute format('alter table %I drop constraint if exists %I', t, t || '_nivel_de_obra_fkey');
    execute format(
      'alter table %I add constraint %I foreign key (nivel_de_obra_id, obra_id) references nivel_de_obra (id, obra_id) on delete set null (nivel_de_obra_id)',
      t, t || '_nivel_de_obra_fkey');
    -- La zona ya no es obligatoria: borrarla deja al elemento sin zona, no lo borra.
    execute format('alter table %I alter column zona_id drop not null', t);
    execute format('alter table %I drop constraint if exists %I', t, t || '_zona_id_fkey');
    execute format('alter table %I add constraint %I foreign key (zona_id) references losa_zona(id) on delete set null', t, t || '_zona_id_fkey');
    execute format('create index if not exists %I on %I (obra_id, nivel_de_obra_id) where nivel_de_obra_id is not null', 'ix_' || t || '_nivel', t);
    execute format('comment on column %I.nivel_de_obra_id is %L', t, 'El nivel de obra del que cuelga el elemento (el de su zona al crearlo); si se borra el nivel queda sin él (0159).');
    execute format('comment on column %I.zona_id is %L', t, 'La zona del nivel donde está el elemento; si se borra la zona queda sin ella (no se borra el elemento) (0159).');
  end loop;
end $$;

-- Un elemento nuevo toma la obra y el nivel de su zona (la API solo dice la zona): así cuelga del nivel sin que cada alta lo repita.
create or replace function app.elemento_de_zona_hereda() returns trigger language plpgsql as $$
declare
  v_obra uuid;
  v_nivel uuid;
begin
  if new.zona_id is not null and (new.obra_id is null or new.nivel_de_obra_id is null) then
    select n.obra_id, z.nivel_de_obra_id into v_obra, v_nivel
      from losa_zona z join nivel_de_obra n on n.id = z.nivel_de_obra_id where z.id = new.zona_id;
    new.obra_id := coalesce(new.obra_id, v_obra);
    new.nivel_de_obra_id := coalesce(new.nivel_de_obra_id, v_nivel);
  end if;
  return new;
end $$;
do $$
declare
  t text;
begin
  foreach t in array array[
    'relleno_zona', 'escalera_zona', 'cimiento_zona', 'muro_concreto_zona', 'zapata_corrida_zona',
    'instalacion_hidrosanitaria_zona', 'instalacion_gas_zona', 'instalacion_electrica_zona'
  ] loop
    execute format('drop trigger if exists trg_%s_hereda_nivel on %I', t, t);
    execute format('create trigger trg_%s_hereda_nivel before insert on %I for each row execute function app.elemento_de_zona_hereda()', t, t);
  end loop;
end $$;

-- ── 3. RLS de los elementos: por obra (ya no por la zona, que puede faltar) ────────────────────────────────
do $$
declare
  t text;
begin
  foreach t in array array[
    'relleno_zona', 'escalera_zona', 'cimiento_zona', 'muro_concreto_zona', 'zapata_corrida_zona',
    'instalacion_hidrosanitaria_zona', 'instalacion_gas_zona', 'instalacion_electrica_zona'
  ] loop
    execute format('drop policy if exists %I on %I', t || '_lectura', t);
    execute format('create policy %I on %I for select using (org_id = app.current_org_id() and app.obra_visible(obra_id))', t || '_lectura', t);
    execute format('drop policy if exists %I on %I', t || '_alta', t);
    execute format(
      'create policy %I on %I for insert with check (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and app.obra_visible(obra_id))',
      t || '_alta', t);
    execute format('drop policy if exists %I on %I', t || '_cambio', t);
    execute format(
      'create policy %I on %I for update using (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and app.obra_visible(obra_id))
         with check (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and app.obra_visible(obra_id))', t || '_cambio', t);
    execute format('drop policy if exists %I on %I', t || '_baja', t);
    execute format(
      'create policy %I on %I for delete using (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and app.obra_visible(obra_id))',
      t || '_baja', t);
  end loop;
end $$;

-- Las tablas que cuelgan de un elemento (bajadas, descansos, abanicos, conexiones) se alcanzan por la obra del elemento.
do $$
declare
  r record;
  existe text;
begin
  for r in
    select * from (values
      ('relleno_bajada', 'relleno_zona', 'relleno_id', array['alta', 'baja', 'cambio', 'lectura']),
      ('escalera_descanso', 'escalera_zona', 'escalera_id', array['alta', 'baja', 'cambio', 'lectura']),
      ('escalera_abanico', 'escalera_zona', 'escalera_id', array['alta', 'baja', 'cambio', 'lectura']),
      ('instalacion_hidrosanitaria_conexion', 'instalacion_hidrosanitaria_zona', 'recorrido_id', array['alta', 'lectura']),
      ('instalacion_gas_conexion', 'instalacion_gas_zona', 'recorrido_id', array['alta', 'lectura']),
      ('instalacion_electrica_conexion', 'instalacion_electrica_zona', 'recorrido_id', array['alta', 'lectura'])
    ) as v(tabla, padre, fk, politicas)
  loop
    existe := format('exists (select 1 from %I p where p.id = %I.%I and app.obra_visible(p.obra_id))', r.padre, r.tabla, r.fk);
    if 'lectura' = any (r.politicas) then
      execute format('drop policy if exists %I on %I', r.tabla || '_lectura', r.tabla);
      execute format('create policy %I on %I for select using (org_id = app.current_org_id() and %s)', r.tabla || '_lectura', r.tabla, existe);
    end if;
    if 'alta' = any (r.politicas) then
      execute format('drop policy if exists %I on %I', r.tabla || '_alta', r.tabla);
      execute format(
        'create policy %I on %I for insert with check (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and %s)', r.tabla || '_alta', r.tabla, existe);
    end if;
    if 'cambio' = any (r.politicas) then
      execute format('drop policy if exists %I on %I', r.tabla || '_cambio', r.tabla);
      execute format(
        'create policy %I on %I for update using (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and %s)
           with check (org_id = app.current_org_id() and app.current_rol() = ''control_obra'')', r.tabla || '_cambio', r.tabla, existe);
    end if;
    if 'baja' = any (r.politicas) then
      execute format('drop policy if exists %I on %I', r.tabla || '_baja', r.tabla);
      execute format(
        'create policy %I on %I for delete using (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and %s)', r.tabla || '_baja', r.tabla, existe);
    end if;
  end loop;
end $$;
