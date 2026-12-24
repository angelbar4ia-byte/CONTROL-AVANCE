/**
 * Cómo se lee una desviación en la pantalla — `src/presupuesto/reglas.ts`
 * (§5.1, §3.6).
 *
 * El cálculo lo hace el dominio y viaja en la respuesta. Lo que se fija aquí es
 * cómo se **presenta**, y hay dos decisiones que importan más de lo que
 * parecen: que gastar de menos porque el trabajo no se hizo no se pinte de
 * verde, y que un porcentaje ausente no se escriba como cero.
 */

import { describe, expect, it } from 'vitest';

import {
  agruparPartidas,
  esRelevante,
  estadoDeObra,
  etiquetaClasificacion,
  filtrarObras,
  obrasACsv,
  ordenarObras,
  partidasACsv,
  resumirPresupuesto,
  soloDesviadas,
  textoPorcentaje,
  tonoClasificacion,
  type FilaDeObra,
  type FilaDePartida,
} from '@/presupuesto/reglas';

describe('cómo se ve cada clasificación', () => {
  it('todas tienen etiqueta legible', () => {
    for (const clasificacion of [
      'sobre_costo',
      'bajo_costo',
      'no_ejecutado',
      'sin_presupuesto',
      'dentro_de_rango',
      'sin_precio',
    ]) {
      expect(etiquetaClasificacion(clasificacion)).not.toContain('_');
    }
  });

  it('sin ejecutar NO se pinta de verde', () => {
    // El importe es negativo, pero gastar de menos porque el trabajo no se hizo
    // no es un ahorro: pintarlo de verde invitaría a leerlo como uno.
    expect(tonoClasificacion('no_ejecutado')).toBe('warn');
    expect(tonoClasificacion('no_ejecutado')).not.toBe('ok');
  });

  it('un extra autorizado no es un error', () => {
    // Es trabajo legítimo (§11.2). Lo que hay que ver es cuánto suma, no que
    // exista.
    expect(tonoClasificacion('sin_presupuesto')).toBe('info');
    expect(tonoClasificacion('sin_presupuesto')).not.toBe('danger');
  });

  it('el sobre costo sí destaca', () => {
    expect(tonoClasificacion('sobre_costo')).toBe('danger');
  });

  it('una clasificación desconocida no rompe la fila', () => {
    expect(etiquetaClasificacion('inventada')).toBe('inventada');
    expect(tonoClasificacion('inventada')).toBe('neutral');
  });

  it('ni «en rango» ni lo que no ha empezado son una desviación', () => {
    expect(esRelevante('dentro_de_rango')).toBe(false);
    expect(esRelevante('no_ejecutado')).toBe(false);
    expect(esRelevante('sobre_costo')).toBe(true);
    expect(esRelevante('sin_precio')).toBe(true);
    expect(esRelevante('sin_presupuesto')).toBe(true);
  });
});

describe('el porcentaje que puede no existir', () => {
  it('sin base no es cero por ciento', () => {
    // `null` significa que no había presupuesto contra el cual comparar.
    // Escribir «0 %» diría que el extra no se desvió de nada.
    expect(textoPorcentaje(null)).toBe('sin base');
    expect(textoPorcentaje(undefined)).toBe('sin base');
  });

  it('lleva signo cuando se pasó', () => {
    expect(textoPorcentaje('30')).toBe('+30.0 %');
    expect(textoPorcentaje('-12.5')).toBe('-12.5 %');
  });

  it('un valor no numérico no imprime NaN', () => {
    expect(textoPorcentaje('sin sentido')).toBe('—');
  });
});

const obra = (datos: Partial<FilaDeObra>): FilaDeObra => ({
  obra_clave: 'OBRA-1',
  proyecto_id: 'p1',
  proyecto_clave: 'NORTE',
  cluster_clave: 'C1',
  prototipo_clave: 'ZAFIRO',
  avance_pct: '50',
  tiene_presupuesto: true,
  presupuesto_version: 1,
  monto_presupuestado: '100000',
  monto_al_avance: '50000',
  monto_ejecutado: '50000',
  desviacion_importe: '0',
  desviacion_pct: '0',
  clasificacion: 'dentro_de_rango',
  destajo_presupuestado: null,
  destajo_al_avance: null,
  destajo_validado: '0',
  ...datos,
});

