-- ============================================================
-- ObraCtrl · 0161 · Zona sin losa, el vacío del nivel (fase 1.2b del reordenamiento del Cuantificador, D-659 §10 y §11)
--
-- Las alturas viven en la LOSA (la zona): la losa marca la cota de piso y la altura de piso a techo y los muros de abajo toman esa altura; el espacio no lleva alturas.
-- La DOBLE ALTURA es una losa más alta sobre la sala (una zona del nivel de abajo con su propia altura libre, que ya es un ajuste de la zona desde la 0159) más un
-- VACÍO en el nivel de arriba. Esta migración agrega el vacío:
--   · `losa_zona.sin_losa`: una zona MARCADA «sin losa» es un VACÍO del nivel (el hueco sobre una doble altura, el cubo de una escalera). Sus polígonos no son losa: no
--     generan cantidades de losa, no llevan elementos de losa y su área se DESCUENTA de la de los polígonos de losa del mismo nivel y de la misma hoja que los contienen.
--     El nombre sigue siendo único por nivel (ux_losa_zona_nombre). Toda zona existente es «con losa».
--
-- Aditiva y reversible; solo Control de obra escribe (las políticas de `losa_zona` ya lo exigen). La migración se puede volver a correr.
-- ============================================================

alter table losa_zona add column if not exists sin_losa boolean not null default false;
comment on column losa_zona.sin_losa is
  'Vacío del nivel (doble altura, cubo de escalera): sus polígonos no son losa y descuentan su área de los polígonos de losa del mismo nivel y hoja que los contienen (0161).';
