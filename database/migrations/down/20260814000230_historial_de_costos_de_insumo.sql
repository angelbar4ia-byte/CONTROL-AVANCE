-- Baja de 0230: se pierde el historial; el costo de hoy de cada insumo no cambia.
drop trigger if exists trg_insumo_costo on insumo;
drop function if exists app.anotar_costo_de_insumo();
drop table if exists insumo_costo;
drop function if exists app.costo_de_catalogo(numeric, numeric);
