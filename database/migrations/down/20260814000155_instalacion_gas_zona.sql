-- Revierte la 0155: desaparecen las salidas y los recorridos de gas de las zonas y sus conexiones (las propuestas del concepto EJ-880 de `propuesta_de_estructura` no se tocan).
drop table if exists instalacion_gas_conexion;
drop table if exists instalacion_gas_zona;
drop function if exists app.instalacion_gas_conexion_valida();
