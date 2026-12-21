/**
 * La ingeniería para compras de la solicitud de cambio en pantalla (S4).
 *
 * Lo que fijan:
 *
 *  1. **Ven Control de obra, el Super intendente y Costos**; el residente y el supervisor no.
 *     Recalcula solo quien autoriza: Costos lee.
 *  2. Solo hay ingeniería cuando Control autorizó algo (autorizada o parcial).
 *  3. Un proveedor vacío se dice «Sin proveedor»; no se deja en blanco.
 *  4. Cada motivo por el que una línea no trae insumos se explica; lo fuera de catálogo
 *     dice que no se inventan insumos.
 *  5. Costos llega a la pantalla: la solicitud de cambio está en su navegación, solo lectura.
 */

import { describe, expect, it } from 'vitest';

import {
  etiquetaMotivoSinInsumos,
  etiquetaProveedor,
  etiquetaTipoDeInsumo,
  puedeRecalcularIngenieria,
  puedeVerIngenieria,
  tieneIngenieria,
} from '@/solicitud-de-cambio/reglas';
import { navegacionDe, rutaPermitida } from '@/shell/navegacion';

describe('ingeniería para compras: quién la ve y quién la recalcula', () => {
  it('la ven Control, el Super intendente y Costos; el residente y el supervisor no', () => {
    expect(puedeVerIngenieria('control_obra')).toBe(true);
    expect(puedeVerIngenieria('super_intendente')).toBe(true);
    expect(puedeVerIngenieria('costos')).toBe(true);
    expect(puedeVerIngenieria('residente')).toBe(false);
    expect(puedeVerIngenieria('supervisor')).toBe(false);
  });

  it('recalcula quien autoriza; Costos solo lee', () => {
    expect(puedeRecalcularIngenieria('control_obra')).toBe(true);
    expect(puedeRecalcularIngenieria('super_intendente')).toBe(true);
    expect(puedeRecalcularIngenieria('costos')).toBe(false);
  });

  it('solo hay ingeniería si algo se autorizó', () => {
    expect(tieneIngenieria('autorizada')).toBe(true);
    expect(tieneIngenieria('parcial')).toBe(true);
    expect(tieneIngenieria('solicitada')).toBe(false);
    expect(tieneIngenieria('rechazada')).toBe(false);
  });

  it('Costos llega a la solicitud de cambio, en solo lectura', () => {
    expect(rutaPermitida('costos', '/solicitudes-cambio')).toBe(true);
    const item = navegacionDe('costos')
      .flatMap((s) => s.items)
      .find((i) => i.a === '/solicitudes-cambio');
    expect(item?.soloLectura).toBe(true);
  });
});

describe('etiquetas de la ingeniería para compras', () => {
  it('un proveedor vacío es «Sin proveedor»', () => {
    expect(etiquetaProveedor('')).toBe('Sin proveedor');
    expect(etiquetaProveedor('   ')).toBe('Sin proveedor');
    expect(etiquetaProveedor(null)).toBe('Sin proveedor');
    expect(etiquetaProveedor('Aceros Ruiz')).toBe('Aceros Ruiz');
  });

  it('los tipos de insumo salen en español y uno desconocido se conserva', () => {
    expect(etiquetaTipoDeInsumo('mano_obra')).toBe('Mano de obra');
    expect(etiquetaTipoDeInsumo('material')).toBe('Material');
    expect(etiquetaTipoDeInsumo('raro')).toBe('raro');
  });

  it('cada motivo sin insumos se explica y lo fuera de catálogo no inventa', () => {
    expect(etiquetaMotivoSinInsumos('fuera_de_catalogo')).toMatch(/No se inventan insumos/);
    expect(etiquetaMotivoSinInsumos('sin_composicion')).toMatch(/APU/);
    expect(etiquetaMotivoSinInsumos('sin_cantidad')).toMatch(/techo/);
    expect(etiquetaMotivoSinInsumos('sin_delta')).toMatch(/antes/);
    expect(etiquetaMotivoSinInsumos('otro')).toBe('otro');
  });
});
