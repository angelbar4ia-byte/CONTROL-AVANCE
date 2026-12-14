-- down · 0200 · Solicitud de cambio sobre el plano
--
-- Se pierden las marcas sobre el plano y, con ellas, la cantidad medida de las
-- líneas que nacieron del plano. Las líneas del plano que ya se enviaron se
-- quedan como tecleadas, con la cantidad que se pidió (`cantidad`). Los borradores
-- no se tocan aquí: los quita el down de la 0199.

drop table if exists solicitud_marca;

drop index if exists uq_solicitud_borrador;

alter table solicitud_cambio_linea drop constraint if exists ck_solicitud_linea_justificacion;
alter table solicitud_cambio_linea drop constraint if exists ck_solicitud_linea_medida_del_plano;
-- Una línea del plano sin justificación (solo en un borrador) no cabe en la regla vieja.
update solicitud_cambio_linea set justificacion = 'sin justificación'
 where btrim(justificacion) = '';
alter table solicitud_cambio_linea drop column cantidad_medida;
alter table solicitud_cambio_linea drop column origen;
alter table solicitud_cambio_linea add constraint solicitud_cambio_linea_justificacion_check
  check (btrim(justificacion) <> '');

alter table solicitud_cambio drop constraint if exists ck_solicitud_cambio_motivo;
update solicitud_cambio set motivo = 'sin motivo' where btrim(motivo) = '';
alter table solicitud_cambio add constraint solicitud_cambio_motivo_check
  check (btrim(motivo) <> '');
