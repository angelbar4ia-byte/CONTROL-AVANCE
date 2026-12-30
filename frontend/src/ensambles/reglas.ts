/**
 * Reflejo de UX del catálogo de ensambles paramétricos (skill
 * `erp-parametrico`, §11.2).
 *
 * Este módulo **no decide nada**. El permiso real lo impone el RBAC del
 * backend (`exigir_rol` en `adapters/api/v1/ensambles.py`), el alcance lo
 * impone RLS (§12.4), y los números —costo, destajo, cantidades acumuladas,
 * la clasificación de cada renglón al regenerar— los calcula el dominio
 * (`domain/catalogos/ensamble.py`). Aquí solo se traduce el contrato a
 * presentación: no se ofrece un botón que el servidor va a responder con 403
 * y no se pinta un estado sin explicar qué hay que hacer con él.
 *
 * El contrato reparte así:
 *   - `GET /ensambles` · `/{id}` · `/renglones` · `/cohorte` · `/explosion`
 *     → **C, SI**
 *   - `GET /ensambles/{id}/tasa/propuesta` → **C, SI** (solo mide, no escribe)
 *   - `POST /ensambles` (Extracción) · `/generar` · `/resolver` · `/cohorte`
 *     (declarar y retirar) · `POST /ensambles/{id}/tasa` (publicar)
 *     → **solo C**
 */

import type {
  CohorteItemRespuesta,
  DecisionDeResolucionPeticion,
  EnsambleRespuesta,
  RenglonEnsamblePeticion,
  RenglonGeneradoRespuesta,
} from '@/api/generado/modelo';
import {
  AccionResolucion,
  EstadoRenglonGenerado,
  MotivoDescarte,
  ModoCantidad,
  OrigenCantidadEnsamble,
} from '@/api/generado/modelo';
import type { Rol } from '@/shell/navegacion';
import type { TonoBadge } from '@/lib/tonos';

/** ¿Este rol consulta ensambles? — leer es (C, SI), igual que el CPU de APU. */
export function puedeConsultarEnsambles(rol: Rol): boolean {
  return rol === 'control_obra' || rol === 'super_intendente';
}

/** ¿Este rol crea (Extracción) o genera/regenera? — solo Control de obra. */
export function puedeEscribirEnsambles(rol: Rol): boolean {
  return rol === 'control_obra';
}

const ETIQUETA_ORIGEN: Record<string, string> = {
  [OrigenCantidadEnsamble.heredada_concepto]: 'Heredada del concepto',
  [OrigenCantidadEnsamble.heredada_destajo]: 'Heredada de un destajo',
  [OrigenCantidadEnsamble.manual]: 'Manual',
};

/** Etiqueta de `origen` (skill §2: "heredar es mejor que capturar"). */
export function etiquetaOrigen(origen: string): string {
  return ETIQUETA_ORIGEN[origen] ?? origen;
}

export const OPCIONES_ORIGEN: readonly { readonly valor: string; readonly etiqueta: string }[] = [
  OrigenCantidadEnsamble.heredada_concepto,
  OrigenCantidadEnsamble.heredada_destajo,
  OrigenCantidadEnsamble.manual,
].map((valor) => ({ valor, etiqueta: etiquetaOrigen(valor) }));

const ETIQUETA_ESTADO: Record<string, string> = {
  [EstadoRenglonGenerado.nuevo]: 'Nuevo',
  [EstadoRenglonGenerado.actualizado]: 'Actualizado',
  [EstadoRenglonGenerado.desvinculado]: 'Editado a mano',
  [EstadoRenglonGenerado.conflicto]: 'Ya existía capturado',
  [EstadoRenglonGenerado.sobra]: 'Ya no está en la receta',
};

/** Etiqueta del estado de un renglón tras generar (skill §6). */
export function etiquetaEstadoRenglon(estado: string): string {
  return ETIQUETA_ESTADO[estado] ?? estado;
}

/**
 * Solo `nuevo` y `actualizado` se escriben sin preguntar; los otros tres
 * nunca se aplican solos y piden una decisión (skill §8, regla 11), así que
 * se pintan como alerta y no como éxito.
 */
export function tonoEstadoRenglon(estado: string): TonoBadge {
  if (estado === EstadoRenglonGenerado.nuevo || estado === EstadoRenglonGenerado.actualizado) {
    return 'ok';
  }
  return estado === EstadoRenglonGenerado.sobra ? 'warn' : 'danger';
}

