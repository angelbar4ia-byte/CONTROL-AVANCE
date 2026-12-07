-- Fase 1.2d (D-659 §10): losa a cuatro aguas (faldones en esquina, con limatesas). La inclinación sigue siendo el jsonb de `losa_zona.inclinacion`; el modo nuevo
-- `cuatro_aguas` guarda `altura_alero_m` y la pendiente (`pendiente_pct`) o la altura de la cumbrera (`altura_cumbrera_m`). Solo se amplía el CHECK de los modos.
alter table losa_zona drop constraint if exists ck_losa_zona_inclinacion;
alter table losa_zona add constraint ck_losa_zona_inclinacion
  check (inclinacion is null or (jsonb_typeof(inclinacion) = 'object' and inclinacion->>'modo' in ('bordes', 'pendiente', 'aguas', 'cuatro_aguas')));
comment on column losa_zona.inclinacion is
  'Inclinación de la losa (0162, 0164): modo bordes | pendiente | aguas | cuatro_aguas, con sus alturas libres, dirección y pendiente o cumbreras. Nula = losa plana.';
