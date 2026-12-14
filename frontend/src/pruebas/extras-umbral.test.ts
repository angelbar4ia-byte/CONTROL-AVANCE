/**
 * El techo desde la pantalla del residente (§6, §11.3, D-660).
 *
 * Estas funciones **no deciden**: la decisión es del servidor y del CHECK
 * `ck_actividad_programada_vs_base`. Aquí solo se avisa mientras el residente
 * mira su obra, para que no descubra el día que necesita la cantidad que hay que
 * pedirla — porque para entonces hay gente parada esperando una autorización.
 *
 * Lo que fijan:
 *
 *  1. **No hay tolerancia libre**: el techo es el proyecto (`cant_base`).
 *  2. **Una cantidad ya autorizada manda sobre el proyecto.** Control firmó una
 *     cantidad concreta.
 *  3. **Lo ya programado de más antes de D-660 se respeta** (`cant_programada_respetada`)
 *     y se marca para regularizar con una solicitud.
 *  4. **Sin margen no es un error**, es la señal de que hay que pedir. Un error
 *     lo corrige el residente solo; esto necesita a Control.
 */

import { describe, expect, it } from 'vitest';

import type { ActividadRespuesta } from '@/api/generado/modelo';
import { margenDe, programadaSobreElProyecto, sinMargen, techoDe } from '@/extras/reglas';

function actividad(sobre: Partial<ActividadRespuesta> = {}): ActividadRespuesta {
  return {
    id: 'act-1',
    obra_id: 'obra-1',
    descripcion: 'Muro de tabique',
    cant_base: '100',
    cant_programada: '100',
    cant_ejecutada: '0',
    tolerancia_pct: '0',
    avance_pct: '0',
    estatus: 'en_proceso',
    bloqueada: false,
    extra: false,
    es_critica: false,
    duracion_dias: '1',
    modo_pago: 'destajo',
    precio_unitario: '0',
    precio_destajo: '150',
    ...sobre,
  } as ActividadRespuesta;
}

describe('el techo', () => {
  it('es el proyecto: ya no hay veinte por ciento de margen', () => {
    expect(techoDe(actividad())).toBe(100);
  });

  it('ignora lo que traiga tolerancia_pct: está retirada', () => {
    expect(techoDe(actividad({ tolerancia_pct: '20' }))).toBe(100);
    expect(techoDe(actividad({ tolerancia_pct: undefined }))).toBe(100);
  });

  it('una cantidad autorizada manda sobre el proyecto', () => {
    // Control firmó "súbele a 300".
    expect(techoDe(actividad({ cant_autorizada: '300' }))).toBe(300);
  });

  it('lo programado antes de D-660 se respeta como techo', () => {
    expect(techoDe(actividad({ cant_programada: '118', cant_programada_respetada: '118' }))).toBe(118);
  });

  it('lo respetado no baja una autorización mayor', () => {
    expect(
      techoDe(actividad({ cant_autorizada: '150', cant_programada: '118', cant_programada_respetada: '118' })),
    ).toBe(150);
  });
});

describe('el margen', () => {
  it('sin nada programado de más, el margen es lo que falta para el techo', () => {
    expect(margenDe(actividad({ cant_programada: '60' }))).toBe(40);
    expect(margenDe(actividad({ cant_programada: '100' }))).toBe(0);
  });

  it('nunca es negativo', () => {
    // Una actividad autorizada y luego reducida podría quedar por encima; un
    // margen negativo se leería como "te sobran -5", que no dice nada.
    expect(margenDe(actividad({ cant_programada: '150', cant_autorizada: '120' }))).toBe(0);
  });

  it('agotado es la señal de que hay que pedir, no un error', () => {
    expect(sinMargen(actividad({ cant_programada: '100' }))).toBe(true);
    expect(sinMargen(actividad({ cant_programada: '99' }))).toBe(false);
  });

  it('una autorización devuelve margen', () => {
    expect(margenDe(actividad({ cant_programada: '100', cant_autorizada: '130' }))).toBe(30);
  });
});

describe('lo programado por encima del proyecto', () => {
  it('se marca para regularizar con una solicitud', () => {
    expect(programadaSobreElProyecto(actividad({ cant_programada: '118', cant_programada_respetada: '118' }))).toBe(true);
  });

  it('no se marca si cabe en el proyecto o en lo autorizado', () => {
    expect(programadaSobreElProyecto(actividad({ cant_programada: '100' }))).toBe(false);
    expect(programadaSobreElProyecto(actividad({ cant_programada: '118', cant_autorizada: '130' }))).toBe(false);
  });
});
