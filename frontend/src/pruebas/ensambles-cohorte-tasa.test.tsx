/**
 * Resolver pendientes, cohorte y tasa con dispersión
 * (`src/ensambles/reglas.ts`, `ReporteGeneracion.tsx`, `PropuestaDeTasa.tsx`;
 * skill `erp-parametrico` §5.7, §6, §8 reglas 9, 11 y 12).
 *
 * Como en `ensambles.test.tsx`, la frontera es: la web **muestra** lo que midió
 * y clasificó el backend y nunca lo recompone. No hay aquí ninguna prueba de
 * "media" ni de "desviación": la tasa y su dispersión llegan hechas.
 *
 * Lo que sí se fija son las reglas de producto:
 *   - nada sale del presupuesto sin que el usuario lo decida: no existe una
 *     acción de quitar, y "conservar" es no decidir (no viaja);
 *   - lo que el usuario vio viaja con la decisión, para que el servidor se
 *     niegue si la partida cambió;
 *   - una tasa nunca se pinta sin su dispersión ni sin saber sobre cuántos
 *     prototipos se midió;
 *   - heredada y estimada nunca son evidencia.
 */

import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type {
  PropuestaTasaRespuesta,
  RenglonGeneradoRespuesta,
  ReporteGeneracionRespuesta,
  ReporteResolucionRespuesta,
} from '@/api/generado/modelo';
import { PropuestaDeTasa } from '@/ensambles/PropuestaDeTasa';
import { ReporteGeneracion } from '@/ensambles/ReporteGeneracion';
import {
  MINIMO_DE_PROTOTIPOS,
  MODOS_POR_DEFECTO,
  OPCIONES_MODO,
  descripcionDeLaEvidencia,
  estaEnLaCohorte,
  etiquetaAccionAplicada,
  etiquetaModo,
  etiquetaMotivoDescarte,
  hayDecisionesPorAplicar,
  modosElegidos,
  opcionesDeDecision,
  peticionDecisiones,
  prototiposPorCohorte,
  renglonesSinElegir,
  requiereConfirmarExtrapolacion,
} from '@/ensambles/reglas';

const desvinculado: RenglonGeneradoRespuesta = {
  clave_concepto: 'MURO',
  estado: 'desvinculado',
  existente: {
    actual: { cantidad: '9.000000', precio_unitario: '100.0000' },
    snapshot: { cantidad: '4.000000', precio_unitario: '100.0000' },
  },
  receta: { cantidad: '4.000000', precio_unitario: '100.0000' },
};
const conflicto: RenglonGeneradoRespuesta = {
  clave_concepto: 'LOSA',
  estado: 'conflicto',
  existente: { actual: { cantidad: '3.000000', precio_unitario: '77.0000' } },
  receta: { cantidad: '1.000000', precio_unitario: '100.0000' },
};
const sobra: RenglonGeneradoRespuesta = {
  clave_concepto: 'PISO',
  estado: 'sobra',
  existente: {
    actual: { cantidad: '2.000000', precio_unitario: '100.0000' },
    snapshot: { cantidad: '2.000000', precio_unitario: '100.0000' },
  },
};

describe('qué se puede decidir en cada estado', () => {
  const valores = (estado: string) => opcionesDeDecision(estado).map((o) => o.valor);

  it('un renglón editado a mano: usar el ensamble o conservar', () => {
    expect(valores('desvinculado')).toEqual(['usar_ensamble', 'conservar']);
  });

  it('un conflicto admite las tres', () => {
    expect(valores('conflicto')).toEqual(['usar_ensamble', 'dejar_aparte', 'conservar']);
  });

  it('una sobra no ofrece usar el ensamble: ya no está en la receta', () => {
    expect(valores('sobra')).toEqual(['dejar_aparte', 'conservar']);
  });

  it('lo que se escribió solo no se decide', () => {
    expect(valores('nuevo')).toEqual([]);
    expect(valores('actualizado')).toEqual([]);
  });

  it('ninguna opción saca una partida del presupuesto', () => {
    const todas = ['desvinculado', 'conflicto', 'sobra'].flatMap(valores);
    expect(todas.some((v) => /quitar|borrar|eliminar/i.test(v))).toBe(false);
  });
});

