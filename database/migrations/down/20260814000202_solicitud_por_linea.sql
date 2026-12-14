-- down · 0202 · Autorización parcial por línea
--
-- Se pierde la decisión por línea. Una solicitud `parcial` vuelve a ser todo o
-- nada: pasa a `autorizada` y sus líneas rechazadas —que nunca abrieron control
-- de cambio— se quitan, con su motivo copiado a la nota de la solicitud para que
-- el rastro no se pierda. Los precios que fijó Control quedan en
-- `precio_unitario` de la línea (lo que se dio de alta en la obra).

update solicitud_cambio s
   set nota_resolucion = btrim(
         coalesce(s.nota_resolucion || ' · ', '')
         || 'Líneas rechazadas: '
         || (select string_agg(coalesce(l.descripcion, 'una línea') || ' (' || l.nota_resolucion || ')', '; ')
               from solicitud_cambio_linea l
              where l.solicitud_cambio_id = s.id and l.estatus = 'rechazada'))
 where s.estatus::text = 'parcial';

delete from solicitud_cambio_linea l
 using solicitud_cambio s
 where s.id = l.solicitud_cambio_id and s.estatus::text = 'parcial' and l.estatus = 'rechazada';

update solicitud_cambio set estatus = 'autorizada' where estatus::text = 'parcial';

update solicitud_cambio_linea set precio_unitario = precio_autorizado
 where precio_autorizado is not null;

alter table solicitud_cambio drop constraint ck_solicitud_cambio_autorizada_completa;
alter table solicitud_cambio add constraint ck_solicitud_cambio_autorizada_completa check (
  estatus <> 'autorizada'
  or (causa is not null
      and btrim(coalesce(impacto, '')) <> ''
      and btrim(coalesce(orden_cambio, '')) <> '')
);

drop index if exists ix_solicitud_linea_estatus;
alter table solicitud_cambio_linea drop constraint ck_solicitud_linea_fuera_con_precio;
alter table solicitud_cambio_linea drop constraint ck_solicitud_linea_resuelta_con_fecha;
alter table solicitud_cambio_linea drop constraint ck_solicitud_linea_rechazo_con_nota;
alter table solicitud_cambio_linea drop column resuelto_en;
alter table solicitud_cambio_linea drop column autorizado_por;
alter table solicitud_cambio_linea drop column precio_autorizado;
alter table solicitud_cambio_linea drop column nota_resolucion;
alter table solicitud_cambio_linea drop column estatus;
