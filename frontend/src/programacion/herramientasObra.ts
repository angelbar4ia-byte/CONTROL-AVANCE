/**
 * Las herramientas del programa **de una obra** (§5.3, §11.2).
 *
 * Hay dos clases, como en el programa base (`vistaGantt.ts`):
 *
 *   - las que cambian la mirada —zoom, ajustar, filtros, exportar— no tocan nada;
 *   - las que cambian el programa —aplazar, término según la duración— **llenan el
 *     formulario** de la actividad y no guardan. Así pasan por el mismo camino que una
 *     captura a mano: el mismo permiso, el mismo recálculo y, si la actividad está
 *     asignada, la misma propuesta de reprogramación (P-4).
 *
 * Módulo puro (§12.11).
 */

import { aDia, aIso, ANCHO_SEMANA } from './escala';
import type { FilaGantt } from './filas';
import type { FormularioProgramacion } from './formulario';

/** Píxeles por semana de cada paso de zoom, del más lejano al más cercano. */
export const PASOS_ZOOM: readonly number[] = [14, 28, ANCHO_SEMANA, 112, 196];

/** `0` = ajustar: el programa entero en el ancho disponible. */
export const ZOOM_AJUSTADO = 0;

export function acercar(zoom: number): number {
  return PASOS_ZOOM.find((paso) => paso > zoom) ?? zoom;
}

export function alejar(zoom: number): number {
  return [...PASOS_ZOOM].reverse().find((paso) => paso < zoom) ?? zoom;
}

/** Día ISO de la semana (1 = lunes … 7 = domingo) de un día contado desde la época. */
function diaDeSemana(dia: number): number {
  return new Date(dia * 86_400_000).getUTCDay() || 7;
}

/**
 * La fecha `dias` días de trabajo después (o antes, si es negativo).
 *
 * Igual que `CalendarioLaboral` en el backend: si la fecha cae en un día que no se
 * trabaja, se cuenta desde el siguiente que sí.
 */
export function sumarDiasHabiles(
  iso: string,
  dias: number,
  habiles: readonly number[],
): string | null {
  let dia = aDia(iso);
  if (dia === null || habiles.length === 0) return null;
  while (!habiles.includes(diaDeSemana(dia))) dia += 1;
  const paso = dias < 0 ? -1 : 1;
  for (let faltan = Math.abs(Math.trunc(dias)); faltan > 0; ) {
    dia += paso;
    if (habiles.includes(diaDeSemana(dia))) faltan -= 1;
  }
  return aIso(dia);
}

/** Corre inicio y término los mismos días de trabajo. La que esté vacía sigue vacía. */
export function recorrerFormulario(
  formulario: FormularioProgramacion,
  dias: number,
  habiles: readonly number[],
): FormularioProgramacion {
  const mover = (iso: string) =>
    iso === '' ? '' : (sumarDiasHabiles(iso, dias, habiles) ?? iso);
  return {
    ...formulario,
    fechaInicio: mover(formulario.fechaInicio),
    fechaTermino: mover(formulario.fechaTermino),
  };
}

/**
 * El término que corresponde al inicio y a lo que ocupa la actividad, con la convención
 * del motor: el día siguiente al último trabajado (`fecha_termino = inicio + span`).
 * Devuelve el formulario igual si falta el inicio o los días no son positivos.
 */
export function terminoSegunDuracion(
  formulario: FormularioProgramacion,
  spanDias: number,
  habiles: readonly number[],
): FormularioProgramacion {
  if (formulario.fechaInicio === '' || !(spanDias > 0)) return formulario;
  const termino = sumarDiasHabiles(formulario.fechaInicio, spanDias, habiles);
  return termino === null ? formulario : { ...formulario, fechaTermino: termino };
}

const ENCABEZADO_CSV = [
  'Actividad',
  'Frente',
  'Inicio',
  'Término',
  'Duración (días)',
  'Avance (%)',
  'Holgura (días)',
  'Atraso (días)',
  'Ruta crítica',
  'Bloqueada',
  'Predecesoras',
];

/** Una celda de CSV. Lo que Excel leería como fórmula se neutraliza con un apóstrofo. */
function celda(valor: string | number | null): string {
  if (valor === null) return '';
  if (typeof valor === 'number') return String(valor);
  const texto = /^[=+\-@\t\r]/.test(valor) ? `'${valor}` : valor;
  return /[",\n\r]/.test(texto) ? `"${texto.replace(/"/g, '""')}"` : texto;
}

/** El programa como CSV, con las predecesoras por nombre y no por id. */
export function programaACsv(
  filas: readonly FilaGantt[],
  todas: readonly FilaGantt[],
  nombreDeFrente: (frenteId: string | null) => string,
): string {
  const nombres = new Map(todas.map((fila) => [fila.actividadId, fila.descripcion]));
  const renglones = filas.map((fila) =>
    [
      fila.descripcion,
      nombreDeFrente(fila.frenteId),
      fila.inicio,
      fila.fin,
      fila.duracionDias,
      fila.avancePct,
      fila.holguraDias,
      fila.desfaseDias,
      fila.esCritica ? 'Sí' : 'No',
      fila.bloqueada ? 'Sí' : 'No',
      fila.dependencias
        .map((d) => {
          const lag = d.lag_dias ?? 0;
          const retraso = lag === 0 ? '' : ` ${lag > 0 ? '+' : ''}${lag} d`;
          return `${nombres.get(d.ref) ?? d.ref} (${d.tipo ?? 'FS'}${retraso})`;
        })
        .join('; '),
    ]
      .map(celda)
      .join(','),
  );
  // El BOM es para que Excel lea los acentos.
  return `\uFEFF${[ENCABEZADO_CSV.join(','), ...renglones].join('\r\n')}\r\n`;
}