describe('del conjunto de elecciones al cuerpo de resolver', () => {
  const pendientes = [desvinculado, conflicto, sobra];

  it('usar el ensamble lleva lo que el usuario vio', () => {
    const [decision] = peticionDecisiones(pendientes, { MURO: 'usar_ensamble' });
    expect(decision).toEqual({
      clave_concepto: 'MURO',
      accion: 'usar_ensamble',
      visto: { cantidad: '9.000000', precio_unitario: '100.0000' },
    });
  });

  it('dejar aparte no necesita lo visto', () => {
    const [decision] = peticionDecisiones(pendientes, { PISO: 'dejar_aparte' });
    expect(decision).toEqual({ clave_concepto: 'PISO', accion: 'dejar_aparte' });
  });

  it('conservar y lo no mirado no viajan: son no decidir', () => {
    expect(peticionDecisiones(pendientes, { MURO: 'conservar' })).toEqual([]);
    expect(peticionDecisiones(pendientes, {})).toEqual([]);
  });

  it('manda solo lo decidido, en el orden del reporte', () => {
    const decisiones = peticionDecisiones(pendientes, {
      PISO: 'dejar_aparte',
      MURO: 'usar_ensamble',
      LOSA: 'conservar',
    });
    expect(decisiones.map((d) => d.clave_concepto)).toEqual(['MURO', 'PISO']);
  });

  it('solo hay algo que aplicar si hay una decisión de verdad', () => {
    expect(hayDecisionesPorAplicar(pendientes, {})).toBe(false);
    expect(hayDecisionesPorAplicar(pendientes, { MURO: 'conservar' })).toBe(false);
    expect(hayDecisionesPorAplicar(pendientes, { MURO: 'usar_ensamble' })).toBe(true);
  });

  it('cuenta los renglones que ni siquiera se han mirado', () => {
    expect(renglonesSinElegir(pendientes, {})).toBe(3);
    expect(renglonesSinElegir(pendientes, { MURO: 'conservar', PISO: 'dejar_aparte' })).toBe(1);
  });

  it('cada acción aplicada se explica en palabras del usuario', () => {
    expect(etiquetaAccionAplicada('usar_ensamble')).toMatch(/pide la receta/);
    expect(etiquetaAccionAplicada('dejar_aparte')).toMatch(/sigue igual/);
    expect(etiquetaAccionAplicada('rara')).toBe('rara');
  });
});

function reporte(pendientes: RenglonGeneradoRespuesta[]): ReporteGeneracionRespuesta {
  return {
    prototipo_nodo_id: 'n1',
    nuevos: [],
    actualizados: [],
    pendientes,
    fuera_de_cohorte: false,
  };
}

describe('ReporteGeneracion con decisiones', () => {
  it('sin onDecidir es de solo lectura: no ofrece nada que decidir', () => {
    render(<ReporteGeneracion reporte={reporte([desvinculado])} />);
    expect(screen.queryAllByRole('radio')).toHaveLength(0);
  });

  it('cada tarjeta ofrece lo que su estado admite y elegir avisa, no escribe', () => {
    const onDecidir = vi.fn();
    render(
      <ReporteGeneracion
        reporte={reporte([desvinculado, sobra])}
        decisiones={{}}
        onDecidir={onDecidir}
      />,
    );

    const tarjetaMuro = screen.getByText('MURO').closest('.card') as HTMLElement;
    expect(within(tarjetaMuro).getAllByRole('radio')).toHaveLength(2);
    const tarjetaPiso = screen.getByText('PISO').closest('.card') as HTMLElement;
    expect(within(tarjetaPiso).getAllByRole('radio')).toHaveLength(2);
    expect(within(tarjetaPiso).queryByLabelText(/Usar lo que pide el ensamble/)).toBeNull();

    fireEvent.click(within(tarjetaMuro).getByLabelText(/Usar lo que pide el ensamble/));
    expect(onDecidir).toHaveBeenCalledWith('MURO', 'usar_ensamble');
  });

  it('marca lo elegido', () => {
    render(
      <ReporteGeneracion
        reporte={reporte([conflicto])}
        decisiones={{ LOSA: 'dejar_aparte' }}
        onDecidir={() => undefined}
      />,
    );
    expect(screen.getByLabelText(/Dejarla aparte/)).toBeChecked();
    expect(screen.getByLabelText(/Conservar como está/)).not.toBeChecked();
  });

  it('el resumen dice qué se aplicó y cuánto queda por decidir', () => {
    const resolucion: ReporteResolucionRespuesta = {
      prototipo_nodo_id: 'n1',
      aplicadas: [{ clave_concepto: 'MURO', accion: 'usar_ensamble' }],
      pendientes: [conflicto],
    };
    render(
      <ReporteGeneracion
        reporte={reporte([conflicto])}
        decisiones={{}}
        onDecidir={() => undefined}
        resolucion={resolucion}
      />,
    );

    const resumen = screen.getByTestId('resumen-resolucion');
    expect(resumen).toHaveTextContent('MURO');
    expect(resumen).toHaveTextContent(/pide la receta/);
    expect(resumen).toHaveTextContent('Quedan 1 por decidir: no se tocaron.');
  });

  it('cuando no queda nada lo dice', () => {
    render(
      <ReporteGeneracion
        reporte={reporte([])}
        resolucion={{
          prototipo_nodo_id: 'n1',
          aplicadas: [{ clave_concepto: 'PISO', accion: 'dejar_aparte' }],
          pendientes: [],
        }}
      />,
    );
    expect(screen.getByTestId('resumen-resolucion')).toHaveTextContent('No queda nada por decidir.');
  });
});

