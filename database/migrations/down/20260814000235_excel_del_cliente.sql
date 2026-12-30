-- Baja de 0235: se pierden los archivos de los clientes. Lo que ya se importó de ellos se queda en su hoja.
alter table hoja_renglon drop column if exists fila_cliente;
alter table hoja_presupuesto drop column if exists archivo_cliente_id;
drop table if exists archivo_del_cliente;
