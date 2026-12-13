-- ============================================================
-- ObraCtrl · 0187 · Escenario 5: prototipo nuevo o versión nueva a partir de lo medido en una obra (fase 4.3 del reordenamiento del Cuantificador, D-659 §3)
--
-- DECISIONES DEL USUARIO (2026-12-13)
--   · El escenario 5 parte de un prototipo: se crea una OBRA DE DISEÑO con árbol propio clonado de la VERSIÓN vigente del prototipo, con todas sus cantidades marcadas «heredadas».
--     Lo medido las sustituye cuando cada parte se acepta (fase 4.1); la cantidad heredada queda guardada para ver la diferencia (`actividad.cant_heredada`).
--   · El resultado es un PROTOTIPO NUEVO con nombre propio o una VERSIÓN NUEVA del prototipo de origen. El original no cambia: sus versiones ya publicadas son inmutables
--     y las casas ya asignadas se quedan en la que tomaron.
--   · El prototipo se PUBLICA solo cuando todas sus partes están autorizadas por Control de obra (lo exige el caso de uso; aquí vive la copia).
--   · Las cantidades de lo publicado salen de lo ACEPTADO (`actividad.cant_base`), no de lo que se esté midiendo después de aceptar.
--
-- QUÉ AGREGA
--   · `obra.forma_de_arranque` admite `prototipo_nuevo`.
--   · `actividad.cant_heredada`: lo que decía el prototipo cuando la obra de diseño nació (nulo en todas las demás obras).
--   · `diseno_de_prototipo`: una por obra de diseño: de qué prototipo y versión salió, a dónde va (prototipo nuevo o versión nueva) y, ya publicado, qué nació.
--   · `diseno_de_prototipo_nodo`: a qué nodo vivo del prototipo de origen corresponde cada nodo del árbol propio (para publicar una versión nueva sobre el mismo prototipo).
--   · `app.diseno_publicar(obra, nota)`: copia lo aceptado al prototipo destino (nodos, presupuesto base, espacios base y cotas por nivel) y publica la versión (security definer,
--     solo Control de obra).
--
-- EFECTO SOBRE LO QUE YA EXISTE: ninguno. Una obra que no es de diseño no tiene fila en `diseno_de_prototipo`; las demás tablas solo ganan una columna nula.
-- Aditiva y reversible; se puede volver a correr. Sin tocar catálogo, usuarios ni presupuestos de las obras.
-- ============================================================

-- 1 · La forma de arranque y la cantidad heredada ----------------------------------------------------------------------------------------------------------------
alter table obra drop constraint if exists ck_obra_forma_de_arranque;
alter table obra add constraint ck_obra_forma_de_arranque
  check (forma_de_arranque is null or forma_de_arranque in ('prototipo', 'catalogo_base', 'ingenieria', 'desde_cero', 'prototipo_nuevo'));

alter table actividad add column if not exists cant_heredada numeric(18,6);
comment on column actividad.cant_heredada is
  'Escenario 5 (0187): la cantidad que traía del prototipo cuando la obra de diseño nació; lo medido la sustituye al aceptar la parte. Nulo en las demás obras.';

-- 2 · La obra de diseño -----------------------------------------------------------------------------------------------------------------------------------------
create table if not exists diseno_de_prototipo (
  id                     uuid primary key default gen_random_uuid(),
  org_id                 uuid not null references organizacion(id) on delete cascade,
  obra_id                uuid not null references obra(id) on delete cascade,
  prototipo_origen_id    uuid references prototipo(id) on delete set null,
  version_origen_id      uuid references prototipo_version(id) on delete set null,
  destino                text not null,
  clave_nuevo            text,
  nombre_nuevo           text,
  estado                 text not null default 'en_diseno',
  prototipo_publicado_id uuid references prototipo(id) on delete set null,
  version_publicada_id   uuid references prototipo_version(id) on delete set null,
  publicado_en           timestamptz,
  publicado_por          uuid references usuario(id) on delete set null,
  autor_id               uuid references usuario(id) on delete set null,
  created_at             timestamptz not null default now(),
  updated_at             timestamptz not null default now(),
  constraint ux_diseno_de_prototipo_obra unique (obra_id),
  constraint ck_diseno_de_prototipo_destino check (destino in ('nuevo', 'version')),
  constraint ck_diseno_de_prototipo_estado check (estado in ('en_diseno', 'publicado')),
  constraint ck_diseno_de_prototipo_nuevo check (destino <> 'nuevo' or (clave_nuevo is not null and nombre_nuevo is not null)),
  constraint ck_diseno_de_prototipo_publicado check (estado <> 'publicado' or publicado_en is not null)
);
create index if not exists ix_diseno_de_prototipo_org on diseno_de_prototipo (org_id, estado);
select app.attach_touch('diseno_de_prototipo');
comment on table diseno_de_prototipo is
  'Escenario 5 (0187): una obra de diseño que parte de un prototipo y termina en un prototipo nuevo o en una versión nueva del mismo. Solo se escribe al crearla y al publicar (`app.diseno_publicar`).';
