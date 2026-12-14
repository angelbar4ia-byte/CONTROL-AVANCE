-- down · 0198 · Solicitud de cambio
--
-- Se pierden las solicitudes (SOV de obra) con su causa, impacto y rastro de
-- rechazo. Los controles de cambio que nacieron de ellas y sus efectos en la
-- obra se quedan: lo único que se pierde es el vínculo hacia la solicitud.

drop index if exists ix_control_cambio_solicitud;
alter table control_cambio drop column if exists solicitud_cambio_id;

drop table if exists solicitud_cambio_linea;
drop table if exists solicitud_cambio;
drop type if exists estatus_solicitud_cambio;
