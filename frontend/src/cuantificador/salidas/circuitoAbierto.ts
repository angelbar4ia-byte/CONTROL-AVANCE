/** El circuito que está abierto en el panel: el plano resalta sus salidas y sus recorridos. Es solo de la vista. */

import { create } from 'zustand';

export const useCircuitoAbierto = create<{ readonly numero: number | null; readonly abrir: (numero: number | null) => void }>()((set) => ({
  numero: null,
  abrir: (numero) => set({ numero }),
}));
