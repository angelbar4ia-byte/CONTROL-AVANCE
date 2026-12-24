-- ============================================================
-- ObraCtrl · 0231 · El artefacto general (A2): cualquier conjunto de elementos (asador, pergolado, cisterna, un contacto…)
--
-- Un artefacto es un ensamble de elementos; cada elemento es su concepto (D-659). El artefacto de muro conserva su tabla (`muro_plantilla`):
-- este es para lo demás. Cuatro tablas, todas con `org_id` y RLS:
--
--   artefacto                    · la ficha versionada (forma, clave, unidad, familia, rama, tipos, validación), como la plantilla de muro.
--   artefacto_elemento           · lo que lleva: regla (por pieza, por metro, uno cada X m…), cantidad, dónde cuenta.
--   artefacto_elemento_concepto  · uno o varios conceptos equivalentes, en orden.
--   artefacto_colocado           · uno puesto en el plano, sobre un trazo o sobre una puerta o ventana.
--
-- La clave es única en la organización entre `artefacto` y `muro_plantilla`, y solo Control de obra la fija (como en la 0207).
-- Un trazo con artefacto no puede además medirse con un enlace, ser un elemento o un muro: se contaría dos veces.
--
-- Aditiva e idempotente. Reversible con su baja.
-- ============================================================

create table if not exists artefacto (
  id              uuid primary key default gen_random_uuid(),
  org_id          uuid not null references organizacion(id) on delete cascade,
  raiz_id         uuid not null,
  version         integer not null default 1,
  vigente         boolean not null default true,
  nombre          text not null,
  forma           text not null,
  clave           text,
  clave_propuesta text,
  unidad_id       uuid,
  familia_id      uuid,
  rama            text,
  simbolo         text,
  tipos           jsonb not null default '[]'::jsonb,
  validacion      text not null default 'por_validar',
  propuso_id      uuid references usuario(id) on delete set null,
  propuso_rol     text,
  validada_por    uuid references usuario(id) on delete set null,
  validada_en     timestamptz,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  constraint ck_artefacto_nombre check (length(btrim(nombre)) between 1 and 80),
  constraint ck_artefacto_forma check (forma in ('punto', 'linea', 'area', 'vano')),
  constraint ck_artefacto_version check (version >= 1),
  constraint ck_artefacto_clave check (clave is null or (length(clave) between 1 and 40 and clave = btrim(clave) and clave !~ '\s')),
  constraint ck_artefacto_clave_propuesta
    check (clave_propuesta is null or (length(clave_propuesta) between 1 and 40 and clave_propuesta = btrim(clave_propuesta) and clave_propuesta !~ '\s')),
  constraint ck_artefacto_rama check (rama is null or length(btrim(rama)) between 1 and 160),
  constraint ck_artefacto_simbolo check (simbolo is null or length(btrim(simbolo)) between 1 and 6),
  constraint ck_artefacto_tipos check (jsonb_typeof(tipos) = 'array'),
  constraint ck_artefacto_validacion check (validacion in ('por_validar', 'validada')),
  constraint ck_artefacto_validada check ((validacion = 'validada') = (validada_por is not null and validada_en is not null)),
  constraint uq_artefacto_org unique (org_id, id),
  constraint fk_artefacto_unidad foreign key (org_id, unidad_id) references artefacto_unidad (org_id, id) on delete restrict,
  constraint fk_artefacto_familia foreign key (org_id, familia_id) references artefacto_familia (org_id, id) on delete restrict
);
create unique index if not exists ux_artefacto_nombre on artefacto (org_id, lower(nombre)) where vigente;
create unique index if not exists ux_artefacto_version on artefacto (raiz_id, version);
create unique index if not exists ux_artefacto_vigente on artefacto (raiz_id) where vigente;
create unique index if not exists ux_artefacto_clave on artefacto (org_id, upper(clave)) where vigente and clave is not null;
drop trigger if exists trg_artefacto_touch on artefacto;
select app.attach_touch('artefacto');

