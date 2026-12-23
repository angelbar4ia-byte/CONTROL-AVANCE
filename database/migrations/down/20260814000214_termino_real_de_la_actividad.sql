-- down · 0214 · La fecha real de término de una actividad
-- La fecha se deriva de la bitácora: volver a aplicar la 0214 la reconstruye,
-- salvo en lo que terminó sin bitácora.
drop trigger if exists trg_actividad_termino_real on actividad;
drop function if exists app.actividad_termino_real();
alter table actividad drop column if exists fecha_real_termino;
