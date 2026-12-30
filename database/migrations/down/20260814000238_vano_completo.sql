-- Baja de 0238 · el vano completo. Los tipos de vano dejan de llevar artefacto y los elementos dejan de distinguir la cara; lo colocado se queda.
-- Se borran los elementos con cara: sin la columna, la versión anterior contaría la boquilla y el marco de fachada también en las puertas interiores.
-- Después de bajar, «Boquillas y marco» no cuenta nada, como antes de subir.
alter table vano_version drop constraint if exists fk_vano_version_artefacto;
drop index if exists ix_vano_version_artefacto;
alter table vano_version drop column if exists artefacto_raiz_id;
do $$
begin
  if exists (select 1 from information_schema.columns where table_schema = 'public' and table_name = 'artefacto_elemento' and column_name = 'cara') then
    delete from artefacto_elemento where cara is not null;
  end if;
end $$;
alter table artefacto_elemento drop constraint if exists ck_artefacto_elemento_cara;
alter table artefacto_elemento drop column if exists cara;
