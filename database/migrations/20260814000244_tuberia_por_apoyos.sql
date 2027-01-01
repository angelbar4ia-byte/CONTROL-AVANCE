-- ============================================================
-- ObraCtrl · 0244 · La tubería por contratrabes y trabes (reglas aprobadas el 2027-01-01)
--
--   · `plano_apoyo`: de una hoja, qué hoja de OTRO nivel de la misma obra tiene lo que la sostiene (la de cimentación para planta baja; la del piso de abajo para una planta alta).
--     Las columnas, los topes y la invalidez por versión o escala son los de `plano_alineacion` (0197). Va en tabla aparte: quien lee `plano_alineacion` no cambia. No se adivina:
--     la deja la copia de planta baja a cimentación o la confirma Control de obra.
--   · `artefacto_colocado.trazado`: el tramo de línea principal que propuso el sistema es `auto` y se rehace solo; lo dibujado por una persona es `manual` (lo de siempre).
--   · `instalacion_gas_zona.compartido`: el recorrido de gas que salió del árbol de la hoja reparte con los demás lo que le sobra a cada aparato. En lo ya guardado queda en falso,
--     así que ninguna cantidad cambia.
--
-- Aditiva y reversible; se puede volver a correr.
-- ============================================================

create table if not exists plano_apoyo (
  id                         uuid primary key default gen_random_uuid(),
  org_id                     uuid not null references organizacion(id) on delete cascade,
  obra_id                    uuid not null references obra(id) on delete cascade,
  plano_id                   uuid not null references plano(id) on delete cascade,
  plano_base_id              uuid not null references plano(id) on delete cascade,
  -- Los dos pares homólogos: (a1, a2) en la hoja de instalaciones y (b1, b2) en la hoja base, en coordenadas de plano de cada una.
  a1_x                       double precision not null,
  a1_y                       double precision not null,
  a2_x                       double precision not null,
  a2_y                       double precision not null,
  b1_x                       double precision not null,
  b1_y                       double precision not null,
  b2_x                       double precision not null,
  b2_y                       double precision not null,
  -- La semejanza hoja base → hoja de instalaciones: escala uniforme, giro (radianes, de +x hacia +y) y traslación.
  escala                     double precision not null,
  giro_rad                   double precision not null,
  tx                         double precision not null,
  ty                         double precision not null,
  -- El error de ajuste contra las escalas calibradas.
  distancia_hoja_m           double precision not null,
  distancia_base_m           double precision not null,
  residuo_m                  double precision not null,
  discrepancia_de_escala     double precision not null,
  -- Con qué estaban las hojas al confirmar: si cambian, la alineación se invalida sola.
  version_plano              integer not null,
  version_base               integer not null,
  escala_plano_m_por_unidad  numeric(18,9) not null,
  escala_base_m_por_unidad   numeric(18,9) not null,
  confirmada_por             uuid references usuario(id) on delete set null,
  confirmada_en              timestamptz not null default now(),
  created_at                 timestamptz not null default now(),
  updated_at                 timestamptz not null default now(),
  constraint ck_plano_apoyo_otra_hoja check (plano_id <> plano_base_id),
  constraint ck_plano_apoyo_escala check (escala > 0 and escala_plano_m_por_unidad > 0 and escala_base_m_por_unidad > 0),
  constraint ck_plano_apoyo_finitos check (
    a1_x between -1e12 and 1e12 and a1_y between -1e12 and 1e12 and a2_x between -1e12 and 1e12 and a2_y between -1e12 and 1e12
    and b1_x between -1e12 and 1e12 and b1_y between -1e12 and 1e12 and b2_x between -1e12 and 1e12 and b2_y between -1e12 and 1e12
    and giro_rad between -7 and 7 and tx between -1e12 and 1e12 and ty between -1e12 and 1e12),
  constraint ck_plano_apoyo_distancia_minima check (distancia_hoja_m >= 1 and distancia_base_m >= 1),
  constraint ck_plano_apoyo_tolerancia check (discrepancia_de_escala <= 0.02 and residuo_m <= 0.15),
  constraint ck_plano_apoyo_versiones check (version_plano > 0 and version_base > 0)
);
-- Una hoja de instalaciones tiene UNA alineación (confirmar otra reemplaza la anterior).
create unique index if not exists ux_plano_apoyo_plano on plano_apoyo (plano_id);
create index if not exists ix_plano_apoyo_base on plano_apoyo (plano_base_id);
create index if not exists ix_plano_apoyo_obra on plano_apoyo (org_id, obra_id);
select app.attach_touch('plano_apoyo');
comment on table plano_apoyo is
  'La hoja de otro nivel que tiene lo que sostiene a esta (contratrabes o trabes): dos pares de puntos homólogos y la semejanza que sale de ellos. Se invalida sola si cambia la versión o la escala de cualquiera de las dos (0244).';
comment on column plano_apoyo.plano_id is 'La hoja cuya tubería sigue los apoyos (0244).';
comment on column plano_apoyo.plano_base_id is 'La hoja de apoyo: de ella se leen las contratrabes y las trabes (0244).';

-- La hoja de apoyo es de la misma obra y de OTRO nivel, y las dos tienen nivel.
create or replace function app.plano_apoyo_valido() returns trigger
language plpgsql
as $$
declare
  h record;
  b record;
begin
  select obra_id, nivel_de_obra_id into h from plano where id = new.plano_id;
  select obra_id, nivel_de_obra_id into b from plano where id = new.plano_base_id;
  if h.obra_id is distinct from new.obra_id or b.obra_id is distinct from new.obra_id then
    raise exception 'La hoja y su hoja de apoyo deben ser de su obra.' using errcode = '23514';
  end if;
  if h.nivel_de_obra_id is null or b.nivel_de_obra_id is null or b.nivel_de_obra_id = h.nivel_de_obra_id then
    raise exception 'La hoja de apoyo es de otro nivel que la hoja que sostiene.' using errcode = '23514';
  end if;
  return new;
end;
$$;
drop trigger if exists plano_apoyo_valido on plano_apoyo;
create trigger plano_apoyo_valido before insert or update of plano_id, plano_base_id, obra_id on plano_apoyo
  for each row execute function app.plano_apoyo_valido();

alter table plano_apoyo enable row level security;
drop policy if exists plano_apoyo_lectura on plano_apoyo;
create policy plano_apoyo_lectura on plano_apoyo
  for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
drop policy if exists plano_apoyo_alta on plano_apoyo;
create policy plano_apoyo_alta on plano_apoyo
  for insert with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists plano_apoyo_cambio on plano_apoyo;
create policy plano_apoyo_cambio on plano_apoyo
  for update using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists plano_apoyo_baja on plano_apoyo;
create policy plano_apoyo_baja on plano_apoyo
  for delete using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
grant select, insert, update, delete on plano_apoyo to authenticated, obractrl_api;

alter table artefacto_colocado add column if not exists trazado text not null default 'manual';
alter table artefacto_colocado drop constraint if exists ck_artefacto_colocado_trazado;
alter table artefacto_colocado add constraint ck_artefacto_colocado_trazado check (trazado in ('manual', 'auto'));
comment on column artefacto_colocado.trazado is 'Solo un tramo de línea principal: `auto` lo propuso el sistema y se rehace solo (0244).';

alter table instalacion_gas_zona add column if not exists compartido boolean not null default false;
comment on column instalacion_gas_zona.compartido is 'Solo REC-GAS: salió del árbol de la hoja y reparte el exceso con los demás que comparten (0244).';
