-- Baja de 0243 · la eléctrica por circuitos. Los recorridos se quedan con la forma que tienen; su tierra se pierde con la columna.
drop policy if exists instalacion_electrica_conexion_auto_alta on instalacion_electrica_conexion;
alter table instalacion_electrica_zona drop constraint if exists ck_instalacion_electrica_tierra;
alter table instalacion_electrica_zona drop column if exists tierra;
drop table if exists circuito_salida;
drop table if exists circuito_electrico;
drop function if exists app.circuito_salida_valida();