const EXPLICACION_ESTADO: Record<string, string> = {
  [EstadoRenglonGenerado.desvinculado]:
    'Alguien editó esta partida a mano después de generarla: no se tocó. Compara lo que tiene hoy con lo que el ensamble pide ahora.',
  [EstadoRenglonGenerado.conflicto]:
    'Ya hay una partida capturada a mano para este concepto dentro de la instancia, que nunca generó este ensamble: no se sabe si es la misma cosa, así que no se tocó.',
  [EstadoRenglonGenerado.sobra]:
    'La partida existe pero el ensamble ya no incluye este concepto. Nada se borra solo: queda en el presupuesto hasta que decidas.',
};

/** Qué pasó y qué hay que hacer con un renglón pendiente (skill §6). */
export function explicacionEstado(estado: string): string {
  return EXPLICACION_ESTADO[estado] ?? '';
}

/**
 * Tasa y dispersión viajan siempre juntas (skill §5.7, regla 9): "un precio
 * paramétrico sin su dispersión es un número disfrazado de certeza". Si una
 * de las dos falta, no se muestra ninguna como dato firme.
 */
export function tasaPublicada(tasa: string | null | undefined, dispersion: string | null | undefined): boolean {
  return tasa != null && dispersion != null;
}

/**
 * El factor es cuántas veces entra el ensamble completo (skill §6): un número
 * positivo. Se valida solo para no pedirle al servidor una explosión que no
 * tiene sentido; el cálculo con él es del backend.
 */
export function factorValido(factor: string): boolean {
  const numero = Number(factor);
  return factor.trim() !== '' && Number.isFinite(numero) && numero > 0;
}

export interface FormularioRenglon {
  /** `'concepto'` o `'sub_ensamble'`: exactamente uno de los dos (skill §0). */
  readonly tipo: 'concepto' | 'sub_ensamble';
  readonly clave: string;
  readonly cantidad: string;
  readonly origen: string;
}

export const RENGLON_VACIO: FormularioRenglon = {
  tipo: 'concepto',
  clave: '',
  cantidad: '',
  origen: OrigenCantidadEnsamble.heredada_concepto,
};

/** Un renglón se puede enviar con clave y una cantidad positiva. */
export function renglonCompleto(renglon: FormularioRenglon): boolean {
  const cantidad = Number(renglon.cantidad);
  return renglon.clave.trim() !== '' && Number.isFinite(cantidad) && cantidad > 0;
}

/**
 * Del formulario al contrato. El orden es la posición en la lista; el backend
 * valida concepto XOR sub-ensamble y que la clave exista (§3.3), aquí solo se
 * arma el cuerpo.
 */
export function peticionRenglon(renglon: FormularioRenglon, orden: number): RenglonEnsamblePeticion {
  const clave = renglon.clave.trim();
  return {
    cantidad: renglon.cantidad,
    origen: renglon.origen as RenglonEnsamblePeticion['origen'],
    clave_concepto: renglon.tipo === 'concepto' ? clave : null,
    clave_sub_ensamble: renglon.tipo === 'sub_ensamble' ? clave : null,
    orden,
  };
}

// ── Resolver lo que Generación dejó pendiente ─────────────────────────────

/**
 * Lo que el usuario puede elegir para un renglón pendiente. `conservar` **no
 * viaja al servidor**: es no decidir nada, y el renglón sigue pendiente. Sirve
 * para que la pantalla distinga "lo vi y lo dejo así" de "todavía no lo miré".
 *
 * No existe una opción que saque algo del presupuesto: nada sale sin que el
 * usuario lo decida, y quitar una partida es otra operación en otra pantalla.
 */
export type Eleccion = 'usar_ensamble' | 'dejar_aparte' | 'conservar';

export interface OpcionDeDecision {
  readonly valor: Eleccion;
  readonly etiqueta: string;
  readonly ayuda: string;
}

const OPCION_USAR: OpcionDeDecision = {
  valor: 'usar_ensamble',
  etiqueta: 'Usar lo que pide el ensamble',
  ayuda: 'La partida queda con la cantidad y el precio de la receta de hoy.',
};
const OPCION_APARTE: OpcionDeDecision = {
  valor: 'dejar_aparte',
  etiqueta: 'Dejarla aparte',
  ayuda: 'Sale de esta instancia pero la partida queda tal cual en el presupuesto.',
};
const OPCION_CONSERVAR: OpcionDeDecision = {
  valor: 'conservar',
  etiqueta: 'Conservar como está',
  ayuda: 'No se hace nada ahora: sigue pendiente.',
};

/**
 * Las opciones que admite cada estado. Reflejan `acciones_permitidas` del
 * dominio, que es quien decide (y quien responde 409 si algo cambió): ofrecer
 * "usar el ensamble" en una sobra sería ofrecer algo que ya no existe en la
 * receta.
 */
