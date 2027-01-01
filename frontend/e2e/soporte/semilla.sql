-- ============================================================
-- Semilla de los E2E de workflows (§11.3).
--
-- Recrea desde cero la organización `e2e`: borra la que haya (el cascade se
-- lleva todo lo que cuelga de ella) y la arma otra vez. Así cada corrida parte
-- del mismo estado y un E2E que dejó basura no contamina al siguiente.
--
-- Uso (desde la raíz del repo):
--   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f frontend/e2e/soporte/semilla.sql
--
-- Usuarios (la contraseña es E2E_PASSWORD; la auth falsa no distingue):
--   res@e2e.mx residente · sup@e2e.mx supervisor · ctrl@e2e.mx control_obra
--   si@e2e.mx super_intendente
--   cos@e2e.mx costos · pro@e2e.mx proyectos
-- ============================================================
\set ON_ERROR_STOP on

delete from organizacion where slug = 'e2e';

insert into organizacion (nombre, slug) values ('Constructora E2E', 'e2e')
returning id as org_id \gset

-- Catálogos canónicos (unidades, frentes, familias...). La semilla espera el
-- valor ya entrecomillado.
\set org_id_q '\'' :org_id '\''
\set org_id :org_id_q
\ir ../../../database/seeds/01_semilla_canonica.sql
\set org_id :org_id_q

begin;

insert into usuario (org_id, nombre, email, rol) values
  (:org_id, 'Rosa Residente',   'res@e2e.mx',  'residente'),
  (:org_id, 'Sara Supervisora', 'sup@e2e.mx',  'supervisor'),
  (:org_id, 'Carlos Control',   'ctrl@e2e.mx', 'control_obra'),
  (:org_id, 'Silvia Superintendente', 'si@e2e.mx', 'super_intendente'),
  (:org_id, 'Carmen Costos', 'cos@e2e.mx', 'costos'),
  (:org_id, 'Pablo Proyectos', 'pro@e2e.mx', 'proyectos');

select id as res_id  from usuario where org_id = :org_id and email = 'res@e2e.mx'  \gset
select id as sup_id  from usuario where org_id = :org_id and email = 'sup@e2e.mx'  \gset
select id as ctrl_id from usuario where org_id = :org_id and email = 'ctrl@e2e.mx' \gset
select id as si_id   from usuario where org_id = :org_id and email = 'si@e2e.mx'   \gset

insert into proyecto (org_id, clave, nombre) values (:org_id, 'PROY-E2E', 'Proyecto E2E')
returning id as proyecto_id \gset

insert into cluster (org_id, proyecto_id, clave, nombre)
values (:org_id, :'proyecto_id', 'CLU-E2E', 'Cluster E2E')
returning id as cluster_id \gset

insert into supervisor_cluster (org_id, supervisor_id, cluster_id)
values (:org_id, :'sup_id', :'cluster_id');
insert into control_proyecto (org_id, usuario_id, proyecto_id)
values (:org_id, :'ctrl_id', :'proyecto_id');
-- Cadena de mando (migración 0042): SI -> Supervisor -> Residente -> Obra.
insert into supervisor_residente (org_id, supervisor_id, residente_id)
values (:org_id, :'sup_id', :'res_id');
insert into superintendente_usuario (org_id, superintendente_id, usuario_id)
values (:org_id, :'si_id', :'sup_id');

-- Árbol del prototipo: etapa -> nivel -> 3 conceptos, cada uno con CPU vigente.
insert into prototipo (org_id, proyecto_id, clave, nombre, plantas)
values (:org_id, :'proyecto_id', 'CAS-E2E', 'Casa E2E', 1)
returning id as proto_id \gset

insert into etapa_constructiva (org_id, clave, descripcion, orden)
values (:org_id, 'CIM', 'Cimentación', 1) returning id as etapa_id \gset
insert into nivel (org_id, clave, descripcion, orden)
values (:org_id, 'PB', 'Planta baja', 1) returning id as nivel_id \gset

select id as unidad_m2 from unidad where org_id = :org_id and clave = 'm2' \gset
select id as unidad_ml from unidad where org_id = :org_id and clave = 'ml' \gset
select id as unidad_kg from unidad where org_id = :org_id and clave = 'kg' \gset
select id as fam_obra from familia where org_id = :org_id and clave = 'FAM-C-OBRA' \gset

