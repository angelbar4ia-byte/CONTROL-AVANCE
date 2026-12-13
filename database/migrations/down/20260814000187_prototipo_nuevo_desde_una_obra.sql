-- Revierte la 0187: desaparece la obra de diseño y la función de publicar. Los prototipos y versiones que ya se publicaron SE QUEDAN (son prototipos y versiones normales).
drop function if exists app.diseno_publicar(uuid, text, jsonb);
drop table if exists diseno_de_prototipo_nodo;
drop table if exists diseno_de_prototipo;
alter table actividad drop column if exists cant_heredada;
update obra set forma_de_arranque = 'prototipo' where forma_de_arranque = 'prototipo_nuevo';
alter table obra drop constraint if exists ck_obra_forma_de_arranque;
alter table obra add constraint ck_obra_forma_de_arranque
  check (forma_de_arranque is null or forma_de_arranque in ('prototipo', 'catalogo_base', 'ingenieria', 'desde_cero'));
