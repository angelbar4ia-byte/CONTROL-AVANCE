-- ============================================================
-- ObraCtrl · 0223 · Catálogo global: una sola versión por concepto
--
-- Un concepto tenía dos versiones que no se conocían: la de cuantificación (`version_concepto`: elemento y parámetros, 0205) y la
-- de precio (`cpu`). Un muro que pasaba de 15 a 20 cm estrenaba versión con el precio del de 15 y nadie lo notaba.
--
-- `version_concepto` pasa a ser LA versión: qué se construye (elemento, parámetros), con qué matriz y a qué precio (`cpu_id`).
--
--   precio_por_actualizar  cambió un parámetro y su precio es el heredado
--   borrador               Costos prepara el precio
--   por_autorizar          Costos lo mandó; decide Control de obra
--   activa                 autorizada. Puede haber varias (muro de 15 y de 20), una por juego de parámetros
--   retirada               la reemplazó otra con los mismos parámetros, o Control de obra la retiró
--
-- La **principal** es la activa cuyo `cpu` es el vigente: es la que toman los presupuestos y las obras nuevas. No se guarda aparte
-- para no tener dos verdades.
--
-- Un disparador en `cpu` sostiene la unión: todo precio que entra en vigor, venga de la carga de Excel, del cálculo de un elemento o
-- de un cambio de unidad, tiene su versión. Es `security definer` porque quien publica no siempre puede escribir versiones.
--
-- PERMISOS: Costos prepara precios y ya no los publica. Conserva dar el primer precio de un concepto recién creado, que es lo que
-- hace al aprobar un cambio de unidad (el concepto nuevo nace con el precio convertido del anterior).
-- ============================================================

alter table version_concepto
  add column estado         text not null default 'activa',
  add column precio_destajo numeric(18,4),
  add column cpu_id         uuid references cpu(id) on delete set null,
  add column matriz         jsonb,
  add column matriz_base    text,
  add column motivo_precio  text,
  add column propuesta_por  uuid references usuario(id) on delete set null,
  add column propuesta_en   timestamptz,
  add column autorizada_por uuid references usuario(id) on delete set null,
  add column autorizada_en  timestamptz,
  add column nota           text;

alter table version_concepto
  add constraint ck_version_concepto_estado check (
    estado in ('precio_por_actualizar', 'borrador', 'por_autorizar', 'activa', 'retirada')),
  add constraint ck_version_concepto_destajo check (
    precio_destajo is null or (precio_destajo >= 0 and precio_destajo <= pu));

create unique index uq_version_concepto_cpu on version_concepto (cpu_id) where cpu_id is not null;
create index ix_version_concepto_estado on version_concepto (org_id, estado);

comment on column version_concepto.estado is
  'precio_por_actualizar | borrador | por_autorizar | activa | retirada (0223). La activa cuyo cpu es el vigente es la principal.';
comment on column version_concepto.cpu_id is 'El precio publicado de esta versión (0223); nulo mientras no se autoriza.';
comment on column version_concepto.matriz is
  'Renglones directos de la matriz de esta versión (0223): lo que se propone y, al dejar de ser la principal, lo que tenía. Nulo: no se guardó.';
comment on column version_concepto.matriz_base is
  'Huella de la matriz en vigor cuando se preparó el precio (0223): si cambió, no se autoriza a ciegas.';
comment on column version_concepto.motivo_precio is 'Por qué cambia el precio, en palabras de quien lo preparó (0223).';
comment on column version_concepto.nota is 'Por qué Control de obra devolvió la propuesta (0223).';

-- Lo que ya hay ---------------------------------------------------------------------------------------------------------------

