-- ============================================================
-- 0203 · Se retira la tolerancia libre: toda diferencia con el proyecto pasa
--        por solicitud de cambio
-- Plan de la solicitud de cambio, fase S3 · decisión D-660
--
-- QUÉ ERA
--
-- La 0049 dejó que `cant_programada` llegara a `cant_base × (1 + tolerancia/100)`
-- sin permiso de nadie (20 % por defecto, copiado de la obra a cada actividad).
-- Era el §6 histórico: un margen para absorber el desperdicio y el error de
-- cuantificación. D-660 lo retira: lo que pasa del proyecto es una diferencia
-- con el proyecto, y toda diferencia con el proyecto se pide en «Solicitud de
-- cambio» y la autoriza Control de obra.
--
-- QUÉ QUEDA
--
-- El techo de lo programable es el que Control firmó o, si nadie ha firmado
-- nada, el proyecto:
--
--     techo = cant_autorizada ?? cant_base
--
-- `cant_base` no se toca nunca. `cant_autorizada` sigue siendo lo único que
-- sube el techo, y solo lo escribe un control de cambio autorizado.
--
-- QUÉ PASA CON LO YA PROGRAMADO DENTRO DEL 20 %
--
-- Hay actividades que hoy tienen `cant_programada > cant_base` sin autorización
-- (programadas bajo la regla vieja, legalmente). No se borran, no se recortan y
-- no se rompen. Tampoco se les inventa una autorización: `cant_autorizada` es
-- "lo que Control firmó" y nadie firmó esto.
--
-- Se respetan con `cant_programada_respetada`: la cantidad que ya estaba
-- programada por encima del proyecto el día del cambio. Es un techo
-- congelado y de un solo sentido:
--
--   · el CHECK lo lee junto con el techo normal, así que la fila sigue siendo
--     válida y el avance, el cierre y la estimación siguen funcionando (un CHECK
--     marcado NOT VALID no sirve: Postgres lo vuelve a evaluar en cada UPDATE de
--     la fila, y bloquearía hasta el avance del móvil);
--   · **nunca crece** (un trigger lo impide, y solo esta migración lo escribe);
--   · **se encoge solo** cuando se programa menos: si hoy hay 118 sobre una base
--     de 100 y el residente baja a 105, lo respetado pasa a 105 y no puede volver
--     a 118 sin solicitud. Sin esto el margen viejo seguiría vivo como un
--     permiso permanente;
--   · se apaga solo cuando lo programado cabe en el proyecto o en lo autorizado.
--
-- La fila queda visible: `cant_programada > coalesce(cant_autorizada, cant_base)`
-- es la lista de lo que hay que regularizar con una solicitud (ver
-- `database/scripts/auditar_sobre_el_proyecto.sql`).
--
-- LAS COLUMNAS DE TOLERANCIA
--
-- `obra.tolerancia_extra_pct` y `actividad.tolerancia_pct` se quedan, en 0 y
-- sin efecto: el contrato publicado aún devuelve `tolerancia_pct` y quitarlo
-- rompería a los clientes viejos (§12.12, expandir y luego contraer). Se
-- retiran en una migración posterior, cuando el contrato publicado se mueva.
-- ============================================================

-- --- Lo respetado ----------------------------------------------------------

alter table actividad add column cant_programada_respetada numeric(18,6)
  check (cant_programada_respetada is null or cant_programada_respetada >= 0);

comment on column actividad.cant_programada_respetada is
  'Cantidad que ya estaba programada por encima del proyecto cuando se retiró la tolerancia libre (0203, D-660). Techo congelado: nunca crece, se encoge al programar menos y se apaga solo al caber en el proyecto o en lo autorizado. No es una autorización: se regulariza con una solicitud de cambio.';

-- Antes del trigger que la protege: este es el único momento en que se escribe.
-- El conteo queda en el log de la migración, porque es lo que alguien va a
-- querer saber al aplicarla en una base real.
do $$
declare
  n integer;
  exceso numeric;
