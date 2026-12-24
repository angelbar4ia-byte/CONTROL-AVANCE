-- 0233 · Los muebles de instalación completos (I1): un punto pone agua, drenaje, gas, eléctrica y el aparato.
--
--  * `recorrido_de_artefacto`: qué recorrido salió de qué elemento de qué mueble puesto. Las conexiones de salida a recorrido de cada instalación no cambian.
--  * `juego_de_muebles` y sus piezas: varios muebles que se ponen de un clic, con su acomodo.
--  * `artefacto_colocado.giro_grados`: hacia dónde mira el símbolo en el plano.
--  * Los recorridos AUTOMÁTICOS los escribe todo el que puede poner un mueble (salen con él). Las salidas, los recorridos hechos a mano, las conexiones y
--    los orígenes siguen siendo solo de Control de obra.

alter table artefacto_colocado add column if not exists giro_grados numeric(5,1) not null default 0;

create table if not exists recorrido_de_artefacto (
  id               uuid primary key default gen_random_uuid(),
  org_id           uuid not null references organizacion(id) on delete cascade,
  obra_id          uuid not null references obra(id) on delete cascade,
  colocado_id      uuid not null references artefacto_colocado(id) on delete cascade,
  elemento_uid     text not null,
  familia          text not null check (familia in ('ducto', 'cable', 'tubo')),
  electrica_id     uuid references instalacion_electrica_zona(id) on delete cascade,
  hidrosanitaria_id uuid references instalacion_hidrosanitaria_zona(id) on delete cascade,
  gas_id           uuid references instalacion_gas_zona(id) on delete cascade,
  created_at       timestamptz not null default now(),
  constraint ck_recorrido_de_artefacto_uno check (num_nonnulls(electrica_id, hidrosanitaria_id, gas_id) = 1),
  constraint ux_recorrido_de_artefacto unique (colocado_id, elemento_uid, familia)
);
create index if not exists ix_recorrido_de_artefacto_electrica on recorrido_de_artefacto (electrica_id) where electrica_id is not null;
create index if not exists ix_recorrido_de_artefacto_hidrosanitaria on recorrido_de_artefacto (hidrosanitaria_id) where hidrosanitaria_id is not null;
create index if not exists ix_recorrido_de_artefacto_gas on recorrido_de_artefacto (gas_id) where gas_id is not null;
create index if not exists ix_recorrido_de_artefacto_obra on recorrido_de_artefacto (obra_id);

create table if not exists juego_de_muebles (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references organizacion(id) on delete cascade,
  nombre     text not null check (length(btrim(nombre)) between 1 and 60),
  orden      integer not null default 0,
  autor_id   uuid references usuario(id) on delete set null,
  created_at timestamptz not null default now()
);
create unique index if not exists ux_juego_de_muebles_nombre on juego_de_muebles (org_id, lower(btrim(nombre)));

create table if not exists juego_de_muebles_pieza (
  id                uuid primary key default gen_random_uuid(),
  org_id            uuid not null references organizacion(id) on delete cascade,
  juego_id          uuid not null references juego_de_muebles(id) on delete cascade,
  artefacto_raiz_id uuid not null references artefacto(id) on delete cascade,
  tipo              text,
  dx_m              numeric(8,3) not null,
  dy_m              numeric(8,3) not null,
  giro_grados       numeric(5,1) not null default 0 check (giro_grados >= 0 and giro_grados < 360),
  orden             integer not null default 0
);
create index if not exists ix_juego_de_muebles_pieza on juego_de_muebles_pieza (juego_id, orden);
create index if not exists ix_juego_de_muebles_pieza_raiz on juego_de_muebles_pieza (artefacto_raiz_id);

-- RLS ------------------------------------------------------------------------------------------------------------------------------------------

alter table recorrido_de_artefacto enable row level security;
alter table juego_de_muebles enable row level security;
alter table juego_de_muebles_pieza enable row level security;

drop policy if exists recorrido_de_artefacto_de_la_obra on recorrido_de_artefacto;
create policy recorrido_de_artefacto_de_la_obra on recorrido_de_artefacto
  using (org_id = app.current_org_id() and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id));

do $$
declare
  t text;
