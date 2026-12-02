-- ============================================================
-- ObraCtrl · 0151 · El muro de concreto armado como elemento de la zona de losa
--
--   · `muro_concreto_zona`: un muro de concreto (MUR-CONCRETO, elemento nuevo de la biblioteca) medido sobre una línea del plano. Largo × altura × espesor:
--       - `trazo_id`                      : la línea del plano; su largo (con la escala) y su altura (cadena: trazo > zona de losa > altura base de la plantilla > 3.00 m)
--                                           se derivan al calcular; los vanos restan (todos menos el castillo). No se guardan.
--       - `espesor_cm`                    : editable por muro; 12 cm por omisión (conservador, a confirmar).
--       - `parrillas`                     : 1 (una, centrada) o 2 (una por cara).
--       - `varilla_vertical`, `separacion_vertical_cm`, `varilla_horizontal`, `separacion_horizontal_cm`: la parrilla de varillas (número de varilla 3 a 6; por omisión
--                                           no. 3 @ 20 cm en los dos sentidos, la del catálogo AUX-06010).
--       - `espacio_id` (0143)             : su cantidad se escribe en la partida de ese espacio, sin doble conteo.
--     Se paga con DOS conceptos nuevos propuestos, como los castillos: el concreto (EJ-850, m³) y el acero con cimbra (EJ-851, m²). Los conceptos se registran como
--     PROPUESTA en `propuesta_de_estructura` (0131): no hay tabla nueva para ellos ni se toca el catálogo. Sin precio ni destajo.
-- Solo Control de obra escribe. Aditiva y reversible: una zona sin muros de concreto se comporta igual que hoy.
-- ============================================================

create table if not exists muro_concreto_zona (
  id                       uuid primary key default gen_random_uuid(),
  org_id                   uuid not null references organizacion(id) on delete cascade,
  zona_id                  uuid not null references losa_zona(id) on delete cascade,
  elemento_clave           text not null,
  trazo_id                 uuid not null references trazo(id) on delete cascade,
  espesor_cm               numeric(6,1) not null default 12,
  parrillas                smallint not null default 1,
  varilla_vertical         smallint not null default 3,
  separacion_vertical_cm   numeric(5,1) not null default 20,
  varilla_horizontal       smallint not null default 3,
  separacion_horizontal_cm numeric(5,1) not null default 20,
  espacio_id               uuid references espacio(id) on delete set null,
  autor_id                 uuid references usuario(id) on delete set null,
  created_at               timestamptz not null default now(),
  updated_at               timestamptz not null default now(),
  constraint ck_muro_concreto_zona_clave check (elemento_clave in ('MUR-CONCRETO')),
  constraint ck_muro_concreto_zona_espesor check (espesor_cm between 8 and 100),
  constraint ck_muro_concreto_zona_parrillas check (parrillas in (1, 2)),
  constraint ck_muro_concreto_zona_varillas check (varilla_vertical between 3 and 6 and varilla_horizontal between 3 and 6),
  constraint ck_muro_concreto_zona_separaciones check (separacion_vertical_cm between 5 and 60 and separacion_horizontal_cm between 5 and 60)
);
-- Una línea del plano mide UN muro de concreto: dos sobre la misma línea contarían lo mismo dos veces.
create unique index if not exists ux_muro_concreto_zona_trazo on muro_concreto_zona (trazo_id);
create index if not exists ix_muro_concreto_zona_zona on muro_concreto_zona (org_id, zona_id, created_at);
create index if not exists ix_muro_concreto_zona_espacio on muro_concreto_zona (espacio_id) where espacio_id is not null;
select app.attach_touch('muro_concreto_zona');

comment on table muro_concreto_zona is
  'Un muro de concreto armado medido sobre una línea del plano: largo × altura (cadena de alturas) × espesor, con su parrilla de varillas; se paga con EJ-850 (m³) y EJ-851 (m²), propuestos (0151).';
comment on column muro_concreto_zona.espesor_cm is 'Espesor del muro en cm, editable por muro; 12 por omisión (0151).';
comment on column muro_concreto_zona.parrillas is '1 = una parrilla centrada; 2 = una por cara (0151).';

alter table muro_concreto_zona enable row level security;
drop policy if exists muro_concreto_zona_lectura on muro_concreto_zona;
create policy muro_concreto_zona_lectura on muro_concreto_zona
  for select
  using (
    org_id = app.current_org_id()
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
drop policy if exists muro_concreto_zona_alta on muro_concreto_zona;
create policy muro_concreto_zona_alta on muro_concreto_zona
  for insert
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
drop policy if exists muro_concreto_zona_cambio on muro_concreto_zona;
create policy muro_concreto_zona_cambio on muro_concreto_zona
  for update
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  )
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists muro_concreto_zona_baja on muro_concreto_zona;
create policy muro_concreto_zona_baja on muro_concreto_zona
  for delete
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
grant select, insert, update, delete on muro_concreto_zona to authenticated, obractrl_api;
