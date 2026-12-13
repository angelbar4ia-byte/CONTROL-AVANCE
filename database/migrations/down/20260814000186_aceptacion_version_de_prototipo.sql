-- Revierte la 0186.
alter table parte_aceptacion drop constraint if exists parte_aceptacion_version_clonada_de_fkey;
alter table parte_aceptacion drop column if exists version_clonada_de;
