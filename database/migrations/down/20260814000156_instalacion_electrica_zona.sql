-- Revierte la 0156: desaparecen las salidas y los recorridos eléctricos de las zonas y sus conexiones (las propuestas de los conceptos EJ-890…898 de `propuesta_de_estructura` no se tocan).
drop table if exists instalacion_electrica_conexion;
drop table if exists instalacion_electrica_zona;
drop function if exists app.instalacion_electrica_conexion_valida();