export function opcionesDeDecision(estado: string): readonly OpcionDeDecision[] {
  switch (estado) {
    case EstadoRenglonGenerado.desvinculado:
      return [OPCION_USAR, OPCION_CONSERVAR];
    case EstadoRenglonGenerado.conflicto:
      return [OPCION_USAR, OPCION_APARTE, OPCION_CONSERVAR];
    case EstadoRenglonGenerado.sobra:
      return [OPCION_APARTE, OPCION_CONSERVAR];
    default:
      return [];
  }
}

/** Lo elegido, por clave de concepto. Lo que no está aquí no se miró todavía. */
export type Elecciones = Readonly<Record<string, Eleccion | undefined>>;

/**
 * Del conjunto de elecciones al cuerpo de `POST /ensambles/{id}/resolver`.
 *
 * Con `usar_ensamble` viaja `visto`: la cifra `actual` que el usuario tenía
 * delante. Es lo que permite al servidor negarse (409) si la partida cambió
 * mientras tanto, en vez de pisar una edición que nadie vio.
 */
export function peticionDecisiones(
  pendientes: readonly RenglonGeneradoRespuesta[],
  elecciones: Elecciones,
): DecisionDeResolucionPeticion[] {
  const decisiones: DecisionDeResolucionPeticion[] = [];
  for (const renglon of pendientes) {
    const eleccion = elecciones[renglon.clave_concepto];
    if (eleccion === 'dejar_aparte') {
      decisiones.push({
        clave_concepto: renglon.clave_concepto,
        accion: AccionResolucion.dejar_aparte,
      });
    } else if (eleccion === 'usar_ensamble' && renglon.existente != null) {
      decisiones.push({
        clave_concepto: renglon.clave_concepto,
        accion: AccionResolucion.usar_ensamble,
        visto: {
          cantidad: renglon.existente.actual.cantidad,
          precio_unitario: renglon.existente.actual.precio_unitario,
        },
      });
    }
  }
  return decisiones;
}

/** ¿Hay algo que mandar? `conservar` y lo no mirado no cuentan. */
export function hayDecisionesPorAplicar(
  pendientes: readonly RenglonGeneradoRespuesta[],
  elecciones: Elecciones,
): boolean {
  return peticionDecisiones(pendientes, elecciones).length > 0;
}

/** Cuántos renglones siguen sin ninguna elección (ni siquiera "conservar"). */
export function renglonesSinElegir(
  pendientes: readonly RenglonGeneradoRespuesta[],
  elecciones: Elecciones,
): number {
  return pendientes.filter((r) => elecciones[r.clave_concepto] === undefined).length;
}

const ETIQUETA_ACCION_APLICADA: Record<string, string> = {
  [AccionResolucion.usar_ensamble]: 'Se usó el ensamble: la partida quedó como pide la receta',
  [AccionResolucion.dejar_aparte]: 'Se dejó aparte: la partida sigue igual, fuera de la instancia',
};

/** Qué se hizo con un renglón, para el resumen tras aplicar. */
export function etiquetaAccionAplicada(accion: string): string {
  return ETIQUETA_ACCION_APLICADA[accion] ?? accion;
}

// ── Cohorte ───────────────────────────────────────────────────────────────

/** ¿Está este prototipo declarado en la cohorte del ensamble? */
export function estaEnLaCohorte(
  cohorte: readonly Pick<CohorteItemRespuesta, 'prototipo_id'>[],
  prototipoId: string,
): boolean {
  return cohorte.some((item) => item.prototipo_id === prototipoId);
}

export interface PrototipoOpcion {
  readonly id: string;
  readonly clave: string;
  readonly nombre: string;
}

export interface OpcionDePrototipo {
  readonly valor: string;
  readonly etiqueta: string;
  readonly dentro: boolean;
}

/**
 * Los prototipos de la lista de generación, los de la cohorte primero: es donde
 * el ensamble se usa. Los de fuera siguen disponibles, pero dicen que lo son,
 * porque elegirlos pide una confirmación.
 */
export function prototiposPorCohorte(
  prototipos: readonly PrototipoOpcion[],
  cohorte: readonly Pick<CohorteItemRespuesta, 'prototipo_id'>[],
): OpcionDePrototipo[] {
  const opciones = prototipos.map((p) => {
    const dentro = estaEnLaCohorte(cohorte, p.id);
    return {
      valor: p.id,
      etiqueta: `${p.clave} · ${p.nombre}${dentro ? '' : ' (fuera de la cohorte)'}`,
      dentro,
    };
  });
  return [...opciones.filter((o) => o.dentro), ...opciones.filter((o) => !o.dentro)];
}

