import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Artefacto, ArtefactoColocado, LineaDelColocado } from '@/api/generado/modelo';
import { porGrupo } from '@/cuantificador/artefactos/instalaciones';
import { LoQueCuentaLaLinea, SubidaDelTramo } from '@/cuantificador/artefactos/LineaDelTramo';
import { marcasDeArtefactos, trazosDeLineas, vaAlLado } from '@/cuantificador/artefactos/marcas';
import { resumirAvisos } from '@/cuantificador/artefactos/propuestas';
import { BORRADOR_VACIO, type Borrador, faltaParaGuardar, peticionDe } from '@/cuantificador/artefactos/reglas';
import { transformacionDeVista } from '@/cuantificador/vista';

afterEach(cleanup);

const borrador = (cubre: string): Borrador => ({
  ...BORRADOR_VACIO,
  nombre: 'Agua fría',
  forma: 'linea',
  elementos: [
    {
      uid: 'u1', llave: 'u1', nombre: 'Línea', regla: 'por_largo', cantidad: '1', cada_m: '', con_extremos: false, lugar: 'su_nivel', va: true, tipos: null,
      servicio: 'hidraulica', lados: null, recibe_recorridos: true,
      conceptos: [{ concepto_id: 'c1', clave: 'IHD-02002', descripcion: '', unidad: 'pza', etiqueta: null, cubre_m: cubre }],
    },
  ],
});

describe('el editor de una línea que cuenta una', () => {
  it('pide los metros que cubre cada equivalente', () => {
    expect(faltaParaGuardar(borrador(''))).toBe('Falta cuántos metros cubre IHD-02002 en «Línea».');
    expect(faltaParaGuardar(borrador('27'))).toBeNull();
  });

  it('manda los metros y si los recorridos llegan a ella; las demás reglas no', () => {
    const [e] = peticionDe(borrador('27')).elementos!;
    expect(e).toMatchObject({ regla: 'por_largo', recibe_recorridos: true, conceptos: [{ concepto_id: 'c1', cubre_m: '27' }] });
    const otro = borrador('27');
    const [p] = peticionDe({ ...otro, elementos: otro.elementos.map((x) => ({ ...x, regla: 'por_metro' as const })) }).elementos!;
    expect(p).not.toHaveProperty('recibe_recorridos');
    expect(p!.conceptos[0]).not.toHaveProperty('cubre_m');
  });
});

describe('la paleta', () => {
  it('pone las líneas principales al final, aparte de los muebles', () => {
    const a = (nombre: string, forma: string, familia: string) => ({ nombre, forma, familia }) as unknown as Artefacto;
    const grupos = porGrupo([a('Agua fría', 'linea', 'Líneas principales'), a('Tanque', 'punto', 'Gas'), a('Guarnición', 'linea', 'Exterior')]);
    expect(grupos.map((g) => [g.grupo, g.muebles.map((m) => m.nombre)])).toEqual([['Gas', ['Tanque']], ['Líneas principales', ['Agua fría']]]);
  });
});

const tramo = (id: string, extra: Partial<ArtefactoColocado> = {}): ArtefactoColocado =>
  ({
    id, trazo_id: `t-${id}`, en_trazo: `t-${id}`, vano_id: null, raiz_id: 'af', tipo: null, nombre: 'Agua fría', simbolo: 'AF', giro_grados: 0,
    lineas: [{ largo_m: 41.25 } as LineaDelColocado], ...extra,
  }) as ArtefactoColocado;
const linea = (id: string, hasta: number) => ({ id: `t-${id}`, geometry: { type: 'LineString', coordinates: [[0, 0], [hasta, 0]] } });

