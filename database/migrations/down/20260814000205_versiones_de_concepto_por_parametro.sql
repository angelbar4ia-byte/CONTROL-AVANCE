-- down · 0205 · Versiones de concepto por cambio de parámetro y trazo guiado por partida y concepto
--
-- Se pierde la liga de cada versión con el elemento que la originó y la partida y el concepto con que se eligió trazar cada elemento. Las versiones
-- mismas (número, fecha, PU) y los trazos se conservan.

drop index if exists ix_trazo_concepto_guia;
drop index if exists ix_trazo_actividad_guia;
alter table trazo drop column if exists concepto_guia_id, drop column if exists actividad_guia_id;

drop index if exists ix_version_concepto_elemento;
alter table version_concepto drop column if exists motivo, drop column if exists parametros, drop column if exists elemento_id;