create table if not exists artefacto_elemento (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references organizacion(id) on delete cascade,
  artefacto_id uuid not null,
  uid          text not null,
  orden        integer not null default 0,
  nombre       text not null,
  servicio     text,
  regla        text not null,
  cantidad     numeric(14,4) not null,
  cada_m       numeric(8,3),
  con_extremos boolean not null default false,
  lados        smallint,
  lugar        text not null default 'su_nivel',
  va           boolean not null default true,
  tipos        text[],
  constraint uq_artefacto_elemento_org unique (org_id, id),
  constraint uq_artefacto_elemento_uid unique (artefacto_id, uid),
  constraint fk_artefacto_elemento foreign key (org_id, artefacto_id) references artefacto (org_id, id) on delete cascade,
  constraint ck_artefacto_elemento_nombre check (length(btrim(nombre)) between 1 and 80),
  constraint ck_artefacto_elemento_servicio check (servicio is null or servicio in ('hidraulica', 'sanitaria', 'gas', 'electrica')),
  constraint ck_artefacto_elemento_regla check (regla in ('por_pieza', 'por_metro', 'por_m2', 'por_metro_de_perimetro', 'por_metro_de_ancho', 'uno_cada')),
  constraint ck_artefacto_elemento_cantidad check (cantidad > 0 and (regla <> 'uno_cada' or cantidad = trunc(cantidad))),
  constraint ck_artefacto_elemento_extremos check (not con_extremos or regla = 'uno_cada'),
  constraint ck_artefacto_elemento_cada check ((regla = 'uno_cada') = (cada_m is not null) and (cada_m is null or cada_m > 0)),
  constraint ck_artefacto_elemento_lados check (lados is null or lados in (3, 4)),
  constraint ck_artefacto_elemento_lugar check (lugar in ('su_nivel', 'donde_arranca'))
);

create table if not exists artefacto_elemento_concepto (
  id          uuid primary key default gen_random_uuid(),
  org_id      uuid not null references organizacion(id) on delete cascade,
  elemento_id uuid not null,
  concepto_id uuid not null references concepto(id) on delete restrict,
  orden       integer not null default 0,
  etiqueta    text,
  constraint uq_artefacto_elemento_concepto unique (elemento_id, concepto_id),
  constraint fk_artefacto_elemento_concepto foreign key (org_id, elemento_id) references artefacto_elemento (org_id, id) on delete cascade,
  constraint ck_artefacto_elemento_concepto_etiqueta check (etiqueta is null or length(btrim(etiqueta)) between 1 and 60)
);
create index if not exists ix_artefacto_elemento_concepto_concepto on artefacto_elemento_concepto (concepto_id);

create table if not exists artefacto_colocado (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references organizacion(id) on delete cascade,
  obra_id      uuid not null references obra(id) on delete cascade,
  trazo_id     uuid references trazo(id) on delete cascade,
  vano_id      uuid references vano(id) on delete cascade,
  artefacto_id uuid not null,
  tipo         text,
  espacio_id   uuid references espacio(id) on delete set null,
  opciones     jsonb not null default '{}'::jsonb,
  autor_id     uuid references usuario(id) on delete set null,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  constraint fk_artefacto_colocado foreign key (org_id, artefacto_id) references artefacto (org_id, id) on delete restrict,
  constraint ck_artefacto_colocado_donde check (num_nonnulls(trazo_id, vano_id) = 1),
  constraint ck_artefacto_colocado_opciones check (jsonb_typeof(opciones) = 'object')
);
create unique index if not exists ux_artefacto_colocado_trazo on artefacto_colocado (trazo_id) where trazo_id is not null;
create unique index if not exists ux_artefacto_colocado_vano on artefacto_colocado (vano_id) where vano_id is not null;
create index if not exists ix_artefacto_colocado_obra on artefacto_colocado (obra_id);
create index if not exists ix_artefacto_colocado_artefacto on artefacto_colocado (artefacto_id);
drop trigger if exists trg_artefacto_colocado_touch on artefacto_colocado;
select app.attach_touch('artefacto_colocado');

