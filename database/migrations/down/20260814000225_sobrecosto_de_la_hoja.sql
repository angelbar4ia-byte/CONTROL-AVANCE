-- Baja de 0225: las hojas vuelven a costo directo.
alter table hoja_presupuesto
  drop column if exists sobrecosto_modo,
  drop column if exists factor,
  drop column if exists ajusta,
  drop column if exists pct_indirectos,
  drop column if exists pct_financiamiento,
  drop column if exists pct_utilidad,
  drop column if exists pct_cargos;
