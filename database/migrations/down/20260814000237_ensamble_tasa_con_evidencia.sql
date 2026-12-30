-- down · 0237 · La tasa de un ensamble nace con su evidencia
-- Solo quita lo que esta migración agregó; `tasa` y `dispersion` se quedan.

alter table ensamble
  drop constraint if exists ck_ensamble_tasa_completa,
  drop constraint if exists ck_ensamble_tasa_n,
  drop column if exists tasa_evidencia,
  drop column if exists tasa_n;
