-- ============================================================
-- ObraCtrl · 0185 · Versiones de prototipo por cantidades; la obra guarda de qué versión salió (fase 4.2 del reordenamiento del Cuantificador, D-659)
--
-- DECISIONES DEL USUARIO (2026-12-13)
--   · La versión de prototipo es una COPIA COMPLETA e INMUTABLE de las cantidades (no diferencias): árbol de nodos con sus cantidades, espacios base con sus ramas y cotas de nivel.
--   · La obra guarda de qué versión salió (`obra.prototipo_version_id`).
--   · Una casa ya asignada QUEDA en la versión que tomó y NO hereda los cambios posteriores del prototipo (espacios incluidos) salvo que se actualice A MANO.
--   · Las cotas de nivel (piso, entrepiso, espesor de losa) también viven en el prototipo: las casas las toman de la versión.
--   · Las cantidades cambian por versión; los precios tienen su propio eje (la versión del catálogo): aquí solo viajan cantidades.
--
-- TABLAS NUEVAS
--   · `prototipo_version`            : una versión (numero 1, 2…; etiqueta «1.0», «1.1»…), con la `huella` del contenido (para no publicar dos veces lo mismo).
--   · `prototipo_version_nodo`       : copia de TODAS las columnas de `prototipo_nodo` en ese momento (`nodo_origen_id` recuerda de qué nodo vivo salió, sin llave foránea).
--   · `prototipo_version_espacio`    : copia de los espacios base (`plantilla_id` = la identidad del espacio base; `version_plantilla` = su contador cuando se copió).
--   · `prototipo_version_espacio_nodo`: sus ramas, apuntando a los nodos copiados.
--   · `prototipo_version_nivel`      : copia de las cotas por nivel del prototipo.
--   · `prototipo_nivel`              : las cotas por nivel del prototipo «vivo» (lo que se publica); solo Control de obra las edita.
-- Las cinco primeras son inmutables (un disparador rechaza todo UPDATE; solo se borran en cascada al borrar el prototipo) y de solo lectura para la API: las escribe la función
-- `app.prototipo_publicar_version` (security definer).
--
-- EFECTO SOBRE LA HERENCIA ACTUAL (cambia comportamiento de TODAS las obras; ningún dato se pierde)
--   Hasta la 0184, cambiar un espacio base del prototipo (`espacio_prototipo`) lo PROPAGABA al instante a todas las obras del prototipo (`app.espacio_propagar_prototipo`): las copias
--   que «heredan» se actualizaban y avisaban. Desde ahora el espacio base «vivo» es un borrador: una obra hereda de la VERSIÓN que tomó (`prototipo_version_espacio`), y esa versión no
--   cambia. Lo que cambia el prototipo llega a una casa solo cuando Control de obra la actualiza a mano (`app.obra_actualizar_version`). Por eso:
--     · se retira `app.espacio_propagar_prototipo` y el disparador de «plantilla borrada» (borrar un espacio base ya no toca a las casas: siguen con su versión);
--     · `espacio.origen_id` deja de ser llave foránea de `espacio_prototipo`: es la IDENTIDAD del espacio base (la misma en todas las versiones);
--     · `espacio_prototipo_omitido.espacio_prototipo_id` igual (es la identidad, no una fila viva).
--
-- QUÉ SE MIGRA, SIN PERDER DATOS
--   · Cada prototipo base (no `de_una_obra`) recibe su versión 1 («1.0») con lo que tiene hoy (nodos, espacios base, sin cotas).
--   · Cada obra (no urbanización) cuyo prototipo base tiene versión queda apuntando a ella, con árbol compartido o propio (en el propio, el base es `prototipo_origen_id`).
--   · Los espacios de las obras (hereda / desvinculado / propio), sus ramas, avisos y omitidos no se tocan: su `origen_id` ya era la identidad del espacio base.
--   · Una obra nueva toma la versión vigente; si el prototipo vivo tiene cambios sin publicar, nace una versión nueva «tomada al crear la obra» con exactamente lo que la obra va a generar
--     (así lo que se genera no cambia: sigue saliendo del prototipo vivo, y queda registrado de qué versión).
--
-- Aditiva y reversible; se puede volver a correr. Sin tocar catálogo, usuarios ni presupuestos.
-- ============================================================

-- 1 · Cotas por nivel del prototipo (vivo) ------------------------------------------------------------------------------------------------------------------------
create table if not exists prototipo_nivel (
  id                 uuid primary key default gen_random_uuid(),
  org_id             uuid not null references organizacion(id) on delete cascade,
  prototipo_id       uuid not null references prototipo(id) on delete cascade,
  nivel_id           uuid not null references nivel(id) on delete restrict,
  tipo               text not null default 'planta',
  cota_piso_m        numeric(8,3),
  altura_entrepiso_m numeric(8,3),
  espesor_losa_m     numeric(6,3),
  autor_id           uuid references usuario(id) on delete set null,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  constraint ck_prototipo_nivel_tipo check (tipo in ('cimentacion', 'planta', 'azotea')),
  constraint ck_prototipo_nivel_cota check (cota_piso_m is null or cota_piso_m between -30 and 100),
  constraint ck_prototipo_nivel_entrepiso check (altura_entrepiso_m is null or (altura_entrepiso_m > 0 and altura_entrepiso_m <= 30)),
  constraint ck_prototipo_nivel_espesor check (espesor_losa_m is null or (espesor_losa_m > 0 and espesor_losa_m <= 3)),
  constraint ck_prototipo_nivel_libre check (altura_entrepiso_m is null or espesor_losa_m is null or altura_entrepiso_m > espesor_losa_m),
  constraint ux_prototipo_nivel_nivel unique (prototipo_id, nivel_id)
);
create unique index if not exists ux_prototipo_nivel_cimentacion on prototipo_nivel (prototipo_id) where tipo = 'cimentacion';
create unique index if not exists ux_prototipo_nivel_azotea on prototipo_nivel (prototipo_id) where tipo = 'azotea';
create index if not exists ix_prototipo_nivel_prototipo on prototipo_nivel (org_id, prototipo_id);
select app.attach_touch('prototipo_nivel');
comment on table prototipo_nivel is
  'Las cotas por nivel (piso, entrepiso, espesor de losa) del prototipo vivo: lo que se copia a la versión al publicar y de ahí a las niveles de cada obra (0185).';