begin
  update actividad
     set cant_programada_respetada = cant_programada
   where cant_programada > coalesce(cant_autorizada, cant_base);
  get diagnostics n = row_count;

  select coalesce(sum(cant_programada - coalesce(cant_autorizada, cant_base)), 0)
    into exceso
    from actividad
   where cant_programada_respetada is not null;

  raise notice '0203: % actividades quedan programadas por encima del proyecto (exceso total %). Se respetan; se regularizan con solicitud de cambio.', n, exceso;
end
$$;

-- --- El CHECK: el proyecto, o lo que Control firmó, o lo respetado ----------

alter table actividad drop constraint if exists ck_actividad_programada_vs_base;
alter table actividad add constraint ck_actividad_programada_vs_base
  check (
    cant_programada <= greatest(
      coalesce(cant_autorizada, cant_base),
      coalesce(cant_programada_respetada, 0)
    )
  );

comment on constraint ck_actividad_programada_vs_base on actividad is
  'Lo programado no pasa del proyecto (`cant_base`) ni de lo que Control autorizó (`cant_autorizada`); lo programado antes de D-660 se respeta en `cant_programada_respetada`. Espejo de `techo_de` en el dominio.';

-- --- La tolerancia, en cero y sin efecto ----------------------------------
-- Después del CHECK nuevo: con el viejo puesto, poner la tolerancia en 0 haría
-- fallar las filas que hoy programan por encima de la base.


alter table obra alter column tolerancia_extra_pct set default 0;
alter table actividad alter column tolerancia_pct set default 0;
update obra set tolerancia_extra_pct = 0 where tolerancia_extra_pct <> 0;
update actividad set tolerancia_pct = 0 where tolerancia_pct <> 0;

comment on column obra.tolerancia_extra_pct is
  'RETIRADA (0203, D-660): ya no concede margen. Toda diferencia con el proyecto pasa por solicitud de cambio. Vale 0; la columna se quita cuando el contrato publicado deje de devolverla.';
comment on column actividad.tolerancia_pct is
  'RETIRADA (0203, D-660): ya no concede margen y el CHECK ya no la lee. Vale 0; la columna se quita cuando el contrato publicado deje de devolverla.';
comment on column actividad.cant_autorizada is
  'Techo explícito que un control de cambio autorizó. Nulo = manda el proyecto (`cant_base`).';

-- --- Lo respetado nunca crece y se encoge solo -----------------------------

create or replace function app.actividad_respetada_solo_baja()
returns trigger
language plpgsql
as $$
begin
  if tg_op = 'INSERT' then
    if new.cant_programada_respetada is not null then
      raise exception 'cant_programada_respetada solo la escribe la migración 0203: lo programado de más se pide en una solicitud de cambio'
        using errcode = '23514';
    end if;
    return new;
  end if;

  if new.cant_programada_respetada is not null then
    if new.cant_programada_respetada is distinct from old.cant_programada_respetada
       and (old.cant_programada_respetada is null
            or new.cant_programada_respetada > old.cant_programada_respetada) then
      raise exception 'cant_programada_respetada no puede crecer: lo programado de más se pide en una solicitud de cambio'
        using errcode = '23514';
    end if;

    -- Se encoge con lo programado y se apaga al caber en el proyecto o en lo
    -- autorizado.
    new.cant_programada_respetada :=
      least(new.cant_programada_respetada, new.cant_programada);
    if new.cant_programada_respetada <= coalesce(new.cant_autorizada, new.cant_base) then
      new.cant_programada_respetada := null;
    end if;
  end if;
  return new;
end
$$;

create trigger trg_actividad_respetada
  before insert or update of cant_programada, cant_base, cant_autorizada, cant_programada_respetada
  on actividad
  for each row execute function app.actividad_respetada_solo_baja();