begin
  foreach t in array array['juego_de_muebles', 'juego_de_muebles_pieza'] loop
    execute format('drop policy if exists %I on %I', t || '_lectura', t);
    execute format('create policy %I on %I for select using (org_id = app.current_org_id())', t || '_lectura', t);
    execute format('drop policy if exists %I on %I', t || '_escritura', t);
    execute format(
      'create policy %I on %I for all using (org_id = app.current_org_id() and app.current_rol()::text in (''control_obra'', ''costos'')) '
      'with check (org_id = app.current_org_id() and app.current_rol()::text in (''control_obra'', ''costos''))', t || '_escritura', t);
  end loop;
  -- Políticas permisivas: se suman a las de Control de obra y solo alcanzan a un recorrido que traza el sistema.
  foreach t in array array['instalacion_electrica_zona', 'instalacion_hidrosanitaria_zona', 'instalacion_gas_zona'] loop
    execute format('drop policy if exists %I on %I', t || '_auto_alta', t);
    execute format(
      'create policy %I on %I for insert with check (org_id = app.current_org_id() and app.obra_visible(obra_id) '
      'and elemento_clave like ''REC-%%'' and trazado = ''auto'')', t || '_auto_alta', t);
    execute format('drop policy if exists %I on %I', t || '_auto_cambio', t);
    execute format(
      'create policy %I on %I for update using (org_id = app.current_org_id() and app.obra_visible(obra_id) '
      'and elemento_clave like ''REC-%%'' and trazado = ''auto'') with check (org_id = app.current_org_id() and app.obra_visible(obra_id) '
      'and elemento_clave like ''REC-%%'' and trazado = ''auto'')', t || '_auto_cambio', t);
    execute format('drop policy if exists %I on %I', t || '_auto_baja', t);
    execute format(
      'create policy %I on %I for delete using (org_id = app.current_org_id() and app.obra_visible(obra_id) '
      'and elemento_clave like ''REC-%%'' and trazado = ''auto'')', t || '_auto_baja', t);
  end loop;
end $$;

grant select, insert, update, delete on recorrido_de_artefacto, juego_de_muebles, juego_de_muebles_pieza to authenticated, obractrl_api;

-- El reinicio de organización también borra los artefactos generales y los juegos: sin esto, con un artefacto dado de alta fallaba al borrar sus conceptos.
create or replace function app.reiniciar_organizacion()
returns jsonb
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  v_org      uuid := app.current_org_id();
  v_tabla    text;
  v_borradas bigint;
  v_resumen  jsonb := '{}'::jsonb;
  v_tablas   text[] := array[
    -- tier 5: hojas sin nada propio que las referencie
    'registro_avance', 'estimacion_concepto', 'solicitud_cierre', 'revision_fisica',
    -- tier 4
    'incidencia_evento', 'cierre_obra_participacion', 'evaluacion_respuesta',
    'periodo_bloqueado', 'actividad',
    -- tier 3
    'salida_almacen', 'incidencia', 'cierre_obra', 'evaluacion', 'expediente_doc',
    'partida_presupuesto', 'programa_base_item', 'cuadrilla_integrante',
    'explosion', 'grupo_funcional_insumo', 'estimacion', 'programa_obra',
    -- tier 2
    'presupuesto', 'programa_base', 'cuadrilla_version', 'cpu', 'insumo',
    'residente_obra', 'obra', 'supervisor_cluster', 'supervisor_residente',
    'superintendente_usuario', 'prototipo_nodo',
    -- tier 1
    'cluster', 'prototipo', 'control_proyecto', 'contratista_frente',
    -- 0233: el artefacto general va antes que sus conceptos (sus elementos se van en cascada); los juegos, antes que él.
    'juego_de_muebles', 'artefacto',
    'cuadrilla', 'concepto', 'etapa_constructiva', 'grupo_funcional',
    'pendiente', 'carga_snapshot',
    -- tier 0: independientes + las 17 auditadas por bitacora (sin bitacora)
    'carga_datos', 'motivo_almacen', 'criterio_evaluacion', 'contratista',
    'unidad', 'nivel', 'tipo_de_espacio', 'frente', 'proyecto', 'familia', 'configuracion',
    'ancla_semana', 'mapeo', 'proceso', 'evidencia', 'notificacion',
    'dispositivo_push', 'idempotencia', 'calendario',
    -- absoluto al final: las 17 de arriba escriben aquí al borrarse
    'bitacora'
  ];
begin
  if v_org is null then
    raise exception 'Sin organización en el contexto de sesión.';
  end if;
  if app.current_rol() <> 'control_obra' then
    raise exception 'Solo Control de obra puede reiniciar la organización.'
      using errcode = '42501';
  end if;

  foreach v_tabla in array v_tablas loop
    execute format('delete from public.%I where org_id = $1', v_tabla)
      using v_org;
    get diagnostics v_borradas = row_count;
    if v_borradas > 0 then
      v_resumen := v_resumen || jsonb_build_object(v_tabla, v_borradas);
    end if;
  end loop;

  return v_resumen;
end;
$$;
