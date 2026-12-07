-- Revierte la 0167: desaparecen la línea divisoria, las subzonas, las caras del muro y el contorno de los espacios (los espacios quedan como estaban: nombre, tipo, m²).
drop table if exists espacio_subzona;
drop trigger if exists linea_divisoria_sigue_al_nodo on muro_nodo;
drop function if exists app.linea_divisoria_sigue_al_nodo();
drop table if exists linea_divisoria;
alter table muro_tramo drop column if exists espacio_der_id;
alter table muro_tramo drop column if exists espacio_izq_id;
drop function if exists app.espacio_fijar_recinto(uuid, text, text, text, numeric, numeric, text, boolean);
drop index if exists ix_espacio_plano;
alter table espacio drop constraint if exists ck_espacio_areas_del_contorno;
alter table espacio drop constraint if exists ck_espacio_version_plano;
alter table espacio drop constraint if exists ck_espacio_contorno_origen;
alter table espacio drop constraint if exists espacio_plano_id_fkey;
alter table espacio
  drop column if exists recinto_cerrado,
  drop column if exists area_ajustada,
  drop column if exists area_pano_m2,
  drop column if exists area_ejes_m2,
  drop column if exists punto_interior,
  drop column if exists geometria_pano,
  drop column if exists geometria_ejes,
  drop column if exists firma_recinto,
  drop column if exists version_plano,
  drop column if exists plano_id,
  drop column if exists contorno_origen;
