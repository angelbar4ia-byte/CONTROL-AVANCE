-- ============================================================
-- ObraCtrl · 0222 · El rol Proyectos
--
-- Proyectos arma los presupuestos y las cotizaciones que se le entregan al cliente y pide los precios que falten. No fija precios
-- (los prepara Costos y los autoriza Control de obra) y no ve obras: `app.obra_visible` y las demás funciones de alcance no lo
-- nombran, así que para él responden que no.
--
-- Va sola: Postgres no deja usar un valor nuevo de un enum en la misma transacción que lo crea.
-- ============================================================

alter type rol_usuario add value if not exists 'proyectos';
