-- Baja de 0240 · cómo abre cada tipo de vano. El plano vuelve a dibujar la puerta de una hoja y la ventana solo con su vidrio.
alter table vano_version drop constraint if exists ck_vano_version_como_abre;
alter table vano_version drop column if exists como_abre;
