-- ============================================================
-- ObraCtrl · 0201 · La solicitud de cambio admite el estatus PARCIAL
-- Plan S2.5 de «solicitud de cambio desde el Cuantificador» · D-660
--
-- Control de obra autoriza o rechaza CADA línea; cuando hay de las dos, la
-- solicitud queda `parcial`. El estatus de la solicitud se **deriva** de sus
-- líneas (todas autorizadas, todas rechazadas o mezcla): nadie lo elige.
--
-- Postgres no deja USAR un valor de enum en la misma transacción que lo agrega
-- (cada migración corre en una), así que esta migración solo lo agrega; la 0202
-- lo usa (las reglas de una solicitud parcial). Mismo patrón que 0199.
-- ============================================================

alter type estatus_solicitud_cambio add value if not exists 'parcial' after 'solicitada';
