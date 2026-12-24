-- Reversa de 0223. Los borradores y las propuestas sin autorizar se van: antes de la 0223 no existían.
drop trigger if exists tr_cpu_borrado_version_de_concepto on cpu;
drop trigger if exists tr_cpu_version_de_concepto on cpu;
drop function if exists app.version_de_concepto_sin_cpu();
drop function if exists app.version_de_concepto_desde_cpu();

drop policy if exists version_concepto_costos_cambio on version_concepto;
drop policy if exists version_concepto_costos_alta on version_concepto;
create policy version_concepto_costos_alta on version_concepto
  for insert
  with check (org_id = app.current_org_id() and app.current_rol() = 'costos');

drop policy if exists cpu_costos_alta on cpu;
create policy cpu_costos_alta on cpu
  for insert
  with check (org_id = app.current_org_id() and app.current_rol() = 'costos');
create policy cpu_costos_vigencia on cpu
  for update
  using      (org_id = app.current_org_id() and app.current_rol() = 'costos')
  with check (org_id = app.current_org_id() and app.current_rol() = 'costos');

delete from version_concepto where estado in ('borrador', 'por_autorizar');
alter table version_concepto
  drop column estado,
  drop column precio_destajo,
  drop column cpu_id,
  drop column matriz,
  drop column matriz_base,
  drop column motivo_precio,
  drop column propuesta_por,
  drop column propuesta_en,
  drop column autorizada_por,
  drop column autorizada_en,
  drop column nota;
