-- Al calibrar, lo que se dibujó a mano sobre la hoja se vuelve a medir desde su polígono: el contorno dibujado y las subzonas guardan m² y la escala los cambia.
-- Calibra quien traza (residente, supervisor, costos…), que no edita espacios: por eso es `security definer`, como `app.espacio_fijar_recinto` (0167). No recibe cifras:
-- lee la escala de la hoja y la geometría guardada.
-- No toca el contorno ni los cuartos de la red (los rehace `SincronizarRecintos`); en los de m² escritos a mano (`area_ajustada`) el paño sigue a la escala y `area_m2` se conserva.
create or replace function app.plano_reescalar_dibujados(p_plano uuid) returns integer
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  v_escala numeric;
  v_espacios integer;
  v_subzonas integer;
begin
  select coalesce(p.escala_m_por_unidad, 1) into v_escala
    from plano p
   where p.id = p_plano and p.org_id = app.current_org_id() and app.obra_visible(p.obra_id);
  if not found then
    return 0;
  end if;

  update espacio e set
    area_pano_m2 = round(cast(ST_Area(e.geometria_pano) as numeric) * v_escala * v_escala, 2),
    area_m2      = case when e.area_ajustada then e.area_m2 else round(cast(ST_Area(e.geometria_pano) as numeric) * v_escala * v_escala, 2) end
  where e.plano_id = p_plano
    and e.contorno_origen = 'dibujado'
    and e.geometria_pano is not null
    and round(cast(ST_Area(e.geometria_pano) as numeric) * v_escala * v_escala, 2) > 0
    and e.org_id = app.current_org_id()
    and app.obra_visible(e.obra_id);
  get diagnostics v_espacios = row_count;

  update espacio_subzona s set area_m2 = greatest(round(cast(ST_Area(s.geometria) as numeric) * v_escala * v_escala, 2), 0.01)
    from espacio e
   where e.id = s.espacio_id
     and e.plano_id = p_plano
     and s.org_id = app.current_org_id()
     and app.obra_visible(s.obra_id);
  get diagnostics v_subzonas = row_count;
  return v_espacios + v_subzonas;
end;
$$;
revoke all on function app.plano_reescalar_dibujados(uuid) from public;
grant execute on function app.plano_reescalar_dibujados(uuid) to authenticated, obractrl_api;
comment on function app.plano_reescalar_dibujados(uuid) is
  'Vuelve a medir, con la escala de la hoja, los contornos dibujados (los m² ajustados se conservan) y las subzonas; solo de la organización y las obras visibles (0239).';
