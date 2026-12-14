-- down · 0203 · Vuelve la tolerancia libre del 20 %
--
-- Las filas con `cant_programada_respetada` nacieron de programaciones que
-- cabían en `cant_base × 1.2` y lo respetado nunca crece, así que el CHECK viejo
-- las acepta sin tocar ningún dato. Lo que se pierde es solo la marca de
-- "programado por encima del proyecto".

drop trigger if exists trg_actividad_respetada on actividad;
drop function if exists app.actividad_respetada_solo_baja();

alter table actividad drop constraint if exists ck_actividad_programada_vs_base;

alter table obra alter column tolerancia_extra_pct set default 20;
alter table actividad alter column tolerancia_pct set default 20;
update obra set tolerancia_extra_pct = 20 where tolerancia_extra_pct = 0;
update actividad set tolerancia_pct = 20 where tolerancia_pct = 0;

alter table actividad add constraint ck_actividad_programada_vs_base
  check (
    cant_programada <= coalesce(
      cant_autorizada,
      cant_base * (1 + tolerancia_pct / 100)
    )
  );

alter table actividad drop column if exists cant_programada_respetada;

comment on column obra.tolerancia_extra_pct is
  'Cuánto puede exceder la cantidad programada a la base sin control de cambio (§6). Lo captura Control al crear la obra: una manzana de remodelación no tolera lo mismo que una casa nueva. 20 es el default histórico del §6.';
comment on column actividad.tolerancia_pct is
  'Copia del umbral de la obra al generar la actividad. Vive aquí y no solo en `obra` porque el CHECK que lo aplica no puede consultar otra tabla, y la base es la última frontera de la ruta offline (§12.5).';
comment on column actividad.cant_autorizada is
  'Techo explícito que un control de cambio autorizó. Nulo = manda la tolerancia. Se guarda la cantidad y no un margen mayor porque es lo que Control firmó.';
