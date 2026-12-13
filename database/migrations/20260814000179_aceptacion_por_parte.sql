-- ============================================================
-- ObraCtrl · 0179 · Aceptación por parte con resumen de diferencias (fase 4.1 del reordenamiento del Cuantificador, D-659 §4)
--
-- Medir ya no mueve el presupuesto: `actividad.cant_base` solo cambia cuando una PARTE se acepta al enviarla a presupuesto. Esta migración guarda lo que cada aceptación
-- cambió, para poder mostrar el resumen de diferencias aunque luego la cantidad vuelva a cambiar:
--
--   · `parte_aceptacion`        una por parte aceptada: quién, cuándo, el importe de la parte antes y después, y de qué árbol se clonó el propio de la obra
--                               (la primera aceptación de una obra con árbol compartido crea su árbol propio; `arbol_clonado_de` es el prototipo del que salió).
--   · `parte_aceptacion_linea`  una por cada actividad cuya cantidad cambió: cantidad antes, cantidad después, precio de la actividad y diferencia de importe.
--
-- Solo se agregan filas (patrón de `parte_transicion`): nadie las reescribe ni las borra. No toca catálogo, prototipos, presupuestos base ni usuarios. Aditiva y reversible.
-- ============================================================
create table if not exists parte_aceptacion (
  id               uuid primary key default gen_random_uuid(),
  org_id           uuid not null references organizacion(id) on delete cascade,
  obra_id          uuid not null references obra(id) on delete cascade,
  clave            text not null,
  usuario_id       uuid not null references usuario(id),
  rol              text not null,
  nota             text,
  importe_antes    numeric(18,2) not null,
  importe_despues  numeric(18,2) not null,
  n_cambios        integer not null default 0,
  arbol_clonado_de uuid references prototipo(id) on delete set null,
  aceptada_en      timestamptz not null default now(),
  constraint ck_parte_aceptacion_cambios check (n_cambios >= 0)
);
create index if not exists ix_parte_aceptacion_obra on parte_aceptacion (org_id, obra_id, aceptada_en desc);

create table if not exists parte_aceptacion_linea (
  id             uuid primary key default gen_random_uuid(),
  org_id         uuid not null references organizacion(id) on delete cascade,
  aceptacion_id  uuid not null references parte_aceptacion(id) on delete cascade,
  actividad_id   uuid references actividad(id) on delete set null,
  concepto_clave text,
  descripcion    text not null default '',
  cant_antes     numeric(18,6) not null,
  cant_despues   numeric(18,6) not null,
  precio         numeric(18,4) not null default 0,
  delta_importe  numeric(18,2) not null
);
create index if not exists ix_parte_aceptacion_linea_aceptacion on parte_aceptacion_linea (org_id, aceptacion_id);

comment on table parte_aceptacion is
  'Cada vez que una parte se aceptó al enviarla a presupuesto: quién, cuándo y cuánto cambió el importe de la parte (0179, D-659 §4). Solo se agrega.';
comment on table parte_aceptacion_linea is
  'Las actividades cuya cantidad cambió en una aceptación: cantidad antes y después, con el precio que traía la actividad (0179). Solo se agrega.';

alter table parte_aceptacion enable row level security;
drop policy if exists parte_aceptacion_lectura on parte_aceptacion;
create policy parte_aceptacion_lectura on parte_aceptacion
  for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
drop policy if exists parte_aceptacion_alta on parte_aceptacion;
create policy parte_aceptacion_alta on parte_aceptacion
  for insert with check (org_id = app.current_org_id() and app.obra_visible(obra_id));
grant select, insert on parte_aceptacion to authenticated, obractrl_api;
revoke update, delete, truncate on parte_aceptacion from authenticated, obractrl_api;

alter table parte_aceptacion_linea enable row level security;
drop policy if exists parte_aceptacion_linea_lectura on parte_aceptacion_linea;
create policy parte_aceptacion_linea_lectura on parte_aceptacion_linea
  for select using (
    org_id = app.current_org_id()
    and exists (select 1 from parte_aceptacion a where a.id = aceptacion_id and app.obra_visible(a.obra_id))
  );
drop policy if exists parte_aceptacion_linea_alta on parte_aceptacion_linea;
create policy parte_aceptacion_linea_alta on parte_aceptacion_linea
  for insert with check (
    org_id = app.current_org_id()
    and exists (select 1 from parte_aceptacion a where a.id = aceptacion_id and app.obra_visible(a.obra_id))
  );
grant select, insert on parte_aceptacion_linea to authenticated, obractrl_api;
revoke update, delete, truncate on parte_aceptacion_linea from authenticated, obractrl_api;
