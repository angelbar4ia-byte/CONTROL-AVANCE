-- down · 0207 · Decisiones del usuario sobre el catálogo guía
--
-- Las plantillas recuperan su unidad y su familia como texto (tomado del catálogo, sin perder ninguna), pierden la clave propuesta y se quitan los
-- catálogos, el disparador de la clave, la reasignación de la partida y la política de solicitud vuelve a la de la 0204.

drop policy if exists propuesta_de_estructura_insert on propuesta_de_estructura;
create policy propuesta_de_estructura_insert on propuesta_de_estructura
  for insert with check (
    org_id = app.current_org_id()
    and app.current_rol()::text in ('costos', 'control_obra', 'residente')
    and estado = 'pendiente' and version is null and decidio_id is null and clave_definitiva is null
  );

alter table actividad drop column if exists reasignada_en, drop column if exists reasignada_por;

drop trigger if exists trg_muro_plantilla_clave on muro_plantilla;
drop function if exists app.guardar_clave_de_artefacto();

alter table muro_plantilla add column unidad text, add column familia text;
update muro_plantilla p set unidad = u.clave from artefacto_unidad u where u.id = p.unidad_id and u.org_id = p.org_id;
update muro_plantilla p set familia = f.nombre from artefacto_familia f where f.id = p.familia_id and f.org_id = p.org_id;
-- La 0206 limitaba la unidad a 12 caracteres y la familia a 40; el catálogo ya lo cumple.
alter table muro_plantilla
  add constraint ck_muro_plantilla_unidad check (unidad is null or length(btrim(unidad)) between 1 and 12),
  add constraint ck_muro_plantilla_familia check (familia is null or length(btrim(familia)) between 1 and 40);

drop index if exists ix_muro_plantilla_familia;
alter table muro_plantilla
  drop constraint if exists ck_muro_plantilla_clave_propuesta,
  drop constraint if exists fk_muro_plantilla_unidad,
  drop constraint if exists fk_muro_plantilla_familia,
  drop column if exists clave_propuesta,
  drop column if exists unidad_id,
  drop column if exists familia_id;
create index ix_muro_plantilla_familia on muro_plantilla (org_id, familia) where vigente and familia is not null;

drop table if exists artefacto_familia;
drop table if exists artefacto_unidad;
