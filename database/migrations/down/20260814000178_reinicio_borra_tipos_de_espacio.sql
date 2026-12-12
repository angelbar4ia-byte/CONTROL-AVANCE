-- Revierte la 0178: el reinicio vuelve a la lista de la 0042 (sin el catálogo de tipos de espacio).
create or replace function app.reiniciar_organizacion()
returns jsonb
language plpgsql
security definer
set search_path = public, app, pg_temp
as $$
declare
  v_org      uuid := app.current_org_id();
  v_tabla    text;
  v_borradas bigint;
  v_resumen  jsonb := '{}'::jsonb;
  v_tablas   text[] := array[
    -- tier 5: hojas sin nada propio que las referencie
    'registro_avance', 'estimacion_concepto', 'solicitud_cierre', 'revision_fisica',
    -- tier 4
    'incidencia_evento', 'cierre_obra_participacion', 'evaluacion_respuesta',
    'periodo_bloqueado', 'actividad',
    -- tier 3
    'salida_almacen', 'incidencia', 'cierre_obra', 'evaluacion', 'expediente_doc',
    'partida_presupuesto', 'programa_base_item', 'cuadrilla_integrante',
    'explosion', 'grupo_funcional_insumo', 'estimacion', 'programa_obra',
    -- tier 2
    'presupuesto', 'programa_base', 'cuadrilla_version', 'cpu', 'insumo',
    'residente_obra', 'obra', 'supervisor_cluster', 'supervisor_residente',
    'superintendente_usuario', 'prototipo_nodo',
    -- tier 1
    'cluster', 'prototipo', 'control_proyecto', 'contratista_frente',
    'cuadrilla', 'concepto', 'etapa_constructiva', 'grupo_funcional',
    'pendiente', 'carga_snapshot',
    -- tier 0: independientes + las 17 auditadas por bitacora (sin bitacora)
    'carga_datos', 'motivo_almacen', 'criterio_evaluacion', 'contratista',
    'unidad', 'nivel', 'frente', 'proyecto', 'familia', 'configuracion',
    'ancla_semana', 'mapeo', 'proceso', 'evidencia', 'notificacion',
    'dispositivo_push', 'idempotencia', 'calendario',
    -- absoluto al final: las 17 de arriba escriben aquí al borrarse
    'bitacora'
  ];
begin
  if v_org is null then
    raise exception 'Sin organización en el contexto de sesión.';
  end if;
  if app.current_rol() <> 'control_obra' then
    raise exception 'Solo Control de obra puede reiniciar la organización.'
      using errcode = '42501';
  end if;

  foreach v_tabla in array v_tablas loop
    execute format('delete from public.%I where org_id = $1', v_tabla)
      using v_org;
    get diagnostics v_borradas = row_count;
    if v_borradas > 0 then
      v_resumen := v_resumen || jsonb_build_object(v_tabla, v_borradas);
    end if;
  end loop;

  return v_resumen;
end;
$$;