comment on column diseno_de_prototipo.destino is '`nuevo`: un prototipo con clave y nombre propios. `version`: una versión nueva del prototipo de origen (0187).';
comment on column diseno_de_prototipo.version_origen_id is 'La versión de prototipo de la que se clonó el árbol propio (la vigente al crear la obra) (0187).';

create table if not exists diseno_de_prototipo_nodo (
  nodo_id    uuid primary key references prototipo_nodo(id) on delete cascade,
  org_id     uuid not null references organizacion(id) on delete cascade,
  diseno_id  uuid not null references diseno_de_prototipo(id) on delete cascade,
  origen_id  uuid not null
);
create index if not exists ix_diseno_de_prototipo_nodo_diseno on diseno_de_prototipo_nodo (diseno_id);
comment on table diseno_de_prototipo_nodo is
  'A qué nodo vivo del prototipo de origen (`origen_id`, sin llave foránea: puede haberse borrado) corresponde cada nodo del árbol propio de una obra de diseño (0187).';

alter table diseno_de_prototipo enable row level security;
drop policy if exists diseno_de_prototipo_lectura on diseno_de_prototipo;
create policy diseno_de_prototipo_lectura on diseno_de_prototipo for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
drop policy if exists diseno_de_prototipo_alta on diseno_de_prototipo;
create policy diseno_de_prototipo_alta on diseno_de_prototipo
  for insert with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
grant select, insert on diseno_de_prototipo to authenticated, obractrl_api;
revoke update, delete, truncate on diseno_de_prototipo from authenticated, obractrl_api;

alter table diseno_de_prototipo_nodo enable row level security;
drop policy if exists diseno_de_prototipo_nodo_lectura on diseno_de_prototipo_nodo;
create policy diseno_de_prototipo_nodo_lectura on diseno_de_prototipo_nodo
  for select using (org_id = app.current_org_id() and exists (select 1 from diseno_de_prototipo d where d.id = diseno_id and app.obra_visible(d.obra_id)));
drop policy if exists diseno_de_prototipo_nodo_alta on diseno_de_prototipo_nodo;
create policy diseno_de_prototipo_nodo_alta on diseno_de_prototipo_nodo
  for insert with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from diseno_de_prototipo d where d.id = diseno_id and d.org_id = diseno_de_prototipo_nodo.org_id and app.obra_visible(d.obra_id))
  );
grant select, insert on diseno_de_prototipo_nodo to authenticated, obractrl_api;
revoke update, delete, truncate on diseno_de_prototipo_nodo from authenticated, obractrl_api;

-- 3 · Publicar: lo aceptado pasa al prototipo destino y nace la versión --------------------------------------------------------------------------------------------
-- Prototipo NUEVO: se crea el prototipo (no es de un solo uso) con el árbol, el presupuesto base, los espacios y las cotas de la obra de diseño, y se publica su versión 1.0.
-- Versión NUEVA: el prototipo de origen toma lo aceptado EN SU LUGAR (los nodos que ya tenía conservan su id: las casas y los programas base siguen ligados a ellos; solo cambian
-- su cantidad y su modo SOLO si la cantidad cambió: una versión cambia por cantidades; lo que el diseño agregó se inserta; nada se borra) y se publica la versión siguiente. Las versiones anteriores y las casas que las tomaron no cambian.
-- La cantidad de cada partida viene de quien llama (`p_cantidades`: `[{nodo, cantidad, modo}]`, lo aceptado según `aportes.cantidades_a_publicar`); la base solo la copia.
create or replace function app.diseno_publicar(p_obra uuid, p_nota text, p_cantidades jsonb)
returns jsonb
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  d record;
  o record;
  v_org uuid;
  v_dest uuid;
  v_version uuid;
  v_ultima record;
  v_base record;
  v_pres uuid;
  v_nuevos int := 0;
  v_cambiadas int := 0;
  v_espacios int := 0;
  v_niveles int := 0;
  e record;
  v_ep uuid;