describe('cohorte (skill §5.7, error nº 10)', () => {
  const cohorte = [{ prototipo_id: 'p1' }, { prototipo_id: 'p2' }];

  it('sabe quién está declarado', () => {
    expect(estaEnLaCohorte(cohorte, 'p1')).toBe(true);
    expect(estaEnLaCohorte(cohorte, 'p3')).toBe(false);
    expect(estaEnLaCohorte([], 'p1')).toBe(false);
  });

  it('un prototipo de fuera pide confirmar la extrapolación; sin elegir, no', () => {
    expect(requiereConfirmarExtrapolacion(cohorte, 'p3')).toBe(true);
    expect(requiereConfirmarExtrapolacion(cohorte, 'p1')).toBe(false);
    expect(requiereConfirmarExtrapolacion(cohorte, '')).toBe(false);
  });

  it('los de la cohorte salen primero y los de fuera lo dicen', () => {
    const opciones = prototiposPorCohorte(
      [
        { id: 'p3', clave: 'CAS-3', nombre: 'Tres' },
        { id: 'p1', clave: 'CAS-1', nombre: 'Uno' },
        { id: 'p2', clave: 'CAS-2', nombre: 'Dos' },
      ],
      cohorte,
    );
    expect(opciones.map((o) => o.valor)).toEqual(['p1', 'p2', 'p3']);
    expect(opciones[0]?.etiqueta).toBe('CAS-1 · Uno');
    expect(opciones[2]?.etiqueta).toBe('CAS-3 · Tres (fuera de la cohorte)');
    expect(opciones.map((o) => o.dentro)).toEqual([true, true, false]);
  });
});

describe('qué cuenta como evidencia de la tasa (reglas 9 y 12)', () => {
  it('por defecto: medida y cargada', () => {
    expect([...MODOS_POR_DEFECTO]).toEqual(['medida', 'cargada']);
  });

  it('capturada se ofrece, pero como advertencia', () => {
    const capturada = OPCIONES_MODO.find((o) => o.valor === 'capturada');
    expect(capturada?.advertencia).toBe(true);
    expect(capturada?.ayuda).toMatch(/queda escrito en la tasa/);
    expect(OPCIONES_MODO.filter((o) => o.advertencia)).toHaveLength(1);
  });

  it('heredada y estimada no se ofrecen: serían circulares', () => {
    const ofrecidas = OPCIONES_MODO.map((o) => o.valor as string);
    expect(ofrecidas).not.toContain('heredada');
    expect(ofrecidas).not.toContain('estimada');
  });

  it('los modos elegidos salen siempre en el mismo orden', () => {
    expect(modosElegidos(new Set(['capturada', 'medida']))).toEqual(['medida', 'capturada']);
    expect(modosElegidos(new Set(['cargada', 'medida']))).toEqual(['medida', 'cargada']);
    expect(modosElegidos(new Set())).toEqual([]);
  });

  it('un modo desconocido no se descarta ni se inventa', () => {
    expect(modosElegidos(new Set(['inventado']))).toEqual([]);
    expect(etiquetaModo('inventado')).toBe('inventado');
    expect(etiquetaModo('medida')).toBe('Medida');
  });

  it('los motivos de descarte hablan el idioma del usuario', () => {
    expect(etiquetaMotivoDescarte('sin_presupuesto')).toBe('Sin presupuesto vigente');
    expect(etiquetaMotivoDescarte('cantidad_sin_evidencia')).toBe('Cantidades sin evidencia');
    expect(etiquetaMotivoDescarte('otro')).toBe('otro');
  });

  it('se necesitan al menos dos prototipos', () => {
    expect(MINIMO_DE_PROTOTIPOS).toBe(2);
  });
});

