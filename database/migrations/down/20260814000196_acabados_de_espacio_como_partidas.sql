-- Revierte la 0188: los acabados del tipo de espacio vuelven a ser solo texto (se pierden los conceptos elegidos; las cantidades que generaban se rehacen sin ellos al sincronizar).
drop index if exists ix_tipo_de_espacio_conceptos;
alter table espacio_subzona drop column if exists concepto_id;
alter table obra_tipo_de_espacio
  drop column if exists azulejo_concepto_id, drop column if exists muro_concepto_id, drop column if exists plafon_concepto_id, drop column if exists piso_concepto_id;
alter table tipo_de_espacio
  drop column if exists azulejo_concepto_id, drop column if exists muro_concepto_id, drop column if exists plafon_concepto_id, drop column if exists piso_concepto_id;
