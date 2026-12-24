/**
 * Cómo se lee una desviación en la pantalla (§5.1, §3.6).
 *
 * El cálculo lo hace el dominio (`domain/presupuesto/rendimiento.py`) y viaja
 * en la respuesta. Aquí solo se decide cómo se ve: qué palabra, qué color y
 * cómo se escribe un porcentaje que puede no existir. También viven aquí las
 * herramientas de la lista: filtrar, ordenar, agrupar y exportar.
 */

import { aCsv } from '@/lib/csv';

const ETIQUETA_CLASIFICACION: Record<string, string> = {
  sobre_costo: 'Sobre costo',
  bajo_costo: 'Bajo costo',
  no_ejecutado: 'Sin ejecutar',
  sin_presupuesto: 'Extra',
  dentro_de_rango: 'En rango',
  sin_precio: 'Sin precio',
};

export function etiquetaClasificacion(clasificacion: string): string {
  return ETIQUETA_CLASIFICACION[clasificacion] ?? clasificacion;
}

/**
 * El tono de cada clasificación.
 *
 * `no_ejecutado` va en `warn` y no en `ok`, aunque el importe sea negativo:
 * gastar de menos porque el trabajo no se hizo **no es un ahorro**, y pintarlo
 * de verde invitaría a leerlo como uno.
 *
 * `sin_presupuesto` va en `info` y no en `danger`: un extra autorizado es
 * trabajo legítimo (§11.2), no un error — lo que hay que ver es cuánto suma.
 */
const TONO_CLASIFICACION: Record<string, string> = {
  sobre_costo: 'danger',
  bajo_costo: 'warn',
  no_ejecutado: 'warn',
  sin_presupuesto: 'info',
  dentro_de_rango: 'neutral',
  sin_precio: 'warn',
};

export function tonoClasificacion(clasificacion: string): string {
  return TONO_CLASIFICACION[clasificacion] ?? 'neutral';
}

/** ¿Merece que alguien la mire? Lo que no ha empezado no se desvía de nada. */
export function esRelevante(clasificacion: string): boolean {
  return clasificacion !== 'dentro_de_rango' && clasificacion !== 'no_ejecutado';
}

/**
 * El porcentaje, o por qué no hay.
 *
 * `null` no es «0 %»: es que no había presupuesto contra el cual comparar, y
 * escribir un cero ahí diría que el extra no se desvió de nada.
 */
export function textoPorcentaje(porcentaje: string | null | undefined): string {
  if (porcentaje === null || porcentaje === undefined) return 'sin base';
  const numero = Number(porcentaje);
  if (!Number.isFinite(numero)) return '—';
  const signo = numero > 0 ? '+' : '';
  return `${signo}${numero.toFixed(1)} %`;
}

/** Lo que las herramientas de la lista necesitan de cada obra. */
export interface FilaDeObra {
  readonly obra_clave: string;
  readonly proyecto_id: string;
  readonly proyecto_clave: string;
  readonly cluster_clave: string;
  readonly prototipo_clave?: string | null;
  readonly avance_pct: string;
  readonly tiene_presupuesto?: boolean;
  readonly presupuesto_version?: number | null;
  readonly monto_presupuestado: string;
  readonly monto_al_avance: string;
  readonly monto_ejecutado: string;
  readonly desviacion_importe: string;
  readonly desviacion_pct?: string | null;
  readonly clasificacion: string;
  readonly destajo_presupuestado?: string | null;
  readonly destajo_al_avance?: string | null;
  readonly destajo_validado?: string;
}

/** Sin presupuesto no hay de qué desviarse: se dice eso y no «Extra». */
export function estadoDeObra(fila: Pick<FilaDeObra, 'tiene_presupuesto' | 'clasificacion'>): {
  readonly etiqueta: string;
  readonly tono: string;
} {
  if (fila.tiene_presupuesto === false) return { etiqueta: 'Sin presupuesto', tono: 'neutral' };
  return {
    etiqueta: etiquetaClasificacion(fila.clasificacion),
    tono: tonoClasificacion(fila.clasificacion),
  };
}

const seDesvia = (fila: FilaDeObra) =>
  fila.tiene_presupuesto !== false && esRelevante(fila.clasificacion);

export function soloDesviadas<T extends FilaDeObra>(filas: readonly T[]): T[] {
  return filas.filter(seDesvia);
}