describe('en el plano', () => {
  it('cada línea lleva una sola etiqueta, en su tramo más largo, con el largo de toda ella', () => {
    const marcas = marcasDeArtefactos([tramo('corto'), tramo('largo')], [linea('corto', 3), linea('largo', 10)], []);
    expect(marcas.map((m) => [m.texto, m.punto])).toEqual([['AF · 41.3 m', [5, 0]]]);
  });

  it('en un tramo que se ve vertical la etiqueta va a un lado, también si lo vertical lo pone el giro de la hoja', () => {
    const [marca] = marcasDeArtefactos([tramo('a')], [linea('a', 10)], []);
    const vista = (rotacionGrados: 0 | 90) => transformacionDeVista({ rotacionGrados, volteoH: false, volteoV: false }).anguloEnPantalla;
    expect(marca!.eje).toEqual([[0, 0], [10, 0]]);
    expect(vaAlLado(marca!.eje, vista(0))).toBe(false);
    expect(vaAlLado(marca!.eje, vista(90))).toBe(true);
    expect(vaAlLado([[0, 0], [1, 8]], vista(0))).toBe(true);
    expect(vaAlLado(undefined, vista(0))).toBe(false);
  });

  it('el color sale del símbolo; con otro símbolo queda el neutro', () => {
    const clases = trazosDeLineas([tramo('a'), tramo('b', { simbolo: 'AC' }), tramo('c', { simbolo: 'X' }), tramo('d', { lineas: [] })]);
    expect([...clases]).toEqual([['t-a', 'af'], ['t-b', 'ac'], ['t-c', 'otra']]);
  });
});

describe('el panel de un tramo', () => {
  const base: LineaDelColocado = {
    uid: 'u', nombre: 'Línea', tramos: 3, largo_m: 41.3, concepto_id: 'c', clave: 'IHD-02003', cubre_m: 48, faltan_m: 0, quedan_m: 6.7,
    elegida: false, cuenta: true, texto: null,
  };

  it('dice lo que mide, lo que cuenta y lo que queda', () => {
    render(<LoQueCuentaLaLinea linea={base} />);
    expect(screen.getByTestId('linea-del-tramo').textContent).toBe('41.3 m en 3 tramos · cuenta 1 IHD-02003, que cubre 48 m · quedan 6.7 m');
  });

  it('si no alcanza lo dice con letra, y lo que no cuenta dice por qué', () => {
    render(<LoQueCuentaLaLinea linea={{ ...base, tramos: 1, largo_m: 52, faltan_m: 4, quedan_m: 0, cuenta: false, texto: 'Sin partida aquí.' }} />);
    expect(screen.getByTestId('linea-del-tramo').textContent).toBe('52.0 m en 1 tramo · IHD-02003, que cubre 48 m, no cuenta · faltan 4.0 m por cubrirSin partida aquí.');
  });

  it('la subida se guarda al salir del campo, y solo si cambió', () => {
    const cambiar = vi.fn();
    render(<SubidaDelTramo subida={0} disabled={false} onCambiar={cambiar} />);
    const campo = screen.getByLabelText('Subida (m)');
    fireEvent.blur(campo);
    fireEvent.change(campo, { target: { value: '2.7' } });
    fireEvent.blur(campo);
    expect(cambiar.mock.calls).toEqual([[2.7]]);
  });
});

describe('avisos de los muebles con líneas', () => {
  it('junta los orígenes y dice que también sirve trazar la línea', () => {
    const conLinea = (o: string, l: string) =>
      `Falta marcar ${o}, o trazar ${l}, en esta hoja: el mueble no trae recorrido. Marca ese origen o traza la línea y el recorrido se traza solo.`;
    const r = resumirAvisos([conLinea('la toma o el hidroneumático', 'la línea de agua'), conLinea('la bajada de aguas negras', 'la línea de drenaje')]);
    expect(r).toEqual([
      'Faltan orígenes en esta hoja: toma o hidroneumático y bajada de aguas negras. Márcalos y los recorridos se trazan solos.',
      'También sirve trazar la línea de agua y la línea de drenaje.',
    ]);
  });
});
