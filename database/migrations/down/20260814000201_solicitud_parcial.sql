-- down · 0201 · Estatus PARCIAL de la solicitud de cambio
--
-- Postgres no sabe quitar un valor de un enum: se recrea el tipo sin él. La 0202
-- (down) ya devolvió las solicitudes `parcial` a `autorizada`, así que aquí no
-- queda ninguna con ese valor.
--
-- Lo que depende de la columna `estatus` (reglas y índices que comparan con un
-- literal) se suelta antes de cambiar el tipo y se vuelve a poner igual que lo
-- dejó la 0200.

alter table solicitud_cambio drop constraint ck_solicitud_cambio_autorizada_completa;
alter table solicitud_cambio drop constraint ck_solicitud_cambio_rechazada_con_nota;
alter table solicitud_cambio drop constraint ck_solicitud_cambio_motivo;
drop index ix_solicitud_cambio;
drop index uq_solicitud_borrador;
alter table solicitud_cambio alter column estatus drop default;

alter type estatus_solicitud_cambio rename to estatus_solicitud_cambio_viejo;
create type estatus_solicitud_cambio as enum ('borrador', 'solicitada', 'autorizada', 'rechazada');
alter table solicitud_cambio
  alter column estatus type estatus_solicitud_cambio
  using estatus::text::estatus_solicitud_cambio;
alter table solicitud_cambio alter column estatus set default 'solicitada';
drop type estatus_solicitud_cambio_viejo;

create index ix_solicitud_cambio on solicitud_cambio (org_id, obra_id, estatus);
create unique index uq_solicitud_borrador on solicitud_cambio (obra_id, solicitado_por)
  where estatus = 'borrador';
alter table solicitud_cambio add constraint ck_solicitud_cambio_autorizada_completa check (
  estatus <> 'autorizada'
  or (causa is not null
      and btrim(coalesce(impacto, '')) <> ''
      and btrim(coalesce(orden_cambio, '')) <> '')
);
alter table solicitud_cambio add constraint ck_solicitud_cambio_rechazada_con_nota check (
  estatus <> 'rechazada' or btrim(coalesce(nota_resolucion, '')) <> ''
);
alter table solicitud_cambio add constraint ck_solicitud_cambio_motivo
  check (estatus = 'borrador' or btrim(motivo) <> '');
