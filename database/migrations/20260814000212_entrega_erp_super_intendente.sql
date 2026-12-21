-- ============================================================
-- ObraCtrl · 0212 · El Super intendente también entrega al ERP
-- Decisión del usuario (2026-12): el Super intendente puede exportar la entrega al
-- ERP externo y ver la bitácora de entregas (0210). Nada más: no gana permisos
-- sobre las solicitudes, las ampliaciones ni el catálogo.
--
-- Solo cambia la lista de roles de las cuatro políticas de la 0210. La bitácora
-- sigue siendo de solo agregar (los privilegios de UPDATE, DELETE y TRUNCATE
-- siguen revocados).
-- ============================================================

drop policy entrega_erp_lectura on entrega_erp;
create policy entrega_erp_lectura on entrega_erp
  for select
  using (
    org_id = app.current_org_id()
    and app.obra_visible(obra_id)
    and app.current_rol()::text in ('control_obra', 'costos', 'super_intendente')
  );

drop policy entrega_erp_alta on entrega_erp;
create policy entrega_erp_alta on entrega_erp
  for insert
  with check (
    org_id = app.current_org_id()
    and app.obra_visible(obra_id)
    and app.current_rol()::text in ('control_obra', 'costos', 'super_intendente')
    and generado_por = app.current_usuario_id()
  );

drop policy entrega_erp_linea_lectura on entrega_erp_linea;
create policy entrega_erp_linea_lectura on entrega_erp_linea
  for select
  using (
    org_id = app.current_org_id()
    and app.current_rol()::text in ('control_obra', 'costos', 'super_intendente')
    and exists (
      select 1 from entrega_erp e
       where e.id = entrega_erp_linea.entrega_id and app.obra_visible(e.obra_id))
  );

drop policy entrega_erp_linea_alta on entrega_erp_linea;
create policy entrega_erp_linea_alta on entrega_erp_linea
  for insert
  with check (
    org_id = app.current_org_id()
    and app.current_rol()::text in ('control_obra', 'costos', 'super_intendente')
    and exists (
      select 1 from entrega_erp e
       where e.id = entrega_erp_linea.entrega_id and app.obra_visible(e.obra_id))
  );
