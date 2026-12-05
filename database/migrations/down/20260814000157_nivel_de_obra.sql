-- Revierte la 0157: las hojas pierden su nivel, desaparece el nivel de obra y el número de nivel del catálogo vuelve a 1..99 (lo que valga 0 o 100 queda sin número explícito).
alter table plano drop constraint if exists plano_nivel_de_obra_fkey;
drop index if exists ix_plano_nivel_de_obra;
alter table plano drop column if exists nivel_de_obra_id;
drop table if exists nivel_de_obra;
update nivel set numero_de_nivel = null where numero_de_nivel in (0, 100);
alter table nivel drop constraint if exists ck_nivel_numero_de_nivel;
alter table nivel add constraint ck_nivel_numero_de_nivel check (numero_de_nivel is null or numero_de_nivel between 1 and 99);
comment on column nivel.numero_de_nivel is
  'Número de nivel del contexto (PB = 1) con el que se eligen los conceptos de un elemento; explícito cuando hay saltos de nivel. Sin él se usa `orden` si los niveles son consecutivos (0141).';
