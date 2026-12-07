-- Revierte la 0164: las losas a cuatro aguas vuelven a ser planas (se pierde su inclinación) y el CHECK vuelve a los tres modos de la 0162.
update losa_zona set inclinacion = null where inclinacion->>'modo' = 'cuatro_aguas';
alter table losa_zona drop constraint if exists ck_losa_zona_inclinacion;
alter table losa_zona add constraint ck_losa_zona_inclinacion
  check (inclinacion is null or (jsonb_typeof(inclinacion) = 'object' and inclinacion->>'modo' in ('bordes', 'pendiente', 'aguas')));
comment on column losa_zona.inclinacion is
  'Inclinación de la losa (0162): modo bordes | pendiente | aguas, dirección hacia donde sube, alturas libres y pendiente o cumbreras. Nula = losa plana.';
