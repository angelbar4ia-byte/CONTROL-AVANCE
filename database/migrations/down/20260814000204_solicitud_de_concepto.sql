-- down · 0204 · Solicitud de concepto desde el Cuantificador
--
-- Las partidas medidas con una clave provisional pierden su liga con la solicitud (la solicitud sigue en la bandeja). Solo Costos y Control de obra
-- vuelven a poder proponer.

alter table actividad drop column if exists propuesta_concepto_id;

drop policy if exists propuesta_de_estructura_insert on propuesta_de_estructura;
create policy propuesta_de_estructura_insert on propuesta_de_estructura
  for insert with check (
    org_id = app.current_org_id()
    and app.current_rol()::text in ('costos', 'control_obra')
    and estado = 'pendiente' and version is null and decidio_id is null and clave_definitiva is null
  );
