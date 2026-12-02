-- Revierte la 0151: desaparecen los muros de concreto de las zonas (las propuestas de los conceptos EJ-850 y EJ-851 de `propuesta_de_estructura` no se tocan).
drop table if exists muro_concreto_zona;
