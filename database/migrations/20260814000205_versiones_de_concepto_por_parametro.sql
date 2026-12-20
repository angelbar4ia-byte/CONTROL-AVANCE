-- ============================================================
-- ObraCtrl · 0205 · Presupuesto como catálogo guía, fase P2: manera 3 «por elemento» y versiones de concepto por cambio de parámetro
--
-- Modelo que pidió el usuario: el CONCEPTO es la descripción y utilización de un ELEMENTO en un presupuesto; el elemento es cómo está compuesto el concepto y
-- puede tener variaciones o parámetros; **cada cambio de parámetro genera una versión nueva del concepto**. Se reutiliza `version_concepto` (0096, D-227): ahora
-- cada versión dice qué elemento y qué parámetros la originaron.
--
--   · `version_concepto.elemento_id`   el elemento cuyo cambio de parámetros creó la versión (nulo en las de alta del catálogo).
--   · `version_concepto.parametros`    la fotografía de los parámetros y materiales del elemento en esa versión.
--   · `version_concepto.motivo`        qué cambió, en palabras («sección 15 → 20 cm»).
--   · `huella`                         (ya existía) hash de esos parámetros: dos cambios que dejan lo mismo no crean versión.
--   El PU NO se inventa: la versión nueva hereda el PU de la anterior (D-226, D-228: el PU solo cambia confirmando el cálculo, «Confirmar cálculo → actualizar APU»).
--
-- Manera 3 (se elige el elemento en Elementos, se pasa a Presupuesto, se elige el concepto o su matriz y se traza): el trazo queda ligado al elemento
-- (`elemento_parametrico_id`, 0105) y, nuevo, a la partida y al concepto con que se eligió trazar:
--   · `trazo.actividad_guia_id`  la partida del presupuesto elegida; su nivel decide dónde cuenta lo que toma el elemento cuando el trazo no trae otro.
--   · `trazo.concepto_guia_id`   el concepto (o la matriz) de ese elemento con que se eligió.
-- Ninguna de las dos escribe cantidad: las cantidades las siguen escribiendo solo los aportes del dominio (`domain/cuantificacion/aportes.py`); `cant_base` no se toca.
-- Las dos son `on delete set null`: no se pierde el trazo si se borra la partida o el concepto.
-- ============================================================

alter table version_concepto
  add column elemento_id uuid references elemento_parametrico(id) on delete set null,
  add column parametros  jsonb,
  add column motivo      text;

comment on column version_concepto.elemento_id is
  'El elemento paramétrico cuyo cambio de parámetros creó esta versión del concepto (0205); nulo en las versiones de alta del catálogo.';
comment on column version_concepto.parametros is
  'Parámetros y materiales del elemento en esta versión (0205): lo que distingue una versión de otra.';
comment on column version_concepto.motivo is
  'Qué cambió para crear la versión, en palabras (0205). El PU se hereda de la anterior hasta confirmar el cálculo.';

create index ix_version_concepto_elemento on version_concepto (org_id, elemento_id) where elemento_id is not null;

alter table trazo
  add column actividad_guia_id uuid references actividad(id) on delete set null,
  add column concepto_guia_id  uuid references concepto(id) on delete set null;

comment on column trazo.actividad_guia_id is
  'La partida del presupuesto con que se eligió trazar este elemento (manera 3, 0205). Da el nivel donde cuenta lo que toma el elemento; no escribe cantidad.';
comment on column trazo.concepto_guia_id is
  'El concepto (o la matriz) del elemento con que se eligió trazar (manera 3, 0205). Tiene que ser uno de los que toman del elemento.';

create index ix_trazo_actividad_guia on trazo (org_id, actividad_guia_id) where actividad_guia_id is not null;
create index ix_trazo_concepto_guia on trazo (org_id, concepto_guia_id) where concepto_guia_id is not null;
