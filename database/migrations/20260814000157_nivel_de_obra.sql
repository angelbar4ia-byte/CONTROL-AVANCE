-- ============================================================
-- ObraCtrl · 0157 · Nivel de obra con cotas (fase 1.1 del reordenamiento del Cuantificador, D-659)
--
-- Hasta hoy «nivel» eran cuatro datos sueltos (el catálogo `nivel`, el texto de la zona de losa, el nivel del muro y el del espacio) y el plano
-- no tenía nivel. Aquí nace el NIVEL DE OBRA: el nivel del catálogo, en una obra, con sus cotas:
--   · `cota_piso_m`        : dónde queda su piso terminado (el piso terminado de PB = 0; la cimentación queda por debajo).
--   · `altura_entrepiso_m` : de su piso al piso del nivel de arriba (piso a piso).
--   · `espesor_losa_m`     : espesor de su losa. De la altura de entrepiso y el espesor sale la altura LIBRE (la del muro bajo losa).
-- Las cotas son de la obra y no del catálogo: dos obras de la misma organización tienen entrepisos distintos. Un nivel es de una de tres
-- clases: `cimentacion` (número de nivel 0), `planta` (1, 2, 3…) y `azotea` (la última planta + 1).
-- Cada hoja de plano apunta a su nivel (`plano.nivel_de_obra_id`): lo que se traza en ella hereda ese nivel cuando no tiene otro.
--
-- Se amplía el rango del número de nivel del catálogo: de 1..99 a 0..100 (cimentación = 0; azotea = último + 1).
--
-- Solo Control de obra escribe niveles; los demás roles que ven la obra los leen. Aditiva y reversible: una hoja sin nivel, un muro sin nivel y
-- una zona de losa se comportan exactamente como hasta hoy (nada de lo guardado cambia). La migración se puede volver a correr.
-- ============================================================

alter table nivel drop constraint if exists ck_nivel_numero_de_nivel;
alter table nivel add constraint ck_nivel_numero_de_nivel check (numero_de_nivel is null or numero_de_nivel between 0 and 100);
comment on column nivel.numero_de_nivel is
  'Número de nivel del contexto (cimentación = 0, PB = 1, azotea = última planta + 1; 0 a 100) con el que se eligen los conceptos de un elemento; explícito cuando hay saltos de nivel. Sin él se usa `orden` si los niveles son consecutivos (0141, 0157).';

create table if not exists nivel_de_obra (
  id                 uuid primary key default gen_random_uuid(),
  org_id             uuid not null references organizacion(id) on delete cascade,
  obra_id            uuid not null references obra(id) on delete cascade,
  nivel_id           uuid not null references nivel(id) on delete restrict,
  tipo               text not null default 'planta',
  cota_piso_m        numeric(8,3),
  altura_entrepiso_m numeric(8,3),
  espesor_losa_m     numeric(6,3),
  autor_id           uuid references usuario(id) on delete set null,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  constraint ck_nivel_de_obra_tipo check (tipo in ('cimentacion', 'planta', 'azotea')),
  constraint ck_nivel_de_obra_cota check (cota_piso_m is null or cota_piso_m between -30 and 100),
  constraint ck_nivel_de_obra_entrepiso check (altura_entrepiso_m is null or (altura_entrepiso_m > 0 and altura_entrepiso_m <= 30)),
  constraint ck_nivel_de_obra_espesor check (espesor_losa_m is null or (espesor_losa_m > 0 and espesor_losa_m <= 3)),
  -- La altura libre (entrepiso − espesor) tiene que quedar positiva.
  constraint ck_nivel_de_obra_libre check (altura_entrepiso_m is null or espesor_losa_m is null or altura_entrepiso_m > espesor_losa_m),
  -- Para que una hoja solo pueda apuntar a un nivel de SU obra (llave compuesta).
  constraint ux_nivel_de_obra_id_obra unique (id, obra_id),
  constraint ux_nivel_de_obra_nivel unique (obra_id, nivel_id)
);
-- Una obra tiene una sola cimentación y una sola azotea.
create unique index if not exists ux_nivel_de_obra_cimentacion on nivel_de_obra (obra_id) where tipo = 'cimentacion';
create unique index if not exists ux_nivel_de_obra_azotea on nivel_de_obra (obra_id) where tipo = 'azotea';
create index if not exists ix_nivel_de_obra_obra on nivel_de_obra (org_id, obra_id);
select app.attach_touch('nivel_de_obra');

comment on table nivel_de_obra is
  'Un nivel del catálogo en una obra, con sus cotas (piso, entrepiso, espesor de losa): el límite del Cuantificador. Cimentación = nivel 0, azotea = último + 1 (0157).';
comment on column nivel_de_obra.cota_piso_m is 'Cota del piso terminado del nivel respecto al piso terminado de PB (= 0); la cimentación queda por debajo; editable (0157).';
comment on column nivel_de_obra.altura_entrepiso_m is 'De su piso al piso del nivel de arriba (piso a piso); con el espesor de la losa da la altura libre del muro bajo losa (0157).';
comment on column nivel_de_obra.espesor_losa_m is 'Espesor de la losa del nivel; entrepiso menos espesor es la altura libre (0157).';

-- La hoja de plano pertenece a un nivel de SU obra; quitar el nivel deja la hoja sin nivel (no la borra).
alter table plano add column if not exists nivel_de_obra_id uuid;
alter table plano drop constraint if exists plano_nivel_de_obra_fkey;
alter table plano
  add constraint plano_nivel_de_obra_fkey foreign key (nivel_de_obra_id, obra_id)
  references nivel_de_obra (id, obra_id) on delete set null (nivel_de_obra_id);
create index if not exists ix_plano_nivel_de_obra on plano (nivel_de_obra_id) where nivel_de_obra_id is not null;
comment on column plano.nivel_de_obra_id is 'El nivel de obra al que pertenece la hoja: lo que se traza en ella hereda ese nivel cuando no tiene otro; null = sin asignar (0157).';

-- RLS: se lee dentro de la organización y de las obras que el rol ve; solo Control de obra escribe niveles.
alter table nivel_de_obra enable row level security;
drop policy if exists nivel_de_obra_lectura on nivel_de_obra;
create policy nivel_de_obra_lectura on nivel_de_obra
  for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
drop policy if exists nivel_de_obra_alta on nivel_de_obra;
create policy nivel_de_obra_alta on nivel_de_obra
  for insert with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists nivel_de_obra_cambio on nivel_de_obra;
create policy nivel_de_obra_cambio on nivel_de_obra
  for update
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists nivel_de_obra_baja on nivel_de_obra;
create policy nivel_de_obra_baja on nivel_de_obra
  for delete using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
grant select, insert, update, delete on nivel_de_obra to authenticated, obractrl_api;
