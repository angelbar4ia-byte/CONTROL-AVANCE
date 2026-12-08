-- ============================================================
-- ObraCtrl · 0171 · Vanos solo sobre un tramo de la red de muros; puerta o ventana como concepto por pieza (fase 2.3 del reordenamiento del Cuantificador, D-659 §12)
--
-- ESTA MIGRACIÓN BORRA DATOS DE EJEMPLO del Cuantificador: los vanos (puertas, ventanas, canceles, arcos, pasos) que NO cuelgan de un tramo de la red de muros (muros sueltos,
-- polilíneas y áreas: la regla D-635 «sobre cualquier línea o área» se retira). Un muro suelto que se quiera con puertas se adopta a la red (`/red-de-muros/adoptar`) y se le
-- vuelven a poner. Se borran, no se dejan «de legado sin cantidad», porque `app.cantidad_conversion` los seguiría restando del muro suelto: un vano sin tramo no tiene dónde
-- vivir en el modelo. Los castillos sembrados como vano (`tipo = 'castillo'`) NO se tocan: su retiro es la fase de contract de los castillos, no ésta. NUNCA toca catálogo
-- (conceptos, insumos, APU, precios), prototipos ni usuarios, roles y organización. Lo borrado no regresa al revertir.
--
--   · Un vano (no castillo) solo se inserta o se mueve a un tramo de la red (`app.vano_solo_en_tramo`), con su posición (el centro, en metros desde el nodo inicial).
--   · El TIPO de vano (`vano_version`: P-01, V-02…) trae su concepto por pieza (`concepto_id`: carpintería o cancelería, en pza) y si lleva castillos de jamba (`jambas`, apagado por
--     defecto). `propuesta_clave` guarda la clave provisional con que se propuso un concepto nuevo por la bandeja de la fase 1.4: al autorizarse, el tipo toma el concepto dado de alta.
--   · El vano sigue a su tipo (`version_id`) y se puede cambiar en UN vano: `concepto_id` y `jambas` del vano, si no son nulos, mandan sobre los del tipo.
--   · Los conceptos de partida: las puertas de intercomunicación (CAR-02010, CAR-02020) del catálogo semilla. El catálogo NO trae una ventana por pieza (solo «Cancelería» por
--     modelo de casa): se propone por la bandeja de conceptos nuevos, sin inventar claves.
--
-- Aditiva en columnas y reversible en forma (lo borrado no regresa). La cantidad de la pieza la escribe la función de aportes, no esta migración.
-- ============================================================

-- Datos de ejemplo: vanos que no están sobre un tramo de la red.
delete from vano where tipo <> 'castillo' and trazo_id not in (select trazo_id from muro_tramo);

alter table vano_version
  add column if not exists concepto_id     uuid references concepto(id) on delete set null,
  add column if not exists propuesta_clave text,
  add column if not exists jambas          boolean not null default false;
comment on column vano_version.concepto_id is 'El concepto por pieza del tipo de vano (carpintería o cancelería, en pza). Sin él, el vano no suma ninguna pieza (0171).';
comment on column vano_version.propuesta_clave is 'La clave provisional del concepto nuevo propuesto por la bandeja de la fase 1.4 para este tipo; autorizada, el tipo toma el concepto dado de alta (0171).';
comment on column vano_version.jambas is 'Si los vanos de este tipo llevan castillos a los lados (jambas), colocados por la regla de la fase 2.2. Apagado por defecto (0171).';

alter table vano
  add column if not exists version_id  uuid references vano_version(id) on delete set null,
  add column if not exists concepto_id uuid references concepto(id) on delete set null,
  add column if not exists jambas      boolean;
create index if not exists ix_vano_version on vano (version_id) where version_id is not null;
comment on column vano.version_id is 'El tipo de vano (P-01, V-02…) del que viene; de él salen el concepto por pieza y las jambas mientras el vano no tenga lo suyo (0171).';
comment on column vano.concepto_id is 'El concepto por pieza de ESTE vano: si no es nulo manda sobre el del tipo (0171).';
comment on column vano.jambas is 'Castillos de jamba de ESTE vano: nulo sigue al tipo; verdadero o falso mandan sobre él (0171).';

-- Los vanos que ya existen siguen a su tipo por clave.
update vano v set version_id = vv.id
  from vano_version vv
 where v.version_id is null and v.tipo <> 'castillo' and vv.org_id = v.org_id and vv.tipo = v.tipo and lower(btrim(vv.clave)) = lower(btrim(v.clave));

-- Los conceptos por pieza que el catálogo semilla sí trae: las puertas de intercomunicación.
update vano_version vv set concepto_id = c.id
  from concepto c
 where vv.concepto_id is null and c.org_id = vv.org_id and vv.tipo = 'puerta'
   and ((vv.clave in ('P-01', 'P-02') and c.clave = 'CAR-02010') or (vv.clave = 'P-03' and c.clave = 'CAR-02020'));

-- Un vano sobre un tramo siempre sabe dónde está: su centro, en metros desde el nodo inicial (sin posición, a la mitad).
update vano v set posicion_m = round((ST_Length(t.geometria) * coalesce(p.escala_m_por_unidad, 1) / 2)::numeric, 3)
  from trazo t join plano p on p.id = t.plano_id
 where t.id = v.trazo_id and v.posicion_m is null and v.tipo <> 'castillo';
alter table vano drop constraint if exists ck_vano_posicion_del_tramo;
alter table vano add constraint ck_vano_posicion_del_tramo check (tipo = 'castillo' or posicion_m is not null);

create or replace function app.vano_solo_en_tramo() returns trigger
language plpgsql
as $$
begin
  if new.tipo <> 'castillo' and not exists (select 1 from muro_tramo mt where mt.trazo_id = new.trazo_id) then
    raise exception 'Un vano solo se coloca sobre un tramo de la red de muros.' using errcode = '23514';
  end if;
  return new;
end;
$$;
drop trigger if exists vano_solo_en_tramo on vano;
create trigger vano_solo_en_tramo before insert or update of trazo_id, tipo on vano
  for each row execute function app.vano_solo_en_tramo();