/**
 * Generar o regenerar fuera de la cohorte es una extrapolación: el servidor la
 * rechaza (409) salvo que se confirme. La pantalla lo pide **antes** de enviar,
 * con una casilla explícita, para que el rechazo sea la excepción y no el
 * camino normal.
 */
export function requiereConfirmarExtrapolacion(
  cohorte: readonly Pick<CohorteItemRespuesta, 'prototipo_id'>[],
  prototipoId: string,
): boolean {
  return prototipoId !== '' && !estaEnLaCohorte(cohorte, prototipoId);
}

// ── Tasa con dispersión ───────────────────────────────────────────────────

/** Mínimo de prototipos para medir una dispersión: con uno solo es indefinida. */
export const MINIMO_DE_PROTOTIPOS = 2;

/** Lo que cuenta como evidencia si nadie dice otra cosa. */
export const MODOS_POR_DEFECTO: readonly ModoCantidad[] = [
  ModoCantidad.medida,
  ModoCantidad.cargada,
];

export interface OpcionDeModo {
  readonly valor: ModoCantidad;
  readonly etiqueta: string;
  readonly ayuda: string;
  /** Aceptarlo es una decisión a sabiendas: se pinta como advertencia. */
  readonly advertencia?: boolean;
}

/**
 * Los orígenes de cantidad que pueden ser evidencia. `heredada` y `estimada`
 * no aparecen: una cantidad que sale del mismo ensamble no puede validarlo (la
 * tasa se confirmaría a sí misma) y el servidor las rechaza.
 */
export const OPCIONES_MODO: readonly OpcionDeModo[] = [
  {
    valor: ModoCantidad.medida,
    etiqueta: 'Medida',
    ayuda: 'Salió de un plano o de un modelo.',
  },
  {
    valor: ModoCantidad.cargada,
    etiqueta: 'Cargada',
    ayuda: 'Viene de un presupuesto cargado desde una fuente externa.',
  },
  {
    valor: ModoCantidad.capturada,
    etiqueta: 'Capturada',
    ayuda:
      'Alguien la escribió a mano. Puede ser buena, pero nada la respalda: si la aceptas, queda escrito en la tasa.',
    advertencia: true,
  },
];

const ETIQUETA_MODO: Record<string, string> = Object.fromEntries(
  OPCIONES_MODO.map((o) => [o.valor, o.etiqueta]),
);

export function etiquetaModo(modo: string): string {
  return ETIQUETA_MODO[modo] ?? modo;
}

/** Los modos marcados, en el orden fijo de `OPCIONES_MODO` (no el de los clics). */
export function modosElegidos(marcados: ReadonlySet<string>): ModoCantidad[] {
  return OPCIONES_MODO.filter((o) => marcados.has(o.valor)).map((o) => o.valor);
}

const ETIQUETA_MOTIVO: Record<string, string> = {
  [MotivoDescarte.sin_presupuesto]: 'Sin presupuesto vigente',
  [MotivoDescarte.sin_divisor]: 'Sin divisor',
  [MotivoDescarte.faltan_conceptos]: 'Le faltan conceptos',
  [MotivoDescarte.cantidad_sin_evidencia]: 'Cantidades sin evidencia',
};

/** Por qué un prototipo de la cohorte no entró a la tasa. */
export function etiquetaMotivoDescarte(motivo: string): string {
  return ETIQUETA_MOTIVO[motivo] ?? motivo;
}

/**
 * La evidencia de una tasa ya publicada, en una línea: sobre cuántos
 * prototipos, cuáles y con qué cantidades. Sin tasa no hay evidencia que
 * describir (y no se inventa una).
 */
export function descripcionDeLaEvidencia(
  ensamble: Pick<EnsambleRespuesta, 'tasa' | 'dispersion' | 'tasa_n' | 'tasa_modos' | 'tasa_prototipos'>,
): string | null {
  if (!tasaPublicada(ensamble.tasa, ensamble.dispersion) || ensamble.tasa_n == null) return null;
  const prototipos = ensamble.tasa_prototipos ?? [];
  const modos = (ensamble.tasa_modos ?? []).map((m) => etiquetaModo(m).toLowerCase());
  const sobre = `Sobre ${ensamble.tasa_n} prototipo${ensamble.tasa_n === 1 ? '' : 's'}`;
  return [
    prototipos.length > 0 ? `${sobre} (${prototipos.join(', ')})` : sobre,
    modos.length > 0 ? `cantidades ${modos.join(', ')}` : null,
  ]
    .filter((parte): parte is string => parte !== null)
    .join(' · ');
}
