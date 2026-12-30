-- Baja de 0237 · el vano completo. Los tipos de vano dejan de llevar artefacto y los elementos dejan de distinguir la cara; lo colocado se queda.
alter table vano_version drop constraint if exists fk_vano_version_artefacto;
drop index if exists ix_vano_version_artefacto;
alter table vano_version drop column if exists artefacto_raiz_id;
alter table artefacto_elemento drop constraint if exists ck_artefacto_elemento_cara;
alter table artefacto_elemento drop column if exists cara;