comment on table artefacto is 'El artefacto general (0231): un conjunto de elementos que se traza con punto, línea, área o sobre una puerta o ventana. El de muro vive en muro_plantilla.';
comment on column artefacto.rama is 'El nombre de la rama del presupuesto donde caen sus conceptos (0231). NULL = la regla de siempre.';
comment on table artefacto_colocado is 'Un artefacto puesto en el plano (0231), en la versión con que se puso.';

-- La clave ------------------------------------------------------------------------------------------------------------------------------------

-- Solo Control de obra la fija o la cambia; una versión nueva hereda la de su raíz.
create or replace function app.guardar_clave_de_artefacto_general() returns trigger
language plpgsql security invoker as $$
declare
  v_rol text := app.current_rol()::text;
begin
  if v_rol is null or v_rol = 'control_obra' then
    return new;
  end if;
  if tg_op = 'UPDATE' then
    if new.clave is distinct from old.clave then
      raise exception 'Solo Control de obra fija o cambia la clave de un artefacto; propón la tuya en la clave propuesta.' using errcode = '42501';
    end if;
  elsif new.clave is not null and not exists (select 1 from artefacto a where a.raiz_id = new.raiz_id and a.clave = new.clave) then
    raise exception 'Solo Control de obra fija o cambia la clave de un artefacto; propón la tuya en la clave propuesta.' using errcode = '42501';
  end if;
  return new;
end;
$$;
drop trigger if exists trg_artefacto_clave on artefacto;
create trigger trg_artefacto_clave before insert or update of clave on artefacto
  for each row execute function app.guardar_clave_de_artefacto_general();

-- Única entre los dos catálogos: un artefacto vigente y un muro vigente de la organización no comparten clave. El candado evita que dos
-- transacciones se la queden a la vez. El mensaje nombra el índice de la tabla que escribe, que es lo que reconoce la aplicación.
create or replace function app.exigir_clave_unica_de_artefacto() returns trigger
language plpgsql security invoker set search_path = public, pg_temp as $$
begin
  if new.clave is null or not new.vigente then
    return new;
  end if;
  perform pg_advisory_xact_lock(hashtextextended(new.org_id::text || '|clave-de-artefacto|' || upper(new.clave), 0));
  if (tg_table_name = 'artefacto' and exists (select 1 from muro_plantilla m where m.org_id = new.org_id and m.vigente and upper(m.clave) = upper(new.clave)))
     or (tg_table_name = 'muro_plantilla' and exists (select 1 from artefacto a where a.org_id = new.org_id and a.vigente and upper(a.clave) = upper(new.clave))) then
    raise exception 'Ya hay un artefacto con esa clave (ux_%_clave).', tg_table_name using errcode = 'unique_violation';
  end if;
  return new;
end;
$$;
drop trigger if exists trg_artefacto_clave_unica on artefacto;
create trigger trg_artefacto_clave_unica before insert or update of clave, vigente on artefacto
  for each row execute function app.exigir_clave_unica_de_artefacto();
drop trigger if exists trg_muro_plantilla_clave_unica on muro_plantilla;
create trigger trg_muro_plantilla_clave_unica before insert or update of clave, vigente on muro_plantilla
  for each row execute function app.exigir_clave_unica_de_artefacto();

-- Solo Control de obra valida.
create or replace function app.guardar_validacion_de_artefacto() returns trigger
language plpgsql security invoker as $$
begin
  if app.current_rol()::text is not null and app.current_rol()::text <> 'control_obra' and new.validacion = 'validada' then
    raise exception 'Solo Control de obra valida un artefacto.' using errcode = '42501';
  end if;
  return new;
end;
$$;
drop trigger if exists trg_artefacto_validacion on artefacto;
create trigger trg_artefacto_validacion before insert or update of validacion on artefacto
  for each row execute function app.guardar_validacion_de_artefacto();

-- No se cuenta dos veces ----------------------------------------------------------------------------------------------------------------------

