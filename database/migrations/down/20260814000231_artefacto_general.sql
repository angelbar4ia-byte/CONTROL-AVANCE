-- Baja de 0231 · el artefacto general. Se pierden los artefactos generales y lo colocado con ellos; los muros no cambian.
drop trigger if exists trg_trazo_sin_artefacto on trazo;
drop trigger if exists trg_enlace_sin_artefacto on enlace_cuantificacion;
drop trigger if exists trg_muro_plantilla_clave_unica on muro_plantilla;
do $$
declare
  t text;
begin
  foreach t in array array['muro_tramo', 'instalacion_electrica_zona', 'instalacion_gas_zona', 'instalacion_hidrosanitaria_zona', 'muro_concreto_zona',
                           'cimiento_zona', 'zapata_corrida_zona', 'relleno_zona', 'relleno_bajada', 'escalera_zona', 'escalera_descanso', 'losa_elemento',
                           'origen_de_instalacion'] loop
    execute format('drop trigger if exists %I on %I', 'trg_' || t || '_sin_artefacto', t);
  end loop;
end $$;
drop table if exists artefacto_colocado;
drop table if exists artefacto_elemento_concepto;
drop table if exists artefacto_elemento;
drop table if exists artefacto;
drop function if exists app.exigir_trazo_sin_artefacto();
drop function if exists app.exigir_clave_unica_de_artefacto();
drop function if exists app.guardar_validacion_de_artefacto();
drop function if exists app.guardar_clave_de_artefacto_general();
