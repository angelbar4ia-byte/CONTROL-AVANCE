-- Revierte la 0239: al calibrar ya no se vuelven a medir los contornos dibujados ni las subzonas (lo ya recalculado se queda).
drop function if exists app.plano_reescalar_dibujados(uuid);