const sinAcentos = (texto: string) =>
  texto.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/** Cada palabra buscada tiene que estar en la clave, el proyecto, el cluster o el prototipo. */
export function filtrarObras<T extends FilaDeObra>(
  filas: readonly T[],
  { texto, proyectoId }: { readonly texto: string; readonly proyectoId: string },
): T[] {
  const palabras = sinAcentos(texto).split(/\s+/).filter(Boolean);
  return filas.filter((fila) => {
    if (proyectoId !== '' && fila.proyecto_id !== proyectoId) return false;
    const donde = sinAcentos(
      [fila.obra_clave, fila.proyecto_clave, fila.cluster_clave, fila.prototipo_clave ?? ''].join(' '),
    );
    return palabras.every((palabra) => donde.includes(palabra));
  });
}

export type OrdenDeObras = 'desviacion' | 'porcentaje' | 'clave' | 'avance' | 'presupuesto';

export const ORDENES: readonly { readonly valor: OrdenDeObras; readonly etiqueta: string }[] = [
  { valor: 'desviacion', etiqueta: 'Mayor desviación en dinero' },
  { valor: 'porcentaje', etiqueta: 'Mayor desviación en porcentaje' },
  { valor: 'avance', etiqueta: 'Mayor avance' },
  { valor: 'presupuesto', etiqueta: 'Mayor presupuesto' },
  { valor: 'clave', etiqueta: 'Clave de obra' },
];

export function ordenarObras<T extends FilaDeObra>(filas: readonly T[], orden: OrdenDeObras): T[] {
  // Lo que no tiene contra qué compararse va al final, no como si se desviara cero.
  const desviacion = (f: T) => (f.tiene_presupuesto === false ? -1 : Math.abs(Number(f.desviacion_importe)));
  const porcentaje = (f: T) => (f.desviacion_pct == null ? -1 : Math.abs(Number(f.desviacion_pct)));
  const valor: Record<Exclude<OrdenDeObras, 'clave'>, (f: T) => number> = {
    desviacion,
    porcentaje,
    avance: (f) => Number(f.avance_pct),
    presupuesto: (f) => Number(f.monto_presupuestado),
  };
  const porClave = (a: T, b: T) =>
    a.obra_clave.localeCompare(b.obra_clave, 'es', { numeric: true });
  if (orden === 'clave') return [...filas].sort(porClave);
  return [...filas].sort((a, b) => valor[orden](b) - valor[orden](a) || porClave(a, b));
}

/** Vacío, y no cero, cuando el dato no existe. */
const numero = (valor: string | null | undefined): number | null =>
  valor === null || valor === undefined ? null : Number(valor);

export function obrasACsv(filas: readonly FilaDeObra[]): string {
  return aCsv(
    [
      'Obra', 'Proyecto', 'Cluster', 'Prototipo', 'Versión del presupuesto', 'Avance (%)',
      'Presupuestado', 'Previsto a su avance', 'Ejecutado', 'Desviación', 'Desviación (%)', 'Estado',
      'Destajo presupuestado', 'Destajo previsto a su avance', 'Destajo validado',
    ],
    filas.map((f) => {
      const con = f.tiene_presupuesto !== false;
      return [
        f.obra_clave, f.proyecto_clave, f.cluster_clave, f.prototipo_clave, f.presupuesto_version,
        numero(f.avance_pct), con ? numero(f.monto_presupuestado) : null,
        con ? numero(f.monto_al_avance) : null, numero(f.monto_ejecutado),
        con ? numero(f.desviacion_importe) : null, numero(f.desviacion_pct), estadoDeObra(f).etiqueta,
        numero(f.destajo_presupuestado), numero(f.destajo_al_avance), numero(f.destajo_validado),
      ];
    }),
  );
}

/** Resumen de la cabecera de «Presupuesto de obras». */
export interface ResumenPresupuesto {
  readonly obras: number;
  readonly presupuestado: number;
  readonly alAvance: number;
  readonly ejecutado: number;
  readonly desviacion: number;
  readonly sobreCosto: number;
  readonly sinPresupuesto: number;
}

/**
 * Las obras sin presupuesto se cuentan pero no entran a la desviación: su gasto completo se leería
 * como sobrecosto.
 */
