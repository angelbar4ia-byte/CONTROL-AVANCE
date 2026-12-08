-- ============================================================
-- ObraCtrl · 0173 · Ventanas, domos y canceles (fase 2.6 del reordenamiento del Cuantificador, D-659 §12 y §16)
--
-- Cinco tipos de pieza, cada uno con su catálogo de tipos (el `vano_version` de la 0117/0171: V-01, VT-01, CA-01, CB-01, D-01…) y sus medidas, que se pueden cambiar en una pieza concreta:
--   · ventana        : vano sobre un tramo de la red, con antepecho (ya existía; la 2.3 le dio su concepto por pieza).
--   · ventanal       : cancel o ventanal de FACHADA. Vano grande sobre un tramo, igual que la ventana pero con su propio tipo (llena `vano.tipo = 'ventanal'`).
--   · cancel_acceso  : cancel de acceso corredizo, de piso a cadena. Vano sobre un tramo, sin antepecho, cuyo alto llega por defecto a la cadena intermedia del muro (EST-02310, 2.30 m,
--                      editable). Si mide más de 2.00 m de ancho alimenta la CE2 como cualquier vano (`cadenas_del_muro`, sin cambios).
--   · cancel_bano    : cancel de baño (regadera). NO es un vano de muro y no descuenta muro: una LÍNEA (su ancho) con su alto dentro de un espacio de tipo baño (`cancel_de_bano`).
--   · domo           : pieza SOBRE LA LOSA (azotea o entrepiso), tipo D-01, D-02… (`domo`). Deja su HUECO en la losa: el domo crea un hueco (`trazo.hueco_de`, el mecanismo de huecos
--                      de siempre, marcado con `trazo.domo_id`) en cada polígono de losa que cubre, y la losa se mide sobre el área real.
--
-- COBRO Y PAGO salen de la MISMA pieza. El concepto se cobra por PIEZA (pza: uno por tipo y medida) y la MATRIZ DE SUBCONTRATO (lo que se paga al subcontratista) va por m² (ancho × alto de cada pieza,
-- sumado por tipo): es una matriz interna del concepto (hojas matriz, 0085) cuya cantidad escribe la función de aportes. Esta migración solo guarda a dónde apunta cada tipo:
--   · `vano_version.concepto_subcontrato_id` : el concepto de la matriz de subcontrato por m² del tipo. `propuesta_subcontrato_clave` guarda la clave provisional con que se propuso por la bandeja de la
--                      fase 1.4; al autorizarse, el tipo toma el concepto dado de alta (igual que el concepto por pieza de la 2.3). Sin precio ni destajo: Costos los define.
--   · `vano.tipo` y `vano_version.tipo` admiten los tipos nuevos; `vano.llega_al_piso` se rehace: el ventanal tiene antepecho y no llega al piso (como la ventana).
--
-- NINGUNA cantidad cambia: no hay conceptos nuevos autorizados todavía y los tipos nuevos no tienen colocaciones. Los datos actuales son de ejemplo. NUNCA toca catálogo (conceptos, insumos, APU,
-- precios), prototipos ni usuarios, roles y organización. Aditiva y reversible; se puede volver a correr.
-- ============================================================

-- ── 1 · Los tipos nuevos en el catálogo de tipos y en los vanos ─────────────────────────────────────────────────────────────────────────────
alter table vano_version drop constraint if exists ck_vano_version_tipo;
alter table vano_version
  add constraint ck_vano_version_tipo check (tipo in ('puerta', 'ventana', 'cancel', 'arco', 'paso', 'castillo', 'ventanal', 'cancel_acceso', 'cancel_bano', 'domo'));

alter table vano drop constraint if exists ck_vano_tipo;
alter table vano
  add constraint ck_vano_tipo check (tipo in ('puerta', 'ventana', 'cancel', 'arco', 'paso', 'castillo', 'ventanal', 'cancel_acceso'));

-- Un ventanal tiene antepecho: no llega al piso, igual que la ventana (la columna era `tipo <> 'ventana'`).
alter table vano drop column if exists llega_al_piso;
alter table vano add column llega_al_piso boolean generated always as (tipo not in ('ventana', 'ventanal')) stored;

alter table vano_version
  add column if not exists concepto_subcontrato_id    uuid references concepto(id) on delete set null,
  add column if not exists propuesta_subcontrato_clave text;
comment on column vano_version.concepto_subcontrato_id is
  'El concepto de la matriz de subcontrato por m² del tipo (lo que se paga al subcontratista: ancho × alto de cada pieza). Sin él, la pieza no suma m² (0173).';
comment on column vano_version.propuesta_subcontrato_clave is
  'La clave provisional de la matriz de subcontrato propuesta por la bandeja de conceptos nuevos (fase 1.4) para este tipo; autorizada, el tipo toma el concepto dado de alta (0173).';

