import { describe, expect, it } from 'vitest';

import { capituloSugerido } from '@/cuantificador/capituloSugerido';

describe('capituloSugerido', () => {
  it('toma el capítulo que más se repite entre las partidas de la etapa', () => {
    expect(capituloSugerido(['EST-02310', 'EST-02320', 'BAP-01010', 'E2E-EXC'])).toBe('EST');
  });
  it('sin partidas con capítulo usa el respaldo de la obra', () => {
    expect(capituloSugerido(['E2E-EXC'], ['ALB-00100', 'ALB-00200', 'EST-00001'])).toBe('ALB');
  });
  it('sin nada no sugiere', () => {
    expect(capituloSugerido([], [])).toBeUndefined();
  });
});
