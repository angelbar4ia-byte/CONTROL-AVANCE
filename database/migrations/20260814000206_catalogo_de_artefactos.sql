-- ============================================================
-- ObraCtrl · 0206 · Catálogo de artefactos: clave, unidad y familia (Presupuesto como catálogo guía, fase P3; modelo D-659)
--
-- «El catálogo» del Presupuesto son los ARTEFACTOS. Hasta hoy una plantilla de muro (`muro_plantilla`, 0133) solo tenía nombre y versión; para listarla
-- como catálogo y para identificarla al trazar (manera 4 «por artefacto») necesita lo mismo que un concepto:
--
--   · `clave`    cómo se llama en el catálogo (MURO-CONF-01). La captura quien la crea (no se inventa automática; igual que la clave propuesta de un concepto)
--                y es ÚNICA por organización entre las plantillas vigentes: todas las versiones de una plantilla comparten la suya y el índice solo mira la
--                vigente, así que subir de versión no choca. Control de obra la puede cambiar después (claves definitivas): cambiarla, igual que la unidad y
--                la familia, es de catálogo y NO crea versión ni quita la validación (no cambia ninguna cantidad).
--   · `unidad`   en qué unidad se traza el artefacto (m² para un muro).
--   · `familia`  a qué familia del catálogo pertenece (Muros).
--
-- Las plantillas que ya existen quedan SIN clave (no se inventa) y con familia «Muros» y unidad «m²», que es lo que son hoy todas.
-- El artefacto sí cambia cantidades, pero solo por los aportes del dominio (`domain/cuantificacion/aportes.py`, D-659): esta migración no escribe ninguna.
-- RLS: la de la tabla (0133, por organización) ya cubre las columnas nuevas. Aditiva y reversible.
-- ============================================================

alter table muro_plantilla
  add column clave   text,
  add column unidad  text,
  add column familia text;

-- Lo que ya hay: plantillas de muro, medidas en m².
update muro_plantilla set familia = 'Muros', unidad = 'm²' where familia is null and unidad is null;

alter table muro_plantilla
  add constraint ck_muro_plantilla_clave check (clave is null or (length(clave) between 1 and 40 and clave = btrim(clave) and clave !~ '\s')),
  add constraint ck_muro_plantilla_unidad check (unidad is null or length(btrim(unidad)) between 1 and 12),
  add constraint ck_muro_plantilla_familia check (familia is null or length(btrim(familia)) between 1 and 40);

-- Una clave por organización, sin distinguir mayúsculas, entre las versiones vigentes.
create unique index ux_muro_plantilla_clave on muro_plantilla (org_id, upper(clave)) where vigente and clave is not null;
create index ix_muro_plantilla_familia on muro_plantilla (org_id, familia) where vigente and familia is not null;

comment on column muro_plantilla.clave is
  'Clave del artefacto en el catálogo (0206): la captura quien lo crea; única por organización entre las versiones vigentes; null = aún sin clave. Cambiarla no crea versión.';
comment on column muro_plantilla.unidad is 'Unidad en que se traza el artefacto (0206): m² para un muro.';
comment on column muro_plantilla.familia is 'Familia del catálogo de artefactos a la que pertenece (0206): Muros.';
