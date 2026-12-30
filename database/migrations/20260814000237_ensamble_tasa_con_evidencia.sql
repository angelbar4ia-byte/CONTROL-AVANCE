-- ============================================================
-- ObraCtrl · 0237 · La tasa de un ensamble nace con su evidencia
-- cerebro CONOCIMIENTO.md §5.7 · skill erp-parametrico (regla 9 y regla 12)
--
-- La 0061 abrió `ensamble.tasa` y `ensamble.dispersion`, y dejó para
-- después quién las escribe. Quien las escribe ahora las publica juntas
-- con lo que las sostiene:
--
--   · `tasa_n`         sobre cuántos prototipos de la cohorte se midió.
--   · `tasa_evidencia` qué orígenes de cantidad se aceptaron como evidencia,
--                      qué prototipos entraron (con su costo, su divisor y el
--                      origen de sus cantidades), cuáles no y por qué, y cuál
--                      era la cohorte declarada en ese momento.
--
-- "Un precio paramétrico sin su dispersión es un número disfrazado de
-- certeza": una dispersión sin saber de cuántos prototipos y de qué origen
-- salió es lo mismo, un piso más abajo. Y la regla 12 —no construir el corpus
-- sobre cantidades capturadas y llamarlo estadística— solo se puede auditar
-- si la tasa dice con qué se midió.
--
-- La evidencia también permite avisar que una tasa quedó **desactualizada**:
-- se compara la cohorte declarada hoy con la que había al medirla.
-- ============================================================

alter table ensamble
  add column tasa_n integer,
  add column tasa_evidencia jsonb;

comment on column ensamble.tasa_n is
  'Cuántos prototipos de la cohorte entraron a medir la tasa (0237). Nunca menos de 2: con uno solo la dispersión no es 0%, es indefinida.';
comment on column ensamble.tasa_evidencia is
  'Lo que sostiene la tasa (0237): modos_aceptados (qué orígenes de cantidad cuentan), observaciones (cada prototipo que entró: costo, divisor, razón y modos), descartadas (los que no entraron y por qué) y cohorte (la declarada al medir).';

-- Las cifras viajan juntas: o la tasa está completa o no hay ninguna. NOT VALID
-- para no objetar filas anteriores a esta migración; toda escritura nueva sí la cumple.
alter table ensamble
  add constraint ck_ensamble_tasa_n check (tasa_n is null or tasa_n >= 2),
  add constraint ck_ensamble_tasa_completa check (
    (tasa is null and dispersion is null and tasa_n is null and tasa_evidencia is null)
    or (tasa is not null and dispersion is not null and tasa_n is not null
        and tasa_evidencia is not null)
  ) not valid;
