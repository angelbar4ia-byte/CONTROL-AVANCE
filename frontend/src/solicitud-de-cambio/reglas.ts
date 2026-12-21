/**
 * Reflejo de UX de la solicitud de cambio, el SOV de obra (D-557 a D-559, D-660).
 *
 * Sin lógica de negocio: lo que vale lo decide el servidor
 * (`domain/obras/solicitud_de_cambio.py`) y lo repite la base con CHECKs
 * (migración 0198). Esto traduce estatus, tipos y causas a texto claro, dice qué
 * puede hacer cada rol y avisa si un renglón ya se puede enviar.
 *
 * Pantalla: «Solicitud de cambio» (en la jerga de obra, el SOV).
 */

import type { Rol } from '@/shell/navegacion';
import type { TonoBadge } from '@/lib/tonos';

const TONO_ESTATUS: Record<string, TonoBadge> = {
  solicitada: 'warn',
  autorizada: 'ok',
  rechazada: 'danger',
  parcial: 'info',
};

export function tonoEstatusSolicitud(estatus: string): TonoBadge {
  return TONO_ESTATUS[estatus] ?? 'outline';
}

const ETIQUETA_ESTATUS: Record<string, string> = {
  solicitada: 'Por resolver',
  autorizada: 'Autorizada',
  rechazada: 'Rechazada',
  parcial: 'Parcial',
};

export function etiquetaEstatusSolicitud(estatus: string): string {
  return ETIQUETA_ESTATUS[estatus] ?? estatus;
}

/** Los cuatro tipos de renglón, con el texto que ve quien captura. */
export const TIPOS_DE_LINEA = [
  { valor: 'extra_catalogo', etiqueta: 'Más cantidad de algo que ya está' },
  { valor: 'alta_catalogo', etiqueta: 'Partida del catálogo que faltaba' },
  { valor: 'fuera_catalogo', etiqueta: 'Trabajo fuera de catálogo' },
  { valor: 'sustitucion', etiqueta: 'Sustituir una actividad por otra' },
  { valor: 'ampliacion', etiqueta: 'Ampliación (nivel o etapa nueva de la obra)' },
] as const;

/** Qué se amplía: un nivel nuevo de la obra o una etapa nueva dentro de un nivel (D-660). */
export const TIPOS_DE_AMPLIACION = [
  { valor: 'nivel', etiqueta: 'Un nivel nuevo' },
  { valor: 'etapa', etiqueta: 'Una etapa nueva en un nivel' },
] as const;

export type TipoDeAmpliacion = (typeof TIPOS_DE_AMPLIACION)[number]['valor'];

export type TipoDeLinea = (typeof TIPOS_DE_LINEA)[number]['valor'];

export function etiquetaTipoDeLinea(tipo: string): string {
  return TIPOS_DE_LINEA.find((t) => t.valor === tipo)?.etiqueta ?? tipo;
}

/** Las nueve causas (CONOCIMIENTO §13.6) y quién paga según D-559. */
export const CAUSAS = [
  { valor: 'error_de_ejecucion', etiqueta: 'Error de ejecución', paga: 'El contratista que lo cometió' },
  { valor: 'necesario_para_ejecutar', etiqueta: 'Necesario para ejecutar', paga: 'La empresa' },
  { valor: 'omision_de_presupuesto', etiqueta: 'Omisión de presupuesto', paga: 'La empresa' },
  { valor: 'omision_de_proyecto', etiqueta: 'Omisión de proyecto', paga: 'La empresa (no se cobra al cliente)' },
  { valor: 'peticion_nueva_del_cliente', etiqueta: 'Petición nueva del cliente', paga: 'El cliente' },
  { valor: 'contrato_cambiado_sin_propagar', etiqueta: 'Contrato cambiado sin propagar', paga: 'El cliente' },
  { valor: 'falta_de_insumos', etiqueta: 'Falta de insumos', paga: 'Es de tiempo, no de costo' },
  { valor: 'temporalidad_o_clima', etiqueta: 'Temporalidad o clima', paga: 'Depende de si dañó' },
  { valor: 'mejora_de_proyecto', etiqueta: 'Mejora de proyecto', paga: 'La empresa' },
] as const;

export function etiquetaCausa(causa: string | null | undefined): string {
  if (!causa) return '—';
  return CAUSAS.find((c) => c.valor === causa)?.etiqueta ?? causa;
}

/** Solo el residente solicita (§4). */
export function puedeSolicitar(rol: Rol): boolean {
  return rol === 'residente';
}

/** Solo Control de obra y el Super intendente resuelven (§4). */
export function puedeResolverSolicitud(rol: Rol): boolean {
  return rol === 'control_obra' || rol === 'super_intendente';
}

export interface FormularioLinea {
  readonly tipo: TipoDeLinea;
  readonly actividadId: string;
  readonly conceptoId: string;
  readonly descripcion: string;
  readonly unidadId: string;
  readonly cantidad: string;
  readonly sustituyeA: string;
  readonly justificacion: string;
  readonly adjunto: string;
  /** Ampliación: `nivel` o `etapa`; el nombre va en `descripcion` y los m² estimados en `cantidad`. */
  readonly ampliacionTipo: TipoDeAmpliacion;
  /** Ampliación de tipo etapa: el nivel del catálogo donde va. */
  readonly ampliacionNivelId: string;
}

