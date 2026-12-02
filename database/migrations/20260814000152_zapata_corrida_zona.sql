-- ============================================================
-- ObraCtrl · 0152 · La zapata corrida como elemento de la zona de losa
--
--   · `zapata_corrida_zona`: una zapata corrida (ZAP-CORRIDA, elemento nuevo de la biblioteca) medida sobre una línea del plano con ANCHO, PERALTE y DESPLANTE (cotas, relativas al
--     piso terminado de PB = 0, como el cimiento de la 0146):
--       - `trazo_id`                      : la línea del plano; su largo (con la escala) se deriva al calcular. No se guarda.
--       - `ancho_cm`, `peralte_cm`        : la sección de la zapata (60 × 20 por omisión, los de la zapata aislada Z-1; a confirmar).
--       - `cota_desplante_m`              : cota del fondo de la zapata; manda sobre el punto de nivel.
--       - `punto_nivel_id`                : MEDICIÓN DERIVADA: un punto de nivel exterior del plano (0137) cuya cota es la del desplante; si el punto cambia, la zapata cambia.
--       - `cota_terreno_m`                : de dónde arranca la excavación; sin ella vale el piso de la zona (`cota_piso_m`).
--       - `holgura_zanja_cm`              : holgura TOTAL que la zanja lleva sobre el ancho de la zapata (20 cm por omisión: 10 por lado).
--       - `ancho_de_lo_que_desplanta_cm`  : ancho de lo que se levanta sobre la zapata dentro de la zanja (descuenta del relleno; 0 por omisión).
--       - `varilla_transversal`, `separacion_transversal_cm`, `varilla_longitudinal`, `separacion_longitudinal_cm`, `recubrimiento_cm`: el acero (no. 3 @ 15 cm, 5 cm de recubrimiento).
--       - `espacio_id` (0143)             : su cantidad se escribe en la partida de ese espacio, sin doble conteo.
--     Concreto, acero y cimbra salen por geometría; la EXCAVACIÓN y el RELLENO de la zanja van incluidos en el elemento (sin concepto aparte). Se paga con un solo concepto nuevo
--     propuesto por metro (EJ-860, clave provisional, sin precio ni destajo) registrado como PROPUESTA en `propuesta_de_estructura` (0131): no se toca el catálogo.
--   · Una línea sirve a UN solo cimiento: un muro de cimentación de piedra (`cimiento_zona`, 0146) o una zapata corrida, nunca los dos. Cada tabla ya tiene su índice único por línea; un
--     disparador en ambas impide que la misma línea esté en las dos (la regla Q107: «un tramo se mide con un solo cimiento»).
-- Solo Control de obra escribe. Aditiva y reversible: una zona sin zapatas se comporta igual que hoy.
-- ============================================================

create table if not exists zapata_corrida_zona (
  id                           uuid primary key default gen_random_uuid(),
  org_id                       uuid not null references organizacion(id) on delete cascade,
  zona_id                      uuid not null references losa_zona(id) on delete cascade,
  elemento_clave               text not null,
  trazo_id                     uuid not null references trazo(id) on delete cascade,
  ancho_cm                     numeric(6,1) not null default 60,
  peralte_cm                   numeric(6,1) not null default 20,
  cota_desplante_m             numeric(8,3),
  punto_nivel_id               uuid references trazo(id) on delete set null,
  cota_terreno_m               numeric(8,3),
  holgura_zanja_cm             numeric(6,1) not null default 20,
  ancho_de_lo_que_desplanta_cm numeric(6,1) not null default 0,
  varilla_transversal          smallint not null default 3,
  separacion_transversal_cm    numeric(5,1) not null default 15,
  varilla_longitudinal         smallint not null default 3,
  separacion_longitudinal_cm   numeric(5,1) not null default 15,
  recubrimiento_cm             numeric(4,1) not null default 5,
  espacio_id                   uuid references espacio(id) on delete set null,
  autor_id                     uuid references usuario(id) on delete set null,
  created_at                   timestamptz not null default now(),
  updated_at                   timestamptz not null default now(),
  constraint ck_zapata_corrida_zona_clave check (elemento_clave in ('ZAP-CORRIDA')),
  constraint ck_zapata_corrida_zona_seccion check (ancho_cm between 20 and 300 and peralte_cm between 10 and 100),
  constraint ck_zapata_corrida_zona_cotas check (
    (cota_desplante_m is null or cota_desplante_m between -30 and 100) and (cota_terreno_m is null or cota_terreno_m between -30 and 100)
  ),
  constraint ck_zapata_corrida_zona_zanja check (holgura_zanja_cm between 0 and 100 and ancho_de_lo_que_desplanta_cm between 0 and 100),
  constraint ck_zapata_corrida_zona_acero check (
    varilla_transversal between 3 and 6 and varilla_longitudinal between 3 and 6
    and separacion_transversal_cm between 5 and 60 and separacion_longitudinal_cm between 5 and 60 and recubrimiento_cm between 2 and 15
  )
);
-- Sin cota tecleada ni punto la zapata no se puede calcular: la API lo exige al escribir; si el punto se borra después el cálculo lo dice (el punto se pone en null).
-- Una línea del plano mide UNA zapata corrida.
create unique index if not exists ux_zapata_corrida_zona_trazo on zapata_corrida_zona (trazo_id);
create index if not exists ix_zapata_corrida_zona_zona on zapata_corrida_zona (org_id, zona_id, created_at);
create index if not exists ix_zapata_corrida_zona_punto on zapata_corrida_zona (punto_nivel_id) where punto_nivel_id is not null;
create index if not exists ix_zapata_corrida_zona_espacio on zapata_corrida_zona (espacio_id) where espacio_id is not null;
select app.attach_touch('zapata_corrida_zona');

