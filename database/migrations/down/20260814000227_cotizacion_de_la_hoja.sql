-- Baja de 0227: se pierden las cotizaciones de hojas. Las obras que nacieron de una se quedan, como «desde cero».
update obra set forma_de_arranque = 'desde_cero' where forma_de_arranque = 'cotizacion';
alter table obra drop constraint ck_obra_forma_de_arranque;
alter table obra add constraint ck_obra_forma_de_arranque check (
  forma_de_arranque is null
  or forma_de_arranque in ('prototipo', 'catalogo_base', 'ingenieria', 'desde_cero', 'prototipo_nuevo'));
drop table if exists cotizacion_de_hoja;
drop function if exists app.cotizacion_de_hoja_no_se_reescribe();
