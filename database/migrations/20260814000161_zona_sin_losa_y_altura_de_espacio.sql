-- ============================================================
-- ObraCtrl · 0161 · Zona sin losa (vacío) y altura propia del espacio (fase 1.2b del reordenamiento del Cuantificador, D-659 §10 y §11)
--
-- Dos excepciones que cruzan niveles (doble altura y cubo de escalera):
--   · `losa_zona.sin_losa`: una zona MARCADA «sin losa» es un VACÍO del nivel (el hueco sobre una doble altura, el cubo de una escalera). Sus polígonos no son losa: no
--     generan cantidades de losa, no llevan elementos de losa y su área se DESCUENTA de la de los polígonos de losa del mismo nivel y de la misma hoja que los contienen.
--     El nombre sigue siendo único por nivel (ux_losa_zona_nombre). No cambia nada de lo que ya hay: toda zona existente es «con losa».
--   · `espacio.altura_libre_m`: altura propia del espacio (la doble altura de la planta de abajo: dos entrepisos menos la losa). Nula = el espacio no cambia la altura
--     (la da el nivel o su zona). Un muro asignado a un espacio con altura propia toma esa altura en lugar de la del nivel o la zona; la explícita del trazo sigue mandando.
--
-- Aditiva y reversible; solo Control de obra escribe (las políticas de `losa_zona` y `espacio` ya lo exigen). La migración se puede volver a correr.
-- ============================================================

alter table losa_zona add column if not exists sin_losa boolean not null default false;
comment on column losa_zona.sin_losa is
  'Vacío del nivel (doble altura, cubo de escalera): sus polígonos no son losa y descuentan su área de los polígonos de losa del mismo nivel y hoja que los contienen (0161).';

alter table espacio add column if not exists altura_libre_m numeric(8,3);
alter table espacio drop constraint if exists ck_espacio_altura_libre;
alter table espacio add constraint ck_espacio_altura_libre check (altura_libre_m is null or (altura_libre_m > 0 and altura_libre_m <= 30));
comment on column espacio.altura_libre_m is
  'Altura propia del espacio (doble altura: dos entrepisos menos la losa); nula = la del nivel o su zona. Los muros del espacio la toman (0161).';
