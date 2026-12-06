-- Revierte la 0159: la zona vuelve a colgar solo del plano con sus tres cotas obligatorias y su nivel como texto, y los elementos vuelven a colgar de su zona
-- (los que habían quedado sin zona se borran, porque antes no podían existir sin ella). Los datos que la 0159 borró no vuelven.

-- Elementos: sin zona no existían.
do $$
declare
  t text;
begin
  foreach t in array array[
    'relleno_zona', 'escalera_zona', 'cimiento_zona', 'muro_concreto_zona', 'zapata_corrida_zona',
    'instalacion_hidrosanitaria_zona', 'instalacion_gas_zona', 'instalacion_electrica_zona'
  ] loop
    execute format('delete from %I where zona_id is null', t);
    execute format('alter table %I drop constraint if exists %I', t, t || '_zona_id_fkey');
    execute format('alter table %I alter column zona_id set not null', t);
    execute format('alter table %I add constraint %I foreign key (zona_id) references losa_zona(id) on delete cascade', t, t || '_zona_id_fkey');
  end loop;
end $$;

-- RLS de los elementos y de lo que cuelga de ellos: otra vez por la zona y su plano.
do $$
declare
  t text;
  r record;
  existe text;
begin
  foreach t in array array[
    'relleno_zona', 'escalera_zona', 'cimiento_zona', 'muro_concreto_zona', 'zapata_corrida_zona',
    'instalacion_hidrosanitaria_zona', 'instalacion_gas_zona', 'instalacion_electrica_zona'
  ] loop
    existe := format('exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = %I.zona_id and app.obra_visible(p.obra_id))', t);
    execute format('drop policy if exists %I on %I', t || '_lectura', t);
    execute format('create policy %I on %I for select using (org_id = app.current_org_id() and %s)', t || '_lectura', t, existe);
    execute format('drop policy if exists %I on %I', t || '_alta', t);
    execute format('create policy %I on %I for insert with check (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and %s)', t || '_alta', t, existe);
    execute format('drop policy if exists %I on %I', t || '_cambio', t);
    execute format(
      'create policy %I on %I for update using (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and %s)
         with check (org_id = app.current_org_id() and app.current_rol() = ''control_obra'')', t || '_cambio', t, existe);
    execute format('drop policy if exists %I on %I', t || '_baja', t);
    execute format('create policy %I on %I for delete using (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and %s)', t || '_baja', t, existe);
  end loop;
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
    existe := format(
      'exists (select 1 from %I p join losa_zona z on z.id = p.zona_id join plano pl on pl.id = z.plano_id where p.id = %I.%I and app.obra_visible(pl.obra_id))',
      r.padre, r.tabla, r.fk);
    if 'lectura' = any (r.politicas) then
      execute format('drop policy if exists %I on %I', r.tabla || '_lectura', r.tabla);
      execute format('create policy %I on %I for select using (org_id = app.current_org_id() and %s)', r.tabla || '_lectura', r.tabla, existe);
    end if;
    if 'alta' = any (r.politicas) then
      execute format('drop policy if exists %I on %I', r.tabla || '_alta', r.tabla);
      execute format('create policy %I on %I for insert with check (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and %s)', r.tabla || '_alta', r.tabla, existe);
    end if;
    if 'cambio' = any (r.politicas) then
      execute format('drop policy if exists %I on %I', r.tabla || '_cambio', r.tabla);
      execute format(
        'create policy %I on %I for update using (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and %s)
           with check (org_id = app.current_org_id() and app.current_rol() = ''control_obra'')', r.tabla || '_cambio', r.tabla, existe);
    end if;
    if 'baja' = any (r.politicas) then
      execute format('drop policy if exists %I on %I', r.tabla || '_baja', r.tabla);
      execute format('create policy %I on %I for delete using (org_id = app.current_org_id() and app.current_rol() = ''control_obra'' and %s)', r.tabla || '_baja', r.tabla, existe);
    end if;
  end loop;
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
    execute format('drop index if exists %I', 'ix_' || t || '_nivel');
    execute format('alter table %I drop constraint if exists %I', t, t || '_nivel_de_obra_fkey');
    execute format('alter table %I drop constraint if exists %I', t, t || '_obra_id_fkey');
    execute format('alter table %I drop column if exists nivel_de_obra_id, drop column if exists obra_id', t);
  end loop;
end $$;

drop function if exists app.elemento_de_zona_hereda();

-- La zona: cotas obligatorias (lo que heredaba del nivel se escribe), texto de nivel, nombre único por plano.
drop trigger if exists trg_losa_zona_en_su_nivel on losa_zona;
drop function if exists app.losa_zona_en_su_nivel();
update losa_zona z set
  cota_piso_m = coalesce(z.cota_piso_m, n.cota_piso_m, 0),
  altura_libre_m = coalesce(z.altura_libre_m, n.altura_entrepiso_m - n.espesor_losa_m, 3.0),
  espesor_m = coalesce(z.espesor_m, n.espesor_losa_m, 0.15)
  from nivel_de_obra n where n.id = z.nivel_de_obra_id;
alter table losa_zona alter column cota_piso_m set default 0;
alter table losa_zona alter column cota_piso_m set not null;
alter table losa_zona alter column altura_libre_m set not null;
alter table losa_zona alter column espesor_m set not null;
alter table losa_zona add column if not exists nivel text;
alter table losa_zona drop constraint if exists ck_losa_zona_nivel;
alter table losa_zona add constraint ck_losa_zona_nivel check (nivel is null or length(btrim(nivel)) between 1 and 40);
drop index if exists ux_losa_zona_nombre;
create unique index ux_losa_zona_nombre on losa_zona (plano_id, lower(btrim(nombre)));
drop index if exists ix_losa_zona_nivel_de_obra;
alter table losa_zona drop constraint if exists losa_zona_nivel_de_obra_id_fkey;
alter table losa_zona drop column if exists nivel_de_obra_id;
comment on table losa_zona is
  'Zona de losa de un plano: cotas del piso terminado, altura libre (al nivel bajo de la losa) y espesor, relativas al piso terminado de PB = 0 (0137). Sus polígonos son trazos con losa_zona_id.';
comment on column losa_zona.cota_piso_m is 'Cota del piso terminado de la zona respecto al piso terminado de PB (= 0); editable (0137).';
comment on column losa_zona.altura_libre_m is 'Del piso terminado al nivel bajo de la losa: la altura que toma el muro que cae bajo esa losa (0137).';
comment on column losa_zona.espesor_m is 'Espesor de la losa de la zona (la cota que sigue a la altura libre); una subzona puede traer el suyo (0137).';
