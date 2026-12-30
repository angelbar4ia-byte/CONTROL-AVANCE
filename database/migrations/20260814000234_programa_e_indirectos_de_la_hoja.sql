-- ============================================================
-- ObraCtrl · 0234 · Programa, indirectos y financiamiento de la hoja de presupuesto
--
-- El programa va en semanas completas contadas desde el arranque: cuántas dura la obra y, en cada renglón, en cuál empieza y cuántas dura.
-- Un renglón sin las suyas se hace en las de su partida o, si tampoco las tiene, durante toda la obra.
--
-- Los gastos indirectos son de campo (de una hoja) o de oficina central (de la empresa: sin hoja). Con ellos, con el programa y con cómo
-- paga el cliente se calculan los porcentajes de indirectos y de financiamiento. Calcularlos no cambia el precio de venta: alguien los usa.
-- ============================================================

alter table hoja_presupuesto
  add column semanas           integer check (semanas between 1 and 260),
  add column arranque          date,
  add column anticipo_pct      numeric(5,2) check (anticipo_pct between 0 and 100),
  add column estimaciones_cada text check (estimaciones_cada in ('semana', 'catorcena', 'mes')),
  add column dias_de_cobro     integer check (dias_de_cobro between 0 and 365),
  add column tasa_anual_pct    numeric(7,4) check (tasa_anual_pct between 0 and 200);
comment on column hoja_presupuesto.semanas is 'Lo que dura la obra. Nulo: todavía no se programa (0234).';
comment on column hoja_presupuesto.arranque is 'Opcional: solo dice en qué día cae cada semana.';
comment on column hoja_presupuesto.dias_de_cobro is 'Del corte de una estimación a que el cliente la paga.';
comment on column hoja_presupuesto.tasa_anual_pct is 'Lo que le cuesta al año a la empresa el dinero que pone mientras cobra.';

alter table hoja_renglon
  add column semana  integer check (semana >= 1),
  add column semanas integer check (semanas >= 1),
  add constraint ck_hoja_renglon_programa check ((semana is null) = (semanas is null));
comment on column hoja_renglon.semana is
  'En la que empieza, contada desde 1. Nula: se hace en las de su partida o durante toda la obra (0234). Que quepa en la obra lo cuida la API.';

create table gasto_indirecto (
  id          uuid primary key default gen_random_uuid(),
  org_id      uuid not null references organizacion(id) on delete cascade,
  hoja_id     uuid references hoja_presupuesto(id) on delete cascade,
  descripcion text not null check (btrim(descripcion) <> ''),
  importe     numeric(14,2) not null check (importe > 0),
  cada        text not null,
  veces       numeric(8,2) check (veces > 0),
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  constraint ck_gasto_indirecto_cada check (
    case when hoja_id is null then cada in ('mes', 'anio') and veces is null else cada in ('semana', 'mes', 'obra') end)
);
select app.attach_touch('gasto_indirecto');
create index ix_gasto_indirecto on gasto_indirecto (org_id, hoja_id, created_at);
comment on table gasto_indirecto is 'Lo que se gasta y no es de ningún concepto: residente, velador, renta de la oficina… (0234)';
comment on column gasto_indirecto.hoja_id is 'La obra en la que se gasta. Nulo: es de la oficina central y lo comparten todas las hojas.';
comment on column gasto_indirecto.veces is 'Cuántas semanas, meses o veces. Nulo: todo lo que dure la obra, o una vez si es por obra.';

-- Lo de una obra lo captura quien arma la hoja; lo de la oficina central mueve a todas y lo cambian Costos y Control de obra.
alter table gasto_indirecto enable row level security;
create policy gasto_indirecto_lectura on gasto_indirecto for select
  using (org_id = app.current_org_id() and app.ve_presupuestos());
create policy gasto_indirecto_escritura on gasto_indirecto for all
  using (org_id = app.current_org_id() and app.arma_presupuestos() and (hoja_id is not null or app.current_rol() in ('control_obra', 'costos')))
  with check (org_id = app.current_org_id() and app.arma_presupuestos() and (hoja_id is not null or app.current_rol() in ('control_obra', 'costos')));
grant select, insert, update, delete on gasto_indirecto to authenticated, obractrl_api;

-- `configuracion` la escriben Control de obra y Super intendente (0012). Costos captura además cuánto construye la empresa al año, que
-- es entre lo que se divide el gasto de la oficina central. Solo esa clave.
create policy configuracion_costo_anual_alta on configuracion for insert
  with check (org_id = app.current_org_id() and app.current_rol() = 'costos' and clave = 'costo_directo_anual' and ambito = 'global' and ambito_id is null);
create policy configuracion_costo_anual_cambio on configuracion for update
  using (org_id = app.current_org_id() and app.current_rol() = 'costos' and clave = 'costo_directo_anual' and ambito = 'global' and ambito_id is null)
  with check (org_id = app.current_org_id() and app.current_rol() = 'costos' and clave = 'costo_directo_anual' and ambito = 'global' and ambito_id is null);
