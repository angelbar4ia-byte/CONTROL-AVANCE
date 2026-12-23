-- ============================================================
-- 0215 · Qué les pasó a las sucesoras al aplicar una reprogramación
--
-- Al aplicarse, las sucesoras libres se recorren solas y las asignadas a un
-- contratista no se mueven: solo se avisa (P-4). Se guarda aquí, y no se vuelve a
-- calcular al leer, porque es la constancia de lo que pasó ese día: el programa
-- sigue cambiando después.
--
-- Cada elemento:
--   actividad_id, actividad, inicio_anterior, inicio_nuevo,
--   motivo: null si se recorrió; 'asignada' | 'iniciada' | 'arranque_fijo' si se
--           quedó quieta (entonces inicio_nuevo es a dónde la empujaría el cambio).
-- ============================================================

alter table reprogramacion
  add column sucesoras jsonb not null default '[]'::jsonb,
  add constraint ck_reprogramacion_sucesoras check (jsonb_typeof(sucesoras) = 'array');

comment on column reprogramacion.sucesoras is
  'Lo que les pasó a las sucesoras al aplicarse (0215): las que se recorrieron (motivo null) y las que solo se avisan.';
