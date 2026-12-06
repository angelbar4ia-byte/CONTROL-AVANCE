-- Revierte la 0161: las zonas «sin losa» vuelven a ser zonas de losa (sus polígonos pasan a contar como losa) y los espacios pierden su altura propia.
alter table espacio drop constraint if exists ck_espacio_altura_libre;
alter table espacio drop column if exists altura_libre_m;
alter table losa_zona drop column if exists sin_losa;
