/** Los ejes y el norte de la hoja, para corregirlos desde la ventana de láminas. */

import { useEffect, useMemo, useState } from 'react';

import type { EjeAGuardar, LaminasRespuesta } from '@/api/generado/modelo';

import type { VistaDelPlano } from '../vista';

import { conDistancia, conUnoMas, distanciaAlAnterior, ejesParaEditar, ejesParaGuardar, norteDelPlano, type EjeEditado } from './ejes';

interface Props {
  readonly datos: LaminasRespuesta;
  readonly vista: VistaDelPlano;
  /** El norte como se ve en la hoja; `null`: sin capturar. */
  readonly norte: number | null;
  readonly puedeEditar: boolean;
  readonly guardando: boolean;
  readonly onGuardarEjes: (ejes: EjeAGuardar[]) => void;
  readonly onGuardarNorte: (grados: number | null) => void;
}

export function EjesYNorte({ datos, vista, norte, puedeEditar, guardando, onGuardarEjes, onGuardarNorte }: Props) {
  const originales = useMemo(() => ejesParaEditar(datos.ejes ?? [], vista), [datos.ejes, vista]);
  const [ejes, setEjes] = useState<readonly EjeEditado[]>(originales);
  useEffect(() => setEjes(originales), [originales]);
  const [grados, setGrados] = useState(norte === null ? '' : String(norte));
  useEffect(() => setGrados(norte === null ? '' : String(norte)), [norte]);
  const mpu = datos.m_por_unidad ?? 1;
  const cambiado = JSON.stringify(ejes) !== JSON.stringify(originales);
  const sinRotulo = ejes.some((e) => e.rotulo.trim() === '');
  // Con punto o con coma, como la distancia; `null`: sin capturar.
  const tecleado = grados.trim() === '' ? null : Number(grados.trim().replace(',', '.'));
  const gradosValidos = tecleado === null || (Number.isFinite(tecleado) && Math.abs(tecleado) <= 360);

  const grupo = (vertical: boolean, titulo: string) => {
    const suyos = ejes.filter((e) => e.vertical === vertical);
    return (
      <fieldset className="laminas__grupo" disabled={!puedeEditar || guardando}>
        <legend>{titulo}</legend>
        {suyos.length === 0 && <p className="laminas__nota">Sin ejes.</p>}
        {suyos.map((e, i) => (
          <div key={e.llave} className="laminas__eje">
            <input
              className="input"
              aria-label={`Rótulo del eje ${e.rotulo}`}
              value={e.rotulo}
              maxLength={4}
              onChange={(ev) => setEjes(ejes.map((o) => (o.llave === e.llave ? { ...o, rotulo: ev.target.value } : o)))}
            />
            {i === 0 ? (
              <span className="laminas__nota">primero</span>
            ) : (
              <Distancia
                etiqueta={`Distancia del eje ${e.rotulo} al anterior, en metros`}
                metros={distanciaAlAnterior(suyos, i, mpu)}
                onCambio={(m) => setEjes(conDistancia(ejes, e.llave, m, mpu))}
              />
            )}
            {puedeEditar && (
              <button type="button" className="btn btn--ghost btn--sm" aria-label={`Quitar el eje ${e.rotulo}`} onClick={() => setEjes(ejes.filter((o) => o.llave !== e.llave))}>
                Quitar
              </button>
            )}
          </div>
        ))}
        {puedeEditar && (
          <button type="button" className="btn btn--sm" onClick={() => setEjes(conUnoMas(ejes, vertical, mpu))}>
            {vertical ? 'Agregar eje vertical' : 'Agregar eje horizontal'}
          </button>
        )}
      </fieldset>
    );
  };

  return (
    <section className="laminas__ejes" aria-label="Ejes y norte">
      <h3>Ejes y norte</h3>
      <p className="laminas__nota">
        {datos.ejes_propuestos ? 'Ejes propuestos: nadie los ha guardado.' : 'Ejes guardados.'}
        {datos.muros_en_diagonal ? ' Los muros en diagonal no llevan eje.' : ''}
        {puedeEditar ? '' : ' Los cambia quien puede trazar.'}
      </p>
      {grupo(true, 'Verticales (distancia en metros)')}
      {grupo(false, 'Horizontales (distancia en metros)')}
      {puedeEditar && (
        <div className="laminas__botones">
          <button type="button" className="btn btn--primary btn--sm" disabled={!cambiado || sinRotulo || guardando} onClick={() => onGuardarEjes(ejesParaGuardar(ejes, vista))}>
            Guardar ejes
          </button>
          <button type="button" className="btn btn--sm" disabled={guardando || datos.ejes_propuestos === true} onClick={() => onGuardarEjes([])}>
            Volver a proponer
          </button>
        </div>
      )}
      <label className="field">
        <span className="field__label">Norte: grados desde arriba de la hoja, en el sentido del reloj</span>
        <input className="input" inputMode="decimal" value={grados} placeholder="Sin capturar" disabled={!puedeEditar || guardando} onChange={(e) => setGrados(e.target.value)} />
      </label>
      {puedeEditar && (
        <div className="laminas__botones">
          <button
            type="button"
            className="btn btn--sm"
            disabled={guardando || !gradosValidos || tecleado === norte}
            onClick={() => onGuardarNorte(tecleado === null ? null : norteDelPlano(tecleado, vista))}
          >
            Guardar norte
          </button>
        </div>
      )}
    </section>
  );
}

/** Deja escribir «2.» sin que se reformatee a media captura: el eje se mueve al salir del campo o con Entrar. */
function Distancia({ etiqueta, metros, onCambio }: { etiqueta: string; metros: number; onCambio: (m: number) => void }) {
  const dado = metros.toFixed(2);
  const [texto, setTexto] = useState(dado);
  useEffect(() => setTexto(dado), [dado]);
  const aplicar = () => {
    // Salir del campo sin tocarlo no mueve el eje al centímetro que se lee.
    if (texto === dado) return;
    const m = Number(texto.replace(',', '.'));
    if (texto.trim() !== '' && Number.isFinite(m) && m > 0) onCambio(m);
    else setTexto(dado);
  };
  return <input className="input" inputMode="decimal" aria-label={etiqueta} value={texto} onChange={(e) => setTexto(e.target.value)} onBlur={aplicar} onKeyDown={(e) => e.key === 'Enter' && aplicar()} />;
}