-- Los tipos con que nace una organización que ya tiene catálogo de vanos (las que no lo tienen lo reciben al abrirlo por primera vez).
insert into vano_version (org_id, tipo, clave, ancho_m, alto_m, antepecho_m)
select o.org_id, n.tipo, n.clave, n.ancho_m, n.alto_m, n.antepecho_m
  from (select distinct org_id from vano_version) o
 cross join (values
   ('ventana',       'V-03',  1.0, 1.2, 0.9),
   ('ventanal',      'VT-01', 2.4, 1.5, 0.9),
   ('ventanal',      'VT-02', 3.0, 1.5, 0.9),
   ('cancel_acceso', 'CA-01', 1.8, 2.3, 0.0),
   ('cancel_acceso', 'CA-02', 2.4, 2.3, 0.0),
   ('cancel_bano',   'CB-01', 0.8, 1.9, 0.0),
   ('cancel_bano',   'CB-02', 1.0, 1.9, 0.0),
   ('domo',          'D-01',  0.9, 0.9, 0.0),
   ('domo',          'D-02',  1.2, 1.2, 0.0)
 ) as n (tipo, clave, ancho_m, alto_m, antepecho_m)
on conflict do nothing;

-- ── 2 · Cancel de baño: una línea dentro de un espacio de tipo baño ────────────────────────────────────────────────────────────────────────
create table if not exists cancel_de_bano (
  id            uuid primary key default gen_random_uuid(),
  org_id        uuid not null references organizacion(id) on delete cascade,
  obra_id       uuid not null references obra(id) on delete cascade,
  espacio_id    uuid not null references espacio(id) on delete cascade,
  plano_id      uuid not null references plano(id) on delete cascade,
  version_plano integer not null check (version_plano > 0),
  geometria     geometry(LineString, 0) not null,
  clave         text not null,
  version_id    uuid references vano_version(id) on delete set null,
  alto_m        numeric(8,3) not null,
  concepto_id   uuid references concepto(id) on delete set null,
  autor_id      uuid references usuario(id) on delete set null,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  constraint ck_cancel_de_bano_dos_puntos check (ST_NPoints(geometria) = 2),
  constraint ck_cancel_de_bano_clave check (length(btrim(clave)) between 1 and 20),
  constraint ck_cancel_de_bano_alto check (alto_m > 0 and alto_m <= 6)
);
create index if not exists ix_cancel_de_bano_espacio on cancel_de_bano (org_id, espacio_id);
create index if not exists ix_cancel_de_bano_plano on cancel_de_bano (org_id, plano_id, version_plano);
create index if not exists ix_cancel_de_bano_obra on cancel_de_bano (org_id, obra_id);
create index if not exists ix_cancel_de_bano_version on cancel_de_bano (version_id) where version_id is not null;
drop trigger if exists trg_cancel_de_bano_touch on cancel_de_bano;
select app.attach_touch('cancel_de_bano');
comment on table cancel_de_bano is
  'Un cancel de baño (regadera): una línea (su ancho) con su alto dentro de un espacio de tipo baño. NO es un vano de muro y no descuenta muro. Aporta su pieza y sus m² por la función de aportes (0173).';
comment on column cancel_de_bano.geometria is 'Los dos extremos del cancel en coordenadas de plano: su largo por la escala del plano es el ancho de la pieza (0173).';
comment on column cancel_de_bano.version_id is 'El tipo del catálogo (CB-01…) del que viene; de él salen el concepto por pieza y la matriz de subcontrato mientras la pieza no tenga lo suyo (0173).';
comment on column cancel_de_bano.concepto_id is 'El concepto por pieza de ESTA pieza: si no es nulo manda sobre el de su tipo (0173).';

-- El cancel de baño solo vive en un espacio de tipo baño, de la misma obra que su hoja.
create or replace function app.cancel_de_bano_en_un_bano() returns trigger
language plpgsql
as $$
begin
  if not exists (select 1 from espacio e where e.id = new.espacio_id and e.tipo = 'bano' and e.obra_id = new.obra_id) then
    raise exception 'Un cancel de baño solo se coloca dentro de un espacio de tipo baño de su obra.' using errcode = '23514';
  end if;
  if not exists (select 1 from plano p where p.id = new.plano_id and p.obra_id = new.obra_id) then
    raise exception 'La hoja del cancel de baño debe ser de la misma obra que su espacio.' using errcode = '23514';
  end if;
  return new;
end;
$$;
drop trigger if exists cancel_de_bano_en_un_bano on cancel_de_bano;
create trigger cancel_de_bano_en_un_bano before insert or update of espacio_id, obra_id, plano_id on cancel_de_bano
  for each row execute function app.cancel_de_bano_en_un_bano();

