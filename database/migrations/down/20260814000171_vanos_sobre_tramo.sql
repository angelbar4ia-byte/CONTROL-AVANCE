-- Revierte la 0171: un vano vuelve a poder ir sobre cualquier línea o área, y desaparecen el concepto por pieza y las jambas por tipo o por vano.
-- Los vanos que borró la migración no regresan.
drop trigger if exists vano_solo_en_tramo on vano;
drop function if exists app.vano_solo_en_tramo();
alter table vano drop constraint if exists ck_vano_posicion_del_tramo;
drop index if exists ix_vano_version;
alter table vano drop column if exists jambas, drop column if exists concepto_id, drop column if exists version_id;
alter table vano_version drop column if exists jambas, drop column if exists propuesta_clave, drop column if exists concepto_id;
