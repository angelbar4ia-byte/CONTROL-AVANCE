-- ============================================================
-- ObraCtrl · 0195 · Escenario 5: el prototipo NUEVO se publica con SOLO lo aceptado (pendiente menor de la fase 4.3, D-659 §3 y §4)
--
-- DECISIÓN DEL USUARIO (2026-12-13): al publicar un prototipo nuevo desde una obra de diseño, el presupuesto v1 (y el árbol) se copia con lo aceptado, no con el presupuesto base
-- completo: coherente con la aceptación por parte, lo no autorizado no pasa al prototipo. «Aceptada» = la parte de la partida se aceptó al enviarla a presupuesto (4.1:
-- `parte_aceptacion`); lo decide `domain.cuantificacion.aportes.partidas_aceptadas` y llega en `p_cantidades[].aceptada`. La base solo deja fuera lo que no lo esté.
-- Una VERSIÓN nueva no cambia. Solo redefine `app.diseno_publicar` (sin tablas ni datos). Reversible: el `down` restaura la de 0187.
-- ============================================================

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
    create temp table _dis_cant (nodo uuid primary key, cantidad numeric not null, modo modo_cantidad not null, precio numeric, aceptada boolean not null default false) on commit drop;
  end if;
  delete from _dis_mapa;
  delete from _dis_cant;

  -- Lo aceptado, tal como lo decide `domain.cuantificacion.aportes.cantidades_a_publicar` (la base no calcula cantidades: las copia). Una partida que el dominio no menciona
  -- conserva la suya. El precio es el de su actividad.
  insert into _dis_cant (nodo, cantidad, modo, precio, aceptada)
  select n.id,
         coalesce((j.value ->> 'cantidad')::numeric, n.cantidad),
         coalesce((j.value ->> 'modo')::modo_cantidad, n.modo_cantidad),
         (select a.precio_unitario from actividad a where a.obra_id = p_obra and a.prototipo_nodo_id = n.id order by a.id limit 1),
         coalesce((j.value ->> 'aceptada')::boolean, false)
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
    -- Solo pasa lo ACEPTADO: una partida cuya parte no se aceptó al enviarla a presupuesto (4.1), o que la obra no tiene, no llega al prototipo nuevo ni a su presupuesto v1.
    -- Quién está aceptada lo decide `aportes.partidas_aceptadas`; aquí solo se deja fuera. (Una versión nueva no cambia: el prototipo de origen ya tiene sus partidas.)
    delete from _dis_mapa m using prototipo_nodo n, _dis_cant c
     where n.id = m.diseno and c.nodo = n.id and n.tipo = 'concepto' and not c.aceptada;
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
