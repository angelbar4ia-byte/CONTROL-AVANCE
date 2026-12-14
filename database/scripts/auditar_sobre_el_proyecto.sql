-- Auditoría de D-660 (migración 0203): ¿cuántas actividades están programadas
-- por encima de lo que el proyecto o Control autorizaron?
--
-- Solo lectura. Correrla ANTES de aplicar la 0203 en una base real dice
-- cuántas filas quedarán marcadas como "respetadas"; correrla después dice cuáles
-- falta regularizar con una solicitud de cambio.
--
--   psql "$DATABASE_URL" -f database/scripts/auditar_sobre_el_proyecto.sql
--
-- Funciona con el esquema de antes y de después de la 0203 (solo lee
-- `cant_base`, `cant_autorizada` y `cant_programada`).

\echo '== Resumen: filas por encima del techo (cant_autorizada o, si no hay, cant_base) =='
select count(*)                                                        as actividades_sobre_el_techo,
       count(distinct obra_id)                                         as obras,
       coalesce(sum(cant_programada - coalesce(cant_autorizada, cant_base)), 0)
                                                                       as exceso_total_en_unidades,
       coalesce(sum((cant_programada - coalesce(cant_autorizada, cant_base))
                    * precio_unitario), 0)                             as exceso_valuado_a_precio_unitario,
       coalesce(max(cant_programada / nullif(coalesce(cant_autorizada, cant_base), 0)), 0)
                                                                       as razon_maxima_sobre_techo
  from actividad
 where cant_programada > coalesce(cant_autorizada, cant_base);

\echo '== Por obra =='
select o.clave as obra, count(*) as actividades,
       sum(a.cant_programada - coalesce(a.cant_autorizada, a.cant_base)) as exceso
  from actividad a
  join obra o on o.id = a.obra_id
 where a.cant_programada > coalesce(a.cant_autorizada, a.cant_base)
 group by o.clave
 order by exceso desc;

\echo '== Detalle (las 50 más pasadas) =='
select o.clave as obra, a.descripcion, a.cant_base, a.cant_autorizada,
       a.cant_programada, a.cant_ejecutada,
       round(100 * (a.cant_programada / nullif(coalesce(a.cant_autorizada, a.cant_base), 0) - 1), 2)
         as pct_sobre_techo
  from actividad a
  join obra o on o.id = a.obra_id
 where a.cant_programada > coalesce(a.cant_autorizada, a.cant_base)
 order by a.cant_programada - coalesce(a.cant_autorizada, a.cant_base) desc
 limit 50;
