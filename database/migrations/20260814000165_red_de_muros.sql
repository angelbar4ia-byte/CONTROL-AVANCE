-- ============================================================
-- ObraCtrl · 0165 · Red de muros por nodos (fase 2.1 del reordenamiento del Cuantificador, D-659 §6, §11 y §13)
--
-- Hasta hoy un muro era un trazo de varios vértices y lo único que unía un muro con otro era `trazo_union` (una fila por extremo, capturada a mano). Aquí nace la RED:
--   · `muro_nodo`  : un punto de la hoja (y de su versión de plano) que comparten los tramos que llegan a él. Las esquinas, las T y los cruces SON nodos.
--   · `muro_tramo` : la extensión 1:1 de un `trazo` que es un muro de DOS vértices: dice cuál es su nodo inicial y cuál el final y cuánto recorta en cada extremo
--                    (`recorte_ini_m`, `recorte_fin_m`). Su id es el del trazo, así que todo lo que hoy cuelga de `trazo_id` (enlaces, vanos, plantilla, espacio,
--                    revestimientos, tomas) sigue funcionando sin cambios, y lo que venga después (castillos 2.2, vanos 2.3, recintos 2.4, cimentación 2.5) cuelga de él.
--
-- Cómo se mide (decisión del usuario, 2026-12-07): a ejes, de nodo a nodo; en una esquina o cruce el volumen de la intersección se cuenta UNA vez: el muro que pasa se
-- mide completo y el que llega recorta medio grosor del que pasa (quién pasa lo decide el dominio, `red_de_muros.py`, y deja el resultado en `recorte_*_m`).
--
-- `app.cantidad_conversion` se reescribe UNA vez (la última versión es la 0162): lo único que cambia es que el recorte del muro suma el de su tramo (`muro_tramo`).
-- Un trazo que no es tramo calcula EXACTAMENTE lo mismo que antes (la prueba de cantidades de referencia lo comprueba). El mismo recorte entra en la medida de los enlaces
-- sin conversión (la fórmula `medida_valor` del adaptador).
--
-- Los datos actuales son de ejemplo: los muros existentes de varios vértices NO se migran solos (partirlos arrastraría vanos, enlaces y revestimientos de un trazo a
-- varios); siguen como «muro legado» y se rehacen con «Trazar muro». Los de dos vértices se pueden adoptar a la red con una acción explícita de la API.
--
-- Lo escribe cualquiera que pueda trazar en la obra (igual que `trazo`). Aditiva y reversible. No toca catálogo, prototipos ni usuarios.
-- ============================================================

