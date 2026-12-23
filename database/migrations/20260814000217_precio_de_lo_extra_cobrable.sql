-- ============================================================
-- 0217 · Lo extra con destajo mayor que su precio total no se podía cobrar (§7.3)
--
-- El control de cambio y el alta extra-catálogo guardaban el precio solo en `precio_destajo`
-- y dejaban `precio_unitario` en cero. El destajo es una porción del total, así que tanto la
-- solicitud de cierre como la estimación rechazaban esas actividades (y con ellas, la
-- estimación entera de la obra). El total pasa a ser, por lo menos, el destajo.
--
-- No cambia lo que se paga: el destajo queda igual.
-- ============================================================

update actividad
   set precio_unitario = precio_destajo
 where extra
   and precio_destajo > precio_unitario;
