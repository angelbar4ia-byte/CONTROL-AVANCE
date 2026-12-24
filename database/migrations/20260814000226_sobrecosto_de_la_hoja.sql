-- ============================================================
-- ObraCtrl · 0226 · Precio de venta de la hoja de presupuesto
--
-- El sobrecosto va en cascada: indirectos sobre el costo directo, financiamiento sobre lo anterior, utilidad sobre lo anterior y
-- cargos adicionales al final. Se fija de dos maneras:
--   factor       costo ÷ factor (0.7 es 42.86 % sobre el costo). Uno de los cuatro porcentajes se deriva para llegar exacto.
--   porcentajes  se capturan los cuatro y el factor sale de ellos.
-- El porcentaje derivado no se guarda: se calcula, para no perder centavos por redondearlo.
-- Un porcentaje nulo es uno que nadie ha capturado, no uno en cero.
-- ============================================================

alter table hoja_presupuesto
  add column sobrecosto_modo    text not null default 'factor' check (sobrecosto_modo in ('factor', 'porcentajes')),
  add column factor             numeric(8,6) not null default 0.7 check (factor > 0 and factor <= 1),
  add column ajusta             text not null default 'utilidad' check (ajusta in ('indirectos', 'financiamiento', 'utilidad', 'cargos')),
  add column pct_indirectos     numeric(8,4) check (pct_indirectos >= 0),
  add column pct_financiamiento numeric(8,4) check (pct_financiamiento >= 0),
  add column pct_utilidad       numeric(8,4) check (pct_utilidad >= 0),
  add column pct_cargos         numeric(8,4) check (pct_cargos >= 0);

comment on column hoja_presupuesto.factor is 'Precio = costo directo ÷ factor. Solo manda en modo `factor`.';
comment on column hoja_presupuesto.ajusta is 'En modo `factor`, el porcentaje que se deriva de los otros tres para llegar al factor.';
