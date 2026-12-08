-- Revierte la 0172: desaparecen los tipos de los tramos de cimentación (los tramos y nodos de la red no se tocan).
drop table if exists cimentacion_tramo;
drop function if exists app.cimentacion_tramo_en_su_nivel();
