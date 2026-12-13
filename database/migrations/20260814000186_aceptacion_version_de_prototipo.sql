-- ============================================================
-- ObraCtrl · 0186 · La aceptación por parte recuerda de qué VERSIÓN de prototipo se clonó el árbol propio (fase 4.1 sobre la 4.2)
--
-- Al aceptar por primera vez una parte en una obra con árbol compartido, el árbol propio se clona de la VERSIÓN de prototipo que la obra tomó
-- (`obra.prototipo_version_id`, 0185), no del prototipo vivo. `parte_aceptacion.arbol_clonado_de` sigue diciendo el prototipo base; esta columna dice la versión.
-- Aditiva y reversible. Sin tocar catálogo, usuarios ni presupuestos.
-- ============================================================
alter table parte_aceptacion add column if not exists version_clonada_de uuid;
alter table parte_aceptacion drop constraint if exists parte_aceptacion_version_clonada_de_fkey;
alter table parte_aceptacion add constraint parte_aceptacion_version_clonada_de_fkey
  foreign key (version_clonada_de) references prototipo_version(id) on delete set null;
comment on column parte_aceptacion.version_clonada_de is
  'La versión de prototipo (0185) de la que se clonó el árbol propio en esta aceptación; nula si no se clonó nada (0186).';
