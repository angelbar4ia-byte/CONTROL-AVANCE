/**
 * Precio por m² de la obra (S5, D-535): reglas puras de la pantalla.
 *
 * Es lo que el cliente paga por cada m² de una ampliación, **con IVA**. Con él se cotiza de
 * **referencia** una ampliación pedida por el cliente; no cobra ni factura. Manda el pactado de la
 * obra; sin él, el configurable de la organización; sin él, el de lista. La frontera real es el
 * servidor: aquí solo se evita mostrar un botón que daría 403.
 */

import type { Rol } from '@/shell/navegacion';

export const ROLES_QUE_FIJAN_PRECIO_M2: readonly Rol[] = ['control_obra', 'costos'];

export function puedeFijarPrecioM2(rol: Rol): boolean {
  return ROLES_QUE_FIJAN_PRECIO_M2.includes(rol);
}

/** El valor de toda la organización (`cotizacion_precio_m2`) lo ven y fijan los mismos roles que fijan el de la obra. */
export function puedeFijarPrecioM2DeLaOrganizacion(rol: Rol): boolean {
  return ROLES_QUE_FIJAN_PRECIO_M2.includes(rol);
}

/**
 * Quién fijó el precio pactado, para la línea «quién y cuándo». Usa el nombre que da el servidor; si no se pudo
 * resolver (la persona ya no existe o no se ve), cae al respaldo genérico.
 */
export function quienFijoElPrecio(
  fijadoPor: string | null | undefined,
  fijadoPorNombre: string | null | undefined,
  usuarioId: string,
): string {
  if (fijadoPor == null) return 'Lo fijó alguien';
  if (fijadoPor === usuarioId) return 'Lo fijaste tú';
  const nombre = fijadoPorNombre?.trim();
  return nombre ? `Lo fijó ${nombre}` : 'Lo fijó otra persona de Control o Costos';
}

export const ETIQUETA_DE_ROL_EN_PRECIO_M2: Partial<Record<Rol, string>> = {
  costos: 'Costos',
  control_obra: 'Control de obra',
  super_intendente: 'Super intendente',
  supervisor: 'Supervisor',
};

export type OrigenPrecioM2 = 'pactado' | 'organizacion' | 'lista';

export const ETIQUETA_DE_ORIGEN: Record<OrigenPrecioM2, string> = {
  pactado: 'Pactado de la obra',
  organizacion: 'Configuración de la organización',
  lista: 'Valor por defecto',
};

export const EXPLICACION_DE_ORIGEN: Record<OrigenPrecioM2, string> = {
  pactado: 'Se pactó para esta obra y manda sobre cualquier otro precio.',
  organizacion:
    'Esta obra no tiene precio pactado: se usa el que la organización tiene configurado para todas sus obras.',
  lista:
    'Esta obra no tiene precio pactado y la organización no configuró uno: se usa el valor por defecto de ObraCtrl.',
};

/** Una obra sin precio pactado cotiza con otro: ahí conviene enlazar a esta pantalla. */
export function faltaPrecioPactado(origen: string | null | undefined): boolean {
  return origen !== undefined && origen !== null && origen !== 'pactado';
}

export function direccionDelPrecioM2(obraId: string): string {
  return `/precio-m2?${new URLSearchParams({ obra: obraId }).toString()}`;
}

/**
 * Lee lo que se escribió como pesos por m². Acepta `$`, comas y espacios («$15,000.50»); devuelve
 * `null` si no es un número mayor que cero o si trae más de dos decimales.
 */
export function leerPrecio(texto: string): number | null {
  const limpio = texto.replace(/[\s$,]/g, '');
  if (!/^\d+(\.\d{1,2})?$/.test(limpio)) return null;
  const n = Number(limpio);
  return Number.isFinite(n) && n > 0 ? n : null;
}

/** Para mandar al servidor: dos decimales exactos, sin separadores. */
export function precioParaEnviar(valor: number): string {
  return valor.toFixed(2);
}

/** Lo que dice el campo cuando está mal escrito (vacío = sin error, aún no se escribe nada). */
export function errorDelPrecio(texto: string): string | null {
  if (texto.trim() === '') return null;
  return leerPrecio(texto) === null
    ? 'Escribe un importe mayor que cero, con máximo dos decimales (por ejemplo 15,000 o 15,000.50).'
    : null;
}

/** Lee metros cuadrados (mayor que cero, máximo dos decimales). */
export function leerMetros(texto: string): number | null {
  const limpio = texto.replace(/[\s,]/g, '');
  if (!/^\d+(\.\d{1,2})?$/.test(limpio)) return null;
  const n = Number(limpio);
  return Number.isFinite(n) && n > 0 ? n : null;
}

/** Cotización de referencia de una ampliación de `m2` metros cuadrados, redondeada a centavos. */
export function cotizacionDeEjemplo(m2: number, precioM2: number): number {
  return Math.round(m2 * precioM2 * 100) / 100;
}

/** Fecha y hora local: `21 dic 26, 14:05`. */
export function fmtFechaHora(valor: string | null | undefined): string {
  if (!valor) return '—';
  const d = new Date(valor);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString('es-MX', { dateStyle: 'medium', timeStyle: 'short' });
}
