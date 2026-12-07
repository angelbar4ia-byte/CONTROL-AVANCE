-- Revierte la 0170: el trigger vuelve a la definición de la 0167 (compara con el operador `=` de geometry).
drop trigger if exists linea_divisoria_sigue_al_nodo on muro_nodo;
create trigger linea_divisoria_sigue_al_nodo after update of geometria on muro_nodo
  for each row when (old.geometria is distinct from new.geometria) execute function app.linea_divisoria_sigue_al_nodo();
