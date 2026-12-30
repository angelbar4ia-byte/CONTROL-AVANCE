-- ============================================================
-- ObraCtrl · 0236 · Las líneas principales de agua y drenaje se miden por su largo (I2)
--
-- Se traza el recorrido y cuenta **una** línea del presupuesto: la que cubra el largo. Son artefactos generales de forma línea; no hay tablas nuevas.
--
--  * `artefacto_elemento.regla` admite `por_largo`; `artefacto_elemento_concepto.cubre_m` dice hasta cuántos metros cubre cada equivalente.
--  * `artefacto_elemento.recibe_recorridos`: los recorridos de las salidas de su servicio terminan en esa línea y no en el origen de la hoja.
--  * `artefacto_colocado.subida_m`: lo que sube o baja el tubo de ese tramo y no se ve en planta.
--
-- Aditiva e idempotente. Reversible con su baja.
-- ============================================================

alter table artefacto_elemento_concepto add column if not exists cubre_m numeric(8,3);
alter table artefacto_elemento_concepto drop constraint if exists ck_artefacto_elemento_concepto_cubre;
alter table artefacto_elemento_concepto add constraint ck_artefacto_elemento_concepto_cubre check (cubre_m is null or cubre_m > 0);

alter table artefacto_elemento add column if not exists recibe_recorridos boolean not null default false;
alter table artefacto_elemento drop constraint if exists ck_artefacto_elemento_regla;
alter table artefacto_elemento add constraint ck_artefacto_elemento_regla
  check (regla in ('por_pieza', 'por_metro', 'por_m2', 'por_metro_de_perimetro', 'por_metro_de_ancho', 'uno_cada', 'por_largo'));
alter table artefacto_elemento drop constraint if exists ck_artefacto_elemento_recibe;
alter table artefacto_elemento add constraint ck_artefacto_elemento_recibe check (not recibe_recorridos or regla = 'por_largo');

alter table artefacto_colocado add column if not exists subida_m numeric(6,3) not null default 0;
alter table artefacto_colocado drop constraint if exists ck_artefacto_colocado_subida;
alter table artefacto_colocado add constraint ck_artefacto_colocado_subida check (subida_m between 0 and 30);

comment on column artefacto_elemento_concepto.cubre_m is 'Hasta cuántos metros cubre este equivalente; solo en la regla por_largo (0236).';
comment on column artefacto_elemento.recibe_recorridos is 'Los recorridos automáticos de su servicio terminan en esta línea (0236).';
comment on column artefacto_colocado.subida_m is 'Metros que sube o baja este tramo, además de lo que mide en planta (0236).';

-- Poner o quitar una línea rehace los recorridos automáticos, y lo puede hacer quien traza. La 0233 ya le deja escribir el recorrido automático; falta unirlo
-- con su salida cuando una salida que no tenía recorrido lo gana. Solo a un recorrido automático: los demás enlaces siguen siendo de Control de obra.
drop policy if exists instalacion_hidrosanitaria_conexion_auto_alta on instalacion_hidrosanitaria_conexion;
create policy instalacion_hidrosanitaria_conexion_auto_alta on instalacion_hidrosanitaria_conexion
  for insert
  with check (
    org_id = app.current_org_id()
    and exists (
      select 1 from instalacion_hidrosanitaria_zona r
       where r.id = recorrido_id and r.elemento_clave like 'REC-%' and r.trazado = 'auto' and app.obra_visible(r.obra_id)
    )
  );