insert into concepto (org_id, tipo, clave, descripcion, unidad_id, familia_id) values
  (:org_id, 'concepto', 'E2E-EXC', 'Excavación de cepas',   :'unidad_m2', :'fam_obra'),
  (:org_id, 'concepto', 'E2E-PLA', 'Plantilla de concreto', :'unidad_m2', :'fam_obra'),
  (:org_id, 'concepto', 'E2E-CIM', 'Cimiento de mampostería', :'unidad_m2', :'fam_obra');

-- Los capítulos del catálogo (fase 1.4): un concepto nuevo se da de alta con la siguiente clave libre del prefijo de su capítulo, y los prefijos salen SOLO
-- del catálogo. Un ancla `PREFIJO-00000` por capítulo que usan los E2E (la primera clave que se da de alta es la `PREFIJO-00001`).
insert into concepto (org_id, tipo, clave, descripcion, unidad_id, familia_id)
select :org_id, 'concepto', p || '-00000', 'Ancla del capítulo ' || p, :'unidad_m2', :'fam_obra'
from unnest(array['ACA','ALB','AUX','BAP','CIM','EST','IEC','IGAS','IHD','ISN','MCT']) as p;

insert into cpu (org_id, concepto_id, version, precio_unitario, precio_destajo, vigente)
select :org_id, c.id, 1,
       case c.clave when 'E2E-EXC' then 120 when 'E2E-PLA' then 200 else 450 end,
       case c.clave when 'E2E-EXC' then 90  when 'E2E-PLA' then 150 else 340 end,
       true
from concepto c where c.org_id = :org_id and c.clave like 'E2E-%';

-- Matrices dentro de matrices (D-583): la losa es la matriz madre y las nervaduras y las trabes son
-- insumos que son otras matrices. No están en el prototipo: se usan dando de alta una actividad.
insert into concepto (org_id, tipo, clave, descripcion, unidad_id, familia_id) values
  (:org_id, 'concepto', 'MTZ-LOSA',  'Losa de cimentación', :'unidad_m2', :'fam_obra'),
  (:org_id, 'concepto', 'MTZ-NERV',  'Nervaduras',          :'unidad_m2', :'fam_obra'),
  (:org_id, 'concepto', 'MTZ-TRABE', 'Trabes',              :'unidad_m2', :'fam_obra'),
  -- Una matriz dentro de una matriz: los bastones (en metros lineales) son insumo de las nervaduras.
  (:org_id, 'concepto', 'MTZ-BAST',  'Bastones',            :'unidad_ml', :'fam_obra'),
  -- Un concepto en kg: se deriva del peso de un elemento (castillos K1) por su cantidad.
  (:org_id, 'concepto', 'ACE-K1',    'Acero en castillos',  :'unidad_kg', :'fam_obra');
insert into cpu (org_id, concepto_id, version, precio_unitario, precio_destajo, vigente)
select :org_id, c.id, 1,
       case c.clave when 'MTZ-LOSA' then 1000 when 'MTZ-NERV' then 200 else 300 end, 0, true
from concepto c where c.org_id = :org_id and (c.clave like 'MTZ-%' or c.clave = 'ACE-K1');
insert into explosion (org_id, concepto_id, tipo_hijo, concepto_hijo_id, categoria, cantidad)
select :org_id, padre.id, 'concepto', hijo.id, 'matriz', q.cantidad
from (values ('MTZ-LOSA', 'MTZ-NERV', 0.5), ('MTZ-LOSA', 'MTZ-TRABE', 0.2), ('MTZ-NERV', 'MTZ-BAST', 3)) as q(padre, hijo, cantidad)
join concepto padre on padre.org_id = :org_id and padre.clave = q.padre
join concepto hijo on hijo.org_id = :org_id and hijo.clave = q.hijo;

insert into prototipo_nodo (org_id, prototipo_id, tipo, nombre, clave, etapa_id, orden)
values (:org_id, :'proto_id', 'etapa', 'Cimentación', 'N-ETA', :'etapa_id', 1)
returning id as n_etapa \gset
insert into prototipo_nodo (org_id, prototipo_id, parent_id, tipo, nombre, clave, nivel_id, orden)
values (:org_id, :'proto_id', :'n_etapa', 'nivel', 'Planta baja', 'N-NIV', :'nivel_id', 1)
returning id as n_nivel \gset
insert into prototipo_nodo (org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, cantidad, orden)
select :org_id, :'proto_id', :'n_nivel', 'concepto', c.descripcion, 'N-' || c.clave, c.id,
       case c.clave when 'E2E-EXC' then 100 when 'E2E-PLA' then 80 else 60 end,
       row_number() over (order by c.clave)