export function lineaVacia(tipo: TipoDeLinea = 'extra_catalogo'): FormularioLinea {
  return {
    tipo,
    actividadId: '',
    conceptoId: '',
    descripcion: '',
    unidadId: '',
    cantidad: '',
    sustituyeA: '',
    justificacion: '',
    adjunto: '',
    ampliacionTipo: 'nivel',
    ampliacionNivelId: '',
  };
}

/**
 * ¿Este renglón ya se puede enviar?
 *
 * Refleja lo que el servidor va a exigir, para no mandar una petición que ya se
 * sabe que falla. Lo fuera de catálogo pide descripción y unidad: no se
 * inventan claves ni conceptos, Control de obra lo da de alta al autorizar.
 */
export function lineaCompleta(linea: FormularioLinea): boolean {
  const cantidad = Number(linea.cantidad);
  if (!Number.isFinite(cantidad) || cantidad <= 0) return false;
  if (linea.justificacion.trim() === '') return false;
  switch (linea.tipo) {
    case 'extra_catalogo':
      return linea.actividadId !== '';
    case 'alta_catalogo':
      return linea.conceptoId !== '';
    case 'fuera_catalogo':
      return linea.descripcion.trim() !== '' && linea.unidadId !== '';
    case 'sustitucion':
      return (
        linea.sustituyeA !== '' &&
        (linea.conceptoId !== '' || linea.descripcion.trim() !== '')
      );
    case 'ampliacion':
      return (
        linea.descripcion.trim() !== '' &&
        (linea.ampliacionTipo === 'nivel' || linea.ampliacionNivelId !== '')
      );
  }
}

export function solicitudCompleta(motivo: string, lineas: readonly FormularioLinea[]): boolean {
  return motivo.trim() !== '' && lineas.length > 0 && lineas.every(lineaCompleta);
}

/** El cuerpo que espera el servidor para un renglón. */
export function lineaParaEnviar(linea: FormularioLinea) {
  return {
    tipo: linea.tipo,
    cantidad: linea.cantidad.trim(),
    justificacion: linea.justificacion.trim(),
    actividad_id: linea.tipo === 'extra_catalogo' ? linea.actividadId : null,
    concepto_id:
      linea.tipo === 'alta_catalogo' || linea.tipo === 'sustitucion'
        ? linea.conceptoId || null
        : null,
    descripcion:
      linea.tipo === 'fuera_catalogo' || linea.tipo === 'sustitucion' || linea.tipo === 'ampliacion'
        ? linea.descripcion.trim() || null
        : null,
    unidad_id: linea.tipo === 'fuera_catalogo' ? linea.unidadId : null,
    sustituye_a: linea.tipo === 'sustitucion' ? linea.sustituyeA : null,
    adjunto_url: linea.adjunto.trim() === '' ? null : linea.adjunto.trim(),
    ampliacion_tipo: linea.tipo === 'ampliacion' ? linea.ampliacionTipo : null,
    ampliacion_nivel_id:
      linea.tipo === 'ampliacion' && linea.ampliacionTipo === 'etapa' ? linea.ampliacionNivelId : null,
  };
}

/** ¿Autorizar ya se puede enviar? Causa, impacto y orden de cambio (D-660). */
export function autorizacionCompleta(datos: {
  readonly causa: string;
  readonly impacto: string;
  readonly orden: string;
}): boolean {
  return datos.causa !== '' && datos.impacto.trim() !== '' && datos.orden.trim() !== '';
}


// ---------------------------------------------------------------------------
// Autorización parcial (S2.5): Control decide cada línea
// ---------------------------------------------------------------------------

const TONO_ESTATUS_DE_LINEA: Record<string, TonoBadge> = {
  pendiente: 'warn',
  autorizada: 'ok',
  rechazada: 'danger',
};

export function tonoEstatusDeLinea(estatus: string): TonoBadge {
  return TONO_ESTATUS_DE_LINEA[estatus] ?? 'outline';
}

const ETIQUETA_ESTATUS_DE_LINEA: Record<string, string> = {
  pendiente: 'Por resolver',
  autorizada: 'Autorizada',
  rechazada: 'Rechazada',
};

export function etiquetaEstatusDeLinea(estatus: string): string {
  return ETIQUETA_ESTATUS_DE_LINEA[estatus] ?? estatus;
}

/** Lo que Control teclea de una línea al resolver. */
export interface DecisionForm {
  readonly autorizada: boolean;
  readonly nota: string;
  readonly precio: string;
}

export const DECISION_INICIAL: DecisionForm = { autorizada: true, nota: '', precio: '' };

/** Lo mínimo de una línea que la regla del precio necesita (el servidor decide igual). */
export interface LineaConPrecio {
  readonly tipo: string;
  readonly concepto_id?: string | null;
}

