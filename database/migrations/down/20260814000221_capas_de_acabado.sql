-- down · 0221 · Acabados del muro por capas
alter table trazo drop constraint if exists ck_trazo_muro_capas, drop column if exists muro_capas;
alter table muro_plantilla drop constraint if exists ck_muro_plantilla_capas, drop column if exists capas;
comment on column muro_plantilla.acabado is null;
drop table if exists obra_partida_de_capa;
drop table if exists capa_de_acabado_concepto;
drop table if exists capa_de_acabado;
