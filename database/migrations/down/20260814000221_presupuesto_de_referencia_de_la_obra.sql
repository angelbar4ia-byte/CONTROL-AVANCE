drop function if exists app.presupuesto_de_obra(uuid);
drop index if exists ix_obra_presupuesto;
alter table obra drop column if exists presupuesto_id;
