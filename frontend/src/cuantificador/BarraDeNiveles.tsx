/**
 * Los niveles de la obra como pestañas sobre el plano (MODELO-DEL-CUANTIFICADOR §13 y §14; fase 3.2).
 *
 * Cada pestaña es un nivel dado de alta en la obra: elegirla abre la hoja de ese nivel y su engrane abre las cotas. «Agregar nivel» da de alta
 * (solo Control de obra) un nivel del árbol que la obra aún no usa. Es navegación: no cambia ningún dato por sí sola.
 */

import { Settings } from 'lucide-react';

import { nivelesDadosDeAlta, rotuloDelNumero, type FilaDeNivel } from './niveles';

interface Props {
  readonly filas: readonly FilaDeNivel[];
  /** El nivel de obra al que pertenece la hoja abierta, o `null` si no lo tiene. */
  readonly nivelDeLaHoja: string | null;
  readonly puedeEditar: boolean;
  readonly onElegir: (fila: FilaDeNivel) => void;
  readonly onCotas: (fila: FilaDeNivel) => void;
}

export function BarraDeNiveles({ filas, nivelDeLaHoja, puedeEditar, onElegir, onCotas }: Props) {
  const dados = nivelesDadosDeAlta(filas);
  const sinAlta = filas.filter((f) => f.deObra === null);
  if (dados.length === 0 && (!puedeEditar || sinAlta.length === 0)) return null;
  return (
    <div className="niveles" role="group" aria-label="Niveles de la obra" data-testid="barra-de-niveles">
      {dados.map((f) => {
        const activo = f.deObra.id === nivelDeLaHoja;
        return (
          <span key={f.nivelId} className={activo ? 'niveles__nivel is-activo' : 'niveles__nivel'} data-nivel={f.clave}>
            <button
              type="button"
              className="niveles__boton"
              aria-pressed={activo}
              title={`${f.descripcion} · ${f.deObra.n_hojas} ${f.deObra.n_hojas === 1 ? 'hoja' : 'hojas'}`}
              onClick={() => onElegir(f)}
            >
              <span className="mono niveles__numero">{rotuloDelNumero(f)}</span> {f.clave}
            </button>
            <button type="button" className="btn-icono niveles__engrane" aria-label={`Cotas del nivel ${f.clave}`} title="Cotas y número del nivel" onClick={() => onCotas(f)}>
              <Settings size={13} aria-hidden />
            </button>
          </span>
        );
      })}
      {puedeEditar && sinAlta.length > 0 && (
        <select
          className="select niveles__alta"
          aria-label="Agregar un nivel a la obra"
          value=""
          onChange={(e) => {
            const f = sinAlta.find((x) => x.nivelId === e.target.value);
            if (f) onCotas(f);
          }}
        >
          <option value="">+ Nivel</option>
          {sinAlta.map((f) => (
            <option key={f.nivelId} value={f.nivelId}>
              {f.clave} · {f.descripcion}
            </option>
          ))}
        </select>
      )}
    </div>
  );
}
