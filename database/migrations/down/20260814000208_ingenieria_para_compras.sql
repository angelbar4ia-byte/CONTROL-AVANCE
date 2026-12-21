-- down · 0208 · Ingeniería de la diferencia para compras
--
-- Se pierden la lista de insumos, las requisiciones en borrador y el delta congelado de cada línea; se pueden volver a calcular solo mientras
-- exista el delta, así que revertir esto es perderlas. El proveedor sugerido de cada insumo también se pierde.

drop table if exists requisicion_linea;
drop table if exists requisicion;
drop table if exists solicitud_insumo;
alter table solicitud_cambio_linea drop column if exists cantidad_adicional;
alter table insumo drop column if exists proveedor_sugerido;