export function resumirPresupuesto(
  filas: readonly Pick<
    FilaDeObra,
    'tiene_presupuesto' | 'monto_presupuestado' | 'monto_al_avance' | 'monto_ejecutado' | 'desviacion_importe' | 'clasificacion'
  >[],
): ResumenPresupuesto {
  const con = filas.filter((f) => f.tiene_presupuesto !== false);
  const suma = (campo: 'monto_presupuestado' | 'monto_al_avance' | 'monto_ejecutado' | 'desviacion_importe') =>
    con.reduce((total, fila) => total + Number(fila[campo]), 0);
  return {
    obras: filas.length,
    presupuestado: suma('monto_presupuestado'),
    alAvance: suma('monto_al_avance'),
    ejecutado: suma('monto_ejecutado'),
    desviacion: suma('desviacion_importe'),
    sobreCosto: con.filter((f) => f.clasificacion === 'sobre_costo').length,
    sinPresupuesto: filas.length - con.length,
  };
}

/** Lo que las herramientas de partidas necesitan de cada una. */
export interface FilaDePartida {
  readonly id: string;
  readonly concepto_clave?: string | null;
  readonly concepto_descripcion?: string | null;
  readonly unidad_clave?: string | null;
  readonly cantidad: string;
  readonly precio_unitario: string;
  readonly importe: string;
  readonly nivel?: string | null;
  readonly nivel_orden?: number | null;
  readonly etapa?: string | null;
  readonly etapa_orden?: number | null;
}

export interface GrupoDePartidas<T> {
  readonly nivel: string;
  readonly etapa: string;
  readonly importe: number;
  readonly partidas: readonly T[];
}

/** Las partidas por nivel y etapa, en el orden de obra; lo que no tiene lugar va al final. */
export function agruparPartidas<T extends FilaDePartida>(partidas: readonly T[]): GrupoDePartidas<T>[] {
  const grupos = new Map<string, T[]>();
  const lugar = (p: T) => [p.nivel_orden ?? Infinity, p.etapa_orden ?? Infinity] as const;
  const enOrden = [...partidas].sort((a, b) => {
    const [na, ea] = lugar(a);
    const [nb, eb] = lugar(b);
    // `Infinity - Infinity` es NaN: se comparan en lugar de restarse.
    return na !== nb ? (na < nb ? -1 : 1) : ea !== eb ? (ea < eb ? -1 : 1) : 0;
  });
  for (const partida of enOrden) {
    const llave = JSON.stringify([partida.nivel ?? null, partida.etapa ?? null]);
    const grupo = grupos.get(llave);
    if (grupo) grupo.push(partida);
    else grupos.set(llave, [partida]);
  }
  return [...grupos.values()].map((lista) => ({
    nivel: lista[0]?.nivel ?? 'Sin nivel',
    etapa: lista[0]?.etapa ?? 'Sin etapa',
    importe: lista.reduce((total, p) => total + Number(p.importe), 0),
    partidas: lista,
  }));
}

export function filtrarPartidas<T extends FilaDePartida>(partidas: readonly T[], texto: string): T[] {
  const palabras = sinAcentos(texto).split(/\s+/).filter(Boolean);
  return partidas.filter((p) => {
    const donde = sinAcentos([p.concepto_clave, p.concepto_descripcion, p.nivel, p.etapa].filter(Boolean).join(' '));
    return palabras.every((palabra) => donde.includes(palabra));
  });
}

export function partidasACsv(partidas: readonly FilaDePartida[]): string {
  return aCsv(
    ['Nivel', 'Etapa', 'Clave', 'Concepto', 'Unidad', 'Cantidad', 'Precio unitario', 'Importe'],
    agruparPartidas(partidas).flatMap((grupo) =>
      grupo.partidas.map((p) => [
        grupo.nivel, grupo.etapa, p.concepto_clave, p.concepto_descripcion, p.unidad_clave,
        numero(p.cantidad), numero(p.precio_unitario), numero(p.importe),
      ]),
    ),
  );
}

const ETIQUETA_CAMBIO: Record<string, string> = {
  agregado: 'Agregado',
  quitado: 'Quitado',
  cantidad: 'Cambió la cantidad',
  precio: 'Cambió el precio',
  cantidad_y_precio: 'Cambió cantidad y precio',
};

export function etiquetaCambio(tipo: string): string {
  return ETIQUETA_CAMBIO[tipo] ?? tipo;
}