from concepto c where c.org_id = :org_id and c.clave like 'E2E-%';

-- Un prototipo aparte para los espacios por prototipo (0149): sus plantillas de espacio se propagan a TODAS las obras del prototipo, así que el spec
-- `zz-espacios-prototipo` no puede usar CAS-E2E (rompería los demás specs). Mismo árbol: etapa -> nivel -> un concepto.
insert into prototipo (org_id, proyecto_id, clave, nombre, plantas)
values (:org_id, :'proyecto_id', 'CAS-ESP-E2E', 'Casa E2E de espacios', 1)
returning id as proto_esp_id \gset
insert into prototipo_nodo (org_id, prototipo_id, tipo, nombre, clave, etapa_id, orden)
values (:org_id, :'proto_esp_id', 'etapa', 'Cimentación', 'N-ETA', :'etapa_id', 1)
returning id as n_etapa_esp \gset
insert into prototipo_nodo (org_id, prototipo_id, parent_id, tipo, nombre, clave, nivel_id, orden)
values (:org_id, :'proto_esp_id', :'n_etapa_esp', 'nivel', 'Planta baja', 'N-NIV', :'nivel_id', 1);
insert into prototipo_nodo (org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, cantidad, orden)
select :org_id, :'proto_esp_id', n.id, 'concepto', c.descripcion, 'N-' || c.clave, c.id, 10, 1
from concepto c, prototipo_nodo n
where c.org_id = :org_id and c.clave = 'E2E-EXC' and n.prototipo_id = :'proto_esp_id' and n.tipo = 'nivel';

-- Calendario y ancla de semana (§3.1). Sin el ancla el sistema no sabe qué
-- semana es y se niega a numerarlas: la estimación (§11.3 E) lo dice con «Nadie
-- ha fijado el ancla de semana». Se ancla a la semana que contiene HOY, no a una
-- fija, para que la semilla sirva en cualquier fecha. También se genera el año
-- pasado: los primeros días de enero siguen siendo de la última semana de
-- diciembre, hasta el primer jueves (obra) o el primer lunes (ordinaria).
select app.generar_calendario(:org_id::uuid, tipo::tipo_semana, anio::smallint)
from unnest(array['obra', 'ordinaria']) tipo,
     generate_series(extract(year from current_date)::int - 1,
                     extract(year from current_date)::int) anio;

insert into ancla_semana (org_id, tipo, anio, semana, fijada_por)
select :org_id, c.tipo, c.anio, c.semana, :'ctrl_id'
from calendario c
where c.org_id = :org_id
  and current_date between c.fecha_inicio and c.fecha_fin;

-- Obras ya existentes, una por workflow, para que cada E2E sea independiente.
-- La del workflow A NO se siembra: se da de alta por la UI.
insert into obra (org_id, cluster_id, prototipo_id, clave, residente_id)
select :org_id, :'cluster_id', :'proto_id', clave, :'res_id'
from (values ('OBRA-C'), ('OBRA-D'), ('OBRA-E'), ('OBRA-F'), ('OBRA-G'), ('OBRA-H')) v(clave);

-- Dos actividades por obra, con cantidad programada (sin ejecución: el avance
-- lo capturan las pruebas, que es lo que se está probando).
insert into actividad
  (org_id, obra_id, concepto_id, descripcion, cant_base, cant_programada,
   precio_unitario, precio_destajo, modo_pago, duracion_dias, nivel_id, etapa_id)
select :org_id, o.id, c.id, c.descripcion, 10, 10,
       p.precio_unitario, p.precio_destajo, 'destajo', 2, :'nivel_id', :'etapa_id'
from obra o
cross join (select id, descripcion from concepto
            where org_id = :org_id and clave in ('E2E-EXC', 'E2E-PLA')) c
join cpu p on p.concepto_id = c.id and p.vigente
where o.org_id = :org_id;

