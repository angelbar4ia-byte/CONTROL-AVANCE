-- Revierte la 0153: desaparecen las salidas y los recorridos hidrosanitarios de las zonas y sus conexiones (las propuestas de los conceptos EJ-870…876 de `propuesta_de_estructura` no se tocan).
drop table if exists instalacion_hidrosanitaria_conexion;
drop table if exists instalacion_hidrosanitaria_zona;
drop function if exists app.instalacion_hidrosanitaria_conexion_valida();
