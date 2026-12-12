-- Revierte la 0177: vuelve el CHECK de 13 valores (los espacios con un tipo propio pasan a «otro») y desaparece el catálogo.
alter table espacio drop constraint if exists fk_espacio_tipo;
alter table espacio_prototipo drop constraint if exists fk_espacio_prototipo_tipo;
update espacio set tipo = 'otro' where tipo not in ('recamara', 'bano', 'cocina', 'sala', 'comedor', 'estancia', 'cochera', 'pasillo', 'escalera', 'patio', 'azotea', 'bodega', 'otro');
update espacio_prototipo set tipo = 'otro' where tipo not in ('recamara', 'bano', 'cocina', 'sala', 'comedor', 'estancia', 'cochera', 'pasillo', 'escalera', 'patio', 'azotea', 'bodega', 'otro');
alter table espacio drop constraint if exists ck_espacio_tipo;
alter table espacio add constraint ck_espacio_tipo check (
  tipo in ('recamara', 'bano', 'cocina', 'sala', 'comedor', 'estancia', 'cochera', 'pasillo', 'escalera', 'patio', 'azotea', 'bodega', 'otro'));
alter table espacio_prototipo drop constraint if exists ck_espacio_prototipo_tipo;
alter table espacio_prototipo add constraint ck_espacio_prototipo_tipo check (
  tipo in ('recamara', 'bano', 'cocina', 'sala', 'comedor', 'estancia', 'cochera', 'pasillo', 'escalera', 'patio', 'azotea', 'bodega', 'otro'));
drop trigger if exists tr_sembrar_tipos_de_espacio on organizacion;
drop function if exists app_sembrar_tipos_al_crear_organizacion();
drop table if exists obra_tipo_de_espacio;
drop table if exists tipo_de_espacio;
drop function if exists sembrar_tipos_de_espacio(uuid);