-- Trabajos (pestaña del cuantificador): el cimiento trae en su receta un destajo con cuadrilla y
-- rendimiento, y un subcontrato sin cuadrilla. Cuadrilla a 1,500 por día; rendimiento teórico 16 por día.
insert into cuadrilla (org_id, clave, nombre, costo_jornada)
values (:org_id, 'CUA-E2E', 'Cuadrilla de mampostería', 1500);
insert into insumo (org_id, tipo, clave, descripcion, costo_base, cuadrilla_id, rendimiento_teorico, origen_rendimiento)
select :org_id, 'mano_obra', 'MOA-E2E-01', 'Mampostería a destajo', 100, c.id, 16, 'semilla'
from cuadrilla c where c.org_id = :org_id and c.clave = 'CUA-E2E';
insert into insumo (org_id, tipo, clave, descripcion, costo_base)
values (:org_id, 'subcontrato', 'SUB-E2E-01', 'Remate a subcontrato', 55);
insert into explosion (org_id, concepto_id, tipo_hijo, insumo_id, categoria, cantidad, orden)
select :org_id, k.id, 'insumo', i.id,
       (case i.clave when 'MOA-E2E-01' then 'destajo' else 'subcontrato' end)::categoria_explosion,
       case i.clave when 'MOA-E2E-01' then 1 else 2 end,
       case i.clave when 'MOA-E2E-01' then 0 else 1 end
from concepto k, insumo i
where k.org_id = :org_id and k.clave = 'E2E-CIM'
  and i.org_id = :org_id and i.clave in ('MOA-E2E-01', 'SUB-E2E-01');

-- Ingeniería para compras de la solicitud de cambio (S4): un concepto del catálogo con composición (cemento con proveedor, arena sin
-- proveedor, mano de obra) para que una partida pedida por solicitud produzca insumos y una requisición por proveedor.
insert into insumo (org_id, tipo, clave, descripcion, unidad_id, costo_base, proveedor_sugerido) values
  (:org_id, 'material',  'ICP-CEM', 'Cemento gris (ingeniería)', :'unidad_m2', 200, 'Cementos E2E'),
  (:org_id, 'material',  'ICP-ARE', 'Arena de río (ingeniería)', :'unidad_m2', 300, null),
  (:org_id, 'mano_obra', 'ICP-OFI', 'Oficial albañil (ingeniería)', :'unidad_m2', 500, null);
insert into concepto (org_id, tipo, clave, descripcion, unidad_id, familia_id) values
  (:org_id, 'concepto', 'E2E-ICP', 'Aplanado con insumos', :'unidad_m2', :'fam_obra');
insert into explosion (org_id, concepto_id, tipo_hijo, insumo_id, categoria, cantidad, orden)
select :org_id, k.id, 'insumo', i.id,
       (case i.clave when 'ICP-OFI' then 'mano_obra' else 'material' end)::categoria_explosion,
       case i.clave when 'ICP-CEM' then 0.5 when 'ICP-ARE' then 0.1 else 1 end,
       case i.clave when 'ICP-CEM' then 0 when 'ICP-ARE' then 1 else 2 end
from concepto k, insumo i
where k.org_id = :org_id and k.clave = 'E2E-ICP'
  and i.org_id = :org_id and i.clave in ('ICP-CEM', 'ICP-ARE', 'ICP-OFI');

-- Catálogo global (0223): un concepto con precio y matriz que ningún otro spec toca. 12 × 20 + 0.5 × 300 = 390, de eso 150 a destajo.
insert into insumo (org_id, tipo, clave, descripcion, unidad_id, costo_base) values
  (:org_id, 'material',  'CGI-BLO', 'Block del catálogo global', :'unidad_m2', 20),
  (:org_id, 'mano_obra', 'CGI-OFI', 'Oficial del catálogo global', :'unidad_m2', 300);
insert into concepto (org_id, tipo, clave, descripcion, unidad_id, familia_id) values
  (:org_id, 'concepto', 'E2E-CGL', 'Muro del catálogo global', :'unidad_m2', :'fam_obra');
insert into cpu (org_id, concepto_id, version, precio_unitario, precio_destajo, vigente)
select :org_id, id, 1, 390, 150, true from concepto where org_id = :org_id and clave = 'E2E-CGL';
insert into explosion (org_id, concepto_id, tipo_hijo, insumo_id, categoria, cantidad, orden)
select :org_id, k.id, 'insumo', i.id,
       (case i.clave when 'CGI-OFI' then 'destajo' else 'material' end)::categoria_explosion,
       case i.clave when 'CGI-OFI' then 0.5 else 12 end, case i.clave when 'CGI-OFI' then 1 else 0 end
