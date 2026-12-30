/** Lo propio de un tramo de línea principal en su panel: lo que mide y cuenta la línea completa, y lo que sube este tramo. */

import { useState } from 'react';

import type { LineaDelColocado } from '@/api/generado/modelo';

import { metros, metrosQueCubre } from './reglas';

export function LoQueCuentaLaLinea({ linea }: { readonly linea: LineaDelColocado }) {
  const cubre = metrosQueCubre(linea.cubre_m);
  return (
    <div className="text-sm" data-testid="linea-del-tramo">
      <p style={{ margin: 0 }}>
        {metros(linea.largo_m)} m en {linea.tramos === 1 ? '1 tramo' : `${linea.tramos} tramos`} ·{' '}
        {linea.cuenta ? `cuenta 1 ${linea.clave}, que cubre ${cubre} m` : `${linea.clave}, que cubre ${cubre} m, no cuenta`} ·{' '}
        {linea.faltan_m > 0 ? <strong>faltan {metros(linea.faltan_m)} m por cubrir</strong> : `quedan ${metros(linea.quedan_m)} m`}
      </p>
      {linea.texto && <p className="text-xs" style={{ margin: 0 }}>{linea.texto}</p>}
      {linea.otra && <p className="text-xs text-mute" style={{ margin: 0 }}>{linea.otra.texto}</p>}
    </div>
  );
}

interface PropsDeSubida {
  readonly subida: number;
  readonly disabled: boolean;
  readonly onCambiar: (subida: number) => void;
}

/** Los metros que el tramo sube y no se ven en planta. Se guarda al salir del campo o con Enter. */
export function SubidaDelTramo({ subida, disabled, onCambiar }: PropsDeSubida) {
  const [valor, setValor] = useState(String(subida));
  function guardar() {
    const nueva = valor.trim() === '' ? 0 : Number(valor);
    // Fuera de rango lo rechaza el servidor y se dice su motivo.
    if (Number.isFinite(nueva) && nueva !== subida) onCambiar(nueva);
  }
  return (
    <label className="text-sm">
      Subida (m)
      <input
        className="input"
        type="number"
        min="0"
        max="30"
        step="any"
        inputMode="decimal"
        value={valor}
        disabled={disabled}
        onChange={(e) => setValor(e.target.value)}
        onBlur={guardar}
        onKeyDown={(e) => {
          if (e.key === 'Enter') guardar();
        }}
      />
    </label>
  );
}
