-- ============================================================
-- ObraCtrl · 0235 · El Excel del cliente, para devolvérselo con nuestros precios
--
-- Quien concursa manda su catálogo en un Excel y quiere la respuesta en ese mismo Excel. Se guarda tal como llegó y, de cada renglón de la
-- hoja, en qué fila venía: con eso una cotización se escribe en su archivo sin mover nada más. Una copia de la hoja comparte el archivo.
--
-- Va en la base y no en el almacén de evidencias porque se lee y se escribe en el servidor, y ese almacén solo firma direcciones.
-- ============================================================

create table archivo_del_cliente (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references organizacion(id) on delete cascade,
  nombre     text not null check (btrim(nombre) <> ''),
  hoja       text not null check (hoja <> ''),
  contenido  bytea not null check (length(contenido) > 0),
  created_at timestamptz not null default now()
);
-- Un .xlsx ya viene comprimido: volver a intentarlo solo tarda.
alter table archivo_del_cliente alter column contenido set storage external;
create index ix_archivo_del_cliente on archivo_del_cliente (org_id);
comment on table archivo_del_cliente is 'El Excel con que empezó una hoja de presupuesto, tal como lo mandó el cliente (0235). No se cambia ni se borra.';
comment on column archivo_del_cliente.hoja is 'La hoja del Excel en que venía su catálogo.';

alter table archivo_del_cliente enable row level security;
create policy archivo_del_cliente_lectura on archivo_del_cliente for select
  using (org_id = app.current_org_id() and app.ve_presupuestos());
create policy archivo_del_cliente_alta on archivo_del_cliente for insert
  with check (org_id = app.current_org_id() and app.arma_presupuestos());
revoke update, delete, truncate on archivo_del_cliente from authenticated, obractrl_api;

alter table hoja_presupuesto
  add column archivo_cliente_id uuid references archivo_del_cliente(id) on delete set null;
create index ix_hoja_presupuesto_archivo on hoja_presupuesto (archivo_cliente_id) where archivo_cliente_id is not null;
comment on column hoja_presupuesto.archivo_cliente_id is 'El Excel con que empezó. Nulo: no llegó en uno, o llegó antes de que se guardaran (0235).';

alter table hoja_renglon
  add column fila_cliente integer check (fila_cliente >= 1);
comment on column hoja_renglon.fila_cliente is 'En qué fila de ese Excel va su precio (0235). Nula: no salió de él.';
