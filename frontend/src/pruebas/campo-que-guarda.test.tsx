/** El campo de captura de las tablas: guarda al salir, y ni pisa lo que se escribe ni deja a la vista lo que no se guardó. */

import { act, fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { numeroEntre } from '@/hojas-de-presupuesto/reglas';
import { CampoQueGuarda, ListaQueGuarda } from '@/lib/CampoQueGuarda';

const leer = numeroEntre(1, 260);
const campo = () => screen.getByRole<HTMLInputElement>('textbox');

function escribir(texto: string) {
  act(() => campo().focus());
  fireEvent.change(campo(), { target: { value: texto } });
}
const salir = () => act(async () => campo().blur());

describe('el campo que guarda', () => {
  it('guarda al salir y con Enter; vacío es quitarlo', async () => {
    const guardar = vi.fn(async () => true);
    render(<CampoQueGuarda valor="4" leer={leer} onGuardar={guardar} />);
    escribir('1,2');
    await salir();
    expect(guardar).toHaveBeenLastCalledWith('12');
    escribir('');
    await act(async () => void fireEvent.keyDown(campo(), { key: 'Enter' }));
    expect(guardar).toHaveBeenLastCalledWith(null);
    expect(guardar).toHaveBeenCalledTimes(2);
  });

  it('no guarda si no cambió, si no se entiende ni con Esc, y vuelve al que estaba', async () => {
    const guardar = vi.fn();
    render(<CampoQueGuarda valor="1,200" leer={numeroEntre(1, 9999, 2)} onGuardar={guardar} />);
    for (const texto of ['1200.00', 'doce', '10000']) {
      escribir(texto);
      expect(campo()).toHaveAttribute('aria-invalid', String(texto !== '1200.00'));
      await salir();
      expect(campo()).toHaveValue('1,200');
    }
    escribir('7');
    fireEvent.keyDown(campo(), { key: 'Escape' });
    await salir();
    expect(campo()).toHaveValue('1,200');
    expect(guardar).not.toHaveBeenCalled();
  });

  it('mientras se guarda enseña lo escrito; si no se pudo, vuelve al guardado', async () => {
    let responder = (_guardado: boolean) => {};
    render(<CampoQueGuarda valor="4" leer={leer} onGuardar={() => new Promise<boolean>((listo) => (responder = listo))} />);
    escribir('9');
    await salir();
    expect(campo()).toHaveValue('9');
    await act(async () => responder(false));
    expect(campo()).toHaveValue('4');
  });

  it('lo que llega del servidor no borra lo que se está escribiendo', async () => {
    const guardar = vi.fn(async () => true);
    const { rerender } = render(<CampoQueGuarda valor="4" leer={leer} onGuardar={guardar} />);
    escribir('15');
    rerender(<CampoQueGuarda valor="6" leer={leer} onGuardar={guardar} />);
    expect(campo()).toHaveValue('15');
    await salir();
    expect(guardar).toHaveBeenCalledWith('15');
    rerender(<CampoQueGuarda valor="15" leer={leer} onGuardar={guardar} />);
    rerender(<CampoQueGuarda valor="8" leer={leer} onGuardar={guardar} />);
    expect(campo()).toHaveValue('8');
  });
});

describe('la lista que guarda', () => {
  it('enseña lo elegido mientras se guarda; si no se pudo, vuelve al guardado', async () => {
    let responder = (_guardado: boolean) => {};
    const guardar = () => new Promise<boolean>((listo) => (responder = listo));
    const lista = (valor: string) => (
      <ListaQueGuarda valor={valor} onGuardar={guardar}>
        <option value="mes">Mes</option>
        <option value="semana">Semana</option>
      </ListaQueGuarda>
    );
    const { rerender } = render(lista('mes'));
    const elegir = () => fireEvent.change(screen.getByRole('combobox'), { target: { value: 'semana' } });
    elegir();
    expect(screen.getByRole('combobox')).toHaveValue('semana');
    await act(async () => responder(false));
    expect(screen.getByRole('combobox')).toHaveValue('mes');
    elegir();
    rerender(lista('semana'));
    await act(async () => responder(true));
    rerender(lista('mes'));
    expect(screen.getByRole('combobox')).toHaveValue('mes');
  });
});