-- Todo concepto con precio vigente y sin versiones recibe la 1.
insert into version_concepto (org_id, concepto_id, version, vigente_desde, pu, precio_destajo, cpu_id, motivo_precio)
select k.org_id, k.concepto_id, 1, k.created_at::date, k.precio_unitario, least(k.precio_destajo, k.precio_unitario), k.id,
       'Precio vigente al crear el catálogo global.'
  from cpu k
 where k.vigente and k.variante is null
   and not exists (select 1 from version_concepto v where v.concepto_id = k.concepto_id);

-- Los que ya tenían versiones. `ultima` es la más reciente; es heredada si nació de un cambio de parámetros. Si el precio vigente
-- cambió después de ese cambio, alguien ya lo revisó.
create temp table _caso on commit drop as
select u.id as ultima_id, u.concepto_id, u.org_id, u.version, k.id as cpu_id, k.precio_unitario, least(k.precio_destajo, k.precio_unitario) as destajo,
       k.created_at::date as desde,
       (u.version > 1 and u.elemento_id is not null) as heredada,
       (k.id is not null and k.precio_unitario <> u.pu) as otro_precio,
       (k.id is not null and k.precio_unitario <> u.pu and greatest(k.updated_at, k.created_at) > u.created_at) as revisada,
       (select b.id from version_concepto b
         where b.concepto_id = u.concepto_id and (b.version = 1 or b.elemento_id is null)
         order by b.version desc limit 1) as base_id
  from (select distinct on (concepto_id) * from version_concepto where cpu_id is null order by concepto_id, version desc) u
  left join cpu k on k.concepto_id = u.concepto_id and k.vigente and k.variante is null
 where not exists (select 1 from version_concepto v where v.concepto_id = u.concepto_id and v.cpu_id is not null);

update version_concepto v set estado = 'retirada' from _caso c where v.concepto_id = c.concepto_id;

-- La última trae el precio vigente y no es heredada, o no hay precio publicado y sigue pendiente.
update version_concepto v
   set estado = case when c.cpu_id is null or c.heredada then 'precio_por_actualizar' else 'activa' end,
       cpu_id = case when c.heredada then null else c.cpu_id end,
       precio_destajo = case when c.heredada then null else c.destajo end
  from _caso c
 where v.id = c.ultima_id and not c.revisada and (c.heredada or not c.otro_precio);

-- La heredada que sigue pendiente deja activa a la anterior, con el precio que rige. Si el precio de esa versión ya no es el que
-- rige, o si el vigente se revisó después, entra una versión nueva con él: el precio de una versión no se reescribe.
update version_concepto v
   set estado = 'activa', cpu_id = c.cpu_id, precio_destajo = c.destajo
  from _caso c
 where v.id = c.base_id and c.base_id <> c.ultima_id and c.heredada and not c.revisada and c.cpu_id is not null and v.pu = c.precio_unitario;

insert into version_concepto (org_id, concepto_id, version, vigente_desde, pu, precio_destajo, cpu_id, huella, elemento_id, parametros, motivo_precio)
select c.org_id, c.concepto_id, c.version + 1, c.desde, c.precio_unitario, c.destajo, c.cpu_id, o.huella, o.elemento_id, o.parametros,
       'Precio vigente al crear el catálogo global.'
  from _caso c
  join version_concepto o on o.id = case when c.revisada then c.ultima_id else c.base_id end
 where c.cpu_id is not null
   and not exists (select 1 from version_concepto v where v.cpu_id = c.cpu_id);

-- La unión --------------------------------------------------------------------------------------------------------------------

create or replace function app.version_de_concepto_desde_cpu()
returns trigger
language plpgsql
security definer
set search_path to 'public', 'pg_temp'
as $$
declare
  v_id     uuid;
  v_huella text;
  v_quien  uuid := (select id from usuario where id = app.current_usuario_id());