comment on table zapata_corrida_zona is
  'Una zapata corrida medida sobre una línea del plano con ancho, peralte y desplante; concreto, acero y cimbra por geometría, excavación y relleno de la zanja incluidos; se paga con EJ-860 (m), propuesto (0152).';
comment on column zapata_corrida_zona.cota_desplante_m is 'Cota del fondo de la zapata; manda sobre la del punto de nivel (0152).';
comment on column zapata_corrida_zona.holgura_zanja_cm is 'Holgura total de la zanja sobre el ancho de la zapata, en cm (0152).';
comment on column zapata_corrida_zona.cota_terreno_m is 'De dónde arranca la excavación; null = el piso de la zona (0152).';

-- Una línea sirve a un solo cimiento: o un muro de cimentación de piedra o una zapata corrida. SECURITY DEFINER para que la comprobación vea las dos tablas sin importar el rol.
create or replace function app.una_linea_un_cimiento()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  if tg_table_name = 'zapata_corrida_zona' then
    if exists (select 1 from public.cimiento_zona where trazo_id = new.trazo_id) then
      raise exception 'La línea ya mide un muro de cimentación: una línea mide un solo cimiento (zapata corrida o muro de piedra).' using errcode = '23505';
    end if;
  else
    if exists (select 1 from public.zapata_corrida_zona where trazo_id = new.trazo_id) then
      raise exception 'La línea ya mide una zapata corrida: una línea mide un solo cimiento (zapata corrida o muro de piedra).' using errcode = '23505';
    end if;
  end if;
  return new;
end;
$$;
drop trigger if exists trg_zapata_corrida_zona_un_cimiento on zapata_corrida_zona;
create trigger trg_zapata_corrida_zona_un_cimiento before insert or update of trazo_id on zapata_corrida_zona
  for each row execute function app.una_linea_un_cimiento();
drop trigger if exists trg_cimiento_zona_un_cimiento on cimiento_zona;
create trigger trg_cimiento_zona_un_cimiento before insert or update of trazo_id on cimiento_zona
  for each row execute function app.una_linea_un_cimiento();

alter table zapata_corrida_zona enable row level security;
drop policy if exists zapata_corrida_zona_lectura on zapata_corrida_zona;
create policy zapata_corrida_zona_lectura on zapata_corrida_zona
  for select
  using (
    org_id = app.current_org_id()
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
drop policy if exists zapata_corrida_zona_alta on zapata_corrida_zona;
create policy zapata_corrida_zona_alta on zapata_corrida_zona
  for insert
  with check (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
drop policy if exists zapata_corrida_zona_cambio on zapata_corrida_zona;
create policy zapata_corrida_zona_cambio on zapata_corrida_zona
  for update
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  )
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra');
drop policy if exists zapata_corrida_zona_baja on zapata_corrida_zona;
create policy zapata_corrida_zona_baja on zapata_corrida_zona
  for delete
  using (
    org_id = app.current_org_id() and app.current_rol() = 'control_obra'
    and exists (select 1 from losa_zona z join plano p on p.id = z.plano_id where z.id = zona_id and app.obra_visible(p.obra_id))
  );
grant select, insert, update, delete on zapata_corrida_zona to authenticated, obractrl_api;
