-- Revierte la 0162 en forma: las columnas del flujo único salen y las políticas vuelven a las de la 0131. Lo borrado (propuestas de ejemplo) no regresa.
drop policy if exists propuesta_de_estructura_select on propuesta_de_estructura;
drop policy if exists propuesta_de_estructura_insert on propuesta_de_estructura;
drop policy if exists propuesta_de_estructura_update on propuesta_de_estructura;
drop policy if exists propuesta_de_estructura_delete on propuesta_de_estructura;
create policy propuesta_de_estructura_scope on propuesta_de_estructura
  for all
  using (org_id = app.current_org_id())
  with check (org_id = app.current_org_id());

drop index if exists ux_propuesta_estructura_concepto_nuevo_vigente;
drop index if exists ux_propuesta_estructura_definitiva;
alter table propuesta_de_estructura drop constraint if exists ck_propuesta_estructura_definitiva;
alter table propuesta_de_estructura drop constraint if exists ck_propuesta_estructura_prefijo;
alter table propuesta_de_estructura drop column if exists concepto_id;
alter table propuesta_de_estructura drop column if exists clave_definitiva;
alter table propuesta_de_estructura drop column if exists prefijo;
