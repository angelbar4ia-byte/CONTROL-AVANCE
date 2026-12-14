-- Revierte la 0197: desaparecen las alineaciones de hojas. El ruteo de los recorridos vuelve a leer solo los muros de la hoja de la salida; los recorridos ya trazados quedan como están.
drop trigger if exists plano_alineacion_valida on plano_alineacion;
drop table if exists plano_alineacion;
drop function if exists app.plano_alineacion_valida();
