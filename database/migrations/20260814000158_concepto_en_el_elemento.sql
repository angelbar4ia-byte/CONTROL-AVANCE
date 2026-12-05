-- ============================================================
-- ObraCtrl · 0158 · El concepto vive en el elemento (reordenamiento del Cuantificador, fase 1.3; modelo D-659 §2, §15 y §16)
--
-- ESTA MIGRACIÓN BORRA DATOS DE EJEMPLO del Paramétrico y reescribe plantillas de muro de ejemplo. NUNCA toca el catálogo (conceptos, insumos, APU,
-- precios), los prototipos y sus presupuestos base, ni usuarios, roles y organización.
--
--   · Se retira `enlace_ranura`: el cambio de concepto por obra desde el Paramétrico. «El elemento ES su concepto»: el concepto lo trae el elemento
--     (`elemento_concepto`), ya no un enlace por obra que mandaba sobre él. Se borra la tabla con sus datos (ejemplo, decisión del usuario del 2026-12-04).
--   · Cada cadena trae su concepto (D-659 §15): CE-1 (EST-02310) deja de ser «cerramiento» y pasa a **intermedia** (a 2.30 m, editable) y CE-2 (EST-02320) a
--     **sobre_vano** (reemplaza a la CE-1 sobre los vanos de más de 2.00 m, hasta los castillos). CD-1 (BAP-01100) queda como cadena de desplante de la barda. La
--     subcategoría entra en la firma anti-duplicados, así que se recalcula con `app.firma_elemento`.
--   · Las plantillas de muro de ejemplo se llevan al modelo: el muro de tabique sobre la losa (interior o fachada) NO lleva cadena de desplante (se desplanta
--     de la losa de cimentación) y su CE-1 pasa a intermedia con arranque 2.30 m; una CE-2 de cerramiento pasa a «sobre vano».
-- Reversible en forma (la tabla vuelve vacía); lo borrado no regresa.
-- ============================================================

drop table if exists enlace_ranura;

-- Cadenas del muro de tabique: su subcategoría y su firma.
update elemento_parametrico
   set subcategoria = 'intermedia',
       firma = app.firma_elemento(categoria, 'intermedia', tipo, parametros, materiales)
 where categoria = 'cadenas' and subcategoria = 'cerramiento' and upper(btrim(clave)) = 'CE-1'
   and not exists (select 1 from elemento_parametrico o where o.org_id = elemento_parametrico.org_id and o.id <> elemento_parametrico.id
                      and o.firma = app.firma_elemento(elemento_parametrico.categoria, 'intermedia', elemento_parametrico.tipo, elemento_parametrico.parametros, elemento_parametrico.materiales));

update elemento_parametrico
   set subcategoria = 'sobre_vano',
       firma = app.firma_elemento(categoria, 'sobre_vano', tipo, parametros, materiales)
 where categoria = 'cadenas' and subcategoria = 'cerramiento' and upper(btrim(clave)) = 'CE-2'
   and not exists (select 1 from elemento_parametrico o where o.org_id = elemento_parametrico.org_id and o.id <> elemento_parametrico.id
                      and o.firma = app.firma_elemento(elemento_parametrico.categoria, 'sobre_vano', elemento_parametrico.tipo, elemento_parametrico.parametros, elemento_parametrico.materiales));

-- Plantillas de muro: sin desplante en el tabique sobre la losa; CE-1 intermedia a 2.30 m; CE-2 sobre vano.
update muro_plantilla p
   set elementos = coalesce((
         select jsonb_agg(
                  case
                    when e->>'clase' = 'cadena' and upper(e->>'ref') = 'CE-1' and coalesce(e->>'posicion', 'cerramiento') in ('cerramiento', 'remate')
                      then e || jsonb_build_object('posicion', 'intermedia', 'z_m', '2.30')
                    when e->>'clase' = 'cadena' and upper(e->>'ref') = 'CE-2' and coalesce(e->>'posicion', 'cerramiento') in ('cerramiento', 'remate')
                      then e || jsonb_build_object('posicion', 'sobre_vano', 'z_m', '2.30')
                    else e
                  end order by ord)
           from jsonb_array_elements(p.elementos) with ordinality as t(e, ord)
          where not (e->>'clase' = 'cadena' and e->>'posicion' = 'desplante'
                     and p.material = 'tabique_rojo' and p.ubicacion in ('interior', 'fachada_a', 'fachada_b'))
       ), '[]'::jsonb)
 where exists (
         select 1 from jsonb_array_elements(p.elementos) e
          where e->>'clase' = 'cadena'
            and ((upper(e->>'ref') in ('CE-1', 'CE-2') and coalesce(e->>'posicion', 'cerramiento') in ('cerramiento', 'remate'))
              or (e->>'posicion' = 'desplante' and p.material = 'tabique_rojo' and p.ubicacion in ('interior', 'fachada_a', 'fachada_b')))
       );