alter table prototipo_nivel enable row level security;
drop policy if exists prototipo_nivel_lectura on prototipo_nivel;
create policy prototipo_nivel_lectura on prototipo_nivel for select using (org_id = app.current_org_id());
drop policy if exists prototipo_nivel_alta on prototipo_nivel;
create policy prototipo_nivel_alta on prototipo_nivel
  for insert with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from prototipo p where p.id = prototipo_nivel.prototipo_id and p.org_id = prototipo_nivel.org_id and not p.de_una_obra)
  );
drop policy if exists prototipo_nivel_cambio on prototipo_nivel;
create policy prototipo_nivel_cambio on prototipo_nivel
  for update
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra')
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists prototipo_nivel_baja on prototipo_nivel;
create policy prototipo_nivel_baja on prototipo_nivel for delete using (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
grant select, insert, update, delete on prototipo_nivel to authenticated, obractrl_api;

-- 2 · La versión y sus copias (inmutables) -------------------------------------------------------------------------------------------------------------------------
create table if not exists prototipo_version (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references organizacion(id) on delete cascade,
  prototipo_id uuid not null references prototipo(id) on delete cascade,
  numero       integer not null,
  etiqueta     text not null,
  nota         text,
  huella       text not null,
  autor_id     uuid,
  created_at   timestamptz not null default now(),
  constraint ck_prototipo_version_numero check (numero >= 1),
  constraint ux_prototipo_version_numero unique (prototipo_id, numero)
);
create index if not exists ix_prototipo_version_prototipo on prototipo_version (org_id, prototipo_id, numero desc);
comment on table prototipo_version is
  'Una versión de prototipo por cantidades: copia completa e inmutable del árbol, los espacios base y las cotas en el momento de publicarla (0185).';
comment on column prototipo_version.etiqueta is 'Cómo se nombra: la primera es «1.0», la siguiente «1.1»… (Zafiro 1.0 → 1.1).';
comment on column prototipo_version.huella is 'Resumen (md5) del contenido copiado: publicar dos veces lo mismo se rechaza (0185).';
comment on column prototipo_version.autor_id is 'Quien la publicó (sin llave foránea: la versión es inmutable); nulo si nació al crear una obra o en la migración (0185).';

create table if not exists prototipo_version_nodo (
  id              uuid primary key default gen_random_uuid(),
  org_id          uuid not null references organizacion(id) on delete cascade,
  version_id      uuid not null references prototipo_version(id) on delete cascade,
  nodo_origen_id  uuid,
  parent_id       uuid references prototipo_version_nodo(id) on delete cascade,
  tipo            tipo_prototipo_nodo not null,
  nombre          text not null,
  clave           text,
  concepto_id     uuid references concepto(id),
  nivel_id        uuid references nivel(id),
  etapa_id        uuid references etapa_constructiva(id),
  orden           integer not null default 0,
  cantidad        numeric(18,6) not null default 0,
  ponderacion     numeric(7,4),
  modo_cantidad   modo_cantidad not null default 'capturada',
  ensamble_id     uuid,
  ensamble_factor numeric(18,6),
  ocurrencia      smallint not null default 1,
  wbs             text,
  nivel_erp       smallint,
  datos_catalogo  jsonb not null default '{}'::jsonb
);
create index if not exists ix_prototipo_version_nodo_version on prototipo_version_nodo (org_id, version_id);
create index if not exists ix_prototipo_version_nodo_parent on prototipo_version_nodo (parent_id);
create index if not exists ix_prototipo_version_nodo_origen on prototipo_version_nodo (version_id, nodo_origen_id);
comment on table prototipo_version_nodo is
  'Copia de prototipo_nodo en el momento de publicar la versión (todas sus columnas); `nodo_origen_id` es el nodo vivo del que salió, sin llave foránea (0185).';

create table if not exists prototipo_version_espacio (
  id                uuid primary key default gen_random_uuid(),
  org_id            uuid not null references organizacion(id) on delete cascade,
  version_id        uuid not null references prototipo_version(id) on delete cascade,
  plantilla_id      uuid not null,
  nombre            text not null,
  tipo              text not null,
  nivel_id          uuid references nivel(id),
  area_m2           numeric(10,2),
  orden             integer not null default 0,
  version_plantilla integer not null,
  constraint ux_prototipo_version_espacio unique (version_id, plantilla_id)
);
create index if not exists ix_prototipo_version_espacio_version on prototipo_version_espacio (org_id, version_id, orden);
comment on table prototipo_version_espacio is
  'Copia de los espacios base del prototipo en la versión; `plantilla_id` es la identidad del espacio base (= espacio.origen_id de las casas) y `version_plantilla` su contador cuando se copió (0185).';

create table if not exists prototipo_version_espacio_nodo (
  id                  uuid primary key default gen_random_uuid(),
  org_id              uuid not null references organizacion(id) on delete cascade,
  version_id          uuid not null references prototipo_version(id) on delete cascade,
  version_espacio_id  uuid not null references prototipo_version_espacio(id) on delete cascade,
  version_nodo_id     uuid not null references prototipo_version_nodo(id) on delete cascade,
  constraint ux_prototipo_version_espacio_nodo unique (version_id, version_nodo_id)
);
create index if not exists ix_prototipo_version_espacio_nodo_espacio on prototipo_version_espacio_nodo (version_espacio_id);

create table if not exists prototipo_version_nivel (
  id                 uuid primary key default gen_random_uuid(),
  org_id             uuid not null references organizacion(id) on delete cascade,
  version_id         uuid not null references prototipo_version(id) on delete cascade,
  nivel_id           uuid not null references nivel(id),
  tipo               text not null,
  cota_piso_m        numeric(8,3),
  altura_entrepiso_m numeric(8,3),
  espesor_losa_m     numeric(6,3),
  constraint ux_prototipo_version_nivel unique (version_id, nivel_id)
);

-- Inmutables: ningún UPDATE (el borrado solo llega en cascada al borrar el prototipo).
create or replace function app._prototipo_version_inmutable()
returns trigger
language plpgsql
as $$
begin
  raise exception 'Una versión de prototipo es inmutable: publica una versión nueva en lugar de cambiar la que ya existe.' using errcode = '55000';
end;
$$;
do $$
declare
  t text;
begin
  foreach t in array array['prototipo_version', 'prototipo_version_nodo', 'prototipo_version_espacio', 'prototipo_version_espacio_nodo', 'prototipo_version_nivel'] loop
    execute format('drop trigger if exists trg_%1$s_inmutable on %1$I', t);
    execute format('create trigger trg_%1$s_inmutable before update on %1$I for each row execute function app._prototipo_version_inmutable()', t);
    execute format('alter table %I enable row level security', t);
    execute format('drop policy if exists %1$s_lectura on %1$I', t);
    execute format('create policy %1$s_lectura on %1$I for select using (org_id = app.current_org_id())', t);
    execute format('revoke all on %I from authenticated, obractrl_api', t);
    execute format('grant select on %I to authenticated, obractrl_api', t);
  end loop;
end $$;

-- 3 · La obra guarda de qué versión salió -------------------------------------------------------------------------------------------------------------------------
alter table obra add column if not exists prototipo_version_id uuid;
alter table obra drop constraint if exists obra_prototipo_version_id_fkey;
alter table obra add constraint obra_prototipo_version_id_fkey foreign key (prototipo_version_id) references prototipo_version(id) on delete set null;
create index if not exists ix_obra_prototipo_version on obra (prototipo_version_id) where prototipo_version_id is not null;
comment on column obra.prototipo_version_id is
  'La versión del prototipo base de la que salió la obra (0185): la obra queda en ella y no hereda lo que el prototipo cambie después, salvo que Control de obra la actualice a mano.';

-- 4 · Lo que se copia: el contenido de un prototipo vivo o de una versión, con rutas estables ---------------------------------------------------------------------------
-- Cada nodo se identifica por su RUTA (clave y ocurrencia bajo el mismo camino), igual que en la herencia de espacios: no cambia entre la copia viva y la versión.
create or replace function app._prototipo_nodos(p_prototipo uuid, p_version uuid)
returns table (
  nodo_id uuid, ruta text, tipo text, nombre text, clave text, concepto_id uuid, nivel_id uuid, etapa_id uuid, orden integer, cantidad numeric,
  ponderacion numeric, modo text, ensamble_factor numeric, wbs text, nivel_erp integer, datos jsonb
)
language plpgsql
stable
security definer
set search_path = public, app, pg_temp
as $$
begin
  if p_version is null then
    return query
    with recursive r as (
      select n.id, coalesce(n.clave, n.tipo::text || ':' || n.nombre) || '#' || n.ocurrencia::text as ruta
        from prototipo_nodo n where n.prototipo_id = p_prototipo and n.parent_id is null
      union all
      select n.id, r.ruta || '/' || coalesce(n.clave, n.tipo::text || ':' || n.nombre) || '#' || n.ocurrencia::text
        from prototipo_nodo n join r on n.parent_id = r.id
    )
    select n.id, r.ruta, n.tipo::text, n.nombre, n.clave, n.concepto_id, n.nivel_id, n.etapa_id, n.orden, n.cantidad, n.ponderacion, n.modo_cantidad::text,
           n.ensamble_factor, n.wbs, n.nivel_erp::integer, n.datos_catalogo
      from prototipo_nodo n join r on r.id = n.id;
  else
    return query
    with recursive r as (
      select n.id, coalesce(n.clave, n.tipo::text || ':' || n.nombre) || '#' || n.ocurrencia::text as ruta
        from prototipo_version_nodo n where n.version_id = p_version and n.parent_id is null
      union all
      select n.id, r.ruta || '/' || coalesce(n.clave, n.tipo::text || ':' || n.nombre) || '#' || n.ocurrencia::text
        from prototipo_version_nodo n join r on n.parent_id = r.id
    )
    select n.id, r.ruta, n.tipo::text, n.nombre, n.clave, n.concepto_id, n.nivel_id, n.etapa_id, n.orden, n.cantidad, n.ponderacion, n.modo_cantidad::text,
           n.ensamble_factor, n.wbs, n.nivel_erp::integer, n.datos_catalogo
      from prototipo_version_nodo n join r on r.id = n.id;
  end if;
end;
$$;
revoke all on function app._prototipo_nodos(uuid, uuid) from public;

-- Los espacios base (con sus ramas por ruta) del prototipo vivo o de una versión.
create or replace function app._prototipo_espacios(p_prototipo uuid, p_version uuid)
returns table (plantilla_id uuid, nombre text, tipo text, nivel_id uuid, area_m2 numeric, orden integer, ramas text)
language plpgsql
stable
security definer
set search_path = public, app, pg_temp
as $$
begin
  if p_version is null then
    return query
    select e.id, e.nombre, e.tipo, e.nivel_id, e.area_m2, e.orden,
           coalesce((select string_agg(x.ruta, '|' order by x.ruta)
                       from espacio_prototipo_nodo en join app._prototipo_nodos(p_prototipo, null) x on x.nodo_id = en.prototipo_nodo_id
                      where en.espacio_prototipo_id = e.id), '')
      from espacio_prototipo e where e.prototipo_id = p_prototipo;
  else
    return query
    select e.plantilla_id, e.nombre, e.tipo, e.nivel_id, e.area_m2, e.orden,
           coalesce((select string_agg(x.ruta, '|' order by x.ruta)
                       from prototipo_version_espacio_nodo en join app._prototipo_nodos(p_prototipo, p_version) x on x.nodo_id = en.version_nodo_id
                      where en.version_espacio_id = e.id), '')
      from prototipo_version_espacio e where e.version_id = p_version;
  end if;
end;
$$;
revoke all on function app._prototipo_espacios(uuid, uuid) from public;

create or replace function app._prototipo_niveles(p_prototipo uuid, p_version uuid)
returns table (nivel_id uuid, tipo text, cota_piso_m numeric, altura_entrepiso_m numeric, espesor_losa_m numeric)
language sql
stable
security definer
set search_path = public, app, pg_temp
as $$
  select n.nivel_id, n.tipo, n.cota_piso_m, n.altura_entrepiso_m, n.espesor_losa_m from prototipo_nivel n where p_version is null and n.prototipo_id = p_prototipo
  union all
  select n.nivel_id, n.tipo, n.cota_piso_m, n.altura_entrepiso_m, n.espesor_losa_m from prototipo_version_nivel n where p_version is not null and n.version_id = p_version
$$;
revoke all on function app._prototipo_niveles(uuid, uuid) from public;

-- La huella: md5 del contenido (nodos, espacios y cotas), sin ids: dos copias con lo mismo dan la misma huella.
create or replace function app._prototipo_huella(p_prototipo uuid, p_version uuid)
returns text
language sql
stable
security definer
set search_path = public, app, pg_temp
as $$
  select md5(coalesce(string_agg(l, E'\n' order by l), '')) from (
    select 'N|' || concat_ws('|', n.ruta, n.tipo, n.nombre, coalesce(n.concepto_id::text, ''), coalesce(n.nivel_id::text, ''), coalesce(n.etapa_id::text, ''), n.orden::text,
                             n.cantidad::text, coalesce(n.ponderacion::text, ''), n.modo, coalesce(n.ensamble_factor::text, ''), coalesce(n.wbs, ''),
                             coalesce(n.nivel_erp::text, ''), n.datos::text) as l
      from app._prototipo_nodos(p_prototipo, p_version) n
    union all
    select 'E|' || concat_ws('|', e.plantilla_id::text, e.nombre, e.tipo, coalesce(e.nivel_id::text, ''), coalesce(e.area_m2::text, ''), e.orden::text, e.ramas)
      from app._prototipo_espacios(p_prototipo, p_version) e
    union all
    select 'V|' || concat_ws('|', v.nivel_id::text, v.tipo, coalesce(v.cota_piso_m::text, ''), coalesce(v.altura_entrepiso_m::text, ''), coalesce(v.espesor_losa_m::text, ''))
      from app._prototipo_niveles(p_prototipo, p_version) v
  ) t
$$;
revoke all on function app._prototipo_huella(uuid, uuid) from public;

-- 5 · Publicar una versión ----------------------------------------------------------------------------------------------------------------------------------------
-- El núcleo: copia lo que el prototipo vivo tiene HOY como versión nueva. Sin revisar rol (lo hacen quienes la llaman).
create or replace function app._prototipo_tomar_version(p_prototipo uuid, p_nota text, p_autor uuid)
returns uuid
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  v_org uuid;
  v_numero integer;
  v_version uuid := gen_random_uuid();
begin
  select org_id into v_org from prototipo where id = p_prototipo;
  if v_org is null then
    raise exception 'El prototipo no existe.' using errcode = '02000';
  end if;
  perform pg_advisory_xact_lock(hashtextextended(p_prototipo::text, 185));
  select coalesce(max(numero), 0) + 1 into v_numero from prototipo_version where prototipo_id = p_prototipo;
  insert into prototipo_version (id, org_id, prototipo_id, numero, etiqueta, nota, huella, autor_id)
  values (v_version, v_org, p_prototipo, v_numero, '1.' || (v_numero - 1)::text, p_nota, app._prototipo_huella(p_prototipo, null), p_autor);

  -- Los nodos con ids nuevos (el padre se traduce por el mapa viejo → nuevo).
  if to_regclass('pg_temp._pv_mapa') is null then
    create temp table _pv_mapa (viejo uuid primary key, nuevo uuid not null) on commit drop;
  end if;
  delete from _pv_mapa;
  insert into _pv_mapa (viejo, nuevo) select n.id, gen_random_uuid() from prototipo_nodo n where n.prototipo_id = p_prototipo;
  insert into prototipo_version_nodo (id, org_id, version_id, nodo_origen_id, parent_id, tipo, nombre, clave, concepto_id, nivel_id, etapa_id, orden, cantidad, ponderacion,
                                      modo_cantidad, ensamble_id, ensamble_factor, ocurrencia, wbs, nivel_erp, datos_catalogo)
  select m.nuevo, v_org, v_version, n.id, mp.nuevo, n.tipo, n.nombre, n.clave, n.concepto_id, n.nivel_id, n.etapa_id, n.orden, n.cantidad, n.ponderacion,
         n.modo_cantidad, n.ensamble_id, n.ensamble_factor, n.ocurrencia, n.wbs, n.nivel_erp, n.datos_catalogo
    from prototipo_nodo n join _pv_mapa m on m.viejo = n.id left join _pv_mapa mp on mp.viejo = n.parent_id
   where n.prototipo_id = p_prototipo;

  if to_regclass('pg_temp._pv_mapa_espacio') is null then
    create temp table _pv_mapa_espacio (viejo uuid primary key, nuevo uuid not null) on commit drop;
  end if;
  delete from _pv_mapa_espacio;
  insert into _pv_mapa_espacio (viejo, nuevo) select e.id, gen_random_uuid() from espacio_prototipo e where e.prototipo_id = p_prototipo;
  insert into prototipo_version_espacio (id, org_id, version_id, plantilla_id, nombre, tipo, nivel_id, area_m2, orden, version_plantilla)
  select m.nuevo, v_org, v_version, e.id, e.nombre, e.tipo, e.nivel_id, e.area_m2, e.orden, e.version
    from espacio_prototipo e join _pv_mapa_espacio m on m.viejo = e.id where e.prototipo_id = p_prototipo;
  insert into prototipo_version_espacio_nodo (org_id, version_id, version_espacio_id, version_nodo_id)
  select v_org, v_version, me.nuevo, mn.nuevo
    from espacio_prototipo_nodo en
    join _pv_mapa_espacio me on me.viejo = en.espacio_prototipo_id
    join _pv_mapa mn on mn.viejo = en.prototipo_nodo_id
   where en.prototipo_id = p_prototipo;

  insert into prototipo_version_nivel (org_id, version_id, nivel_id, tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m)
  select v_org, v_version, n.nivel_id, n.tipo, n.cota_piso_m, n.altura_entrepiso_m, n.espesor_losa_m from prototipo_nivel n where n.prototipo_id = p_prototipo;
  return v_version;
end;
$$;
revoke all on function app._prototipo_tomar_version(uuid, text, uuid) from public;

-- Control de obra publica la versión nueva del prototipo base. Rechaza si no cambió nada desde la última.
create or replace function app.prototipo_publicar_version(p_prototipo uuid, p_nota text)
returns jsonb
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  p record;
  v_ultima record;
  v_version uuid;
  v_resultado jsonb;
begin
  select id, org_id, de_una_obra into p from prototipo where id = p_prototipo and org_id = app.current_org_id();
  if not found then
    raise exception 'El prototipo no existe o no es de tu organización.' using errcode = '42501';
  end if;
  if app.current_rol() <> 'control_obra' then
    raise exception 'Solo Control de obra publica versiones de un prototipo.' using errcode = '42501';
  end if;
  if p.de_una_obra then
    raise exception 'Las versiones son del prototipo base; el árbol propio de una obra sigue al base del que salió.' using errcode = '22023';
  end if;
  select id, numero, etiqueta, huella into v_ultima from prototipo_version where prototipo_id = p_prototipo order by numero desc limit 1;
  if found and v_ultima.huella = app._prototipo_huella(p_prototipo, null) then
    raise exception 'El prototipo no ha cambiado desde la versión %: no hay nada nuevo que publicar.', v_ultima.etiqueta using errcode = '22023';
  end if;
  v_version := app._prototipo_tomar_version(p_prototipo, nullif(btrim(coalesce(p_nota, '')), ''), app.current_usuario_id());
  select jsonb_build_object('id', v.id, 'numero', v.numero, 'etiqueta', v.etiqueta,
                            'nodos', (select count(*) from prototipo_version_nodo where version_id = v.id),
                            'espacios', (select count(*) from prototipo_version_espacio where version_id = v.id),
                            'niveles', (select count(*) from prototipo_version_nivel where version_id = v.id))
    into v_resultado from prototipo_version v where v.id = v_version;
  return v_resultado;
end;
$$;
revoke all on function app.prototipo_publicar_version(uuid, text) from public;
grant execute on function app.prototipo_publicar_version(uuid, text) to authenticated, obractrl_api;

-- La versión que toma una obra nueva: la última si coincide con lo que el prototipo vivo tiene; si no (cambios sin publicar), nace una nueva con exactamente eso.
create or replace function app._prototipo_asegurar_version(p_prototipo uuid)
returns uuid
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  v_ultima record;
begin
  select id, huella into v_ultima from prototipo_version where prototipo_id = p_prototipo order by numero desc limit 1;
  if found and v_ultima.huella = app._prototipo_huella(p_prototipo, null) then
    return v_ultima.id;
  end if;
  return app._prototipo_tomar_version(p_prototipo,
    case when found then 'Tomada al crear una obra: el prototipo tenía cambios sin publicar.' else 'Versión inicial.' end, null);
end;
$$;
revoke all on function app._prototipo_asegurar_version(uuid) from public;

-- 6 · Qué versión toma cada obra: al nacer (o cambiar de prototipo base) toma la vigente ------------------------------------------------------------------------------
create or replace function app._obra_base_del_prototipo(p_prototipo uuid, p_origen uuid)
returns uuid
language sql
stable
security definer
set search_path = public, app, pg_temp
as $$
  select case when p.de_una_obra then p_origen else p.id end from prototipo p where p.id = p_prototipo
$$;
revoke all on function app._obra_base_del_prototipo(uuid, uuid) from public;

create or replace function app._obra_tomar_version()
returns trigger
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  v_nuevo uuid;
  v_viejo uuid;
begin
  if new.es_urba or new.prototipo_id is null then
    new.prototipo_version_id := null;
    return new;
  end if;
  v_nuevo := app._obra_base_del_prototipo(new.prototipo_id, new.prototipo_origen_id);
  if tg_op = 'UPDATE' then
    v_viejo := case when old.prototipo_id is null then null else app._obra_base_del_prototipo(old.prototipo_id, old.prototipo_origen_id) end;
    if v_nuevo is not distinct from v_viejo then
      return new;  -- el mismo prototipo base (p. ej. el árbol propio): la obra sigue en su versión
    end if;
  end if;
  new.prototipo_version_id := case when v_nuevo is null then null else app._prototipo_asegurar_version(v_nuevo) end;
  return new;
end;
$$;
revoke all on function app._obra_tomar_version() from public;
drop trigger if exists trg_obra_tomar_version on obra;
create trigger trg_obra_tomar_version before insert or update of prototipo_id, prototipo_origen_id on obra for each row execute function app._obra_tomar_version();

-- Las cotas de la versión pasan a los niveles de la obra que aún no los tienen (nunca pisan las de la obra).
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
  -- La azotea es siempre la última planta + 1 (el recorrido de siempre del nivel de obra).
  update nivel set numero_de_nivel = sub.numero
    from (
      select a.nivel_id, (select max(app.numero_de_nivel(p.nivel_id)) + 1 from nivel_de_obra p where p.obra_id = p_obra and p.tipo = 'planta') as numero
        from nivel_de_obra a where a.obra_id = p_obra and a.tipo = 'azotea'
    ) sub
   where nivel.id = sub.nivel_id and sub.numero is not null and sub.numero <= 100 and nivel.numero_de_nivel is distinct from sub.numero;
  return v_n;
end;
$$;
revoke all on function app._obra_tomar_cotas(uuid) from public;

-- 7 · La herencia de espacios sale de la VERSIÓN de la obra ------------------------------------------------------------------------------------------------------
drop trigger if exists trg_espacio_plantilla_borrada on espacio_prototipo;
drop function if exists app._espacio_plantilla_borrada();
drop function if exists app.espacio_propagar_prototipo(uuid, boolean);
alter table espacio drop constraint if exists espacio_origen_id_fkey;
alter table espacio_prototipo_omitido drop constraint if exists espacio_prototipo_omitido_espacio_prototipo_id_fkey;
alter table espacio_aviso drop constraint if exists espacio_aviso_espacio_prototipo_id_fkey;
comment on column espacio.origen_id is
  'La identidad del espacio base del prototipo (espacio_prototipo.id), la misma en todas las versiones; sin llave foránea: borrar el espacio base vivo no toca a las casas (0185).';

-- Qué nodo del árbol de la obra corresponde a cada nodo copiado en la versión (por posición, como en la 0149).
create or replace function app.espacio_nodos_equivalentes_version(p_version uuid, p_destino uuid)
returns table (base_id uuid, destino_id uuid)
language plpgsql
stable
security definer
set search_path = public, app, pg_temp
as $$
begin
  return query
  with recursive d as (
    select n.id, coalesce(n.clave, n.tipo::text || ':' || n.nombre) || '#' || n.ocurrencia::text as ruta
      from prototipo_nodo n where n.prototipo_id = p_destino and n.parent_id is null
    union all
    select n.id, d.ruta || '/' || coalesce(n.clave, n.tipo::text || ':' || n.nombre) || '#' || n.ocurrencia::text
      from prototipo_nodo n join d on n.parent_id = d.id
  ), b as (
    select x.nodo_id as id, x.ruta from app._prototipo_nodos(null, p_version) x
  )
  select distinct on (b.id) b.id, d.id from b join d on d.ruta = b.ruta order by b.id, d.id;
end;
$$;
revoke all on function app.espacio_nodos_equivalentes_version(uuid, uuid) from public;

drop function if exists app._espacio_aplicar_ramas(uuid, uuid, uuid, uuid, uuid);
create or replace function app._espacio_aplicar_ramas(p_obra uuid, p_espacio uuid, p_vep uuid, p_version uuid, p_destino uuid)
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
  select count(*) into v_total from prototipo_version_espacio_nodo where version_espacio_id = p_vep;
  with eq as (select * from app.espacio_nodos_equivalentes_version(p_version, p_destino)),
       mapeadas as (
         select eq.destino_id from prototipo_version_espacio_nodo pn join eq on eq.base_id = pn.version_nodo_id where pn.version_espacio_id = p_vep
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

-- El núcleo, ahora contra la versión. Con `p_plantilla` nulo recorre todos los espacios base de la versión.
--   · p_crear: crea la copia de los espacios que la obra aún no tiene (obra nueva, versión nueva) salvo los omitidos o con nombre repetido.
--   · p_forzar: pone al día aunque la versión del espacio coincida (volver a heredar).
--   · p_avisar: deja aviso de lo que hizo.
--   · p_version: la versión de la que se hereda; por omisión la de la obra.
-- Una copia `desvinculado` NO se toca nunca (salvo p_forzar: volver a heredar); una `hereda` se actualiza si su versión quedó atrás.
drop function if exists app._espacio_sincronizar(uuid, uuid, boolean, boolean, boolean);
create or replace function app._espacio_sincronizar(p_obra uuid, p_plantilla uuid, p_crear boolean, p_forzar boolean, p_avisar boolean, p_version uuid default null)
returns jsonb
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  o record;
  v_version uuid;
  ep record;
  e record;
  v_ramas jsonb;
  v_nuevo uuid;
  v_nombre text;
  v_creados int := 0;
  v_actualizados int := 0;
  v_omitidos int := 0;
  v_tipo text;
begin
  select id, org_id, prototipo_id, prototipo_origen_id, prototipo_version_id, es_urba into o from obra where id = p_obra;
  if not found or o.es_urba then
    return jsonb_build_object('creados', 0, 'actualizados', 0, 'omitidos', 0);
  end if;
  v_version := coalesce(p_version, o.prototipo_version_id);
  if v_version is null then
    return jsonb_build_object('creados', 0, 'actualizados', 0, 'omitidos', 0);
  end if;

  for ep in select * from prototipo_version_espacio x where x.version_id = v_version and (p_plantilla is null or x.plantilla_id = p_plantilla) order by x.orden, x.plantilla_id loop
    select * into e from espacio where obra_id = p_obra and origen_id = ep.plantilla_id;
    -- El tipo del espacio base puede haberse retirado del catálogo después de publicar la versión: la copia cae en «otro» en lugar de fallar.
    v_tipo := case when exists (select 1 from tipo_de_espacio t where t.org_id = o.org_id and t.clave = ep.tipo) then ep.tipo else 'otro' end;
    if not found then
      if not p_crear then
        continue;
      end if;
      if exists (select 1 from espacio_prototipo_omitido m where m.obra_id = p_obra and m.espacio_prototipo_id = ep.plantilla_id) then
        continue;
      end if;
      if exists (select 1 from espacio x where x.obra_id = p_obra and lower(btrim(x.nombre)) = lower(btrim(ep.nombre))) then
        insert into espacio_prototipo_omitido (org_id, obra_id, espacio_prototipo_id, motivo) values (o.org_id, p_obra, ep.plantilla_id, 'nombre_repetido')
          on conflict do nothing;
        perform app._espacio_avisar(p_obra, null, ep.plantilla_id, 'nombre_repetido',
          format('El espacio «%s» del prototipo no se heredó: esta obra ya tiene uno con ese nombre. Renómbralo y vuelve a heredar, o déjalo como está.', ep.nombre));
        v_omitidos := v_omitidos + 1;
        continue;
      end if;
      insert into espacio (org_id, obra_id, nombre, tipo, nivel_id, area_m2, orden, origen_id, herencia, version_origen)
      values (o.org_id, p_obra, ep.nombre, v_tipo, ep.nivel_id, ep.area_m2,
              coalesce((select max(x.orden) + 1 from espacio x where x.obra_id = p_obra), 0), ep.plantilla_id, 'hereda', ep.version_plantilla)
      returning id into v_nuevo;
      v_ramas := app._espacio_aplicar_ramas(p_obra, v_nuevo, ep.id, v_version, o.prototipo_id);
      v_creados := v_creados + 1;
      if p_avisar then
        perform app._espacio_avisar(p_obra, v_nuevo, ep.plantilla_id, 'heredado', format('Hereda el espacio «%s» del prototipo.', ep.nombre));
      end if;
    elsif e.herencia = 'hereda' and (p_forzar or e.version_origen < ep.version_plantilla) then
      v_nombre := ep.nombre;
      if exists (select 1 from espacio x where x.obra_id = p_obra and x.id <> e.id and lower(btrim(x.nombre)) = lower(btrim(ep.nombre))) then
        v_nombre := e.nombre;
        perform app._espacio_avisar(p_obra, e.id, ep.plantilla_id, 'nombre_repetido',
          format('El prototipo renombró el espacio a «%s», pero esta obra ya tiene otro con ese nombre: conserva «%s».', ep.nombre, e.nombre));
      end if;
      update espacio set nombre = v_nombre, tipo = v_tipo, nivel_id = ep.nivel_id, area_m2 = ep.area_m2, version_origen = ep.version_plantilla, herencia = 'hereda'
       where id = e.id;
      v_ramas := app._espacio_aplicar_ramas(p_obra, e.id, ep.id, v_version, o.prototipo_id);
      v_actualizados := v_actualizados + 1;
      if p_avisar then
        perform app._espacio_avisar(p_obra, e.id, ep.plantilla_id, 'actualizado',
          format('El espacio «%s» se actualizó con el prototipo (versión %s del espacio).', ep.nombre, ep.version_plantilla));
      end if;
    elsif p_forzar and e.herencia = 'desvinculado' then
      -- Volver a heredar: la copia vuelve a seguir al prototipo y pierde sus ajustes.
      if exists (select 1 from espacio x where x.obra_id = p_obra and x.id <> e.id and lower(btrim(x.nombre)) = lower(btrim(ep.nombre))) then
        raise exception 'Ya hay otro espacio llamado «%» en esta obra: renómbralo antes de volver a heredar.', ep.nombre using errcode = '23505';
      end if;
      update espacio set nombre = ep.nombre, tipo = v_tipo, nivel_id = ep.nivel_id, area_m2 = ep.area_m2, version_origen = ep.version_plantilla, herencia = 'hereda'
       where id = e.id;
      v_ramas := app._espacio_aplicar_ramas(p_obra, e.id, ep.id, v_version, o.prototipo_id);
      v_actualizados := v_actualizados + 1;
    else
      continue;
    end if;
    if (v_ramas ->> 'sin_equivalente')::int > 0 then
      perform app._espacio_avisar(p_obra, coalesce(v_nuevo, e.id), ep.plantilla_id, 'rama_sin_equivalente',
        format('%s rama(s) del espacio «%s» no existen en el árbol de esta obra y no se asignaron.', v_ramas ->> 'sin_equivalente', ep.nombre));
    end if;
    if (v_ramas ->> 'en_conflicto')::int > 0 then
      perform app._espacio_avisar(p_obra, coalesce(v_nuevo, e.id), ep.plantilla_id, 'rama_en_conflicto',
        format('%s rama(s) del espacio «%s» ya son de otro espacio de esta obra y no se movieron.', v_ramas ->> 'en_conflicto', ep.nombre));
    end if;
    v_nuevo := null;
  end loop;
  return jsonb_build_object('creados', v_creados, 'actualizados', v_actualizados, 'omitidos', v_omitidos);
end;
$$;
revoke all on function app._espacio_sincronizar(uuid, uuid, boolean, boolean, boolean, uuid) from public;

-- Una obra (que quien pregunta ve) hereda un espacio de SU versión que no tenía: lo quita de los omitidos y lo crea.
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
  if not exists (
    select 1 from prototipo_version_espacio x join obra o on o.prototipo_version_id = x.version_id
     where o.id = p_obra and x.plantilla_id = p_ep and x.org_id = app.current_org_id()
  ) then
    raise exception 'El espacio base no existe en la versión de prototipo de esta obra.' using errcode = '42501';
  end if;
  delete from espacio_prototipo_omitido where obra_id = p_obra and espacio_prototipo_id = p_ep;
  return app._espacio_sincronizar(p_obra, p_ep, true, false, false);
end;
$$;
revoke all on function app.espacio_heredar_plantilla(uuid, uuid) from public;
grant execute on function app.espacio_heredar_plantilla(uuid, uuid) to authenticated, obractrl_api;

-- Actualizar una casa a otra versión del prototipo, A MANO (única vía por la que lo que cambia el prototipo llega a una casa ya asignada):
--   · la obra pasa a apuntar a esa versión (puede ser una más nueva o una anterior);
--   · los espacios que HEREDAN se actualizan y avisan, los nuevos de la versión se crean, los desvinculados y los propios NO se tocan;
--   · un espacio que la versión ya no trae: si la casa lo heredaba queda como espacio propio (con todo lo asignado) y avisa;
--   · las cotas de la versión se llevan a los niveles de la obra que aún no los tienen (las de la obra no se pisan).
-- Las actividades (cantidades ya generadas, presupuesto) NO se tocan aquí: cambian por el flujo de siempre (control de cambio si ya están asignadas).
create or replace function app.obra_actualizar_version(p_obra uuid, p_version uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  o record;
  v record;
  e record;
  v_anterior uuid;
  v_r jsonb;
  v_cotas integer;
  v_propios integer := 0;
begin
  select id, org_id, prototipo_id, prototipo_origen_id, prototipo_version_id, es_urba into o from obra where id = p_obra and org_id = app.current_org_id();
  if not found or app.current_rol() <> 'control_obra' or not app.obra_visible(p_obra) then
    raise exception 'Solo Control de obra actualiza la versión de prototipo de una obra que ve.' using errcode = '42501';
  end if;
  if o.es_urba or o.prototipo_id is null then
    raise exception 'Esta obra no sale de un prototipo.' using errcode = '22023';
  end if;
  select * into v from prototipo_version where id = p_version and org_id = o.org_id;
  if not found then
    raise exception 'La versión de prototipo no existe o no es de tu organización.' using errcode = '42501';
  end if;
  if v.prototipo_id is distinct from app._obra_base_del_prototipo(o.prototipo_id, o.prototipo_origen_id) then
    raise exception 'Esa versión es de otro prototipo: la obra solo cambia de versión dentro de su prototipo.' using errcode = '22023';
  end if;
  v_anterior := o.prototipo_version_id;
  update obra set prototipo_version_id = p_version where id = p_obra;
  v_r := app._espacio_sincronizar(p_obra, null, true, false, true, p_version);
  for e in
    select x.id, x.nombre, x.herencia from espacio x
     where x.obra_id = p_obra and x.origen_id is not null
       and not exists (select 1 from prototipo_version_espacio y where y.version_id = p_version and y.plantilla_id = x.origen_id)
  loop
    update espacio set herencia = 'propio', origen_id = null, version_origen = null where id = e.id;
    if e.herencia = 'hereda' then
      perform app._espacio_avisar(p_obra, e.id, null, 'prototipo_borrado',
        format('La versión %s del prototipo ya no tiene el espacio «%s»: queda como espacio propio de la obra con todo lo asignado.', v.etiqueta, e.nombre));
    end if;
    v_propios := v_propios + 1;
  end loop;
  v_cotas := app._obra_tomar_cotas(p_obra);
  return v_r || jsonb_build_object('version_anterior', v_anterior, 'version', p_version, 'propios', v_propios, 'niveles', v_cotas);
end;
$$;
revoke all on function app.obra_actualizar_version(uuid, uuid) from public;
grant execute on function app.obra_actualizar_version(uuid, uuid) to authenticated, obractrl_api;

-- «Volver a heredar» vuelve a la VERSIÓN de la obra (no al espacio base vivo).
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

-- Una obra nueva hereda los espacios de la versión que tomó (sin avisos: es su estado de partida) y sus cotas.
create or replace function app._espacio_heredar_al_crear_obra()
returns trigger
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
begin
  if new.prototipo_id is not null and not new.es_urba then
    perform app._espacio_sincronizar(new.id, null, true, false, false);
    perform app._obra_tomar_cotas(new.id);
  end if;
  return null;
end;
$$;
revoke all on function app._espacio_heredar_al_crear_obra() from public;

-- 8 · Diferencias entre dos versiones (o contra el prototipo vivo, sin publicar) ----------------------------------------------------------------------------------------
-- p_de y p_a son versiones; nulo = el prototipo vivo (lo que aún no se publica).
create or replace function app.prototipo_version_diferencias(p_prototipo uuid, p_de uuid, p_a uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, app, pg_temp
as $$
declare
  v_nodos jsonb;
  v_espacios jsonb;
  v_niveles jsonb;
begin
  if not exists (select 1 from prototipo where id = p_prototipo and org_id = app.current_org_id()) then
    raise exception 'El prototipo no existe o no es de tu organización.' using errcode = '42501';
  end if;
  if (p_de is not null and not exists (select 1 from prototipo_version where id = p_de and prototipo_id = p_prototipo))
     or (p_a is not null and not exists (select 1 from prototipo_version where id = p_a and prototipo_id = p_prototipo)) then
    raise exception 'La versión no es de este prototipo.' using errcode = '22023';
  end if;

  with a as (select x.*, row_number() over (partition by x.ruta order by x.orden, x.nodo_id) as rn from app._prototipo_nodos(p_prototipo, p_de) x),
       b as (select x.*, row_number() over (partition by x.ruta order by x.orden, x.nodo_id) as rn from app._prototipo_nodos(p_prototipo, p_a) x),
       j as (
         select coalesce(b.ruta, a.ruta) as ruta, coalesce(b.nombre, a.nombre) as nombre, coalesce(b.clave, a.clave) as clave, coalesce(b.tipo, a.tipo) as tipo,
                a.cantidad as antes, b.cantidad as ahora, a.ruta is null as es_nuevo, b.ruta is null as es_quitado,
                (a.concepto_id, a.nombre, a.nivel_id, a.etapa_id, a.modo, a.ensamble_factor, a.wbs, a.datos)
                   is distinct from (b.concepto_id, b.nombre, b.nivel_id, b.etapa_id, b.modo, b.ensamble_factor, b.wbs, b.datos) as otro
           from a full join b on a.ruta = b.ruta and a.rn = b.rn
       )
  select coalesce(jsonb_agg(jsonb_build_object(
           'ruta', ruta, 'nombre', nombre, 'clave', clave, 'tipo', tipo, 'antes', antes, 'ahora', ahora,
           'cambio', case when es_nuevo then 'nuevo' when es_quitado then 'quitado' when antes is distinct from ahora then 'cantidad' else 'otro' end)
         order by ruta), '[]'::jsonb)
    into v_nodos
    from j where es_nuevo or es_quitado or antes is distinct from ahora or otro;

  with a as (select * from app._prototipo_espacios(p_prototipo, p_de)), b as (select * from app._prototipo_espacios(p_prototipo, p_a))
  select coalesce(jsonb_agg(jsonb_build_object(
           'plantilla_id', coalesce(b.plantilla_id, a.plantilla_id), 'nombre', coalesce(b.nombre, a.nombre), 'antes', a.nombre, 'area_antes', a.area_m2, 'area_ahora', b.area_m2,
           'cambio', case when a.plantilla_id is null then 'nuevo' when b.plantilla_id is null then 'quitado' else 'cambiado' end)
         order by coalesce(b.nombre, a.nombre)), '[]'::jsonb)
    into v_espacios
    from a full join b on a.plantilla_id = b.plantilla_id
   where a.plantilla_id is null or b.plantilla_id is null
      or (a.nombre, a.tipo, a.nivel_id, a.area_m2, a.ramas) is distinct from (b.nombre, b.tipo, b.nivel_id, b.area_m2, b.ramas);

  with a as (select * from app._prototipo_niveles(p_prototipo, p_de)), b as (select * from app._prototipo_niveles(p_prototipo, p_a))
  select coalesce(jsonb_agg(jsonb_build_object(
           'nivel_id', coalesce(b.nivel_id, a.nivel_id), 'clave', (select clave from nivel where id = coalesce(b.nivel_id, a.nivel_id)),
           'cota_antes', a.cota_piso_m, 'cota_ahora', b.cota_piso_m, 'entrepiso_antes', a.altura_entrepiso_m, 'entrepiso_ahora', b.altura_entrepiso_m,
           'espesor_antes', a.espesor_losa_m, 'espesor_ahora', b.espesor_losa_m,
           'cambio', case when a.nivel_id is null then 'nuevo' when b.nivel_id is null then 'quitado' else 'cambiado' end)
         order by coalesce(b.nivel_id, a.nivel_id)), '[]'::jsonb)
    into v_niveles
    from a full join b on a.nivel_id = b.nivel_id
   where a.nivel_id is null or b.nivel_id is null
      or (a.tipo, a.cota_piso_m, a.altura_entrepiso_m, a.espesor_losa_m) is distinct from (b.tipo, b.cota_piso_m, b.altura_entrepiso_m, b.espesor_losa_m);

  return jsonb_build_object('nodos', v_nodos, 'espacios', v_espacios, 'niveles', v_niveles);
end;
$$;
revoke all on function app.prototipo_version_diferencias(uuid, uuid, uuid) from public;
grant execute on function app.prototipo_version_diferencias(uuid, uuid, uuid) to authenticated, obractrl_api;

-- ¿El prototipo vivo tiene cambios sin publicar? (compara contra la última versión)
create or replace function app.prototipo_tiene_cambios_sin_publicar(p_prototipo uuid)
returns boolean
language plpgsql
stable
security definer
set search_path = public, app, pg_temp
as $$
declare
  v_huella text;
begin
  if not exists (select 1 from prototipo where id = p_prototipo and org_id = app.current_org_id()) then
    raise exception 'El prototipo no existe o no es de tu organización.' using errcode = '42501';
  end if;
  select huella into v_huella from prototipo_version where prototipo_id = p_prototipo order by numero desc limit 1;
  return v_huella is distinct from app._prototipo_huella(p_prototipo, null);
end;
$$;
revoke all on function app.prototipo_tiene_cambios_sin_publicar(uuid) from public;
grant execute on function app.prototipo_tiene_cambios_sin_publicar(uuid) to authenticated, obractrl_api;

-- 9 · Migración de lo que ya existe: versión 1 de cada prototipo base y cada obra en ella -----------------------------------------------------------------------------------
do $$
declare
  p record;
  v uuid;
begin
  for p in select id from prototipo where not de_una_obra and not exists (select 1 from prototipo_version v where v.prototipo_id = prototipo.id) order by id loop
    v := app._prototipo_tomar_version(p.id, 'Versión inicial: lo que tenía el prototipo al pasar a versiones.', null);
  end loop;
  -- Las obras toman la última versión de su prototipo base (compartido o propio). Se actualiza con el disparador apagado: no es un cambio de prototipo.
  alter table obra disable trigger trg_obra_tomar_version;
  update obra o
     set prototipo_version_id = (select v.id from prototipo_version v where v.prototipo_id = b.base_id order by v.numero desc limit 1)
    from (select o2.id, app._obra_base_del_prototipo(o2.prototipo_id, o2.prototipo_origen_id) as base_id from obra o2 where not o2.es_urba and o2.prototipo_id is not null) b
   where o.id = b.id and b.base_id is not null and o.prototipo_version_id is null;
  alter table obra enable trigger trg_obra_tomar_version;
end $$;
