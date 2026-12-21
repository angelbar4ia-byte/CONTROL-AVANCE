-- down · 0212 · El Super intendente deja de entregar al ERP
--
-- Vuelve la lista de roles de la 0210 (Control de obra y Costos). Las entregas que
-- ya hizo un super intendente se conservan, pero dejan de verse hasta que se vuelva
-- a aplicar el up.

drop policy entrega_erp_lectura on entrega_erp;
create policy entrega_erp_lectura on entrega_erp
  for select
  using (
    org_id = app.current_org_id()
    and app.obra_visible(obra_id)
    and app.current_rol()::text in ('control_obra', 'costos')
  );

drop policy entrega_erp_alta on entrega_erp;
create policy entrega_erp_alta on entrega_erp
  for insert
  with check (
    org_id = app.current_org_id()
    and app.obra_visible(obra_id)
    and app.current_rol()::text in ('control_obra', 'costos')
    and generado_por = app.current_usuario_id()
  );

drop policy entrega_erp_linea_lectura on entrega_erp_linea;
create policy entrega_erp_linea_lectura on entrega_erp_linea
  for select
  using (
    org_id = app.current_org_id()
    and app.current_rol()::text in ('control_obra', 'costos')
    and exists (
      select 1 from entrega_erp e
       where e.id = entrega_erp_linea.entrega_id and app.obra_visible(e.obra_id))
  );

drop policy entrega_erp_linea_alta on entrega_erp_linea;
create policy entrega_erp_linea_alta on entrega_erp_linea
  for insert
  with check (
    org_id = app.current_org_id()
    and app.current_rol()::text in ('control_obra', 'costos')
    and exists (
      select 1 from entrega_erp e
       where e.id = entrega_erp_linea.entrega_id and app.obra_visible(e.obra_id))
  );
