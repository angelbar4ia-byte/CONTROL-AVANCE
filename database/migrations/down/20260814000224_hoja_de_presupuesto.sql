-- Baja de 0224: se pierden las hojas de presupuesto y las solicitudes de precio.
drop trigger if exists tr_cpu_atiende_solicitudes on cpu;
drop function if exists app.atender_solicitudes_de_precio();
drop table if exists solicitud_precio;
drop table if exists hoja_renglon;
drop table if exists hoja_presupuesto;
drop function if exists app.ve_presupuestos();
drop function if exists app.arma_presupuestos();
