-- ============================================================
-- ObraCtrl · 0237 · El vano completo: la puerta o ventana que al colocarse cuenta también su boquilla, su marco y su sellado (A3).
--
--   artefacto_elemento.cara          · a qué cara del vano va el elemento (interior o fachada); vacío: siempre. Solo en artefactos de puerta o ventana.
--   vano_version.artefacto_raiz_id   · el artefacto que lleva cada tipo de vano. Se guarda la raíz: se coloca la versión que se esté trazando. Si el
--                                      artefacto se borra, el tipo se queda sin él (no se borra el tipo).
--
-- La cara de cada puerta o ventana no se guarda: se calcula al leer, con la misma clasificación que las capas de acabado del muro.
--
-- Aditiva e idempotente. Reversible con su baja.
-- ============================================================

alter table artefacto_elemento add column if not exists cara text;
alter table artefacto_elemento drop constraint if exists ck_artefacto_elemento_cara;
alter table artefacto_elemento add constraint ck_artefacto_elemento_cara check (cara is null or cara in ('interior', 'fachada'));

alter table vano_version add column if not exists artefacto_raiz_id uuid;
alter table vano_version drop constraint if exists fk_vano_version_artefacto;
alter table vano_version add constraint fk_vano_version_artefacto foreign key (org_id, artefacto_raiz_id)
  references artefacto (org_id, id) on delete set null (artefacto_raiz_id);
create index if not exists ix_vano_version_artefacto on vano_version (artefacto_raiz_id) where artefacto_raiz_id is not null;
