-- ============================================================
-- ObraCtrl · 0176 · Recintos descartados (fase 3.2 del reordenamiento del Cuantificador, D-659 §7)
--
-- La propuesta de un recinto NO se guarda: es una función de la red de muros (0167), así que siempre está al día. Pero no todo recinto que cierra la red es un espacio
-- (un ducto, el hueco de una escalera, un patinillo): Control de obra lo DESCARTA y la propuesta deja de salir. Lo único que se guarda es la firma del recinto descartado,
-- con la que se le reconoce al recalcular (la firma sigue igual al mover un nodo). Se puede recuperar. Un recinto confirmado no se descarta: se le quita el contorno.
--
-- NINGUNA cantidad cambia: es solo una lista de propuestas que no se quieren ver. Aditiva y reversible; se puede volver a correr.
-- ============================================================
create table if not exists recinto_descartado (
  id            uuid primary key default gen_random_uuid(),
  org_id        uuid not null references organizacion(id) on delete cascade,
  plano_id      uuid not null references plano(id) on delete cascade,
  version_plano integer not null check (version_plano > 0),
  firma         text not null check (length(firma) between 1 and 40),
  autor_id      uuid references usuario(id) on delete set null,
  created_at    timestamptz not null default now(),
  constraint uq_recinto_descartado unique (plano_id, version_plano, firma)
);
create index if not exists ix_recinto_descartado_plano on recinto_descartado (org_id, plano_id, version_plano);
comment on table recinto_descartado is
  'Firmas de los recintos que la red de muros cierra pero que Control de obra decidió que no son un espacio (ducto, cubo, patinillo): la propuesta deja de salir (0176).';

alter table recinto_descartado enable row level security;
drop policy if exists recinto_descartado_scope on recinto_descartado;
create policy recinto_descartado_scope on recinto_descartado
  for all
  using (org_id = app.current_org_id() and exists (select 1 from plano p where p.id = recinto_descartado.plano_id and app.obra_visible(p.obra_id)))
  with check (org_id = app.current_org_id() and exists (select 1 from plano p where p.id = recinto_descartado.plano_id and app.obra_visible(p.obra_id)));
grant select, insert, update, delete on recinto_descartado to authenticated, obractrl_api;
