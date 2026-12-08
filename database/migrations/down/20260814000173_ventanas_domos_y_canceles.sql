-- Revierte la 0173: desaparecen los cancels de baño, los domos (con los huecos que dejaron en la losa) y los tipos de ventanal, cancel de acceso, cancel de baño y domo
-- (con los vanos que ya los usaban y las matrices de subcontrato de los tipos). Lo borrado no regresa.
drop trigger if exists espacio_con_cancel_sigue_siendo_bano on espacio;
drop function if exists app.espacio_con_cancel_sigue_siendo_bano();
drop table if exists cancel_de_bano;
drop function if exists app.cancel_de_bano_en_un_bano();
delete from trazo where domo_id is not null;
drop index if exists ix_trazo_domo;
alter table trazo drop constraint if exists ck_trazo_domo_es_hueco;
alter table trazo drop column if exists domo_id;
drop table if exists domo;
drop function if exists app.domo_en_su_obra();
delete from vano where tipo in ('ventanal', 'cancel_acceso');
delete from vano_version where tipo in ('ventanal', 'cancel_acceso', 'cancel_bano', 'domo') or clave = 'V-03';
alter table vano_version drop column if exists propuesta_subcontrato_clave, drop column if exists concepto_subcontrato_id;
alter table vano drop column if exists llega_al_piso;
alter table vano add column llega_al_piso boolean generated always as (tipo <> 'ventana') stored;
alter table vano drop constraint if exists ck_vano_tipo;
alter table vano add constraint ck_vano_tipo check (tipo in ('puerta', 'ventana', 'cancel', 'arco', 'paso', 'castillo'));
alter table vano_version drop constraint if exists ck_vano_version_tipo;
alter table vano_version add constraint ck_vano_version_tipo check (tipo in ('puerta', 'ventana', 'cancel', 'arco', 'paso', 'castillo'));
