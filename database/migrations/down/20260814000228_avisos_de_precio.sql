-- Baja de 0228: ya no se sabe qué solicitudes se avisaron.
drop function if exists app.tomar_precios_por_avisar();
drop index if exists ix_solicitud_precio_ultima_del_renglon;
drop index if exists ix_solicitud_precio_ultima_del_concepto;
drop index if exists ix_solicitud_precio_por_avisar;
alter table solicitud_precio drop column if exists avisada_en;
