-- Baja de 0215. Se pierde la constancia de qué sucesoras movió cada reprogramación;
-- las fechas movidas siguen en `actividad` y en la bitácora `programa_edicion`.
alter table reprogramacion
  drop constraint ck_reprogramacion_sucesoras,
  drop column sucesoras;
