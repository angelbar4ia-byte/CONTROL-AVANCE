/** Un renglón de la hoja: a qué partida pertenece y, si es del catálogo, con qué versión se presupuesta. */

import { useState } from 'react';
import { Link } from 'react-router-dom';

import type { ErrorApi } from '@/api/cliente';
import { useVerConceptoDelCatalogoGlobalApiV1CatalogoGlobalConceptoIdGet } from '@/api/generado/catalogo-global/catalogo-global';
import type { CambiarRenglonPeticion, ConceptoConVersionesRespuesta, RenglonDeHojaRespuesta } from '@/api/generado/modelo';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN } from '@/lib/formato';
import { Sheet } from '@/lib/Sheet';
import { destinosDe } from './reglas';

interface Props {
  readonly renglon: RenglonDeHojaRespuesta;
  readonly renglones: readonly RenglonDeHojaRespuesta[];
  readonly edita: boolean;
  readonly ocupado: boolean;
  readonly onGuardar: (cambios: CambiarRenglonPeticion) => void;
  readonly onQuitar: () => void;
  readonly onCerrar: () => void;
}

export function EditarRenglon({ renglon: r, renglones, edita, ocupado, onGuardar, onQuitar, onCerrar }: Props) {
  const [padre, setPadre] = useState(r.parent_id ?? '');
  const [descripcion, setDescripcion] = useState(r.descripcion);
  const [version, setVersion] = useState(r.version_id ?? '');
  const [confirma, setConfirma] = useState(false);
  const concepto = useVerConceptoDelCatalogoGlobalApiV1CatalogoGlobalConceptoIdGet<ConceptoConVersionesRespuesta, ErrorApi>(r.concepto_id ?? '', {
    query: { enabled: r.concepto_id != null },
  });
  const activas = (concepto.data?.versiones ?? []).filter((v) => v.estado === 'activa' && Number(v.precio_unitario) > 0);
  const libre = r.concepto_id == null;
  const dentro = r.tipo === 'partida' ? renglones.filter((x) => x.numero.startsWith(`${r.numero}.`)).length : 0;
  const cambios: CambiarRenglonPeticion = {
    ...(padre !== (r.parent_id ?? '') && { parent_id: padre || null }),
    ...(libre && descripcion.trim() !== r.descripcion && { descripcion: descripcion.trim() }),
    ...(version !== (r.version_id ?? '') && version !== '' && { version_id: version }),
  };

  return (
    <Sheet titulo={r.clave ?? r.descripcion} subtitulo={r.numero} onCerrar={onCerrar}>
      <form
        className="sheet__body col gap-12"
        onSubmit={(e) => {
          e.preventDefault();
          onGuardar(cambios);
        }}
      >
        {libre ? (
          <label className="field">
            <span className="field__label">{r.tipo === 'partida' ? 'Nombre' : 'Descripción'}</span>
            <input className="input" maxLength={500} disabled={!edita} value={descripcion} onChange={(e) => setDescripcion(e.target.value)} />
          </label>
        ) : (
          <p className="text-sm">{r.descripcion}</p>
        )}
        <label className="field">
          <span className="field__label">Dentro de</span>
          <select className="select" disabled={!edita} value={padre} onChange={(e) => setPadre(e.target.value)}>
            <option value="">La raíz</option>
            {destinosDe(renglones, r).map((p) => (
              <option key={p.id} value={p.id}>
                {p.numero} {p.descripcion}
              </option>
            ))}
          </select>
        </label>
        {concepto.error && <ErrorBanner mensaje={concepto.error.message} />}
        {activas.length > 0 && (
          <fieldset className="col gap-8" style={{ border: 0, padding: 0, margin: 0 }} disabled={!edita}>
            <legend className="field__label">Versión con la que se presupuesta</legend>
            {activas.map((v) => (
              <label key={v.id} className="row gap-8 text-sm" style={{ alignItems: 'flex-start' }}>
                <input type="radio" name="version" checked={version === v.id} onChange={() => setVersion(v.id)} />
                <span>
                  Versión {v.version}
                  {v.es_principal && ' (principal)'} · <span className="mono">{fmtMXN(v.precio_unitario)}</span>
                  {v.motivo && <div className="text-xs text-mute">{v.motivo}</div>}
                </span>
              </label>
            ))}
          </fieldset>
        )}
        {r.concepto_id && <Link to={`/catalogo-global?concepto=${r.concepto_id}`}>Ver su matriz en el catálogo</Link>}
        {edita && (
          <div className="row gap-8" style={{ flexWrap: 'wrap' }}>
            <button type="submit" className="btn btn--primary" disabled={ocupado || Object.keys(cambios).length === 0 || descripcion.trim() === ''}>
              Guardar
            </button>
            <button type="button" className="btn btn--danger" disabled={ocupado} onClick={() => (dentro > 0 && !confirma ? setConfirma(true) : onQuitar())}>
              {confirma ? `Sí, quitar con sus ${dentro} renglones` : 'Quitar'}
            </button>
          </div>
        )}
      </form>
    </Sheet>
  );
}
