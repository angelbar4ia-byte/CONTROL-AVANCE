-- ============================================================
-- ObraCtrl · 0197 · Alineación declarada de dos hojas del mismo nivel (ruteo de recorridos de instalaciones entre hojas; decisión del usuario del 2026-12-14)
--
-- Cada hoja de plano tiene sus propias coordenadas (SRID 0) y NO comparten origen: el recorrido de una instalación trazado en la hoja de instalaciones no podía leer los muros de la hoja de
-- arquitectura. Esta migración guarda la relación entre las dos hojas **tal como la declara y la confirma una persona**: dos pares de puntos homólogos (la misma esquina o el mismo eje en
-- cada hoja). De ahí se calcula una semejanza (traslación, giro y escala uniforme, sin espejo) que lleva los puntos de la hoja BASE a las coordenadas de la hoja de instalaciones
-- (`z_hoja = a · z_base + t`, `domain/cuantificacion/alineacion_de_hojas.py`).
--
--   · `plano_alineacion`: una por hoja de instalaciones (`plano_id`); la hoja base (`plano_base_id`) es otra hoja de la MISMA obra y del MISMO nivel (por defecto la de arquitectura; la
--     aplicación la sugiere y la persona la confirma).
--   · Se guardan los cuatro puntos, la transformación calculada, el error de ajuste (`residuo_m`, `discrepancia_de_escala`), quién la confirmó y cuándo, y **con qué versión y qué escala
--     estaba cada hoja**. Si después cambia la `version` de cualquiera de las dos hojas o su `escala_m_por_unidad`, la alineación queda INVALIDADA sola (la aplicación lo detecta al leerla:
--     comparar lo guardado contra la hoja actual) y no se usa hasta que se vuelva a confirmar.
--   · No se puede confirmar un ajuste que se pase de tolerancia: lo vigilan el dominio y esta tabla (los topes de abajo son los mismos de `alineacion_de_hojas.py`; hay una prueba que los compara):
--       discrepancia_de_escala <= 0.02   (la escala implícita del ajuste se aparta ≤ 2 % de las escalas calibradas)
--       residuo_m              <= 0.15   (ningún punto queda a más de 15 cm de donde lo ponen las escalas calibradas)
--       distancia mínima entre los dos puntos de cada hoja: 1 m.
--   · RLS como los orígenes de instalación (0175): lo lee quien ve la obra; solo Control de obra confirma, cambia o borra.
--
-- NINGUNA cantidad cambia: sin una alineación todo el ruteo se comporta como antes. NUNCA toca catálogo (conceptos, insumos, APU, precios), prototipos ni usuarios, roles y organización.
-- Aditiva y reversible; se puede volver a correr.
-- ============================================================

create table if not exists plano_alineacion (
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
  constraint ck_plano_alineacion_otra_hoja check (plano_id <> plano_base_id),
  constraint ck_plano_alineacion_escala check (escala > 0 and escala_plano_m_por_unidad > 0 and escala_base_m_por_unidad > 0),
  constraint ck_plano_alineacion_finitos check (
    a1_x between -1e12 and 1e12 and a1_y between -1e12 and 1e12 and a2_x between -1e12 and 1e12 and a2_y between -1e12 and 1e12
    and b1_x between -1e12 and 1e12 and b1_y between -1e12 and 1e12 and b2_x between -1e12 and 1e12 and b2_y between -1e12 and 1e12
    and giro_rad between -7 and 7 and tx between -1e12 and 1e12 and ty between -1e12 and 1e12),
  constraint ck_plano_alineacion_distancia_minima check (distancia_hoja_m >= 1 and distancia_base_m >= 1),
  constraint ck_plano_alineacion_tolerancia check (discrepancia_de_escala <= 0.02 and residuo_m <= 0.15),
  constraint ck_plano_alineacion_versiones check (version_plano > 0 and version_base > 0)
);
-- Una hoja de instalaciones tiene UNA alineación (confirmar otra reemplaza la anterior).
create unique index if not exists ux_plano_alineacion_plano on plano_alineacion (plano_id);
create index if not exists ix_plano_alineacion_base on plano_alineacion (plano_base_id);
create index if not exists ix_plano_alineacion_obra on plano_alineacion (org_id, obra_id);
select app.attach_touch('plano_alineacion');
comment on table plano_alineacion is
  'La alineación declarada y confirmada de una hoja de instalaciones con otra hoja base del mismo nivel y la misma obra: dos pares de puntos homólogos y la semejanza que sale de ellos. Se invalida sola si cambia la versión o la escala de cualquiera de las dos hojas (0197).';
comment on column plano_alineacion.plano_id is 'La hoja de instalaciones: sus recorridos se rutean por los muros de la hoja base llevados a sus coordenadas (0197).';
comment on column plano_alineacion.plano_base_id is 'La hoja base (por defecto la de arquitectura del nivel): de ella se leen los muros (0197).';
comment on column plano_alineacion.escala is 'Escala uniforme de la semejanza hoja base → hoja de instalaciones (unidades de la hoja por unidad de la base) (0197).';
comment on column plano_alineacion.residuo_m is '|dA − dB| / 2: cuánto queda cada punto (m) de donde lo ponen las escalas calibradas; tope 0.15 m (0197).';
comment on column plano_alineacion.discrepancia_de_escala is '|dA − dB| / media: cuánto se aparta la escala implícita de las calibradas (fracción); tope 0.02 (0197).';

-- La hoja base es de la misma obra y del mismo nivel que la hoja de instalaciones, y las dos tienen nivel.
create or replace function app.plano_alineacion_valida() returns trigger
language plpgsql
as $$
declare
  h record;
  b record;
begin
  select obra_id, nivel_de_obra_id into h from plano where id = new.plano_id;
  select obra_id, nivel_de_obra_id into b from plano where id = new.plano_base_id;
  if h.obra_id is distinct from new.obra_id or b.obra_id is distinct from new.obra_id then
    raise exception 'Las dos hojas de la alineación deben ser de su obra.' using errcode = '23514';
  end if;
  if h.nivel_de_obra_id is null or b.nivel_de_obra_id is distinct from h.nivel_de_obra_id then
    raise exception 'Las dos hojas de la alineación deben ser del mismo nivel.' using errcode = '23514';
  end if;
  return new;
end;
$$;
drop trigger if exists plano_alineacion_valida on plano_alineacion;
create trigger plano_alineacion_valida before insert or update of plano_id, plano_base_id, obra_id on plano_alineacion
  for each row execute function app.plano_alineacion_valida();

alter table plano_alineacion enable row level security;
drop policy if exists plano_alineacion_lectura on plano_alineacion;
create policy plano_alineacion_lectura on plano_alineacion
  for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
drop policy if exists plano_alineacion_alta on plano_alineacion;
create policy plano_alineacion_alta on plano_alineacion
  for insert with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists plano_alineacion_cambio on plano_alineacion;
create policy plano_alineacion_cambio on plano_alineacion
  for update using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists plano_alineacion_baja on plano_alineacion;
create policy plano_alineacion_baja on plano_alineacion
  for delete using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
grant select, insert, update, delete on plano_alineacion to authenticated, obractrl_api;
