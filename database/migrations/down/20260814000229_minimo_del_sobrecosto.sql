-- Baja de 0229: el mínimo deja de existir y se pierde qué autorizó Control de obra en cada hoja.
delete from configuracion where clave = 'sobrecosto_minimo_pct';
drop trigger if exists tr_hoja_minimo_al_crear on hoja_presupuesto;
drop trigger if exists tr_hoja_minimo_al_cambiar on hoja_presupuesto;
drop function if exists app.hoja_minimo_autorizado();
alter table hoja_presupuesto
  drop constraint if exists ck_hoja_minimo_autorizado,
  drop column if exists minimo_autorizado_en,
  drop column if exists minimo_autorizado_por,
  drop column if exists minimo_autorizado_pct;
