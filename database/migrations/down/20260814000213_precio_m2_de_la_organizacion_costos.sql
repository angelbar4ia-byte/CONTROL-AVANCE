-- down · 0213 · Costos deja de fijar el precio por m² de la organización
--
-- Se quitan las dos políticas de Costos sobre `configuracion`. El valor que Costos haya
-- fijado se conserva; vuelve a poder cambiarlo solo Control de obra o Super intendente.

drop policy if exists configuracion_precio_m2_costos_cambio on configuracion;
drop policy if exists configuracion_precio_m2_costos_alta on configuracion;
