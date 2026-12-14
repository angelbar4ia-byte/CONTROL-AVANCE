/**
 * Reglas de captura de avance en el móvil (§6).
 *
 * `src/lib/reglasAvance.ts` es un **puerto** de
 * `backend/src/obractrl/domain/avance/reglas.py`, y un puerto sin pruebas es
 * una copia que se va separando del original sin que nadie lo note. Los casos
 * de aquí son los mismos que los de `backend/tests/domain/test_avance.py`: si
 * uno cambia, el otro tiene que cambiar en el mismo PR.
 *
 * Que coincidan importa porque el móvil valida **antes** de escribir a SQLite
 * (§12.5). Si el teléfono fuera más permisivo, el residente capturaría un
 * número que el servidor rechaza al sincronizar, horas después y sin nadie
 * frente a la pantalla para corregirlo.
 */

import {
  aplicarCaptura,
  calcularAvance,
  ErrorDeCaptura,
  resolverEstatus,
  MENSAJE_SOLICITUD_DE_CAMBIO,
  UMBRAL_CASI_PCT,
  excedenteDe,
  validarEjecucion,
  validarProgramacion,
} from '@/lib/reglasAvance';

describe('validarProgramacion (D-660: sin tolerancia libre)', () => {
  it('acepta justo el techo', () => {
    expect(() => validarProgramacion(100, 100)).not.toThrow();
  });

  it('rechaza un milímetro por encima del techo', () => {
    expect(() => validarProgramacion(100.1, 100)).toThrow(ErrorDeCaptura);
  });

  it('el 120% de antes ya no cabe', () => {
    expect(() => validarProgramacion(120, 100)).toThrow(ErrorDeCaptura);
  });

  it('el rechazo manda a la solicitud de cambio', () => {
    try {
      validarProgramacion(101, 100);
      throw new Error('debió rechazar');
    } catch (e) {
      expect((e as ErrorDeCaptura).message).toContain(MENSAJE_SOLICITUD_DE_CAMBIO);
      expect((e as ErrorDeCaptura).message).toContain('Solicitud de cambio');
    }
  });

  it('señala el campo, no solo el mensaje', () => {
    // La UI usa `campo` para marcar el input; sin eso el residente recibe un
    // error genérico y no sabe cuál de los dos números corregir.
    try {
      validarProgramacion(-1, 100);
      throw new Error('debió rechazar');
    } catch (e) {
      expect((e as ErrorDeCaptura).campo).toBe('cant_programada');
    }
  });
});

describe('validarEjecucion (0066: registrar nunca se bloquea)', () => {
  it('permite ejecutar exactamente lo programado', () => {
    expect(() => validarEjecucion(50)).not.toThrow();
  });

  it('deja ejecutar más de lo programado: el excedente se comprueba aparte', () => {
    expect(() => validarEjecucion(51)).not.toThrow();
  });

  it('lo único imposible es ejecutar menos que nada', () => {
    expect(() => validarEjecucion(-1)).toThrow(ErrorDeCaptura);
  });
});

describe('excedenteDe', () => {
  it('es lo ejecutado por encima de lo programado que aún no se decidió', () => {
    expect(excedenteDe(80, 100)).toBe(0);
    expect(excedenteDe(100, 100)).toBe(0);
    expect(excedenteDe(120, 100)).toBe(20);
    expect(excedenteDe(120, 100, 20)).toBe(0);
    expect(excedenteDe(130, 100, 20)).toBe(10);
  });

  it('la captura lo reporta y el avance sigue topado en 100', () => {
    const r = aplicarCaptura({ cantBase: 100, cantProgramada: 100, cantEjecutada: 115 });
    expect(r.cantExcedente).toBe(15);
    expect(r.avancePct).toBe(100);
  });
});

describe('calcularAvance', () => {
  it('es sobre la base, no sobre lo programado', () => {
    // Con sobreprograma, medir contra lo programado escondería el exceso:
    // 120 sobre 100 de base es 100%, no 83%.
    expect(calcularAvance(50, 100)).toBe(50);
    expect(calcularAvance(120, 100)).toBe(100);
  });

  it('con base cero devuelve 0 en vez de dividir', () => {
    expect(calcularAvance(10, 0)).toBe(0);
  });
});

describe('resolverEstatus', () => {
  it('pasa a `casi` en el umbral, no después', () => {
    expect(resolverEstatus(UMBRAL_CASI_PCT, 'en_proceso')).toBe('casi');
    expect(resolverEstatus(89.99, 'en_proceso')).toBe('en_proceso');
  });

  it('nunca pisa un estatus de flujo', () => {
    // `pendiente_cierre` lo puso el workflow C; que el motor de avance lo
    // devolviera a `casi` desharía una solicitud de cierre en curso.
    expect(resolverEstatus(95, 'pendiente_cierre')).toBe('pendiente_cierre');
    expect(resolverEstatus(95, 'concluida')).toBe('concluida');
    expect(resolverEstatus(10, 'retrasada')).toBe('retrasada');
  });
});

describe('aplicarCaptura', () => {
  it('deriva porcentaje y estatus de una captura válida', () => {
    const resultado = aplicarCaptura({
      cantBase: 100,
      cantProgramada: 100,
      cantEjecutada: 95,
      estatusActual: 'en_proceso',
    });

    expect(resultado.avancePct).toBe(95);
    expect(resultado.estatus).toBe('casi');
  });

  it('valida antes de derivar: programar de más sigue siendo un error', () => {
    expect(() =>
      aplicarCaptura({ cantBase: 100, cantProgramada: 130, cantEjecutada: 10, techo: 100 }),
    ).toThrow(ErrorDeCaptura);
  });

  it('sin techo conocido (offline) no valida la programada contra la base: capturar avance no la toca', () => {
    // Una fila programada antes de D-660 (118 sobre 100) debe poder capturar
    // avance; el servidor y el CHECK de la base son la frontera.
    const r = aplicarCaptura({ cantBase: 100, cantProgramada: 118, cantEjecutada: 50 });
    expect(r.cantProgramada).toBe(118);
  });

  it('ejecutar de más ya no lo es: se registra y queda como excedente', () => {
    const r = aplicarCaptura({ cantBase: 100, cantProgramada: 100, cantEjecutada: 101 });
    expect(r.cantExcedente).toBe(1);
  });
});
