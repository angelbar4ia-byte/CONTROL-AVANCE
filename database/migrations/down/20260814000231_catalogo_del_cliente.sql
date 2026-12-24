-- Baja de 0231: se pierde cómo escribió el cliente cada renglón; los que ya se ligaron quedan con el texto de nuestro catálogo.
drop trigger if exists tr_hoja_renglon_cambia_de_concepto on hoja_renglon;
drop function if exists app.solicitudes_al_cambiar_de_concepto();
drop index if exists ix_hoja_renglon_ligado;
alter table hoja_renglon
  drop constraint if exists ck_hoja_renglon_cliente,
  drop column if exists clave_cliente,
  drop column if exists descripcion_cliente,
  drop column if exists unidad_cliente;
