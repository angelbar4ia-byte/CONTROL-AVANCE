-- ============================================================
-- ObraCtrl · 0215 · El tipo de un castillo de la red puesto a mano (parte B de A1c, D-661)
--
-- Los castillos de la red salen del artefacto del muro (su tipo y su separación), no solo de la regla de la hoja. En planta se puede mover, quitar, crear y CAMBIAR DE TIPO cada uno.
--   · `muro_castillo.tipo_a_mano`: el tipo (`elemento_ref`) de un castillo de regla lo puso quien cuantifica. Mientras esté, al rehacer los castillos (cambio de la red, del artefacto,
--     de la versión) el tipo NO se devuelve al que dice el artefacto; «Restaurar» lo apaga. Un castillo manual no lo necesita: su tipo ya es suyo y simplemente cambia.
--
-- Es del muro, no del artefacto: no crea versión del artefacto, no le quita la autorización y no toca otros muros.
-- Aditiva e idempotente. RLS: la de `muro_castillo` (0168), sin cambios. No toca catálogo, prototipos ni usuarios.
-- ============================================================

alter table muro_castillo add column if not exists tipo_a_mano boolean not null default false;
alter table muro_castillo drop constraint if exists ck_muro_castillo_tipo_a_mano;
alter table muro_castillo add constraint ck_muro_castillo_tipo_a_mano check (origen = 'regla' or not tipo_a_mano);
comment on column muro_castillo.tipo_a_mano is
  'El tipo del castillo de regla lo eligió quien cuantifica (0215): rehacer los castillos no lo devuelve al tipo del artefacto; «Restaurar» lo apaga. Un castillo manual no lo usa.';