begin
  select * into d from diseno_de_prototipo where obra_id = p_obra and org_id = app.current_org_id();
  if not found or not app.obra_visible(p_obra) then
    raise exception 'La obra no es un diseño de prototipo o está fuera de tu alcance.' using errcode = '42501';
  end if;
  if app.current_rol() <> 'control_obra' then
    raise exception 'Solo Control de obra publica un prototipo.' using errcode = '42501';
  end if;
  if d.estado = 'publicado' then
    raise exception 'Este diseño ya se publicó.' using errcode = '22023';
  end if;
  v_org := d.org_id;
  select id, prototipo_id into o from obra where id = p_obra;

  if to_regclass('pg_temp._dis_mapa') is null then
    create temp table _dis_mapa (diseno uuid primary key, destino uuid not null, es_nuevo boolean not null) on commit drop;
  end if;
  if to_regclass('pg_temp._dis_cant') is null then
    create temp table _dis_cant (nodo uuid primary key, cantidad numeric not null, modo modo_cantidad not null, precio numeric) on commit drop;
  end if;
  delete from _dis_mapa;
  delete from _dis_cant;

  -- Lo aceptado, tal como lo decide `domain.cuantificacion.aportes.cantidades_a_publicar` (la base no calcula cantidades: las copia). Una partida que el dominio no menciona
  -- conserva la suya. El precio es el de su actividad.
  insert into _dis_cant (nodo, cantidad, modo, precio)
  select n.id,
         coalesce((j.value ->> 'cantidad')::numeric, n.cantidad),
         coalesce((j.value ->> 'modo')::modo_cantidad, n.modo_cantidad),
         (select a.precio_unitario from actividad a where a.obra_id = p_obra and a.prototipo_nodo_id = n.id order by a.id limit 1)
    from prototipo_nodo n
    left join jsonb_array_elements(coalesce(p_cantidades, '[]'::jsonb)) j(value) on (j.value ->> 'nodo')::uuid = n.id
   where n.prototipo_id = o.prototipo_id;

  if d.destino = 'nuevo' then
    if exists (select 1 from prototipo p where p.org_id = v_org and p.clave = d.clave_nuevo) then
      raise exception 'Ya existe un prototipo con la clave «%»: elige otra.', d.clave_nuevo using errcode = '22023';
    end if;
    select proyecto_id, m2, niveles, recamaras, plantas into v_base from prototipo where id = o.prototipo_id;
    insert into prototipo (org_id, proyecto_id, clave, nombre, m2, niveles, recamaras, plantas, de_una_obra)
    values (v_org, v_base.proyecto_id, d.clave_nuevo, d.nombre_nuevo, v_base.m2, v_base.niveles, v_base.recamaras, v_base.plantas, false)
    returning id into v_dest;

    insert into _dis_mapa (diseno, destino, es_nuevo) select n.id, gen_random_uuid(), true from prototipo_nodo n where n.prototipo_id = o.prototipo_id;
    insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, nivel_id, etapa_id, orden, cantidad, ponderacion, modo_cantidad,
                                ensamble_id, ensamble_factor, ocurrencia, wbs, nivel_erp, datos_catalogo)
    select m.destino, v_org, v_dest, mp.destino, n.tipo, n.nombre, n.clave, n.concepto_id, n.nivel_id, n.etapa_id, n.orden, c.cantidad, n.ponderacion, c.modo,
           n.ensamble_id, n.ensamble_factor, n.ocurrencia, n.wbs, n.nivel_erp, n.datos_catalogo
      from prototipo_nodo n
      join _dis_mapa m on m.diseno = n.id
      join _dis_cant c on c.nodo = n.id
      left join _dis_mapa mp on mp.diseno = n.parent_id
     where n.prototipo_id = o.prototipo_id;
    get diagnostics v_nuevos = row_count;

    -- El presupuesto base del prototipo nuevo: las partidas con lo aceptado, a los precios que traía el árbol propio.
    insert into presupuesto (org_id, prototipo_id, version, vigente, origen, monto_total, estado, nota)
    values (v_org, v_dest, 1, true, 'clon', 0, 'confirmada', 'Publicado desde la obra de diseño')
    returning id into v_pres;
    insert into partida_presupuesto (org_id, presupuesto_id, concepto_id, prototipo_nodo_id, cantidad, precio_unitario, importe, orden)
    select v_org, v_pres, n.concepto_id, m.destino, c.cantidad, coalesce(c.precio, pp.precio_unitario, 0), round(c.cantidad * coalesce(c.precio, pp.precio_unitario, 0), 2), n.orden
      from prototipo_nodo n
      join _dis_mapa m on m.diseno = n.id
      join _dis_cant c on c.nodo = n.id
      left join lateral (
        select x.precio_unitario from partida_presupuesto x join presupuesto p on p.id = x.presupuesto_id and p.vigente where x.prototipo_nodo_id = n.id limit 1
      ) pp on true
     where n.prototipo_id = o.prototipo_id and n.tipo = 'concepto';
    update presupuesto set monto_total = coalesce((select sum(importe) from partida_presupuesto where presupuesto_id = v_pres), 0) where id = v_pres;
  else
    v_dest := d.prototipo_origen_id;
    if v_dest is null or not exists (select 1 from prototipo p where p.id = v_dest and not p.de_una_obra) then
      raise exception 'El prototipo de origen ya no existe: publica este diseño como un prototipo nuevo.' using errcode = '22023';
    end if;
    -- Los nodos que ya existían en el prototipo conservan su id; los que el diseño agregó nacen con id nuevo.
    insert into _dis_mapa (diseno, destino, es_nuevo)
    select n.id, coalesce(x.origen_id, gen_random_uuid()), x.origen_id is null
      from prototipo_nodo n
      left join (
        select dn.nodo_id, dn.origen_id from diseno_de_prototipo_nodo dn
         where dn.diseno_id = d.id and exists (select 1 from prototipo_nodo v where v.id = dn.origen_id and v.prototipo_id = v_dest)
      ) x on x.nodo_id = n.id
     where n.prototipo_id = o.prototipo_id;

    update prototipo_nodo v
       set cantidad = c.cantidad, modo_cantidad = c.modo
      from _dis_mapa m join _dis_cant c on c.nodo = m.diseno
     where not m.es_nuevo and v.id = m.destino and v.tipo = 'concepto' and v.cantidad is distinct from c.cantidad;
    get diagnostics v_cambiadas = row_count;

    insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, nivel_id, etapa_id, orden, cantidad, ponderacion, modo_cantidad,
                                ensamble_id, ensamble_factor, ocurrencia, wbs, nivel_erp, datos_catalogo)
    select m.destino, v_org, v_dest, mp.destino, n.tipo, n.nombre, n.clave, n.concepto_id, n.nivel_id, n.etapa_id, n.orden, c.cantidad, n.ponderacion, c.modo,
           n.ensamble_id, n.ensamble_factor, n.ocurrencia, n.wbs, n.nivel_erp, n.datos_catalogo
      from prototipo_nodo n
      join _dis_mapa m on m.diseno = n.id and m.es_nuevo
      join _dis_cant c on c.nodo = n.id
      left join _dis_mapa mp on mp.diseno = n.parent_id
     where n.prototipo_id = o.prototipo_id;
    get diagnostics v_nuevos = row_count;

    -- El presupuesto base vigente del prototipo sigue a sus nodos.
    select id into v_pres from presupuesto where prototipo_id = v_dest and vigente;
    if v_pres is not null then
      update partida_presupuesto p
         set cantidad = c.cantidad, importe = round(c.cantidad * p.precio_unitario, 2)
        from _dis_mapa m join _dis_cant c on c.nodo = m.diseno
       where not m.es_nuevo and p.presupuesto_id = v_pres and p.prototipo_nodo_id = m.destino and p.cantidad is distinct from c.cantidad;
      insert into partida_presupuesto (org_id, presupuesto_id, concepto_id, prototipo_nodo_id, cantidad, precio_unitario, importe, orden)
      select v_org, v_pres, n.concepto_id, m.destino, c.cantidad, coalesce(c.precio, 0), round(c.cantidad * coalesce(c.precio, 0), 2), n.orden
        from prototipo_nodo n
        join _dis_mapa m on m.diseno = n.id and m.es_nuevo
        join _dis_cant c on c.nodo = n.id
       where n.prototipo_id = o.prototipo_id and n.tipo = 'concepto';
      update presupuesto set monto_total = coalesce((select sum(importe) from partida_presupuesto where presupuesto_id = v_pres), 0) where id = v_pres;
    end if;
  end if;

  -- Los espacios base: los de la obra de diseño. En un prototipo nuevo nacen todos; en una versión nueva los que la obra heredó se actualizan (su contador sube si cambiaron),
  -- los propios se agregan y los que el diseño no menciona se dejan como estaban.
  create temp table if not exists _dis_espacio (espacio uuid primary key, plantilla uuid not null) on commit drop;
  delete from _dis_espacio;
  for e in select * from espacio where obra_id = p_obra order by orden, id loop
    v_ep := null;
    if d.destino = 'version' then
      select id into v_ep from espacio_prototipo where prototipo_id = v_dest and (id = e.origen_id or lower(btrim(nombre)) = lower(btrim(e.nombre))) order by (id = e.origen_id) desc limit 1;
    end if;
    if v_ep is null then
      insert into espacio_prototipo (org_id, prototipo_id, nombre, tipo, nivel_id, area_m2, orden, version, autor_id)
      values (v_org, v_dest, e.nombre, e.tipo, e.nivel_id, e.area_m2, e.orden, 1, app.current_usuario_id())
      returning id into v_ep;
    else
      update espacio_prototipo set nombre = e.nombre, tipo = e.tipo, nivel_id = e.nivel_id, area_m2 = e.area_m2, orden = e.orden, version = version + 1
       where id = v_ep and (nombre is distinct from e.nombre or tipo is distinct from e.tipo or nivel_id is distinct from e.nivel_id or area_m2 is distinct from e.area_m2);
      delete from espacio_prototipo_nodo where espacio_prototipo_id = v_ep;
    end if;
    insert into _dis_espacio (espacio, plantilla) values (e.id, v_ep) on conflict do nothing;
    v_espacios := v_espacios + 1;
  end loop;
  -- Las ramas, ya con todos los espacios puestos (un nodo solo cuelga de un espacio: lo que cambió de espacio en el diseño se mueve).
  delete from espacio_prototipo_nodo x
   using _dis_mapa m
   where x.prototipo_id = v_dest and x.prototipo_nodo_id = m.destino
     and exists (select 1 from espacio_nodo en where en.obra_id = p_obra and en.prototipo_nodo_id = m.diseno);
  insert into espacio_prototipo_nodo (org_id, prototipo_id, espacio_prototipo_id, prototipo_nodo_id)
  select v_org, v_dest, de.plantilla, m.destino
    from espacio_nodo en
    join _dis_espacio de on de.espacio = en.espacio_id
    join _dis_mapa m on m.diseno = en.prototipo_nodo_id
   where en.obra_id = p_obra
  on conflict do nothing;

  -- Las cotas por nivel de la obra de diseño.
  insert into prototipo_nivel (org_id, prototipo_id, nivel_id, tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m, autor_id)
  select v_org, v_dest, n.nivel_id, n.tipo, n.cota_piso_m, n.altura_entrepiso_m, n.espesor_losa_m, app.current_usuario_id()
    from nivel_de_obra n where n.obra_id = p_obra
  on conflict on constraint ux_prototipo_nivel_nivel
  do update set tipo = excluded.tipo, cota_piso_m = excluded.cota_piso_m, altura_entrepiso_m = excluded.altura_entrepiso_m, espesor_losa_m = excluded.espesor_losa_m;
  get diagnostics v_niveles = row_count;

  -- La versión. En una versión nueva se rechaza si lo aceptado no cambió nada respecto de la última.
  if d.destino = 'version' then
    select id, etiqueta, huella into v_ultima from prototipo_version where prototipo_id = v_dest order by numero desc limit 1;
    if found and v_ultima.huella = app._prototipo_huella(v_dest, null) then
      raise exception 'Lo aceptado no cambia nada respecto de la versión %: no hay nada nuevo que publicar.', v_ultima.etiqueta using errcode = '22023';
    end if;
  end if;
  v_version := app._prototipo_tomar_version(v_dest, coalesce(nullif(btrim(coalesce(p_nota, '')), ''), 'Publicada desde la obra de diseño.'), app.current_usuario_id());

  update diseno_de_prototipo
     set estado = 'publicado', prototipo_publicado_id = v_dest, version_publicada_id = v_version, publicado_en = now(), publicado_por = app.current_usuario_id()
   where id = d.id;

  return (
    select jsonb_build_object('prototipo_id', v_dest, 'version_id', v.id, 'numero', v.numero, 'etiqueta', v.etiqueta, 'destino', d.destino,
                              'nodos_nuevos', v_nuevos, 'partidas_con_otra_cantidad', v_cambiadas, 'espacios', v_espacios, 'niveles', v_niveles)
      from prototipo_version v where v.id = v_version
  );
end;
$$;
revoke all on function app.diseno_publicar(uuid, text, jsonb) from public;
grant execute on function app.diseno_publicar(uuid, text, jsonb) to authenticated, obractrl_api;