const cara = obra({
  obra_clave: 'OBRA-10', monto_ejecutado: '60000', desviacion_importe: '10000', desviacion_pct: '20',
  clasificacion: 'sobre_costo',
});
const barata = obra({
  obra_clave: 'OBRA-2', proyecto_id: 'p2', proyecto_clave: 'Río', monto_ejecutado: '20000',
  desviacion_importe: '-30000', desviacion_pct: '-60', clasificacion: 'bajo_costo',
});
const sinPresupuesto = obra({
  obra_clave: 'URBA-1', tiene_presupuesto: false, presupuesto_version: null, prototipo_clave: null,
  monto_presupuestado: '0', monto_al_avance: '0', monto_ejecutado: '70000', desviacion_importe: '70000',
  desviacion_pct: null, clasificacion: 'sin_presupuesto',
});
const claves = (filas: readonly FilaDeObra[]) => filas.map((f) => f.obra_clave);

describe('resumen de la cabecera', () => {
  it('lo que no tiene presupuesto se cuenta, pero no se lee como sobrecosto', () => {
    const resumen = resumirPresupuesto([cara, barata, sinPresupuesto]);
    expect(resumen.obras).toBe(3);
    expect(resumen.presupuestado).toBe(200000);
    expect(resumen.alAvance).toBe(100000);
    expect(resumen.ejecutado).toBe(80000);
    expect(resumen.desviacion).toBe(-20000);
    expect(resumen.sobreCosto).toBe(1);
    expect(resumen.sinPresupuesto).toBe(1);
  });

  it('sin obras, todo en cero', () => {
    expect(resumirPresupuesto([])).toMatchObject({ obras: 0, desviacion: 0 });
  });
});

describe('herramientas de la lista', () => {
  const todas = [obra({}), cara, barata, sinPresupuesto];

  it('sin presupuesto lo dice y no aparece como «Extra» ni como desviada', () => {
    expect(estadoDeObra(sinPresupuesto).etiqueta).toBe('Sin presupuesto');
    expect(claves(soloDesviadas(todas))).toEqual(['OBRA-10', 'OBRA-2']);
  });

  it('busca por varias palabras y sin acentos, y acota por proyecto', () => {
    expect(claves(filtrarObras(todas, { texto: 'zafiro rio', proyectoId: '' }))).toEqual(['OBRA-2']);
    expect(claves(filtrarObras(todas, { texto: '', proyectoId: 'p2' }))).toEqual(['OBRA-2']);
  });

  it('ordena por desviación con lo que no se puede comparar al final', () => {
    expect(claves(ordenarObras(todas, 'desviacion'))).toEqual(['OBRA-2', 'OBRA-10', 'OBRA-1', 'URBA-1']);
    expect(claves(ordenarObras(todas, 'porcentaje')).at(-1)).toBe('URBA-1');
  });

  it('por clave usa el número: la 2 va antes que la 10', () => {
    expect(claves(ordenarObras(todas, 'clave'))).toEqual(['OBRA-1', 'OBRA-2', 'OBRA-10', 'URBA-1']);
  });

  it('exporta vacío, y no cero, lo que no existe', () => {
    const [, renglon] = obrasACsv([sinPresupuesto]).split('\r\n');
    expect(renglon).toBe('URBA-1,NORTE,C1,,,50,,,70000,,,Sin presupuesto,,,0');
  });
});

describe('partidas por nivel y etapa', () => {
  const partida = (id: string, datos: Partial<FilaDePartida>): FilaDePartida => ({
    id, concepto_clave: id, concepto_descripcion: `Concepto ${id}`, unidad_clave: 'm2', cantidad: '2',
    precio_unitario: '50', importe: '100', nivel: null, nivel_orden: null, etapa: null, etapa_orden: null,
    ...datos,
  });
  const partidas = [
    partida('sin-lugar', {}),
    partida('alta', { nivel: 'Planta alta', nivel_orden: 2, etapa: 'Muros', etapa_orden: 1 }),
    partida('baja-1', { nivel: 'Planta baja', nivel_orden: 1, etapa: 'Muros', etapa_orden: 1 }),
    partida('baja-2', { nivel: 'Planta baja', nivel_orden: 1, etapa: 'Muros', etapa_orden: 1 }),
  ];

  it('en el orden de obra, con su subtotal, y lo que no tiene lugar al final', () => {
    const grupos = agruparPartidas(partidas);
    expect(grupos.map((g) => [g.nivel, g.etapa, g.importe])).toEqual([
      ['Planta baja', 'Muros', 200],
      ['Planta alta', 'Muros', 100],
      ['Sin nivel', 'Sin etapa', 100],
    ]);
  });

  it('exporta en ese mismo orden', () => {
    const renglones = partidasACsv(partidas).trim().split('\r\n');
    expect(renglones[1]).toBe('Planta baja,Muros,baja-1,Concepto baja-1,m2,2,50,100');
    expect(renglones).toHaveLength(5);
  });
});
