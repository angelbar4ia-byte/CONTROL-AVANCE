-- Revierte la 0152: desaparecen las zapatas corridas de las zonas y la regla de una línea un cimiento (la propuesta del concepto EJ-860 de `propuesta_de_estructura` no se toca).
drop trigger if exists trg_cimiento_zona_un_cimiento on cimiento_zona;
drop table if exists zapata_corrida_zona;
drop function if exists app.una_linea_un_cimiento();