-- Lo que ya lleva artefacto no puede además medirse con un enlace, ni volverse otra cosa: elemento, muro, losa, domo, salida, recorrido, cimiento…
create or replace function app.exigir_trazo_sin_artefacto() returns trigger
language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  v_trazo uuid;
begin
  if tg_table_name = 'enlace_cuantificacion' then
    if not new.vigente then
      return new;
    end if;
    v_trazo := new.trazo_id;
  elsif tg_table_name = 'trazo' then
    if num_nonnulls(new.elemento_parametrico_id, new.muro_plantilla_id, new.grosor_m, new.losa_zona_id, new.domo_id) = 0 then
      return new;
    end if;
    v_trazo := new.id;
  else
    v_trazo := (to_jsonb(new) ->> 'trazo_id')::uuid;
    if tg_table_name = 'relleno_bajada' and not exists (select 1 from artefacto_colocado c where c.trazo_id = v_trazo) then
      v_trazo := (to_jsonb(new) ->> 'linea_trazo_id')::uuid;
    end if;
  end if;
  if exists (select 1 from artefacto_colocado c where c.trazo_id = v_trazo) then
    raise exception 'Ese trazo lleva un artefacto: quítaselo antes de medirlo de otra forma (artefacto_en_el_trazo).' using errcode = 'check_violation';
  end if;
  return new;
end;
$$;
drop trigger if exists trg_enlace_sin_artefacto on enlace_cuantificacion;
create trigger trg_enlace_sin_artefacto before insert or update of vigente, trazo_id on enlace_cuantificacion
  for each row execute function app.exigir_trazo_sin_artefacto();
drop trigger if exists trg_trazo_sin_artefacto on trazo;
create trigger trg_trazo_sin_artefacto before update of elemento_parametrico_id, muro_plantilla_id, grosor_m, losa_zona_id, domo_id on trazo
  for each row execute function app.exigir_trazo_sin_artefacto();
do $$
declare
  t text;
begin
  foreach t in array array['muro_tramo', 'instalacion_electrica_zona', 'instalacion_gas_zona', 'instalacion_hidrosanitaria_zona', 'muro_concreto_zona',
                           'cimiento_zona', 'zapata_corrida_zona', 'relleno_zona', 'relleno_bajada', 'escalera_zona', 'escalera_descanso', 'losa_elemento',
                           'origen_de_instalacion'] loop
    execute format('drop trigger if exists %I on %I', 'trg_' || t || '_sin_artefacto', t);
    execute format('create trigger %I before insert or update of %s on %I for each row execute function app.exigir_trazo_sin_artefacto()',
                   'trg_' || t || '_sin_artefacto', case when t = 'relleno_bajada' then 'trazo_id, linea_trazo_id' else 'trazo_id' end, t);
  end loop;
end $$;

-- RLS ------------------------------------------------------------------------------------------------------------------------------------------

alter table artefacto enable row level security;
alter table artefacto_elemento enable row level security;
alter table artefacto_elemento_concepto enable row level security;
alter table artefacto_colocado enable row level security;

do $$
declare
  t text;
begin
  foreach t in array array['artefacto', 'artefacto_elemento', 'artefacto_elemento_concepto'] loop
    execute format('drop policy if exists %I on %I', t || '_lectura', t);
    execute format('create policy %I on %I for select using (org_id = app.current_org_id())', t || '_lectura', t);
    execute format('drop policy if exists %I on %I', t || '_escritura', t);
    execute format(
      'create policy %I on %I for all using (org_id = app.current_org_id() and app.current_rol()::text in (''control_obra'', ''costos'')) '
      'with check (org_id = app.current_org_id() and app.current_rol()::text in (''control_obra'', ''costos''))', t || '_escritura', t);
  end loop;
end $$;

drop policy if exists artefacto_colocado_de_la_obra on artefacto_colocado;
create policy artefacto_colocado_de_la_obra on artefacto_colocado
  using (org_id = app.current_org_id() and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id));

grant select, insert, update, delete on artefacto, artefacto_elemento, artefacto_elemento_concepto, artefacto_colocado to authenticated, obractrl_api;
