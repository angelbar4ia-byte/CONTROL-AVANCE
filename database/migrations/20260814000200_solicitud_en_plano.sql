-- ============================================================
-- ObraCtrl · 0200 · Solicitud de cambio capturada sobre el plano
-- Plan S2 de «solicitud de cambio desde el Cuantificador» · D-660 · MODELO §2
--
-- LA SOLICITUD ES UNA CAPA, NO UNA EDICIÓN
--
-- En modo «Solicitud» el residente traza o mide sobre el plano como siempre
-- (trazo simple: área, largo, conteo), pero lo que traza **no es un `trazo` ni
-- tiene `enlace_cuantificacion`**. Cae en `solicitud_marca`, una capa aparte:
--
--   * `trazo` + `enlace_cuantificacion` son lo que alimenta `_recalcular_nodo`,
--     «Medido contra la base», la aceptación por parte y, por ahí, `cant_base`.
--     Una marca que viviera ahí empujaría el proyecto antes de que Control
--     autorice. Aquí no hay tabla de enlaces, así que **no hay camino** desde una
--     marca hasta una cantidad del proyecto: ni `aportes.py`, ni `actividad_matriz`.
--   * La marca guarda su geometría y CÓMO se mide (`medida` × `factor`, los mismos
--     campos del enlace); la cantidad no se congela: se lee con la escala del plano
--     (`ST_Area × escala²`, `ST_Length × escala`, conteo = 1), igual que un enlace.
--
-- La línea de la solicitud guarda la suma de sus marcas (`cantidad_medida`): lo que
-- se **agrega** al proyecto. El total que se pide (el techo nuevo) se calcula al
-- autorizar sobre el techo de ese momento, no sobre el de cuando se marcó: otra
-- solicitud autorizada entre tanto no deja la cifra vieja.
--
-- EL BORRADOR
--
-- Marcar es una captura larga, así que la solicitud nace como `borrador` (0199):
-- una por residente y obra. Un borrador relaja dos reglas que protegen a Control y
-- que se vuelven a exigir **al enviar** (el caso de uso las valida): el motivo y la
-- justificación de cada línea.
-- ============================================================

-- --- el borrador relaja motivo y justificación ----------------------------

alter table solicitud_cambio drop constraint solicitud_cambio_motivo_check;
alter table solicitud_cambio add constraint ck_solicitud_cambio_motivo
  check (estatus = 'borrador' or btrim(motivo) <> '');

alter table solicitud_cambio_linea add column origen text not null default 'tecleada'
  check (origen in ('tecleada', 'plano'));
alter table solicitud_cambio_linea add column cantidad_medida numeric(18,6)
  check (cantidad_medida is null or cantidad_medida > 0);
alter table solicitud_cambio_linea add constraint ck_solicitud_linea_medida_del_plano
  check ((origen = 'plano') = (cantidad_medida is not null));

alter table solicitud_cambio_linea drop constraint solicitud_cambio_linea_justificacion_check;
alter table solicitud_cambio_linea add constraint ck_solicitud_linea_justificacion
  check (origen = 'plano' or btrim(justificacion) <> '');

-- Un borrador por residente y obra: el panel del Cuantificador lo abre o lo crea.
create unique index uq_solicitud_borrador on solicitud_cambio (obra_id, solicitado_por)
  where estatus = 'borrador';

comment on column solicitud_cambio_linea.origen is
  'tecleada (S1) o plano (S2). Una línea del plano se arma con marcas; su cantidad se recalcula al autorizar (0200).';
comment on column solicitud_cambio_linea.cantidad_medida is
  'Lo que las marcas del plano AGREGAN al proyecto, en la unidad de la línea. No es el techo que se pide: ese se calcula al autorizar (0200).';

-- --- la capa de marcas ------------------------------------------------------

create table solicitud_marca (
  id                  uuid primary key default gen_random_uuid(),
  org_id              uuid not null references organizacion(id) on delete cascade,
  solicitud_cambio_id uuid not null references solicitud_cambio(id) on delete cascade,
  linea_id            uuid not null references solicitud_cambio_linea(id) on delete cascade,
  plano_id            uuid not null references plano(id) on delete cascade,
  version_plano       integer not null,
  geometria           geometry(Geometry, 0) not null,
  fuente              fuente_trazo not null default 'pdf',
  medida              medida_cuantificacion not null,
  factor              numeric(18,6) not null check (factor > 0),
  autor_id            uuid references usuario(id),
  created_at          timestamptz not null default now()
);
create index ix_solicitud_marca_linea on solicitud_marca (linea_id);
create index ix_solicitud_marca_plano on solicitud_marca (plano_id);
create index ix_solicitud_marca_geometria on solicitud_marca using gist (geometria);

comment on table solicitud_marca is
  'Una marca de la solicitud sobre el plano (0200): geometría + cómo se mide. NO es un trazo ni tiene enlace de cuantificación: no alimenta cantidades del proyecto, solo la cantidad medida de su línea. Las cantidades del proyecto las escribe únicamente domain/cuantificacion/aportes.py.';
comment on column solicitud_marca.medida is
  'La métrica de la marca, la misma de `enlace_cuantificacion.medida`: area/perimetro/longitud salen de PostGIS con la escala del plano; conteo vale 1 (0200).';
comment on column solicitud_marca.factor is
  'medida × factor = cantidad de la marca en la unidad de la línea (la altura de un muro lo vuelve m²); igual que el factor de un enlace (0200).';

alter table solicitud_marca enable row level security;
create policy solicitud_marca_scope on solicitud_marca
  for all
  using (
    org_id = app.current_org_id()
    and exists (
      select 1 from solicitud_cambio s
       where s.id = solicitud_marca.solicitud_cambio_id
         and app.obra_visible(s.obra_id))
  )
  with check (
    org_id = app.current_org_id()
    and exists (
      select 1 from solicitud_cambio s
       where s.id = solicitud_marca.solicitud_cambio_id
         and app.obra_visible(s.obra_id))
  );

grant select, insert, update, delete on solicitud_marca to authenticated, obractrl_api;
