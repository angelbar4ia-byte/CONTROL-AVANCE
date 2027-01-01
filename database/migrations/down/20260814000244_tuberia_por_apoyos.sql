-- Baja de 0244 · la tubería por contratrabes y trabes. Las líneas propuestas se quedan dibujadas, como cualquier otra.
alter table instalacion_gas_zona drop column if exists compartido;
alter table artefacto_colocado drop constraint if exists ck_artefacto_colocado_trazado;
alter table artefacto_colocado drop column if exists trazado;
drop table if exists plano_apoyo;
drop function if exists app.plano_apoyo_valido();
