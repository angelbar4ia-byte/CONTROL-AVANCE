-- ============================================================
-- ObraCtrl · 0213 · Costos fija el precio por m² de la organización
-- Decisión del usuario (2026-12-21): Control de obra y Costos ven y fijan el precio por m²
-- de la organización (`cotizacion_precio_m2`, con IVA), el que se usa cuando una obra no
-- tiene precio pactado (0209).
--
-- `configuracion` solo la escriben Control de obra y Super intendente (`app.es_config()`,
-- 0012). Aquí Costos gana permiso de alta y cambio sobre UNA sola clave de la
-- organización: `cotizacion_precio_m2`, ámbito global y vigente. Ninguna otra
-- configuración cambia para Costos y no puede borrar (quitar el valor no es una acción
-- de la pantalla: el valor queda hasta que alguien lo cambie).
--
-- Las políticas de RLS se suman (OR) a las de la 0012: Control de obra y Super intendente
-- siguen igual. La auditoría (`bitacora`) ya cubre `configuracion`.
-- ============================================================

create policy configuracion_precio_m2_costos_alta on configuracion
  for insert
  with check (
    org_id = app.current_org_id()
    and app.current_rol()::text = 'costos'
    and clave = 'cotizacion_precio_m2'
    and ambito = 'global'
    and ambito_id is null
  );

create policy configuracion_precio_m2_costos_cambio on configuracion
  for update
  using (
    org_id = app.current_org_id()
    and app.current_rol()::text = 'costos'
    and clave = 'cotizacion_precio_m2'
    and ambito = 'global'
    and ambito_id is null
  )
  with check (
    org_id = app.current_org_id()
    and app.current_rol()::text = 'costos'
    and clave = 'cotizacion_precio_m2'
    and ambito = 'global'
    and ambito_id is null
  );

comment on policy configuracion_precio_m2_costos_alta on configuracion is
  'Costos puede dar de alta solo el precio por m² de la organización (0213).';
comment on policy configuracion_precio_m2_costos_cambio on configuracion is
  'Costos puede cambiar solo el precio por m² de la organización (0213).';
