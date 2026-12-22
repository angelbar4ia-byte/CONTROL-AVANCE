-- down · 0215 · El tipo de un castillo de la red puesto a mano
--
-- Se quita la marca: todos los castillos de regla vuelven a seguir el tipo que dice el artefacto (o la hoja) en el siguiente recálculo. Los castillos manuales conservan su tipo.

alter table muro_castillo drop constraint if exists ck_muro_castillo_tipo_a_mano;
alter table muro_castillo drop column if exists tipo_a_mano;
