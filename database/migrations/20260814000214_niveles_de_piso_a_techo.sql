-- ============================================================
-- ObraCtrl · 0214 · Niveles por altura de piso a techo (D-662)
--
-- «Nivel» es la altura de piso a techo; «planta» es el nivel de obra (0157). Una zona de losa (0137, 0159) es un NIVEL: una losa con su altura. Esta migración le da lo que le falta:
--   · `losa_zona.arranca_en_id`: el nivel sobre cuya losa arranca (misma obra y planta de orden menor: así no hay ciclos). Nulo = se infiere por las plantas (lo decide el dominio).
--   · `losa_zona.nodo_id`: la partida (la rama del árbol del prototipo de la obra) de su losa. Ahí se mide la losa y a ella llega el acero de los castillos que arrancan sobre ella.
--   · `losa_zona.plano_id` acepta nulo: el nivel existe antes de tener hoja y antes de dibujar su losa. Las políticas de la zona y de sus elementos de losa dejan de pasar por
--     `plano` y pasan por el nivel de obra, que ya trae la obra.
--   · `trazo.nivel_piso_techo_id`: el nivel elegido al trazar un muro (de la misma planta que su hoja).
-- El número del nivel NO se guarda: sale de las plantas y de las alturas (dominio). Solo Control de obra escribe, como hasta hoy. Aditiva: ningún trazo, muro ni cantidad guardados cambia.
-- La migración se puede volver a correr.
-- ============================================================

-- ── 1 · La zona (el nivel) ───────────────────────────────────────────────────────────────────────────────────
alter table losa_zona alter column plano_id drop not null;
alter table losa_zona add column if not exists arranca_en_id uuid;
alter table losa_zona add column if not exists nodo_id uuid;

alter table losa_zona drop constraint if exists losa_zona_arranca_en_id_fkey;
alter table losa_zona add constraint losa_zona_arranca_en_id_fkey foreign key (arranca_en_id) references losa_zona(id) on delete set null;
alter table losa_zona drop constraint if exists losa_zona_nodo_id_fkey;
alter table losa_zona add constraint losa_zona_nodo_id_fkey foreign key (nodo_id) references prototipo_nodo(id) on delete set null;
alter table losa_zona drop constraint if exists ck_losa_zona_arranca_en_otro;
alter table losa_zona add constraint ck_losa_zona_arranca_en_otro check (arranca_en_id is null or arranca_en_id <> id);
create index if not exists ix_losa_zona_arranca_en on losa_zona (arranca_en_id) where arranca_en_id is not null;
create index if not exists ix_losa_zona_nodo on losa_zona (nodo_id) where nodo_id is not null;

comment on column losa_zona.arranca_en_id is 'El nivel (otra zona) sobre cuya losa arranca este; misma obra y planta de orden menor. Nulo: se infiere (0214).';
comment on column losa_zona.nodo_id is 'La partida del árbol del prototipo de la obra donde se mide la losa de este nivel y donde llega el acero de los castillos que arrancan sobre ella (0214).';

-- La hoja es opcional: el nivel existe antes de tener hoja. Si la tiene, es de la misma planta que el nivel.
create or replace function app.losa_zona_en_su_nivel() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
declare
  v_nivel uuid;
begin
  if new.plano_id is not null then
    select nivel_de_obra_id into v_nivel from plano where id = new.plano_id;
    if v_nivel is distinct from new.nivel_de_obra_id then
      raise exception 'La zona de losa debe ser del nivel de su hoja' using errcode = '23514';
    end if;
  end if;
  if tg_op = 'UPDATE' and old.nivel_de_obra_id is distinct from new.nivel_de_obra_id then
    raise exception 'Una zona no cambia de nivel' using errcode = '23514';
  end if;
  return new;
end $$;

-- ── El número de planta es de cada obra ───────────────────────────────────────────────────────────────────────
-- El catálogo `nivel` lo comparten todas las obras de la organización: un número escrito ahí (la azotea = última planta + 1) cambiaba el de las demás obras. Con este número se
-- eligen los conceptos del muro (EST-02010 en las dos primeras plantas, EST-02011 desde la tercera):
--   · cimentación → 0 (se conoce por su tipo, el catálogo no necesita un 0);
--   · planta → el número que el catálogo tenga puesto a mano; si no, su lugar entre las plantas de ESA obra (1, 2, 3…) por el orden del catálogo;
--   · azotea → la planta más alta de esa obra + 1;
--   · un nivel que la obra no usa (o sin obra: los prototipos) → `app.numero_de_nivel`, como siempre.
create or replace function app.numero_de_planta(p_obra uuid, p_nivel uuid)
returns integer
language sql
stable
as $$
  with plantas as (
    select d.nivel_id, d.tipo, n.numero_de_nivel::integer as manual,
           (row_number() over (partition by d.tipo order by n.orden, n.clave))::integer as lugar
      from nivel_de_obra d join nivel n on n.id = d.nivel_id
     where d.obra_id = p_obra
  )
  select case
           when p_obra is null or not exists (select 1 from plantas where nivel_id = p_nivel) then app.numero_de_nivel(p_nivel)
           else (
             select case q.tipo
                      when 'cimentacion' then 0
                      when 'planta' then coalesce(q.manual, q.lugar)
                      else coalesce((select max(coalesce(m.manual, m.lugar)) from plantas m where m.tipo = 'planta'), 0) + 1
                    end
               from plantas q where q.nivel_id = p_nivel
           )
         end