from concepto k, insumo i
where k.org_id = :org_id and k.clave = 'E2E-CGL' and i.org_id = :org_id and i.clave in ('CGI-BLO', 'CGI-OFI');

-- Presupuestos a clientes (0225): un concepto sin precio que Proyectos pide. Ningún otro spec lo toca.
insert into concepto (org_id, tipo, clave, descripcion, unidad_id, familia_id) values
  (:org_id, 'concepto', 'E2E-HSP', 'Pérgola sin precio', :'unidad_m2', :'fam_obra');

-- «Presupuesto de obras» (0221): una obra terminada con 20 % más volumen que su presupuesto, que arrancó con la versión 1 cuando el prototipo
-- ya va en la 2, y con el mismo concepto en dos niveles. Prototipo propio y sin residente: ningún otro spec la toca. Sin `plantas`: con ellas
-- se ofrecería como catálogo base de las obras nuevas (`q-escenario-nuevo`).
insert into prototipo (org_id, proyecto_id, clave, nombre)
values (:org_id, :'proyecto_id', 'CAS-PRE-E2E', 'Casa E2E de presupuesto') returning id as proto_pre \gset
insert into nivel (org_id, clave, descripcion, orden) values (:org_id, 'PRE-PA', 'Planta alta de presupuesto', 90) returning id as nivel_pre \gset
insert into prototipo_nodo (org_id, prototipo_id, tipo, nombre, clave, etapa_id, orden)
values (:org_id, :'proto_pre', 'etapa', 'Cimentación', 'N-ETA', :'etapa_id', 1) returning id as pre_etapa \gset
insert into prototipo_nodo (org_id, prototipo_id, parent_id, tipo, nombre, clave, nivel_id, orden) values
  (:org_id, :'proto_pre', :'pre_etapa', 'nivel', 'Planta baja', 'N-PB', :'nivel_id', 1),
  (:org_id, :'proto_pre', :'pre_etapa', 'nivel', 'Planta alta', 'N-PA', :'nivel_pre', 2);
insert into prototipo_nodo (org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, cantidad, orden)
select :org_id, :'proto_pre', n.id, 'concepto', c.descripcion, 'N-' || c.clave, c.id, 50, 1
from prototipo_nodo n, concepto c
where n.prototipo_id = :'proto_pre' and n.tipo = 'nivel' and c.org_id = :org_id and c.clave = 'E2E-EXC';
insert into presupuesto (org_id, prototipo_id, version, vigente, monto_total) values
  (:org_id, :'proto_pre', 1, false, 12000), (:org_id, :'proto_pre', 2, true, 14400);
insert into partida_presupuesto (org_id, presupuesto_id, concepto_id, prototipo_nodo_id, cantidad, precio_unitario, importe)
select :org_id, p.id, n.concepto_id, n.id, 40 + 10 * p.version, 120, (40 + 10 * p.version) * 120
from presupuesto p join prototipo_nodo n on n.prototipo_id = p.prototipo_id and n.tipo = 'concepto'
where p.prototipo_id = :'proto_pre';
insert into obra (org_id, cluster_id, prototipo_id, clave, presupuesto_id)
select :org_id, :'cluster_id', :'proto_pre', 'OBRA-PRESUPUESTO', p.id from presupuesto p where p.prototipo_id = :'proto_pre' and p.version = 1
returning id as obra_pre \gset
insert into actividad (org_id, obra_id, concepto_id, prototipo_nodo_id, descripcion, cant_base, cant_programada, precio_unitario, precio_destajo, modo_pago, nivel_id, etapa_id)
select :org_id, :'obra_pre', n.concepto_id, n.id, n.nombre, 60, 60, 120, 90, 'destajo', padre.nivel_id, :'etapa_id'
from prototipo_nodo n join prototipo_nodo padre on padre.id = n.parent_id where n.prototipo_id = :'proto_pre' and n.tipo = 'concepto';
insert into registro_avance (org_id, actividad_id, delta_ejecutado) select :org_id, id, 60 from actividad where obra_id = :'obra_pre';

commit;

select 'semilla e2e lista: ' || count(*) || ' actividades en ' ||
       (select count(*) from obra where org_id = :org_id) || ' obras'
from actividad where org_id = :org_id;
