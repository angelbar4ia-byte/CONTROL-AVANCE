-- ============================================================
-- ObraCtrl · 0188 · Acabados de un tipo de espacio como partidas (reordenamiento del Cuantificador, decisión del usuario del 2026-12-13; D-659 §7)
--
-- Hasta hoy los acabados de un tipo de espacio (0177) eran TEXTO que describe el cuarto: no generaban ninguna cantidad. Ahora cada acabado puede apuntar a un CONCEPTO del catálogo y
-- entonces genera una partida con cantidad por el espacio, medida por la función de aportes (la SQL no calcula nada aquí):
--   · `piso_concepto_id`     piso: el área del espacio (a paño) menos sus subzonas (fase 2.4).
--   · `plafon_concepto_id`   plafón: el área del espacio (a paño).
--   · `muro_concepto_id`     acabado de la cara interior del muro: por cada cara de tramo que da al espacio, largo a paño × altura del tramo − vanos (− el azulejo si lo hay).
--   · `azulejo_concepto_id`  azulejo: lo mismo, solo hasta `azulejo_altura_m`.
-- La subzona de piso (la charola del baño) puede traer su propio concepto (`espacio_subzona.concepto_id`): su área sale del piso base y se cobra con el suyo.
--
-- NO se inventa ningún concepto ni clave: las columnas nacen VACÍAS (null) y Control de obra elige un concepto existente del catálogo o propone uno nuevo por la bandeja de
-- autorización de siempre. Con la columna vacía el acabado sigue siendo informativo, exactamente como hasta hoy: NINGUNA cantidad existente cambia.
-- Cada obra puede ajustar el concepto igual que el texto (`obra_tipo_de_espacio`: vacío = se hereda del catálogo de la organización).
-- Aditiva y reversible; se puede volver a correr.
-- ============================================================
alter table tipo_de_espacio
  add column if not exists piso_concepto_id    uuid references concepto(id) on delete set null,
  add column if not exists plafon_concepto_id  uuid references concepto(id) on delete set null,
  add column if not exists muro_concepto_id    uuid references concepto(id) on delete set null,
  add column if not exists azulejo_concepto_id uuid references concepto(id) on delete set null;

alter table obra_tipo_de_espacio
  add column if not exists piso_concepto_id    uuid references concepto(id) on delete set null,
  add column if not exists plafon_concepto_id  uuid references concepto(id) on delete set null,
  add column if not exists muro_concepto_id    uuid references concepto(id) on delete set null,
  add column if not exists azulejo_concepto_id uuid references concepto(id) on delete set null;

alter table espacio_subzona
  add column if not exists concepto_id uuid references concepto(id) on delete set null;

create index if not exists ix_tipo_de_espacio_conceptos on tipo_de_espacio (piso_concepto_id, plafon_concepto_id, muro_concepto_id, azulejo_concepto_id);

comment on column tipo_de_espacio.piso_concepto_id    is 'Concepto del catálogo con que se cobra el piso del espacio (m²); vacío = el acabado solo describe el cuarto (0188).';
comment on column tipo_de_espacio.plafon_concepto_id  is 'Concepto del catálogo con que se cobra el plafón del espacio (m²) (0188).';
comment on column tipo_de_espacio.muro_concepto_id    is 'Concepto del catálogo con que se cobra el acabado de la cara interior del muro (m²) (0188).';
comment on column tipo_de_espacio.azulejo_concepto_id is 'Concepto del catálogo con que se cobra el azulejo del muro hasta `azulejo_altura_m` (m²) (0188).';
comment on column espacio_subzona.concepto_id         is 'Concepto del piso de la subzona (m²); vacío = la subzona se cobra con el piso del tipo del espacio (0188).';
