-- Baja de 0241 · ejes y norte de una hoja: las láminas vuelven a usar los ejes propuestos y el norte queda sin capturar.
drop table if exists eje_de_plano;
alter table plano drop constraint if exists ck_plano_norte;
alter table plano drop column if exists norte_grados;