/**
 * ¿Control debe fijar el precio de esta línea al autorizarla? Lo fuera de catálogo no tiene
 * precio de catálogo (ni concepto ni APU), y una sustitución sin concepto tampoco. El
 * estimado del residente es solo referencia.
 */
export function pideElPrecio(linea: LineaConPrecio): boolean {
  return linea.tipo === 'fuera_catalogo' || (linea.tipo === 'sustitucion' && !linea.concepto_id);
}

/** ¿La decisión de esta línea ya se puede enviar? Rechazar pide el motivo; autorizar lo fuera de catálogo, el precio. */
export function decisionCompleta(linea: LineaConPrecio, d: DecisionForm): boolean {
  if (!d.autorizada) return d.nota.trim() !== '';
  const precio = Number(d.precio);
  if (pideElPrecio(linea)) return d.precio.trim() !== '' && Number.isFinite(precio) && precio > 0;
  return d.precio.trim() === '' || (Number.isFinite(precio) && precio >= 0);
}

/** El estatus que va a quedar la solicitud, para decírselo a Control antes de confirmar. */
export function estatusResultante(decisiones: readonly DecisionForm[]): 'autorizada' | 'rechazada' | 'parcial' {
  const autorizadas = decisiones.filter((d) => d.autorizada).length;
  if (autorizadas === decisiones.length) return 'autorizada';
  return autorizadas === 0 ? 'rechazada' : 'parcial';
}

/** El cuerpo de `lineas` que espera el servidor: una decisión por línea. */
export function cuerpoDeDecisiones(
  lineas: readonly (LineaConPrecio & { readonly id: string })[],
  decisiones: Readonly<Record<string, DecisionForm>>,
) {
  return lineas.map((linea) => {
    const d = decisiones[linea.id] ?? DECISION_INICIAL;
    return {
      linea_id: linea.id,
      autorizada: d.autorizada,
      nota: d.autorizada || d.nota.trim() === '' ? null : d.nota.trim(),
      precio_unitario: d.autorizada && d.precio.trim() !== '' ? d.precio.trim() : null,
    };
  });
}

/**
 * «Ir a cuantificar»: abre el Cuantificador de la obra, donde ya aparece el nivel nuevo de la
 * ampliación para cuantificar sus m² con las herramientas de siempre (sin tocar `cant_base`).
 */
export function direccionParaCuantificarAmpliacion(obraId: string): string {
  return `/cuantificador?${new URLSearchParams({ obra: obraId }).toString()}`;
}

/** Abre el Cuantificador en el plano de la línea, con las marcas de la solicitud a la vista (solo lectura). */
export function direccionDelPlano(obraId: string, planoId: string, solicitudId: string, lineaId: string): string {
  const q = new URLSearchParams({ obra: obraId, plano: planoId, solicitud: solicitudId, linea: lineaId });
  return `/cuantificador?${q.toString()}`;
}

// ---------------------------------------------------------------------------
// Ingeniería para compras (S4, 0208)
// ---------------------------------------------------------------------------

/** Ven la ingeniería para compras Control de obra, el Super intendente y Costos (no hay un rol «Compras» todavía). */
export function puedeVerIngenieria(rol: Rol): boolean {
  return rol === 'control_obra' || rol === 'super_intendente' || rol === 'costos';
}

/** Recalcula quien autoriza (Costos solo lee). */
export function puedeRecalcularIngenieria(rol: Rol): boolean {
  return puedeResolverSolicitud(rol);
}

/** Hay ingeniería que mostrar solo cuando Control autorizó algo. */
export function tieneIngenieria(estatus: string): boolean {
  return estatus === 'autorizada' || estatus === 'parcial';
}

const ETIQUETA_TIPO_DE_INSUMO: Record<string, string> = {
  material: 'Material',
  mano_obra: 'Mano de obra',
  equipo: 'Equipo',
  herramienta: 'Herramienta',
  subcontrato: 'Subcontrato',
  acarreo: 'Acarreo',
};

export function etiquetaTipoDeInsumo(tipo: string): string {
  return ETIQUETA_TIPO_DE_INSUMO[tipo] ?? tipo;
}

/** Un proveedor vacío es el grupo «sin proveedor»: se dice, no se deja en blanco. */
export function etiquetaProveedor(proveedor: string | null | undefined): string {
  return proveedor && proveedor.trim() !== '' ? proveedor : 'Sin proveedor';
}

const ETIQUETA_MOTIVO_SIN_INSUMOS: Record<string, string> = {
  fuera_de_catalogo:
    'Fuera de catálogo: no tiene composición, solo el concepto y su importe. No se inventan insumos.',
  sin_composicion: 'El concepto aún no tiene APU cargado en el catálogo.',
  sin_cantidad: 'Lo pedido cabía en el techo que ya había: no hay cantidad adicional.',
  sin_delta: 'Se autorizó antes de que se guardara la cantidad adicional: no se reconstruye.',
};

export function etiquetaMotivoSinInsumos(motivo: string): string {
  return ETIQUETA_MOTIVO_SIN_INSUMOS[motivo] ?? motivo;
}
