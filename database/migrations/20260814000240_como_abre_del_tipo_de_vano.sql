-- ============================================================
-- ObraCtrl · 0240 · Cómo abre cada tipo de puerta y ventana. Solo cambia cómo se dibuja en el plano: no entra en ninguna cuenta.
--
--   vano_version.como_abre · una_hoja, dos_hojas, corrediza, fija, proyeccion o vacío (sin elegir).
--
-- Qué acepta cada tipo lo decide el dominio (`domain/cuantificacion/como_abre.py`); la base solo cuida que sea uno de los cinco.
-- Aditiva e idempotente. Reversible con su baja.
-- ============================================================

alter table vano_version add column if not exists como_abre text;
alter table vano_version drop constraint if exists ck_vano_version_como_abre;
alter table vano_version add constraint ck_vano_version_como_abre
  check (como_abre is null or como_abre in ('una_hoja', 'dos_hojas', 'corrediza', 'fija', 'proyeccion'));

comment on column vano_version.como_abre is 'Cómo abre la puerta o ventana de este tipo; vacío: sin elegir. Solo para dibujarla (0240).';
