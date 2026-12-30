-- Baja de 0236 · las líneas principales por su largo. Se pierden los metros que cubre cada concepto, la subida de cada tramo y los elementos «por_largo».
delete from artefacto_elemento where regla = 'por_largo';
drop policy if exists instalacion_hidrosanitaria_conexion_auto_alta on instalacion_hidrosanitaria_conexion;

alter table artefacto_elemento drop constraint if exists ck_artefacto_elemento_recibe;
alter table artefacto_elemento drop column if exists recibe_recorridos;
alter table artefacto_elemento drop constraint if exists ck_artefacto_elemento_regla;
alter table artefacto_elemento add constraint ck_artefacto_elemento_regla
  check (regla in ('por_pieza', 'por_metro', 'por_m2', 'por_metro_de_perimetro', 'por_metro_de_ancho', 'uno_cada'));
alter table artefacto_elemento_concepto drop constraint if exists ck_artefacto_elemento_concepto_cubre;
alter table artefacto_elemento_concepto drop column if exists cubre_m;
alter table artefacto_colocado drop constraint if exists ck_artefacto_colocado_subida;
alter table artefacto_colocado drop column if exists subida_m;
