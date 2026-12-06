-- Revierte la 0161: las zonas «sin losa» vuelven a ser zonas de losa (sus polígonos pasan a contar como losa).
alter table losa_zona drop column if exists sin_losa;