$$;
comment on function app.numero_de_planta(uuid, uuid) is 'El número de planta de un nivel del catálogo en una obra (cimentación 0, plantas 1, 2…, azotea = la más alta + 1). Sin obra o sin ese nivel en la obra: app.numero_de_nivel (0214).';

-- Candados de «arranca en» y de la partida: misma obra, planta de orden menor, nodo del prototipo de la obra.
create or replace function app.losa_zona_arranque_y_partida() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
declare
  v_obra uuid;
  v_orden int;
  v_obra_otra uuid;
  v_orden_otra int;
begin
  select n.obra_id, app.numero_de_planta(n.obra_id, n.nivel_id)
    into v_obra, v_orden
    from nivel_de_obra n join nivel v on v.id = n.nivel_id where n.id = new.nivel_de_obra_id;
  if new.arranca_en_id is not null then
    select n.obra_id, app.numero_de_planta(n.obra_id, n.nivel_id)
      into v_obra_otra, v_orden_otra
      from losa_zona z join nivel_de_obra n on n.id = z.nivel_de_obra_id join nivel v on v.id = n.nivel_id where z.id = new.arranca_en_id;
    if v_obra_otra is distinct from v_obra then
      raise exception 'El nivel donde arranca debe ser de la misma obra' using errcode = '23514';
    end if;
    if v_orden_otra >= v_orden then
      raise exception 'El nivel donde arranca debe estar en una planta de abajo' using errcode = '23514';
    end if;
  end if;
  if new.nodo_id is not null and not exists (
    select 1 from prototipo_nodo p join obra o on o.prototipo_id = p.prototipo_id where p.id = new.nodo_id and o.id = v_obra
  ) then
    raise exception 'La partida del nivel debe ser del prototipo de la obra' using errcode = '23514';
  end if;
  return new;
end $$;
drop trigger if exists trg_losa_zona_arranque_y_partida on losa_zona;
create trigger trg_losa_zona_arranque_y_partida before insert or update of arranca_en_id, nodo_id on losa_zona
  for each row execute function app.losa_zona_arranque_y_partida();

-- ── 2 · RLS: por la obra del nivel de obra, no por la hoja ───────────────────────────────────────────────────
drop policy if exists losa_zona_lectura on losa_zona;
create policy losa_zona_lectura on losa_zona
  for select
  using (
    org_id = app.current_org_id()
    and exists (select 1 from nivel_de_obra n where n.id = nivel_de_obra_id and app.obra_visible(n.obra_id))
  );
drop policy if exists losa_zona_alta on losa_zona;
create policy losa_zona_alta on losa_zona
  for insert
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from nivel_de_obra n where n.id = nivel_de_obra_id and app.obra_visible(n.obra_id))
  );
drop policy if exists losa_zona_cambio on losa_zona;
create policy losa_zona_cambio on losa_zona
  for update
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from nivel_de_obra n where n.id = nivel_de_obra_id and app.obra_visible(n.obra_id))
  )
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists losa_zona_baja on losa_zona;
create policy losa_zona_baja on losa_zona
  for delete
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from nivel_de_obra n where n.id = nivel_de_obra_id and app.obra_visible(n.obra_id))
  );

-- Los elementos de losa (trabes, nervaduras) llegan a la obra por el nivel de su zona.
drop policy if exists losa_elemento_lectura on losa_elemento;
create policy losa_elemento_lectura on losa_elemento for select using (
  org_id = app.current_org_id()
  and exists (select 1 from losa_zona z join nivel_de_obra n on n.id = z.nivel_de_obra_id where z.id = zona_id and app.obra_visible(n.obra_id))
);
drop policy if exists losa_elemento_alta on losa_elemento;
create policy losa_elemento_alta on losa_elemento for insert with check (
  org_id = app.current_org_id() and app.current_rol() = 'control_obra'
  and exists (select 1 from losa_zona z join nivel_de_obra n on n.id = z.nivel_de_obra_id where z.id = zona_id and app.obra_visible(n.obra_id))
);
drop policy if exists losa_elemento_cambio on losa_elemento;
create policy losa_elemento_cambio on losa_elemento for update
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join nivel_de_obra n on n.id = z.nivel_de_obra_id where z.id = zona_id and app.obra_visible(n.obra_id))
  )
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists losa_elemento_baja on losa_elemento;
create policy losa_elemento_baja on losa_elemento for delete using (
  org_id = app.current_org_id() and app.current_rol() = 'control_obra'
  and exists (select 1 from losa_zona z join nivel_de_obra n on n.id = z.nivel_de_obra_id where z.id = zona_id and app.obra_visible(n.obra_id))
);

