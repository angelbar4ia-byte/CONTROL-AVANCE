-- ============================================================
-- 0218 · Con cuántas cuadrillas se ejecuta una actividad (§7.6)
--
-- Al mover una fecha, lo que depende de ella se recorre, salvo que se refuerce: con más
-- cuadrillas dura menos y puede terminar cuando ya estaba programada. Para saber cuánto
-- se acorta hay que saber con cuántas se calculó la duración.
--
-- 1 = la cuadrilla con la que se programó la duración actual.
-- ============================================================

alter table actividad
  add column cuadrillas smallint not null default 1,
  add constraint ck_actividad_cuadrillas check (cuadrillas between 1 and 50);

comment on column actividad.cuadrillas is
  'Cuadrillas con las que se calcula duracion_dias (0218). Subirlas acorta la duración en proporción a lo que falta por ejecutar.';
