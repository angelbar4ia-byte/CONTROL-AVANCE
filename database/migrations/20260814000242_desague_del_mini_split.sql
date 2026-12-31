-- ============================================================
-- ObraCtrl · 0242 · El desagüe del mini split va en tubo de PVC HD de 1/2"
--
--   · La salida del mini split (ISN-01130…01133) trae 6 m de PVC HD de 1/2", pero el recorrido sanitario nacía de 4" (PVC sanitario) y no le restaba ese tubo.
--   · `REC-SAN` admite además 1/2" y 3/4" (PVC HD); la de 3/4" queda para cuando se cambie de medida.
--   · Los recorridos que trazó el sistema, de 4" y con salidas que son TODAS de mini split, pasan a 1/2". Los de a mano no se tocan.
-- Aditiva, idempotente y reversible.
-- ============================================================

alter table instalacion_hidrosanitaria_zona drop constraint if exists ck_instalacion_hidrosanitaria_diametro;
alter table instalacion_hidrosanitaria_zona add constraint ck_instalacion_hidrosanitaria_diametro check (
  diametro is null
  or (elemento_clave = 'REC-HID' and diametro in ('1/2', '3/4', '1'))
  or (elemento_clave = 'REC-SAN' and diametro in ('1/2', '3/4', '2', '3', '4', '6'))
);

-- Cada salida de un recorrido, suelta o de un mueble, con si es de mini split.
with salidas as (
  select c.recorrido_id, s.aparato is not distinct from 'mini_split' as es_mini_split
    from instalacion_hidrosanitaria_conexion c
    join instalacion_hidrosanitaria_zona s on s.id = c.salida_id
  union all
  select r.hidrosanitaria_id,
         -- El elemento del mueble lleva una salida de mini split y ninguna otra salida sanitaria.
         coalesce(bool_or(upper(k.clave) in ('ISN-01130', 'ISN-01131', 'ISN-01132', 'ISN-01133')), false)
           and not coalesce(bool_or(upper(k.clave) like 'ISN-01%' and upper(k.clave) not in ('ISN-01130', 'ISN-01131', 'ISN-01132', 'ISN-01133')), false)
    from recorrido_de_artefacto r
    join artefacto_colocado a on a.id = r.colocado_id
    join artefacto_elemento e on e.artefacto_id = a.artefacto_id and e.uid = r.elemento_uid
    left join artefacto_elemento_concepto ec on ec.elemento_id = e.id
    left join concepto k on k.id = ec.concepto_id
   where r.hidrosanitaria_id is not null
   group by r.id, r.hidrosanitaria_id
)
update instalacion_hidrosanitaria_zona i
   set diametro = '1/2'
 where i.elemento_clave = 'REC-SAN'
   and i.trazado = 'auto'
   and i.diametro = '4'
   and i.id in (select recorrido_id from salidas group by recorrido_id having bool_and(es_mini_split));

comment on table instalacion_hidrosanitaria_zona is
  'Salida de un aparato (punto) o recorrido de tubería (línea) de la instalación hidráulica o sanitaria medido en el plano; los conceptos salen del catálogo y el exceso del recorrido se paga con EJ-870…878 propuestos (0153, 0242).';