begin
  select id, huella into v_id, v_huella from version_concepto where cpu_id = new.id;
  if v_id is not null then
    update version_concepto
       set estado = 'activa', pu = new.precio_unitario, precio_destajo = least(new.precio_destajo, new.precio_unitario),
           autorizada_por = case when estado in ('activa', 'retirada') then autorizada_por else v_quien end,
           autorizada_en  = case when estado in ('activa', 'retirada') then autorizada_en else now() end
     where id = v_id;
  else
    -- Un precio publicado por fuera del catálogo global: hereda los parámetros de la principal que reemplaza. Lo que esté pendiente
    -- por un cambio de parámetros sigue pendiente: este precio no dice que lo haya revisado.
    insert into version_concepto (org_id, concepto_id, version, pu, precio_destajo, cpu_id, huella, elemento_id, parametros,
                                  motivo_precio, autorizada_por, autorizada_en)
    select new.org_id, new.concepto_id,
           coalesce((select max(version) from version_concepto where concepto_id = new.concepto_id), 0) + 1,
           new.precio_unitario, least(new.precio_destajo, new.precio_unitario), new.id,
           p.huella, p.elemento_id, p.parametros, 'Precio publicado.', v_quien, now()
      from (select 1) uno
      left join lateral (
        select v.huella, v.elemento_id, v.parametros
          from version_concepto v left join cpu k on k.id = v.cpu_id
         where v.concepto_id = new.concepto_id and v.estado = 'activa'
         order by k.version desc nulls last limit 1) p on true
    returning id, huella into v_id, v_huella;
  end if;

  -- Una activa por juego de parámetros.
  update version_concepto
     set estado = 'retirada'
   where concepto_id = new.concepto_id and id <> v_id and estado = 'activa' and huella is not distinct from v_huella;
  return null;
end;
$$;

create trigger tr_cpu_version_de_concepto
  after insert or update of vigente, precio_unitario, precio_destajo on cpu
  for each row when (new.vigente and new.variante is null)
  execute function app.version_de_concepto_desde_cpu();

-- Al revertir una carga se borra el precio que trajo: su versión deja de estar activa.
create or replace function app.version_de_concepto_sin_cpu()
returns trigger
language plpgsql
security definer
set search_path to 'public', 'pg_temp'
as $$
begin
  update version_concepto v
     set cpu_id = null,
         estado = case when exists (select 1 from version_concepto o
                                     where o.concepto_id = v.concepto_id and o.id <> v.id and o.cpu_id is not null
                                       and o.huella is not distinct from v.huella)
                       then 'retirada' else 'precio_por_actualizar' end
   where v.cpu_id = old.id and v.estado = 'activa'
     -- Si lo que se borra es el concepto, sus versiones se van con él.
     and exists (select 1 from concepto c where c.id = old.concepto_id);
  return old;
end;
$$;

create trigger tr_cpu_borrado_version_de_concepto
  before delete on cpu
  for each row when (old.variante is null)
  execute function app.version_de_concepto_sin_cpu();

revoke all on function app.version_de_concepto_desde_cpu() from public;
revoke all on function app.version_de_concepto_sin_cpu() from public;

-- Permisos --------------------------------------------------------------------------------------------------------------------

drop policy version_concepto_costos_alta on version_concepto;
create policy version_concepto_costos_alta on version_concepto
  for insert
  with check (org_id = app.current_org_id() and app.current_rol() = 'costos'
              and estado in ('precio_por_actualizar', 'borrador', 'por_autorizar') and cpu_id is null);
create policy version_concepto_costos_cambio on version_concepto
  for update
  using      (org_id = app.current_org_id() and app.current_rol() = 'costos'
              and estado in ('precio_por_actualizar', 'borrador', 'por_autorizar'))
  with check (org_id = app.current_org_id() and app.current_rol() = 'costos'
              and estado in ('precio_por_actualizar', 'borrador', 'por_autorizar') and cpu_id is null);

drop policy cpu_costos_vigencia on cpu;
drop policy cpu_costos_alta on cpu;
create policy cpu_costos_alta on cpu
  for insert
  with check (org_id = app.current_org_id() and app.current_rol() = 'costos' and version = 1);
