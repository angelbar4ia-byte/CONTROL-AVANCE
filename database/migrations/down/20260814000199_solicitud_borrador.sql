-- down · 0199 · Borrador de la solicitud de cambio
--
-- Postgres no sabe quitar un valor de un enum: se recrea el tipo sin él. Los
-- borradores (solicitudes que nunca se enviaron, con sus líneas) se pierden: no
-- son de nadie más que de quien las armaba. Las ya enviadas no se tocan.
--
-- Las dos reglas que comparan `estatus` con un literal y el índice se sueltan antes
-- de cambiar el tipo y se vuelven a poner igual que las dejó la 0198.

delete from solicitud_cambio where estatus::text = 'borrador';

alter table solicitud_cambio drop constraint ck_solicitud_cambio_autorizada_completa;
alter table solicitud_cambio drop constraint ck_solicitud_cambio_rechazada_con_nota;
drop index ix_solicitud_cambio;
alter table solicitud_cambio alter column estatus drop default;

alter type estatus_solicitud_cambio rename to estatus_solicitud_cambio_viejo;
create type estatus_solicitud_cambio as enum ('solicitada', 'autorizada', 'rechazada');
alter table solicitud_cambio
  alter column estatus type estatus_solicitud_cambio
  using estatus::text::estatus_solicitud_cambio;
alter table solicitud_cambio alter column estatus set default 'solicitada';
drop type estatus_solicitud_cambio_viejo;

create index ix_solicitud_cambio on solicitud_cambio (org_id, obra_id, estatus);
alter table solicitud_cambio add constraint ck_solicitud_cambio_autorizada_completa check (
  estatus <> 'autorizada'
  or (causa is not null
      and btrim(coalesce(impacto, '')) <> ''
      and btrim(coalesce(orden_cambio, '')) <> '')
);
alter table solicitud_cambio add constraint ck_solicitud_cambio_rechazada_con_nota check (
  estatus <> 'rechazada' or btrim(coalesce(nota_resolucion, '')) <> ''
);
