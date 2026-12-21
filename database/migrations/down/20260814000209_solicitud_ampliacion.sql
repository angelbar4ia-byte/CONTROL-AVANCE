-- down · 0209 · Ampliación de construcción en la solicitud de cambio
--
-- Se pierde lo pedido como ampliación: las líneas `ampliacion` se borran (no abrieron control de cambio ni
-- tocaron actividades; lo que dieron de alta —un nivel, una etapa— se queda en el catálogo y en la obra, porque
-- puede tener ya trabajo cuantificado). Si una solicitud se queda sin líneas, se borra también.
--
-- Postgres no sabe quitar un valor de un enum: se recrea el tipo sin él. Las columnas y reglas que dependen
-- del tipo se sueltan antes y se ponen igual que las dejó la 0198 y la 0204.

drop table obra_precio_m2;

delete from solicitud_cambio_linea where tipo::text = 'ampliacion';
delete from solicitud_cambio s
 where not exists (select 1 from solicitud_cambio_linea l where l.solicitud_cambio_id = s.id)
   and s.estatus::text <> 'borrador';

drop index uq_solicitud_linea_nivel_creado;
drop index uq_solicitud_linea_etapa_creada;
alter table solicitud_cambio_linea
  drop constraint ck_solicitud_linea_referencia_m2,
  drop constraint ck_solicitud_linea_alta_de_ampliacion,
  drop constraint ck_solicitud_linea_ampliacion_nivel_sin_padre,
  drop constraint ck_solicitud_linea_ampliacion_etapa_con_nivel,
  drop constraint ck_solicitud_linea_ampliacion_con_nombre,
  drop constraint ck_solicitud_linea_ampliacion_con_tipo,
  drop constraint ck_solicitud_linea_ampliacion_tipo,
  drop column cotizacion_referencia,
  drop column precio_m2_referencia,
  drop column etapa_creada_id,
  drop column nivel_creado_id,
  drop column ampliacion_nivel_id,
  drop column ampliacion_tipo;

alter table control_cambio drop constraint ck_control_cambio_sin_ampliacion;

-- Lo que depende de la columna `tipo` (reglas que comparan con literales) se suelta, se cambia el tipo y se repone.
alter table solicitud_cambio_linea drop constraint ck_solicitud_linea_extra_con_actividad;
alter table solicitud_cambio_linea drop constraint ck_solicitud_linea_alta_con_concepto;
alter table solicitud_cambio_linea drop constraint ck_solicitud_linea_fuera_con_descripcion;
alter table solicitud_cambio_linea drop constraint ck_solicitud_linea_sustitucion_con_origen;
alter table solicitud_cambio_linea drop constraint ck_solicitud_linea_fuera_con_precio;

alter type tipo_control_cambio rename to tipo_control_cambio_viejo;
create type tipo_control_cambio as enum ('extra_catalogo', 'fuera_catalogo', 'sustitucion', 'alta_catalogo');
alter table control_cambio
  alter column tipo type tipo_control_cambio using tipo::text::tipo_control_cambio;
alter table solicitud_cambio_linea
  alter column tipo type tipo_control_cambio using tipo::text::tipo_control_cambio;
drop type tipo_control_cambio_viejo;

alter table solicitud_cambio_linea add constraint ck_solicitud_linea_extra_con_actividad check (
  tipo <> 'extra_catalogo' or actividad_id is not null);
alter table solicitud_cambio_linea add constraint ck_solicitud_linea_alta_con_concepto check (
  tipo <> 'alta_catalogo' or concepto_id is not null);
alter table solicitud_cambio_linea add constraint ck_solicitud_linea_fuera_con_descripcion check (
  tipo <> 'fuera_catalogo' or btrim(coalesce(descripcion, '')) <> '');
alter table solicitud_cambio_linea add constraint ck_solicitud_linea_sustitucion_con_origen check (
  tipo <> 'sustitucion' or sustituye_a is not null);
alter table solicitud_cambio_linea add constraint ck_solicitud_linea_fuera_con_precio check (
  estatus <> 'autorizada' or tipo <> 'fuera_catalogo' or precio_autorizado is not null);
