-- down · 0214 · Niveles por altura de piso a techo
alter table losa_zona drop column if exists uso_elegido;
-- La función de tomar cotas vuelve a la de la 0185 (con la escritura de la azotea en el catálogo).
create or replace function app._obra_tomar_cotas(p_obra uuid)
returns integer
language plpgsql
security definer
set search_path = public, app, pg_temp
as $fn$
declare
  v_n integer;
begin
  insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m)
  select o.org_id, o.id, n.nivel_id, n.tipo, n.cota_piso_m, n.altura_entrepiso_m, n.espesor_losa_m
    from obra o join prototipo_version_nivel n on n.version_id = o.prototipo_version_id
   where o.id = p_obra
  on conflict do nothing;
  get diagnostics v_n = row_count;
  update nivel set numero_de_nivel = sub.numero
    from (
      select a.nivel_id, (select max(app.numero_de_nivel(p.nivel_id)) + 1 from nivel_de_obra p where p.obra_id = p_obra and p.tipo = 'planta') as numero
        from nivel_de_obra a where a.obra_id = p_obra and a.tipo = 'azotea'
    ) sub
   where nivel.id = sub.nivel_id and sub.numero is not null and sub.numero <= 100 and nivel.numero_de_nivel is distinct from sub.numero;
  return v_n;
end;
$fn$;
revoke all on function app._obra_tomar_cotas(uuid) from public;
drop trigger if exists trg_plano_suelta_el_nivel_de_sus_muros on plano;
drop function if exists app.plano_suelta_el_nivel_de_sus_muros();
--
-- Se quita lo que la 0214 agregó. Las zonas que quedaron sin hoja (nivel todavía sin plano) no caben en el esquema anterior (hoja obligatoria): se borran con sus polígonos sueltos.
-- Lo demás (zonas con hoja, trazos, cantidades) se conserva.

drop trigger if exists trg_trazo_nivel_piso_techo on trazo;
drop function if exists app.trazo_nivel_piso_techo_de_su_planta();
drop index if exists ix_trazo_nivel_piso_techo;
alter table trazo drop constraint if exists trazo_nivel_piso_techo_id_fkey;
alter table trazo drop column if exists nivel_piso_techo_id;

-- Las zonas sin hoja no existían antes: sus polígonos (no hay, no tienen hoja) y sus elementos se van con ellas.
delete from losa_zona where plano_id is null;

drop policy if exists losa_elemento_lectura on losa_elemento;
create policy losa_elemento_lectura on losa_elemento for select using (
  org_id = app.current_org_id()
  and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
);
drop policy if exists losa_elemento_alta on losa_elemento;
create policy losa_elemento_alta on losa_elemento for insert with check (
  org_id = app.current_org_id() and app.current_rol() = 'control_obra'
  and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
);
drop policy if exists losa_elemento_cambio on losa_elemento;
create policy losa_elemento_cambio on losa_elemento for update
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  )
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists losa_elemento_baja on losa_elemento;
create policy losa_elemento_baja on losa_elemento for delete using (
  org_id = app.current_org_id() and app.current_rol() = 'control_obra'
  and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
);

drop policy if exists losa_zona_lectura on losa_zona;
create policy losa_zona_lectura on losa_zona
  for select
  using (
    org_id = app.current_org_id()
    and exists (select 1 from plano p where p.id = plano_id and app.obra_visible(p.obra_id))
  );
drop policy if exists losa_zona_alta on losa_zona;
create policy losa_zona_alta on losa_zona
  for insert
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from plano p where p.id = plano_id and app.obra_visible(p.obra_id))
  );
drop policy if exists losa_zona_cambio on losa_zona;
create policy losa_zona_cambio on losa_zona
  for update
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from plano p where p.id = plano_id and app.obra_visible(p.obra_id))
  )
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists losa_zona_baja on losa_zona;
create policy losa_zona_baja on losa_zona
  for delete
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from plano p where p.id = plano_id and app.obra_visible(p.obra_id))
  );

drop trigger if exists trg_losa_zona_arranque_y_partida on losa_zona;
drop function if exists app.losa_zona_arranque_y_partida();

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

drop index if exists ix_losa_zona_nodo;
drop index if exists ix_losa_zona_arranca_en;
alter table losa_zona drop constraint if exists ck_losa_zona_arranca_en_otro;
alter table losa_zona drop constraint if exists losa_zona_nodo_id_fkey;
alter table losa_zona drop constraint if exists losa_zona_arranca_en_id_fkey;
alter table losa_zona drop column if exists nodo_id;
alter table losa_zona drop column if exists arranca_en_id;
alter table losa_zona alter column plano_id set not null;

drop function if exists app.numero_de_planta(uuid, uuid);
