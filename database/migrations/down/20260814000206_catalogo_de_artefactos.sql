-- down · 0206 · Catálogo de artefactos: clave, unidad y familia
--
-- Las plantillas pierden su clave, unidad y familia; se conservan nombre, versiones, validación y todo lo medido con ellas.

drop index if exists ix_muro_plantilla_familia;
drop index if exists ux_muro_plantilla_clave;
alter table muro_plantilla
  drop constraint if exists ck_muro_plantilla_familia,
  drop constraint if exists ck_muro_plantilla_unidad,
  drop constraint if exists ck_muro_plantilla_clave;
alter table muro_plantilla drop column if exists familia, drop column if exists unidad, drop column if exists clave;
