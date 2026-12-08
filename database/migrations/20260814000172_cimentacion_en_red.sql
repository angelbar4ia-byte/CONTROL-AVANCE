-- ============================================================
-- ObraCtrl · 0172 · Cimentación como red por nodos en su nivel (fase 2.5 del reordenamiento del Cuantificador, D-659 §10 y §11)
--
-- MODELO (confirmado por el usuario): las obras usan LOSA DE CIMENTACIÓN, colada sobre el terreno en toda la planta, con CONTRATRABES (peraltadas hacia abajo) bajo los muros. Los muros de
-- planta baja desplantan directo sobre la losa. El nivel 0 tiene su losa (`losa_zona` en una hoja del nivel 0) y su RED: tramos de dos vértices con nodos compartidos, que por omisión
-- son contratrabes siguiendo los ejes de los muros de PB. Los otros tipos (cimiento de mampostería, zapata corrida, cadena de desplante, muro de concreto) se quedan para obras con cimiento corrido.
--
-- NO hay tablas de red nuevas: se reutilizan `muro_nodo` y `muro_tramo` (0165) —un tramo de cimentación es un tramo cuyo plano es del nivel 0—, así que el recorte a ejes y «la esquina se cuenta
-- una vez» son los del dominio (`red_de_muros.py`). Lo único nuevo es `cimentacion_tramo`: el TIPO de cada tramo y la clave del elemento de la biblioteca de la que sale su concepto y su sección
-- (la contratrabe: categoría «contratrabes», subcategoría «cimentacion»). Cuelga del tramo (mismo id que el trazo; se borra con él) y de su nivel de obra, con su espacio, su zona (la losa de
-- cimentación) y si la cadena de desplante es aparente.
-- Dar tipo a un tramo crea su elemento (contratrabe en la matriz de la losa con pago propio, cimiento, zapata corrida, muro de concreto) y su cantidad la escribe la función de aportes; la cadena de
-- desplante (sin elemento de zona) la toma `TomasDeCadenasDeDesplante` de esta tabla. Un tramo solo puede vivir en una hoja cuyo nivel es el de cimentación (se comprueba al escribirlo).
-- «Copiar la red de planta baja» la hace la API: copia nodos y tramos de la red del nivel 1 a la hoja de cimentación como contratrabes; desde entonces cada red se edita por separado.
--
-- NINGUNA cantidad existente cambia. Los datos actuales son de ejemplo. Aditiva y reversible; se puede volver a correr.
-- ============================================================

create table if not exists cimentacion_tramo (
  trazo_id         uuid primary key references muro_tramo(trazo_id) on delete cascade,
  org_id           uuid not null references organizacion(id) on delete cascade,
  obra_id          uuid not null references obra(id) on delete cascade,
  nivel_de_obra_id uuid not null,
  tipo             text not null,
  elemento_clave   text,
  aparente         boolean not null default false,
  espacio_id       uuid references espacio(id) on delete set null,
  zona_id          uuid references losa_zona(id) on delete set null,
  autor_id         uuid references usuario(id) on delete set null,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  constraint ck_cimentacion_tramo_tipo check (tipo in ('cimiento_mamposteria', 'zapata_corrida', 'cadena_desplante', 'contratrabe', 'muro_concreto')),
  constraint ck_cimentacion_tramo_clave check (elemento_clave is null or length(btrim(elemento_clave)) between 1 and 40),
  constraint cimentacion_tramo_nivel_fkey foreign key (nivel_de_obra_id, obra_id) references nivel_de_obra(id, obra_id) on delete cascade
);
create index if not exists ix_cimentacion_tramo_nivel on cimentacion_tramo (obra_id, nivel_de_obra_id);
create index if not exists ix_cimentacion_tramo_espacio on cimentacion_tramo (espacio_id) where espacio_id is not null;
drop trigger if exists trg_cimentacion_tramo_touch on cimentacion_tramo;
select app.attach_touch('cimentacion_tramo');
comment on table cimentacion_tramo is
  'El tipo de un tramo de la red de cimentación (cimiento de mampostería, zapata corrida, cadena de desplante, contratrabe, muro de concreto) y la clave del elemento del que sale su concepto; no escribe cantidades (0172).';

-- El tramo debe estar en una hoja del nivel de cimentación que dice la fila. SECURITY DEFINER: la comprobación ve la hoja sin importar el rol.
create or replace function app.cimentacion_tramo_en_su_nivel() returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
declare
  v_nivel uuid;
  v_tipo  text;
begin
  select p.nivel_de_obra_id into v_nivel
    from muro_tramo mt join plano p on p.id = mt.plano_id
   where mt.trazo_id = new.trazo_id;
  select n.tipo into v_tipo from nivel_de_obra n where n.id = v_nivel;
  if v_nivel is distinct from new.nivel_de_obra_id or v_tipo is distinct from 'cimentacion' then
    raise exception 'Un tramo de cimentación debe estar en una hoja del nivel de cimentación.' using errcode = '23514';
  end if;
  return new;
end;
$$;
drop trigger if exists trg_cimentacion_tramo_en_su_nivel on cimentacion_tramo;
create trigger trg_cimentacion_tramo_en_su_nivel before insert or update of trazo_id, nivel_de_obra_id on cimentacion_tramo
  for each row execute function app.cimentacion_tramo_en_su_nivel();

-- RLS: lectura dentro de la organización y las obras visibles; solo Control de obra escribe el tipo (es una decisión de estructura).
alter table cimentacion_tramo enable row level security;
drop policy if exists cimentacion_tramo_lectura on cimentacion_tramo;
create policy cimentacion_tramo_lectura on cimentacion_tramo
  for select using (org_id = app.current_org_id() and app.obra_visible(obra_id));
drop policy if exists cimentacion_tramo_alta on cimentacion_tramo;
create policy cimentacion_tramo_alta on cimentacion_tramo
  for insert with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists cimentacion_tramo_cambio on cimentacion_tramo;
create policy cimentacion_tramo_cambio on cimentacion_tramo
  for update
  using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id))
  with check (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
drop policy if exists cimentacion_tramo_baja on cimentacion_tramo;
create policy cimentacion_tramo_baja on cimentacion_tramo
  for delete using (org_id = app.current_org_id() and app.current_rol() = 'control_obra' and app.obra_visible(obra_id));
grant select, insert, update, delete on cimentacion_tramo to authenticated, obractrl_api;