create table if not exists muro_nodo (
  id            uuid primary key default gen_random_uuid(),
  org_id        uuid not null references organizacion(id) on delete cascade,
  plano_id      uuid not null references plano(id) on delete cascade,
  version_plano integer not null check (version_plano > 0),
  geometria     geometry(Point) not null,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index if not exists ix_muro_nodo_plano on muro_nodo (org_id, plano_id, version_plano);
create index if not exists ix_muro_nodo_geometria on muro_nodo using gist (geometria);
select app.attach_touch('muro_nodo');
comment on table muro_nodo is
  'Un nodo de la red de muros de una hoja: lo comparten los tramos que llegan a él; las esquinas, T y cruces salen de él (0165).';

create table if not exists muro_tramo (
  trazo_id      uuid primary key references trazo(id) on delete cascade,
  org_id        uuid not null references organizacion(id) on delete cascade,
  plano_id      uuid not null references plano(id) on delete cascade,
  nodo_ini_id   uuid not null references muro_nodo(id) on delete restrict,
  nodo_fin_id   uuid not null references muro_nodo(id) on delete restrict,
  recorte_ini_m numeric(8,4) not null default 0,
  recorte_fin_m numeric(8,4) not null default 0,
  orden         bigint generated always as identity,
  created_at    timestamptz not null default now(),
  constraint ck_muro_tramo_nodos_distintos check (nodo_ini_id <> nodo_fin_id),
  constraint ck_muro_tramo_recortes check (recorte_ini_m >= 0 and recorte_fin_m >= 0),
  constraint ux_muro_tramo_orden unique (orden)
);
-- Dos tramos entre los mismos dos nodos (en cualquier sentido) se contarían dos veces.
create unique index if not exists ux_muro_tramo_par_de_nodos on muro_tramo (least(nodo_ini_id, nodo_fin_id), greatest(nodo_ini_id, nodo_fin_id));
create index if not exists ix_muro_tramo_plano on muro_tramo (org_id, plano_id);
create index if not exists ix_muro_tramo_nodo_ini on muro_tramo (nodo_ini_id);
create index if not exists ix_muro_tramo_nodo_fin on muro_tramo (nodo_fin_id);
comment on table muro_tramo is
  'Un muro de dos vértices con sus nodos (0165): `trazo_id` es el id estable del tramo; `recorte_*_m` es lo que recorta en cada extremo (medio grosor del muro que pasa).';
comment on column muro_tramo.orden is 'Número de trazo, creciente: desempata quién pasa en un nodo cuando el grosor es igual.';

-- Coherencia: el trazo de un tramo es una línea de dos puntos, con grosor, que empieza en su nodo inicial y termina en el final. Se revisa al CERRAR la transacción
-- (mover un nodo cambia primero uno y luego el otro), con la misma comparación exacta en los dos lados.
create or replace function app.muro_tramo_es_coherente(p_trazo uuid) returns boolean
language sql stable as $$
  select not exists (select 1 from muro_tramo mt where mt.trazo_id = p_trazo)
      or exists (
        select 1
          from muro_tramo mt
          join trazo t on t.id = mt.trazo_id
          join muro_nodo a on a.id = mt.nodo_ini_id
          join muro_nodo b on b.id = mt.nodo_fin_id
         where mt.trazo_id = p_trazo
           and t.hueco_de is null and t.grosor_m is not null
           and GeometryType(t.geometria) = 'LINESTRING' and ST_NPoints(t.geometria) = 2
           and a.plano_id = t.plano_id and b.plano_id = t.plano_id
           and a.version_plano = t.version_plano and b.version_plano = t.version_plano
           and ST_Equals(ST_StartPoint(t.geometria), a.geometria)
           and ST_Equals(ST_EndPoint(t.geometria), b.geometria));
$$;

create or replace function app.muro_tramo_validar() returns trigger
language plpgsql as $$
declare
  v_trazos uuid[];
begin
  if tg_table_name = 'muro_tramo' then
    v_trazos := array[new.trazo_id];
  elsif tg_table_name = 'muro_nodo' then
    select coalesce(array_agg(trazo_id), '{}') into v_trazos from muro_tramo where nodo_ini_id = new.id or nodo_fin_id = new.id;
  else
    v_trazos := array[new.id];
  end if;
  if exists (select 1 from unnest(v_trazos) x where not app.muro_tramo_es_coherente(x)) then
    raise exception 'La red de muros quedó incoherente: un tramo debe ser una línea de dos vértices con grosor que va de su nodo inicial a su nodo final (mueve el nodo, no el tramo).'
      using errcode = '23514';
  end if;
  return null;
end;
$$;
drop trigger if exists muro_tramo_coherente on muro_tramo;
create constraint trigger muro_tramo_coherente after insert or update on muro_tramo
  deferrable initially deferred for each row execute function app.muro_tramo_validar();
drop trigger if exists muro_nodo_coherente on muro_nodo;
create constraint trigger muro_nodo_coherente after update of geometria on muro_nodo
  deferrable initially deferred for each row execute function app.muro_tramo_validar();
drop trigger if exists trazo_de_tramo_coherente on trazo;
create constraint trigger trazo_de_tramo_coherente after update of geometria, grosor_m on trazo
  deferrable initially deferred for each row execute function app.muro_tramo_validar();

-- RLS: como `trazo`: dentro de la organización y de las obras que el rol ve.
alter table muro_nodo enable row level security;
drop policy if exists muro_nodo_scope on muro_nodo;
create policy muro_nodo_scope on muro_nodo
  for all
  using (org_id = app.current_org_id() and exists (select 1 from plano p where p.id = muro_nodo.plano_id and app.obra_visible(p.obra_id)))
  with check (org_id = app.current_org_id() and exists (select 1 from plano p where p.id = muro_nodo.plano_id and app.obra_visible(p.obra_id)));
alter table muro_tramo enable row level security;
drop policy if exists muro_tramo_scope on muro_tramo;
create policy muro_tramo_scope on muro_tramo
  for all
  using (org_id = app.current_org_id() and exists (select 1 from plano p where p.id = muro_tramo.plano_id and app.obra_visible(p.obra_id)))
  with check (org_id = app.current_org_id() and exists (select 1 from plano p where p.id = muro_tramo.plano_id and app.obra_visible(p.obra_id)));
grant select, insert, update, delete on muro_nodo, muro_tramo to authenticated, obractrl_api;

create or replace function app.cantidad_conversion(p_trazo uuid, p_conv jsonb)
returns jsonb
language plpgsql
stable
as $$
declare
  g          geometry;
  esc        numeric;
  pend       numeric;
  gro        numeric;
  fm         jsonb;
  huecos     int := 0;
  tipo       text;
  modo       text := coalesce(p_conv->>'modo', '');
  lm         numeric := 0;   -- largo del eje (m)
  recorte    numeric := 0;   -- lo que pierden las uniones (m)
  lutil      numeric := 0;
  fi         numeric;        -- largo de la cara «interior» (m)
  fe         numeric;        -- largo de la cara «exterior» (m)
  fizq       numeric;
  fder       numeric;
  area       numeric := 0;
  perim      numeric := 0;
  alt        numeric := coalesce(nullif(p_conv->>'alt', '')::numeric, 2.6);
  alt_ef     numeric;
  hay_partes boolean := coalesce(jsonb_array_length(p_conv->'partes'), 0) > 0;
  mide       text := coalesce(p_conv->>'mide', 'cara2');
  lado       text := coalesce(p_conv->>'lado', 'der');
  cara       text := coalesce(p_conv->>'cara', 'int');
  gro_c      numeric;
  esp        numeric := coalesce(nullif(p_conv->>'esp', '')::numeric, 0.12);
  descuento  numeric := coalesce(nullif(p_conv->>'desc', '')::numeric, 0);
  pw         numeric := coalesce(nullif(p_conv->>'pw', '')::numeric, 0.6);
  ph         numeric := coalesce(nullif(p_conv->>'ph', '')::numeric, 0.6);
  merma      numeric := coalesce(nullif(p_conv->>'merma', '')::numeric, 5);
  sep        numeric := coalesce(nullif(p_conv->>'sep', '')::numeric, 2.5);
  d_area     numeric := 0;   -- m² de vanos, por cara
  d_ml       numeric := 0;   -- metros de vanos que llegan al piso
  n_caras    int := 1;
  base       numeric := 0;
  valor      numeric := 0;
  unidad     text := 'pza';
  tiene_vano boolean := to_regclass('public.vano') is not null;
  tiene_union boolean := to_regclass('public.trazo_union') is not null;
  v          record;
  q          record;
  ocupa      numeric;
  off_d      numeric;
  hay_tramos boolean := coalesce(jsonb_array_length(p_conv->'tramos'), 0) > 0;
  tramos_hecho boolean := false;
  tr         record;
  lm0        numeric;
  frac       numeric;
  alt_t      numeric;
  base_t     numeric;
  d_t        numeric;
  alt_acum   numeric := 0;
  pos_c      numeric;
  cast_m2    numeric := 0;   -- m² por cara que restan los castillos estimados de la plantilla confinada (0154)
begin
  select app.geometria_efectiva(t.id, t.geometria), coalesce(pl.escala_m_por_unidad, 1),
         coalesce(t.pendiente_pct, 0), t.grosor_m, t.forma, coalesce(t.muro_castillos_m2, 0)
    into g, esc, pend, gro, fm, cast_m2
    from trazo t join plano pl on pl.id = t.plano_id
   where t.id = p_trazo;
  if g is null then
    return jsonb_build_object('valor', 0, 'unidad', 'pza', 'tipo', 'sin_trazo');
  end if;

  tipo := case ST_GeometryType(g)
            when 'ST_Point' then 'punto'
            when 'ST_LineString' then case when gro is not null then 'muro' else 'linea' end
            when 'ST_MultiLineString' then 'linea'
            else case when fm is not null then 'forma' else 'area' end end;

  -- Altura que suma: la única, o la de las partes que suman.
  if hay_partes then
    select coalesce(sum(greatest((x->>'hasta_m')::numeric - (x->>'desde_m')::numeric, 0))
                    filter (where coalesce((x->>'suma')::boolean, true)), 0)
      into alt_ef from jsonb_array_elements(p_conv->'partes') x;
  else
    alt_ef := alt;
  end if;

  if tipo in ('muro', 'linea') then
    lm := ST_Length(g) * esc * sqrt(1 + power(pend / 100.0, 2));
    if tiene_union then
      select coalesce(sum(case u.op when 'union' then coalesce(o.grosor_m, 0) / 2.0
                                    when 'empalme' then ST_Length(ST_Intersection(ST_GeometryN(g, 1), o.geometria)) * esc
                                    else 0 end), 0)
        into recorte
        from trazo_union u join trazo o on o.id = u.con_trazo_id where u.trazo_id = p_trazo;
    end if;
    -- La RED DE MUROS (0165): un tramo de dos vértices recorta, en cada extremo, lo que dice su nodo (`muro_tramo.recorte_*_m`: medio grosor del muro que pasa).
    -- Un tramo de la red no trae `trazo_union`, así que las dos fuentes nunca se suman sobre el mismo muro.
    recorte := recorte + coalesce((select mt.recorte_ini_m + mt.recorte_fin_m from muro_tramo mt where mt.trazo_id = p_trazo), 0);
    lutil := greatest(lm - recorte, 0);
    -- Largo de cada cara: el eje desplazado medio grosor, con las esquinas en inglete. La «izquierda» es la que se ve
    -- a la izquierda del sentido en que se dibujó (coordenadas de pantalla: y hacia abajo).
    gro_c := coalesce(nullif(p_conv->>'gro', '')::numeric, gro, 0.15);
    off_d := (coalesce(gro, gro_c) / 2.0) / esc;
    fizq := lutil; fder := lutil;
    if ST_GeometryType(g) = 'ST_LineString' and off_d > 0 then
      begin
        fizq := greatest(ST_Length(ST_OffsetCurve(g, -off_d, 'join=mitre mitre_limit=5')) * esc * sqrt(1 + power(pend / 100.0, 2)) - recorte, 0);
        fder := greatest(ST_Length(ST_OffsetCurve(g,  off_d, 'join=mitre mitre_limit=5')) * esc * sqrt(1 + power(pend / 100.0, 2)) - recorte, 0);
      exception when others then
        fizq := lutil; fder := lutil;
      end;
    end if;
    fi := case when lado = 'izq' then fizq else fder end;
    fe := case when lado = 'izq' then fder else fizq end;
  elsif tipo in ('area', 'forma') then
    area := ST_Area(g) * power(esc, 2);
    perim := ST_Perimeter(g) * esc;
  end if;
  select count(*) into huecos from trazo h where h.hueco_de = p_trazo;

  -- Vanos: lo que descuentan (m² por cara y metros de los que llegan al piso).
  if tiene_vano then
    for v in select ancho_m, alto_m, antepecho_m, piezas, llega_al_piso from vano where trazo_id = p_trazo loop
      if hay_partes then
        ocupa := 0;
        for q in select (x->>'desde_m')::numeric as d, (x->>'hasta_m')::numeric as h
                   from jsonb_array_elements(p_conv->'partes') x
                  where coalesce((x->>'suma')::boolean, true) loop
          ocupa := ocupa + greatest(0, least(v.antepecho_m + v.alto_m, q.h) - greatest(v.antepecho_m, q.d));
        end loop;
      else
        ocupa := v.alto_m;
      end if;
      d_area := d_area + v.ancho_m * ocupa * v.piezas;
      if v.llega_al_piso then d_ml := d_ml + v.ancho_m * v.piezas; end if;
    end loop;
  end if;

  -- Los castillos ESTIMADOS de la plantilla confinada restan de la mampostería como un vano más (0154): `trazo.muro_castillos_m2` es lo que ocupan por
  -- cara (ancho × alto × piezas) y lo mantiene la aplicación. Solo en las conversiones de área y de volumen de un muro; un trazo sin plantilla confinada trae 0
  -- y calcula exactamente lo mismo que antes.
  if tipo in ('muro', 'linea') and modo in ('area', 'vol') and not (hay_tramos) then
    d_area := d_area + cast_m2;
  end if;

  -- Tramos lógicos (0138): el muro se reparte a lo largo de su eje en tramos, cada uno con su altura (o sus partes de altura que
  -- suman); cada vano cae en el tramo donde está su centro (`posicion_m`) y las cantidades se suman por tramo. Sin `tramos`, nada cambia.
  if hay_tramos and tipo in ('muro', 'linea') and modo in ('area', 'vol') then
    lm0 := ST_Length(g) * esc;
    n_caras := case when mide in ('eje', 'cara1') then 1 else 2 end;
    d_area := 0; base := 0;
    for tr in select x as j, (x->>'desde_m')::numeric as d, (x->>'hasta_m')::numeric as h
                from jsonb_array_elements(p_conv->'tramos') x loop
      frac := case when lm0 > 0 then greatest(tr.h - tr.d, 0) / lm0 else 0 end;
      if coalesce(jsonb_array_length(tr.j->'partes'), 0) > 0 then
        select coalesce(sum(greatest((x->>'hasta_m')::numeric - (x->>'desde_m')::numeric, 0))
                        filter (where coalesce((x->>'suma')::boolean, true)), 0)
          into alt_t from jsonb_array_elements(tr.j->'partes') x;
      else
        alt_t := coalesce(nullif(tr.j->>'alt', '')::numeric, alt);
        -- Muro bajo una losa inclinada (0162): `alt` es la altura al inicio del tramo y `alt_fin` la del final; el área es la de un trapecio (largo × altura media).
        if nullif(tr.j->>'alt_fin', '') is not null then
          alt_t := (alt_t + (tr.j->>'alt_fin')::numeric) / 2.0;
        end if;
      end if;
      base_t := case mide when 'eje' then lutil * frac
                          when 'cara1' then (case when cara = 'ext' then fe else fi end) * frac
                          else (fi + fe) * frac end;
      d_t := cast_m2 * frac;
      if tiene_vano then
        for v in select ancho_m, alto_m, antepecho_m, piezas, posicion_m from vano where trazo_id = p_trazo loop
          pos_c := least(greatest(coalesce(v.posicion_m, 0), 0), greatest(lm0 - 0.000001, 0));
          if pos_c >= tr.d - 0.000001 and pos_c < tr.h - 0.000001 then
            if coalesce(jsonb_array_length(tr.j->'partes'), 0) > 0 then
              ocupa := 0;
              for q in select (x->>'desde_m')::numeric as d, (x->>'hasta_m')::numeric as h
                         from jsonb_array_elements(tr.j->'partes') x
                        where coalesce((x->>'suma')::boolean, true) loop
                ocupa := ocupa + greatest(0, least(v.antepecho_m + v.alto_m, q.h) - greatest(v.antepecho_m, q.d));
              end loop;
            else
              ocupa := v.alto_m;
            end if;
            d_t := d_t + v.ancho_m * ocupa * v.piezas;
          end if;
        end loop;
      end if;
      if modo = 'area' then
        valor := valor + greatest(base_t * alt_t - d_t * n_caras, 0);
      else
        valor := valor + greatest(lutil * frac * alt_t - d_t, 0) * gro_c;
      end if;
      base := base + base_t; alt_acum := alt_acum + base_t * alt_t; d_area := d_area + d_t;
    end loop;
    alt_ef := case when base > 0 then alt_acum / base else alt end;
    unidad := case when modo = 'area' then 'm²' else 'm³' end;
    tramos_hecho := true;
  end if;

  if tipo in ('muro', 'linea') then
    if tramos_hecho then
      null;
    elsif modo = 'largo' then
      valor := greatest(lutil - d_ml, 0); unidad := 'ml';
    elsif modo = 'area' then
      if mide = 'eje' then base := lutil; n_caras := 1;
      elsif mide = 'cara1' then base := case when cara = 'ext' then fe else fi end; n_caras := 1;
      else base := fi + fe; n_caras := 2; end if;
      valor := greatest(base * alt_ef - d_area * n_caras, 0); unidad := 'm²';
    elsif modo = 'vol' then
      valor := greatest(lutil * alt_ef - d_area, 0) * gro_c; unidad := 'm³';
    else
      valor := case when sep > 0 then ceil(greatest(lutil - d_ml, 0) / sep) + 1 else 0 end; unidad := 'pza';
    end if;
  elsif tipo = 'area' then
    if modo = 'area' then valor := greatest(area - d_area, 0); unidad := 'm²';
    elsif modo = 'vol' then valor := greatest((area - d_area) * esp - descuento, 0); unidad := 'm³';
    elsif modo = 'pza' then
      valor := case when pw * ph > 0 then ceil(greatest(area - d_area, 0) / (pw * ph) * (1 + merma / 100.0)) else 0 end;
      unidad := 'pza';
    else
      if alt > 0 then valor := greatest(perim * alt - d_area, 0); unidad := 'm²';
      else valor := greatest(perim - d_ml, 0); unidad := 'ml'; end if;
    end if;
  elsif tipo = 'forma' then
    if modo = 'area' then valor := area; unidad := 'm²';
    elsif modo = 'vol' then valor := area * alt; unidad := 'm³';
    else valor := 1; unidad := 'pza'; end if;
  else
    valor := 1; unidad := 'pza';
  end if;

  return jsonb_build_object(
    'valor', round(valor, 6), 'unidad', unidad, 'tipo', tipo, 'modo', modo,
    'largo', round(lutil, 6), 'cara_interior', round(coalesce(fi, 0), 6), 'cara_exterior', round(coalesce(fe, 0), 6),
    'base', round(base, 6), 'n_caras', n_caras, 'altura', round(coalesce(alt_ef, 0), 6),
    'area', round(area, 6), 'perimetro', round(perim, 6),
    'vanos_m2', round(d_area, 6), 'vanos_ml', round(d_ml, 6),
    'huecos', huecos, 'pendiente_pct', pend
  );
end;
$$;