-- ── 3 · El nivel que se eligió al trazar ─────────────────────────────────────────────────────────────────────
alter table trazo add column if not exists nivel_piso_techo_id uuid;
alter table trazo drop constraint if exists trazo_nivel_piso_techo_id_fkey;
alter table trazo add constraint trazo_nivel_piso_techo_id_fkey foreign key (nivel_piso_techo_id) references losa_zona(id) on delete set null;
create index if not exists ix_trazo_nivel_piso_techo on trazo (nivel_piso_techo_id) where nivel_piso_techo_id is not null;
comment on column trazo.nivel_piso_techo_id is 'El nivel (altura de piso a techo) que se eligió al trazar el muro: de la misma planta que su hoja. Da la altura cuando no hay losa dibujada encima (0214).';

create or replace function app.trazo_nivel_piso_techo_de_su_planta() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if new.nivel_piso_techo_id is not null and not exists (
    select 1 from losa_zona z join plano p on p.id = new.plano_id
     where z.id = new.nivel_piso_techo_id and z.nivel_de_obra_id = p.nivel_de_obra_id
  ) then
    raise exception 'El nivel elegido debe ser de la misma planta que la hoja' using errcode = '23514';
  end if;
  return new;
end $$;
drop trigger if exists trg_trazo_nivel_piso_techo on trazo;
create trigger trg_trazo_nivel_piso_techo before insert or update of nivel_piso_techo_id on trazo
  for each row when (new.nivel_piso_techo_id is not null) execute function app.trazo_nivel_piso_techo_de_su_planta();

-- ── 4 · La hoja que cambia de planta suelta el nivel de sus muros ─────────────────────────────────────────────
-- El nivel elegido al trazar es de la planta de la hoja. Si la hoja pasa a otra planta, sus muros dejan de tener ese nivel (el de la planta anterior): vuelven a medirse con la
-- losa dibujada o con las cotas de la planta nueva, y la API dice cuántos fueron.
create or replace function app.plano_suelta_el_nivel_de_sus_muros() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  update trazo set nivel_piso_techo_id = null where plano_id = new.id and nivel_piso_techo_id is not null;
  return new;
end $$;
drop trigger if exists trg_plano_suelta_el_nivel_de_sus_muros on plano;
create trigger trg_plano_suelta_el_nivel_de_sus_muros after update of nivel_de_obra_id on plano
  for each row when (old.nivel_de_obra_id is distinct from new.nivel_de_obra_id) execute function app.plano_suelta_el_nivel_de_sus_muros();

-- ── 5 · La azotea ya no escribe su número en el catálogo ──────────────────────────────────────────────────────
-- Antes, tomar las cotas de la versión dejaba escrito en `nivel.numero_de_nivel` el de la azotea (última planta + 1), y ese catálogo es de todas las obras. Ahora el número sale de
-- app.numero_de_planta (por obra): se quita esa escritura. Lo demás de la función es igual que en la 0185.
create or replace function app._obra_tomar_cotas(p_obra uuid)
returns integer
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  v_n integer;
begin
  insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m)
  select o.org_id, o.id, n.nivel_id, n.tipo, n.cota_piso_m, n.altura_entrepiso_m, n.espesor_losa_m
    from obra o join prototipo_version_nivel n on n.version_id = o.prototipo_version_id
   where o.id = p_obra
  on conflict do nothing;
  get diagnostics v_n = row_count;
  return v_n;
end;
$$;
revoke all on function app._obra_tomar_cotas(uuid) from public;

-- ── 6 · El uso de la losa de un nivel: elegido a mano o calculado ─────────────────────────────────────────────
-- `uso_elegido` dice si alguien lo eligió (entonces se queda). Mientras no, el sistema lo recalcula al agregar, cambiar o quitar una planta (capítulo del presupuesto o posición).
-- Las zonas que ya existen cuentan como elegidas: no cambian.
alter table losa_zona add column if not exists uso_elegido boolean not null default true;
comment on column losa_zona.uso_elegido is 'Verdadero si el uso de la losa (cimentación, entrepiso, azotea) lo eligió una persona; falso si lo calcula el sistema y se recalcula al cambiar las plantas de la obra (0214).';
