-- Revierte la 0185: desaparecen las versiones de prototipo, las cotas por nivel del prototipo y la versión guardada en cada obra; la herencia de espacios vuelve a propagarse
-- al instante desde el espacio base vivo (comportamiento de la 0149). Ningún espacio de ninguna obra se pierde: los que apuntan a un espacio base que ya no existe quedan propios.
drop trigger if exists trg_obra_tomar_version on obra;
drop function if exists app._obra_tomar_version();
drop function if exists app._obra_tomar_cotas(uuid);
drop function if exists app.obra_actualizar_version(uuid, uuid);
drop function if exists app.prototipo_publicar_version(uuid, text);
drop function if exists app.prototipo_version_diferencias(uuid, uuid, uuid);
drop function if exists app.prototipo_tiene_cambios_sin_publicar(uuid);
drop function if exists app._prototipo_asegurar_version(uuid);
drop function if exists app._prototipo_tomar_version(uuid, text, uuid);
drop function if exists app._obra_base_del_prototipo(uuid, uuid);
drop function if exists app.espacio_nodos_equivalentes_version(uuid, uuid);
drop function if exists app._espacio_sincronizar(uuid, uuid, boolean, boolean, boolean, uuid);
drop function if exists app._espacio_aplicar_ramas(uuid, uuid, uuid, uuid, uuid);
drop function if exists app._prototipo_huella(uuid, uuid);
drop function if exists app._prototipo_niveles(uuid, uuid);
drop function if exists app._prototipo_espacios(uuid, uuid);
drop function if exists app._prototipo_nodos(uuid, uuid);

alter table obra drop constraint if exists obra_prototipo_version_id_fkey;
drop index if exists ix_obra_prototipo_version;
alter table obra drop column if exists prototipo_version_id;

drop table if exists prototipo_version_nivel;
drop table if exists prototipo_version_espacio_nodo;
drop table if exists prototipo_version_espacio;
drop table if exists prototipo_version_nodo;
drop table if exists prototipo_version;
drop function if exists app._prototipo_version_inmutable();
drop table if exists prototipo_nivel;

-- Las llaves foráneas hacia el espacio base vivo vuelven; lo que apuntaba a uno que ya no existe se limpia antes (los espacios quedan propios, nada se borra de ellos).
update espacio set herencia = 'propio', origen_id = null, version_origen = null
 where origen_id is not null and not exists (select 1 from espacio_prototipo p where p.id = espacio.origen_id);
delete from espacio_prototipo_omitido where not exists (select 1 from espacio_prototipo p where p.id = espacio_prototipo_omitido.espacio_prototipo_id);
update espacio_aviso set espacio_prototipo_id = null where espacio_prototipo_id is not null and not exists (select 1 from espacio_prototipo p where p.id = espacio_aviso.espacio_prototipo_id);
alter table espacio drop constraint if exists espacio_origen_id_fkey;
alter table espacio add constraint espacio_origen_id_fkey foreign key (origen_id) references espacio_prototipo(id) on delete set null;
alter table espacio_prototipo_omitido drop constraint if exists espacio_prototipo_omitido_espacio_prototipo_id_fkey;
alter table espacio_prototipo_omitido add constraint espacio_prototipo_omitido_espacio_prototipo_id_fkey foreign key (espacio_prototipo_id) references espacio_prototipo(id) on delete cascade;
alter table espacio_aviso drop constraint if exists espacio_aviso_espacio_prototipo_id_fkey;
alter table espacio_aviso add constraint espacio_aviso_espacio_prototipo_id_fkey foreign key (espacio_prototipo_id) references espacio_prototipo(id) on delete set null;
comment on column espacio.origen_id is null;

-- Las funciones de la 0149, tal como estaban.
-- Funciones -------------------------------------------------------------------------------------------------------------------------------------------------

