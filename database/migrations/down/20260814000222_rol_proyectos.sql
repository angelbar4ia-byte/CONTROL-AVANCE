-- Reversa de 0222. Postgres no quita valores de un enum: el valor se queda y nadie lo usa. Quien lo tenga se desactiva.
update usuario set estatus = 'inactivo' where rol::text = 'proyectos';
