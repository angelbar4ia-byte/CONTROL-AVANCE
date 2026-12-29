-- ============================================================
-- ObraCtrl · 0232 · El catálogo del cliente en la hoja de presupuesto
--
-- El cliente manda su lista de conceptos y espera la cotización con sus palabras. El renglón conserva la clave, la descripción y la
-- unidad con que llegó, aparte de las de nuestro catálogo, que son las que usan las matrices y la obra.
--
-- También es la memoria de lo que ya se ligó: cuando vuelva a llegar ese texto se propone el mismo concepto.
--
-- Se puede repetir: antes de llegar a `main` llevó el número 0231, y una base que la tenga así la recibe otra vez con este.
-- ============================================================

alter table hoja_renglon
  add column if not exists clave_cliente       text,
  add column if not exists descripcion_cliente text,
  add column if not exists unidad_cliente      text,
  drop constraint if exists ck_hoja_renglon_cliente,
  add constraint ck_hoja_renglon_cliente
    check (case when descripcion_cliente is null then num_nonnulls(clave_cliente, unidad_cliente) = 0 else btrim(descripcion_cliente) <> '' end);
comment on column hoja_renglon.descripcion_cliente is
  'Cómo lo escribió el cliente en su catálogo, y como lo lee en la cotización (0232). Nulo: el renglón no llegó en un catálogo.';

create index if not exists ix_hoja_renglon_ligado on hoja_renglon (org_id) where descripcion_cliente is not null and concepto_id is not null;

-- ------------------------------------------------------------
-- Las solicitudes de precio de un renglón que cambia de concepto. Lo que se pidió fuera de catálogo ahora es del concepto con que se liga,
-- y si tiene precio queda atendido. Lo demás era de lo que el renglón llevaba antes: sigue su curso, pero ya no es de este renglón, que
-- así puede pedir lo suyo.
-- Es `security definer` porque Proyectos cambia la hoja y no puede escribir la respuesta de una solicitud.
-- ------------------------------------------------------------
create or replace function app.solicitudes_al_cambiar_de_concepto()
returns trigger language plpgsql security definer set search_path to 'public', 'pg_temp' as $$
declare
  v_tiene_precio boolean := exists (
    select 1 from cpu where concepto_id = new.concepto_id and vigente and variante is null and precio_unitario > 0);
begin
  update solicitud_precio
     set concepto_id = new.concepto_id,
         estado = case when v_tiene_precio then 'atendida' else estado end,
         resuelta_en = case when v_tiene_precio then now() end,
         resuelta_por = case when v_tiene_precio then (select id from usuario where id = app.current_usuario_id()) end
   where renglon_id = new.id and org_id = new.org_id and estado = 'pendiente' and concepto_id is null;
  update solicitud_precio
     set renglon_id = null
   where renglon_id = new.id and org_id = new.org_id and concepto_id is distinct from new.concepto_id;
  return null;
end;
$$;
revoke all on function app.solicitudes_al_cambiar_de_concepto() from public;
drop trigger if exists tr_hoja_renglon_cambia_de_concepto on hoja_renglon;
create trigger tr_hoja_renglon_cambia_de_concepto
  after update of concepto_id on hoja_renglon
  for each row when (new.concepto_id is distinct from old.concepto_id)
  execute function app.solicitudes_al_cambiar_de_concepto();