-- Qué nodo del árbol de la obra corresponde a cada nodo del prototipo base: el mismo si la obra usa el árbol compartido; con árbol propio (copia con otros ids), el que
-- ocupa la misma posición (camino de clave+ocurrencia; sin clave, tipo y nombre).
create or replace function app.espacio_nodos_equivalentes(p_base uuid, p_destino uuid)
returns table (base_id uuid, destino_id uuid)
language plpgsql
stable
security definer
set search_path = public, app, pg_temp
as $$
begin
  if p_base = p_destino then
    return query select n.id, n.id from prototipo_nodo n where n.prototipo_id = p_base;
    return;
  end if;
  return query
  with recursive b as (
    select n.id, coalesce(n.clave, n.tipo::text || ':' || n.nombre) || '#' || n.ocurrencia::text as ruta
      from prototipo_nodo n where n.prototipo_id = p_base and n.parent_id is null
    union all
    select n.id, b.ruta || '/' || coalesce(n.clave, n.tipo::text || ':' || n.nombre) || '#' || n.ocurrencia::text
      from prototipo_nodo n join b on n.parent_id = b.id
  ), d as (
    select n.id, coalesce(n.clave, n.tipo::text || ':' || n.nombre) || '#' || n.ocurrencia::text as ruta
      from prototipo_nodo n where n.prototipo_id = p_destino and n.parent_id is null
    union all
    select n.id, d.ruta || '/' || coalesce(n.clave, n.tipo::text || ':' || n.nombre) || '#' || n.ocurrencia::text
      from prototipo_nodo n join d on n.parent_id = d.id
  )
  select distinct on (b.id) b.id, d.id from b join d on d.ruta = b.ruta order by b.id, d.id;
end;
$$;
revoke all on function app.espacio_nodos_equivalentes(uuid, uuid) from public;

create or replace function app._espacio_avisar(p_obra uuid, p_espacio uuid, p_ep uuid, p_tipo text, p_mensaje text)
returns void
language sql
security definer
set search_path = public, app, pg_temp
as $$
  insert into espacio_aviso (org_id, obra_id, espacio_id, espacio_prototipo_id, tipo, mensaje)
  select o.org_id, o.id, p_espacio, p_ep, p_tipo, p_mensaje from obra o where o.id = p_obra
$$;
revoke all on function app._espacio_avisar(uuid, uuid, uuid, text, text) from public;

