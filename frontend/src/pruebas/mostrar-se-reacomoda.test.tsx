/** El menú de «Mostrar» abre hacia donde cabe aunque la cabecera se acomode después de abrirlo. */

import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { MostrarDelPlano } from '@/cuantificador/MostrarDelPlano';

afterEach(() => vi.restoreAllMocks());

describe('«Mostrar» cuando el botón cambia de renglón', () => {
  it('si el botón pasa al borde izquierdo con el menú abierto, el menú se voltea hacia la derecha', () => {
    let derecha = 1270;
    vi.spyOn(HTMLButtonElement.prototype, 'getBoundingClientRect').mockImplementation(() => ({ right: derecha }) as DOMRect);
    const menu = () => screen.getByRole('group', { name: 'Qué se muestra en el plano' });
    const props = { presentes: ['muros'] as const, ocultas: new Set<never>(), onAlternar: () => {} };
    const r = render(<MostrarDelPlano {...props} />);
    fireEvent.click(screen.getByRole('button', { name: 'Mostrar' }));
    expect(menu().className).toBe('mostrar__menu');

    derecha = 90;
    r.rerender(<MostrarDelPlano {...props} />);
    expect(menu().className).toContain('mostrar__menu--derecha');
  });
});
