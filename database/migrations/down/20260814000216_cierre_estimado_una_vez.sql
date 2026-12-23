-- Baja de 0216. Se pierde qué cierre cobró cada renglón; los renglones y sus importes siguen.
drop index if exists uq_estimacion_concepto_cierre;
alter table estimacion_concepto drop column if exists solicitud_cierre_id;
