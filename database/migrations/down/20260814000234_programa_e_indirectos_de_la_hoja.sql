-- Baja de 0234: se pierden el programa de cada hoja, los gastos indirectos y las condiciones de pago. Los porcentajes ya usados se quedan.
drop policy if exists configuracion_costo_anual_cambio on configuracion;
drop policy if exists configuracion_costo_anual_alta on configuracion;
drop table if exists gasto_indirecto;
alter table hoja_renglon
  drop constraint if exists ck_hoja_renglon_programa,
  drop column if exists semana,
  drop column if exists semanas;
alter table hoja_presupuesto
  drop column if exists semanas,
  drop column if exists arranque,
  drop column if exists anticipo_pct,
  drop column if exists estimaciones_cada,
  drop column if exists dias_de_cobro,
  drop column if exists tasa_anual_pct;
