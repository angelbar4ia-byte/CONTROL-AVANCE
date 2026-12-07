-- ============================================================
-- ObraCtrl · 0170 · El trigger de la línea divisoria sobrevive a pg_dump / pg_restore en cualquier PostGIS
--
-- La 0167 creó `linea_divisoria_sigue_al_nodo` con `when (old.geometria is distinct from new.geometria)`. Eso compara `geometry` con el operador `=`, y al RESTAURAR un
-- respaldo `pg_restore` ejecuta el CREATE TRIGGER con el search_path vacío: el operador queda ambiguo («operator is not unique: public.geometry = public.geometry») y el
-- restore se cae. Pasa o no según la versión de PostGIS y la instalación (en CI pasaba; en Supabase y en otras instalaciones, no): un respaldo que no se restaura no es respaldo.
--
-- Arreglo de raíz: no depender de ningún operador de `geometry`. Se compara la representación binaria (`bytea`, cuyo `=` es de pg_catalog y no tiene candidatos que
-- compitan). `ST_AsEWKB` incluye el SRID, así que un cambio de SRID también cuenta. `IS DISTINCT FROM` conserva el trato de nulos de antes. El resto de las migraciones se
-- revisó: este era el único trigger, política, índice o restricción que compara `geometry` con un operador.
--
-- Ningún dato ni cantidad cambia. Aditiva y reversible; se puede volver a correr.
-- ============================================================
drop trigger if exists linea_divisoria_sigue_al_nodo on muro_nodo;
create trigger linea_divisoria_sigue_al_nodo after update of geometria on muro_nodo
  for each row when (ST_AsEWKB(old.geometria) is distinct from ST_AsEWKB(new.geometria)) execute function app.linea_divisoria_sigue_al_nodo();