-- Deja al espacio de la obra con las ramas de la plantilla (llevadas al árbol de la obra). Devuelve {puestas, sin_equivalente, en_conflicto}.
create or replace function app._espacio_aplicar_ramas(p_obra uuid, p_espacio uuid, p_ep uuid, p_base uuid, p_destino uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  v_total int;
  v_puestas int;
  v_mapeadas int;
  v_org uuid;
begin
  select org_id into v_org from obra where id = p_obra;
  delete from espacio_nodo where espacio_id = p_espacio;
  select count(*) into v_total from espacio_prototipo_nodo where espacio_prototipo_id = p_ep;
  with eq as (select * from app.espacio_nodos_equivalentes(p_base, p_destino)),
       mapeadas as (
         select eq.destino_id from espacio_prototipo_nodo pn join eq on eq.base_id = pn.prototipo_nodo_id where pn.espacio_prototipo_id = p_ep
       ),
       puestas as (
         insert into espacio_nodo (org_id, obra_id, espacio_id, prototipo_nodo_id)
         select v_org, p_obra, p_espacio, m.destino_id from mapeadas m
          where not exists (select 1 from espacio_nodo x where x.obra_id = p_obra and x.prototipo_nodo_id = m.destino_id)
         returning 1
       )
  select (select count(*) from mapeadas), (select count(*) from puestas) into v_mapeadas, v_puestas;
  return jsonb_build_object('puestas', v_puestas, 'sin_equivalente', v_total - v_mapeadas, 'en_conflicto', v_mapeadas - v_puestas);
end;
$$;
revoke all on function app._espacio_aplicar_ramas(uuid, uuid, uuid, uuid, uuid) from public;

-- El núcleo. Con `p_ep` nulo recorre todas las plantillas del prototipo base de la obra.
--   · p_crear: crea la copia de las plantillas que la obra aún no tiene (obra nueva, plantilla nueva) salvo las omitidas o con nombre repetido.
--   · p_forzar: pone al día aunque la versión coincida (volver a heredar).
--   · p_avisar: deja aviso de lo que hizo.
-- Una copia `desvinculado` NO se toca nunca (salvo p_forzar: volver a heredar); una `hereda` se actualiza si su versión quedó atrás.
create or replace function app._espacio_sincronizar(p_obra uuid, p_ep uuid, p_crear boolean, p_forzar boolean, p_avisar boolean)
returns jsonb
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  o record;
  v_base uuid;
  ep record;
  e record;
  v_ramas jsonb;
  v_nuevo uuid;
  v_nombre text;
  v_creados int := 0;
  v_actualizados int := 0;
  v_omitidos int := 0;
begin
  select id, org_id, prototipo_id, prototipo_origen_id, es_urba into o from obra where id = p_obra;
  if not found or o.es_urba then
    return jsonb_build_object('creados', 0, 'actualizados', 0, 'omitidos', 0);
  end if;
  select case when p.de_una_obra then o.prototipo_origen_id else p.id end into v_base from prototipo p where p.id = o.prototipo_id;
  if v_base is null then
    return jsonb_build_object('creados', 0, 'actualizados', 0, 'omitidos', 0);
  end if;

  for ep in select * from espacio_prototipo x where x.prototipo_id = v_base and (p_ep is null or x.id = p_ep) order by x.orden, x.id loop
    select * into e from espacio where obra_id = p_obra and origen_id = ep.id;
    if not found then
      if not p_crear then
        continue;
      end if;
      if exists (select 1 from espacio_prototipo_omitido m where m.obra_id = p_obra and m.espacio_prototipo_id = ep.id) then
        continue;
      end if;
      if exists (select 1 from espacio x where x.obra_id = p_obra and lower(btrim(x.nombre)) = lower(btrim(ep.nombre))) then
        insert into espacio_prototipo_omitido (org_id, obra_id, espacio_prototipo_id, motivo) values (o.org_id, p_obra, ep.id, 'nombre_repetido')
          on conflict do nothing;
        perform app._espacio_avisar(p_obra, null, ep.id, 'nombre_repetido',
          format('El espacio «%s» del prototipo no se heredó: esta obra ya tiene uno con ese nombre. Renómbralo y vuelve a heredar, o déjalo como está.', ep.nombre));
        v_omitidos := v_omitidos + 1;
        continue;
      end if;
      insert into espacio (org_id, obra_id, nombre, tipo, nivel_id, area_m2, orden, origen_id, herencia, version_origen)
      values (o.org_id, p_obra, ep.nombre, ep.tipo, ep.nivel_id, ep.area_m2,
              coalesce((select max(x.orden) + 1 from espacio x where x.obra_id = p_obra), 0), ep.id, 'hereda', ep.version)
      returning id into v_nuevo;
      v_ramas := app._espacio_aplicar_ramas(p_obra, v_nuevo, ep.id, v_base, o.prototipo_id);
      v_creados := v_creados + 1;
      if p_avisar then
        perform app._espacio_avisar(p_obra, v_nuevo, ep.id, 'heredado', format('Hereda el espacio «%s» del prototipo.', ep.nombre));
      end if;
    elsif e.herencia = 'hereda' and (p_forzar or e.version_origen < ep.version) then
      v_nombre := ep.nombre;
      if exists (select 1 from espacio x where x.obra_id = p_obra and x.id <> e.id and lower(btrim(x.nombre)) = lower(btrim(ep.nombre))) then
        v_nombre := e.nombre;
        perform app._espacio_avisar(p_obra, e.id, ep.id, 'nombre_repetido',
          format('El prototipo renombró el espacio a «%s», pero esta obra ya tiene otro con ese nombre: conserva «%s».', ep.nombre, e.nombre));
      end if;
      update espacio set nombre = v_nombre, tipo = ep.tipo, nivel_id = ep.nivel_id, area_m2 = ep.area_m2, version_origen = ep.version, herencia = 'hereda'
       where id = e.id;
      v_ramas := app._espacio_aplicar_ramas(p_obra, e.id, ep.id, v_base, o.prototipo_id);
      v_actualizados := v_actualizados + 1;
      if p_avisar then
        perform app._espacio_avisar(p_obra, e.id, ep.id, 'actualizado',
          format('El espacio «%s» se actualizó con el prototipo (versión %s).', ep.nombre, ep.version));
      end if;
    elsif p_forzar and e.herencia = 'desvinculado' then
      -- Volver a heredar: la copia propia vuelve a seguir al prototipo y pierde sus ajustes.
      if exists (select 1 from espacio x where x.obra_id = p_obra and x.id <> e.id and lower(btrim(x.nombre)) = lower(btrim(ep.nombre))) then
        raise exception 'Ya hay otro espacio llamado «%» en esta obra: renómbralo antes de volver a heredar.', ep.nombre using errcode = '23505';
      end if;
      update espacio set nombre = ep.nombre, tipo = ep.tipo, nivel_id = ep.nivel_id, area_m2 = ep.area_m2, version_origen = ep.version, herencia = 'hereda'
       where id = e.id;
      v_ramas := app._espacio_aplicar_ramas(p_obra, e.id, ep.id, v_base, o.prototipo_id);
      v_actualizados := v_actualizados + 1;
    else
      continue;
    end if;
    if (v_ramas ->> 'sin_equivalente')::int > 0 then
      perform app._espacio_avisar(p_obra, coalesce(v_nuevo, e.id), ep.id, 'rama_sin_equivalente',
        format('%s rama(s) del espacio «%s» no existen en el árbol de esta obra y no se asignaron.', v_ramas ->> 'sin_equivalente', ep.nombre));
    end if;
    if (v_ramas ->> 'en_conflicto')::int > 0 then
      perform app._espacio_avisar(p_obra, coalesce(v_nuevo, e.id), ep.id, 'rama_en_conflicto',
        format('%s rama(s) del espacio «%s» ya son de otro espacio de esta obra y no se movieron.', v_ramas ->> 'en_conflicto', ep.nombre));
    end if;
    v_nuevo := null;
  end loop;
  return jsonb_build_object('creados', v_creados, 'actualizados', v_actualizados, 'omitidos', v_omitidos);
end;
$$;
revoke all on function app._espacio_sincronizar(uuid, uuid, boolean, boolean, boolean) from public;

-- Control de obra cambió una plantilla: llega a todas las obras de su prototipo (también las que no ve), y avisa.
create or replace function app.espacio_propagar_prototipo(p_ep uuid, p_crear boolean)
returns jsonb
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  ep record;
  v_obra uuid;
  v_r jsonb;
  v_obras int := 0;
  v_creados int := 0;
  v_actualizados int := 0;
  v_omitidos int := 0;
begin
  select * into ep from espacio_prototipo where id = p_ep and org_id = app.current_org_id();
  if not found then
    raise exception 'La plantilla de espacio no existe o no es de tu organización.' using errcode = '42501';
  end if;
  if app.current_rol() <> 'control_obra' then
    raise exception 'Solo Control de obra propaga los espacios de un prototipo.' using errcode = '42501';
  end if;
  for v_obra in
    select o.id from obra o
     where o.org_id = ep.org_id and not o.es_urba and (o.prototipo_id = ep.prototipo_id or o.prototipo_origen_id = ep.prototipo_id)
     order by o.clave
  loop
    v_r := app._espacio_sincronizar(v_obra, ep.id, p_crear, false, true);
    v_obras := v_obras + 1;
    v_creados := v_creados + (v_r ->> 'creados')::int;
    v_actualizados := v_actualizados + (v_r ->> 'actualizados')::int;
    v_omitidos := v_omitidos + (v_r ->> 'omitidos')::int;
  end loop;
  return jsonb_build_object('obras', v_obras, 'creados', v_creados, 'actualizados', v_actualizados, 'omitidos', v_omitidos);
end;
$$;
revoke all on function app.espacio_propagar_prototipo(uuid, boolean) from public;
grant execute on function app.espacio_propagar_prototipo(uuid, boolean) to authenticated, obractrl_api;

-- Una obra (que quien pregunta ve) hereda una plantilla que no tenía: la quita de las omitidas y la crea.
create or replace function app.espacio_heredar_plantilla(p_obra uuid, p_ep uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
begin
  if app.current_rol() <> 'control_obra' or not app.obra_visible(p_obra) then
    raise exception 'Solo Control de obra decide la herencia de los espacios de una obra que ve.' using errcode = '42501';
  end if;
  if not exists (select 1 from espacio_prototipo where id = p_ep and org_id = app.current_org_id()) then
    raise exception 'La plantilla de espacio no existe o no es de tu organización.' using errcode = '42501';
  end if;
  delete from espacio_prototipo_omitido where obra_id = p_obra and espacio_prototipo_id = p_ep;
  return app._espacio_sincronizar(p_obra, p_ep, true, false, false);
end;
$$;
revoke all on function app.espacio_heredar_plantilla(uuid, uuid) from public;
grant execute on function app.espacio_heredar_plantilla(uuid, uuid) to authenticated, obractrl_api;

-- Volver a heredar una copia desvinculada: vuelve a seguir al prototipo (pierde sus ajustes). El espacio y lo asignado a él (muros, losas) se conservan.
create or replace function app.espacio_volver_a_heredar(p_espacio uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  e record;
begin
  select * into e from espacio where id = p_espacio and org_id = app.current_org_id();
  if not found or not app.obra_visible(e.obra_id) or app.current_rol() <> 'control_obra' then
    raise exception 'Solo Control de obra vuelve a heredar un espacio de una obra que ve.' using errcode = '42501';
  end if;
  if e.herencia = 'propio' then
    raise exception 'Este espacio nació en la obra: no tiene origen al que volver.' using errcode = '22023';
  end if;
  return app._espacio_sincronizar(e.obra_id, e.origen_id, false, true, false);
end;
$$;
revoke all on function app.espacio_volver_a_heredar(uuid) from public;
grant execute on function app.espacio_volver_a_heredar(uuid) to authenticated, obractrl_api;

-- Una obra nueva hereda todas las plantillas de su prototipo (sin avisos: es su estado de partida).
create or replace function app._espacio_heredar_al_crear_obra()
returns trigger
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
begin
  if new.prototipo_id is not null and not new.es_urba then
    perform app._espacio_sincronizar(new.id, null, true, false, false);
  end if;
  return null;
end;
$$;
revoke all on function app._espacio_heredar_al_crear_obra() from public;
drop trigger if exists trg_espacio_heredar_al_crear_obra on obra;
create trigger trg_espacio_heredar_al_crear_obra after insert on obra for each row execute function app._espacio_heredar_al_crear_obra();

-- Borrar una plantilla (o su prototipo): las copias que la seguían quedan propias, con su aviso; nada de lo asignado se pierde.
create or replace function app._espacio_plantilla_borrada()
returns trigger
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  e record;
begin
  for e in select id, obra_id, nombre, herencia from espacio where origen_id = old.id loop
    update espacio set herencia = 'propio', origen_id = null, version_origen = null where id = e.id;
    if e.herencia = 'hereda' then
      perform app._espacio_avisar(e.obra_id, e.id, null, 'prototipo_borrado',
        format('El prototipo ya no tiene el espacio «%s»: queda como espacio propio de la obra con todo lo asignado.', e.nombre));
    end if;
  end loop;
  return old;
end;
$$;
revoke all on function app._espacio_plantilla_borrada() from public;
drop trigger if exists trg_espacio_plantilla_borrada on espacio_prototipo;
create trigger trg_espacio_plantilla_borrada before delete on espacio_prototipo for each row execute function app._espacio_plantilla_borrada();