describe('la evidencia de una tasa publicada', () => {
  it('dice sobre cuántos prototipos, cuáles y con qué cantidades', () => {
    expect(
      descripcionDeLaEvidencia({
        tasa: '105.0000',
        dispersion: '4.76',
        tasa_n: 2,
        tasa_modos: ['cargada', 'medida'],
        tasa_prototipos: ['CAS-1', 'CAS-2'],
      }),
    ).toBe('Sobre 2 prototipos (CAS-1, CAS-2) · cantidades cargada, medida');
  });

  it('sin tasa publicada no inventa una evidencia', () => {
    expect(
      descripcionDeLaEvidencia({ tasa: null, dispersion: null, tasa_n: null, tasa_modos: [], tasa_prototipos: [] }),
    ).toBeNull();
  });

  it('una tasa sin dispersión tampoco se describe como firme', () => {
    expect(
      descripcionDeLaEvidencia({ tasa: '105', dispersion: null, tasa_n: 2, tasa_modos: [], tasa_prototipos: [] }),
    ).toBeNull();
  });
});

const propuesta = (parcial: Partial<PropuestaTasaRespuesta> = {}): PropuestaTasaRespuesta => ({
  calculada: { tasa: '105.0000', dispersion: '4.76', n: 2, prototipos: ['CAS-1', 'CAS-2'] },
  usadas: [
    { prototipo_clave: 'CAS-1', numerador: '1000.0000', divisor: '10.000000', razon: '100.0000', modos: ['medida'] },
    { prototipo_clave: 'CAS-2', numerador: '1100.0000', divisor: '10.000000', razon: '110.0000', modos: ['cargada'] },
  ],
  descartadas: [
    {
      prototipo_clave: 'CAS-3',
      motivo: 'cantidad_sin_evidencia',
      detalle: 'Sus cantidades son capturadas a mano.',
    },
  ],
  modos_aceptados: ['cargada', 'medida'],
  cohorte_declarada: 3,
  ...parcial,
});

describe('PropuestaDeTasa', () => {
  it('la tasa nunca va sin su dispersión ni sin saber sobre cuántos prototipos', () => {
    render(<PropuestaDeTasa propuesta={propuesta()} />);

    const kpis = screen.getByTestId('propuesta-tasa');
    const valorDe = (etiqueta: string) =>
      within(kpis)
        .getAllByText(etiqueta)
        .find((el) => el.classList.contains('kpi__label'))?.nextElementSibling;
    expect(valorDe('Tasa')).toHaveTextContent('105');
    expect(valorDe('Dispersión')).toHaveTextContent('4.76');
    expect(valorDe('Dispersión')?.nextElementSibling).toHaveTextContent('Sobre 2 prototipos');
  });

  it('lista a quienes entraron con el origen de sus cantidades', () => {
    render(<PropuestaDeTasa propuesta={propuesta()} />);
    const entraron = screen.getByRole('region', { name: 'Prototipos que entraron' });
    expect(within(entraron).getByText('CAS-1')).toBeInTheDocument();
    expect(within(entraron).getByText('CAS-2')).toBeInTheDocument();
    expect(within(entraron).getByText('Medida')).toBeInTheDocument();
    expect(within(entraron).getByText('Cargada')).toBeInTheDocument();
  });

  it('dice quién no entró y por qué, sin esconderlo', () => {
    render(<PropuestaDeTasa propuesta={propuesta()} />);
    const fuera = screen.getByRole('region', { name: 'Prototipos que no entraron' });
    const tarjeta = within(fuera).getByText('CAS-3').closest('.card') as HTMLElement;
    expect(tarjeta).toHaveAttribute('data-motivo', 'cantidad_sin_evidencia');
    expect(tarjeta).toHaveTextContent('Cantidades sin evidencia');
    expect(tarjeta).toHaveTextContent('capturadas a mano');
  });

  it('sin descartados no pinta la sección', () => {
    render(<PropuestaDeTasa propuesta={propuesta({ descartadas: [] })} />);
    expect(screen.queryByRole('region', { name: 'Prototipos que no entraron' })).toBeNull();
  });

  it('con menos de dos prototipos no pinta una tasa: dice qué falta', () => {
    render(
      <PropuestaDeTasa
        propuesta={propuesta({
          calculada: null,
          usadas: [
            { prototipo_clave: 'CAS-1', numerador: '1000', divisor: '10', razon: '100', modos: ['medida'] },
          ],
        })}
      />,
    );

    const aviso = screen.getByTestId('sin-tasa');
    expect(aviso).toHaveTextContent('Entraron 1 de 3 prototipos declarados');
    expect(aviso).toHaveTextContent('al menos 2');
    expect(aviso).toHaveTextContent(/indefinida/);
    // Ningún KPI de tasa ni de dispersión: no hay número que mostrar.
    expect(screen.queryByText('Dispersión')).toBeNull();
  });
});
