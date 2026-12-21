-- down · 0210 · Entrega al ERP externo
--
-- Se pierde la bitácora de entregas (quién, cuándo, hash y contenido) y, con ella,
-- la marca de «ya exportada» de cada línea; la próxima entrega volverá a ofrecer
-- todo lo autorizado. Las solicitudes y sus líneas no se tocan. El folio de la
-- solicitud se quita (el siguiente up lo vuelve a numerar en el orden de creación).

drop table if exists entrega_erp_linea;
drop table if exists entrega_erp;

drop index if exists uq_solicitud_cambio_folio;
alter table solicitud_cambio drop column if exists folio;
