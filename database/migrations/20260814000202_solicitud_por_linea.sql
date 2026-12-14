-- ============================================================
-- ObraCtrl · 0202 · Autorización parcial: Control decide cada línea
-- Plan S2.5 de «solicitud de cambio desde el Cuantificador» · D-660
-- (respuestas del usuario tras S1: «autorización parcial: sí, por línea»; «el
-- precio de lo fuera de catálogo lo pone Control de obra al autorizar»)
--
-- QUÉ SE DECIDE POR LÍNEA Y QUÉ POR SOLICITUD
--
-- * Por línea: autorizarla o rechazarla, la nota del rechazo y —en lo fuera de
--   catálogo— el precio que fija Control. El residente lee el motivo de cada
--   rechazo en su línea.
-- * Por solicitud: causa, impacto y orden de cambio. Una sola resolución cubre
--   todas las líneas autorizadas (como en S1, donde una orden de cambio cubría
--   los controles que abría). Así los CHECKs de la 0198 siguen siendo ciertos:
--   una solicitud con algo autorizado (`autorizada` o `parcial`) lleva causa,
--   impacto y orden; una `rechazada` lleva su nota.
--
-- Solo las líneas autorizadas abren control de cambio. Una rechazada no tiene
-- efecto en la obra, y `cant_base` no se toca en ningún caso.
--
-- EL PRECIO
--
-- `precio_unitario` sigue siendo el estimado del residente (referencia, nunca
-- pactado). `precio_autorizado` es el que Control fija al autorizar y es el que
-- se da de alta en la actividad. Una línea fuera de catálogo autorizada lo exige.
-- ============================================================

alter table solicitud_cambio_linea add column estatus text not null default 'pendiente'
  check (estatus in ('pendiente', 'autorizada', 'rechazada'));
alter table solicitud_cambio_linea add column nota_resolucion text;
alter table solicitud_cambio_linea add column precio_autorizado numeric(18,6)
  check (precio_autorizado is null or precio_autorizado >= 0);
alter table solicitud_cambio_linea add column autorizado_por uuid references usuario(id);
alter table solicitud_cambio_linea add column resuelto_en timestamptz;

-- Lo ya resuelto en S1 hereda la decisión de su solicitud: todo o nada.
update solicitud_cambio_linea l
   set estatus = 'autorizada',
       precio_autorizado = l.precio_unitario,
       autorizado_por = s.autorizado_por,
       resuelto_en = s.resuelto_en
  from solicitud_cambio s
 where s.id = l.solicitud_cambio_id and s.estatus = 'autorizada';

update solicitud_cambio_linea l
   set estatus = 'rechazada',
       nota_resolucion = s.nota_resolucion,
       autorizado_por = s.autorizado_por,
       resuelto_en = s.resuelto_en
  from solicitud_cambio s
 where s.id = l.solicitud_cambio_id and s.estatus = 'rechazada';

alter table solicitud_cambio_linea add constraint ck_solicitud_linea_rechazo_con_nota
  check (estatus <> 'rechazada' or btrim(coalesce(nota_resolucion, '')) <> '');
alter table solicitud_cambio_linea add constraint ck_solicitud_linea_resuelta_con_fecha
  check ((estatus = 'pendiente') = (resuelto_en is null));
-- Lo fuera de catálogo no tiene precio de catálogo: autorizarlo sin el precio de
-- Control lo daría de alta a precio 0 (que es el hueco que esto cierra). Que sea
-- mayor que cero lo valida el dominio; la base exige que alguien lo haya puesto.
alter table solicitud_cambio_linea add constraint ck_solicitud_linea_fuera_con_precio
  check (estatus <> 'autorizada' or tipo <> 'fuera_catalogo' or precio_autorizado is not null);

-- Una solicitud con algo autorizado lleva causa, impacto y orden de cambio.
alter table solicitud_cambio drop constraint ck_solicitud_cambio_autorizada_completa;
alter table solicitud_cambio add constraint ck_solicitud_cambio_autorizada_completa check (
  estatus not in ('autorizada', 'parcial')
  or (causa is not null
      and btrim(coalesce(impacto, '')) <> ''
      and btrim(coalesce(orden_cambio, '')) <> '')
);

create index ix_solicitud_linea_estatus on solicitud_cambio_linea (solicitud_cambio_id, estatus);

comment on column solicitud_cambio_linea.estatus is
  'pendiente | autorizada | rechazada: lo que Control decidió de esta línea (0202). El estatus de la solicitud se deriva de aquí.';
comment on column solicitud_cambio_linea.nota_resolucion is
  'El motivo del rechazo de esta línea; el residente lo lee (0202).';
comment on column solicitud_cambio_linea.precio_autorizado is
  'El precio que Control de obra fijó al autorizar la línea; el estimado del residente (precio_unitario) es solo referencia (0202).';
