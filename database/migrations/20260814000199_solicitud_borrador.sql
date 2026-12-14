-- ============================================================
-- ObraCtrl · 0199 · La solicitud de cambio admite un BORRADOR
-- Plan S2 de «solicitud de cambio desde el Cuantificador» · D-660
--
-- POR QUÉ UN ESTATUS Y NO UNA BANDERA
--
-- Una solicitud que se arma sobre el plano no se captura de una vez: el residente
-- marca, mide, vuelve a marcar y, al final, escribe el motivo y la envía. Mientras
-- tanto no es de Control de obra. Con un estatus propio **todo lo que ya filtra por
-- `estatus = 'solicitada'` (la bandeja de Control, `resolver`, los contadores) deja
-- fuera el borrador sin tocar una línea**; con una bandera habría que acordarse de
-- excluirla en cada consulta.
--
-- Postgres no deja USAR un valor de enum en la misma transacción que lo agrega
-- (cada migración corre en una), así que esta migración solo lo agrega; la 0200 lo
-- usa (índice único de un borrador por residente y obra).
-- ============================================================

alter type estatus_solicitud_cambio add value if not exists 'borrador' before 'solicitada';
