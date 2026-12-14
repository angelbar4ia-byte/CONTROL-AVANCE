-- ============================================================
-- ObraCtrl · 0204 · Solicitud de concepto desde el Cuantificador (Presupuesto como catálogo guía, fase P1; modelo D-659)
--
-- Un concepto nuevo NO entra directo al catálogo: se SOLICITA (clave propuesta, descripción, unidad y familia) y queda pendiente en la bandeja de
-- Control de obra, que lo autoriza (da la clave definitiva y lo da de alta) o lo rechaza con nota. Es la bandeja que ya existe
-- (`propuesta_de_estructura`, clase `concepto_nuevo`, 0131/0163): no se crea una tabla paralela.
--
--   · Quién puede solicitar: el residente (que mide) se suma a Costos y Control de obra. Solo Control de obra decide (sin cambios).
--   · Mientras está en solicitud se puede MEDIR con la clave provisional: la partida de la obra nace sin concepto y queda ligada a la solicitud
--     (`actividad.propuesta_concepto_id`). Al autorizarse, la partida toma el concepto dado de alta; si se rechaza, queda ligada a la solicitud
--     rechazada y la pantalla lo dice. Nada se escribe en el catálogo oficial hasta autorizar.
--   · Las cantidades siguen escribiéndolas solo los aportes del dominio (`domain/cuantificacion/aportes.py`).
-- Solo agrega una columna y ensancha una política de inserción; no toca datos.
-- ============================================================

alter table actividad
  add column propuesta_concepto_id uuid references propuesta_de_estructura(id) on delete set null;
create index ix_actividad_propuesta_concepto on actividad (org_id, propuesta_concepto_id) where propuesta_concepto_id is not null;
comment on column actividad.propuesta_concepto_id is
  'La solicitud de concepto nuevo con cuya clave provisional se mide esta partida (0204). Sin concepto del catálogo hasta que Control de obra la autorice.';

drop policy if exists propuesta_de_estructura_insert on propuesta_de_estructura;
create policy propuesta_de_estructura_insert on propuesta_de_estructura
  for insert with check (
    org_id = app.current_org_id()
    and app.current_rol()::text in ('costos', 'control_obra', 'residente')
    and estado = 'pendiente' and version is null and decidio_id is null and clave_definitiva is null
  );