-- Un espacio con cancel de baño no deja de ser baño (el cancel se quedaría sin lugar): se quita el cancel primero.
create or replace function app.espacio_con_cancel_sigue_siendo_bano() returns trigger
language plpgsql
as $$
begin
  if new.tipo <> 'bano' and exists (select 1 from cancel_de_bano c where c.espacio_id = new.id) then
    raise exception 'El espacio tiene un cancel de baño: quítalo antes de cambiarle el tipo.' using errcode = '23514';
  end if;
  return new;
end;
$$;
drop trigger if exists espacio_con_cancel_sigue_siendo_bano on espacio;
create trigger espacio_con_cancel_sigue_siendo_bano before update of tipo on espacio
  for each row execute function app.espacio_con_cancel_sigue_siendo_bano();

alter table cancel_de_bano enable row level security;
drop policy if exists cancel_de_bano_scope on cancel_de_bano;
create policy cancel_de_bano_scope on cancel_de_bano
  for all
  using (org_id = app.current_org_id() and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id));
grant select, insert, update, delete on cancel_de_bano to authenticated, obractrl_api;

-- ── 3 · Domo: pieza sobre la losa, con su hueco ───────────────────────────────────────────────────────────────────────────────────────────
create table if not exists domo (
  id            uuid primary key default gen_random_uuid(),
  org_id        uuid not null references organizacion(id) on delete cascade,
  obra_id       uuid not null references obra(id) on delete cascade,
  plano_id      uuid not null references plano(id) on delete cascade,
  version_plano integer not null check (version_plano > 0),
  centro        geometry(Point, 0) not null,
  ancho_m       numeric(8,3) not null,
  largo_m       numeric(8,3) not null,
  angulo_grados numeric(6,2) not null default 0,
  clave         text not null,
  version_id    uuid references vano_version(id) on delete set null,
  concepto_id   uuid references concepto(id) on delete set null,
  losa_trazo_id uuid references trazo(id) on delete set null,
  autor_id      uuid references usuario(id) on delete set null,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  constraint ck_domo_clave check (length(btrim(clave)) between 1 and 20),
  constraint ck_domo_medidas check (ancho_m > 0 and ancho_m <= 6 and largo_m > 0 and largo_m <= 6),
  constraint ck_domo_angulo check (angulo_grados > -360 and angulo_grados < 360)
);
create index if not exists ix_domo_plano on domo (org_id, plano_id, version_plano);
create index if not exists ix_domo_obra on domo (org_id, obra_id);
create index if not exists ix_domo_version on domo (version_id) where version_id is not null;
create index if not exists ix_domo_losa on domo (losa_trazo_id) where losa_trazo_id is not null;
drop trigger if exists trg_domo_touch on domo;
select app.attach_touch('domo');
comment on table domo is
  'Un domo (D-01, D-02…) sobre la losa de una azotea o un entrepiso: un rectángulo de ancho × largo centrado en un punto. Deja su hueco en cada polígono de losa que cubre (trazo.hueco_de + trazo.domo_id). Aporta su pieza y sus m² por la función de aportes (0173).';
comment on column domo.largo_m is 'La otra medida del rectángulo en planta (el «alto» del tipo de catálogo del domo) (0173).';
comment on column domo.losa_trazo_id is 'El polígono de losa donde cae su centro; nulo si ese polígono se borró (el domo queda sin hueco y se avisa) (0173).';

alter table trazo add column if not exists domo_id uuid references domo(id) on delete cascade;
alter table trazo drop constraint if exists ck_trazo_domo_es_hueco;
alter table trazo add constraint ck_trazo_domo_es_hueco check (domo_id is null or hueco_de is not null);
create index if not exists ix_trazo_domo on trazo (domo_id) where domo_id is not null;
comment on column trazo.domo_id is 'Si no es nulo, este hueco lo dejó un domo en la losa: se rehace al mover o cambiar el domo y se va con él (0173).';

-- El domo se coloca en una hoja de su obra.
create or replace function app.domo_en_su_obra() returns trigger
language plpgsql
as $$
begin
  if not exists (select 1 from plano p where p.id = new.plano_id and p.obra_id = new.obra_id) then
    raise exception 'La hoja del domo debe ser de su obra.' using errcode = '23514';
  end if;
  return new;
end;
$$;
drop trigger if exists domo_en_su_obra on domo;
create trigger domo_en_su_obra before insert or update of plano_id, obra_id on domo
  for each row execute function app.domo_en_su_obra();

alter table domo enable row level security;
drop policy if exists domo_scope on domo;
create policy domo_scope on domo
  for all
  using (org_id = app.current_org_id() and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.obra_visible(obra_id));
grant select, insert, update, delete on domo to authenticated, obractrl_api;
