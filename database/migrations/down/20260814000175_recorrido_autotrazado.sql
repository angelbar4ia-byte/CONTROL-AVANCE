-- Revierte la 0175: desaparecen los orígenes de instalación y la marca de quién trazó cada recorrido. Los recorridos quedan como están (con su línea); lo que se pierde es solo la
-- marca 'auto' (todos pasan a ser lo que el usuario ve: líneas del plano).
do $$
declare
  t text;
begin
  foreach t in array array['instalacion_hidrosanitaria_zona', 'instalacion_gas_zona', 'instalacion_electrica_zona'] loop
    execute format('alter table %I drop constraint if exists ck_%s_trazado', t, t);
    execute format('alter table %I drop column if exists trazado', t);
  end loop;
end $$;
drop trigger if exists origen_de_instalacion_valido on origen_de_instalacion;
drop table if exists origen_de_instalacion;
drop function if exists app.origen_de_instalacion_valido();
