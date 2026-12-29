/** Un renglón de la hoja: a qué partida pertenece, qué concepto del catálogo es y con qué versión se presupuesta. */

import { useState } from 'react';
import { Link } from 'react-router-dom';

import type { ErrorApi } from '@/api/cliente';
import { useVerConceptoDelCatalogoGlobalApiV1CatalogoGlobalConceptoIdGet } from '@/api/generado/catalogo-global/catalogo-global';
import { analisisDeHojaApiV1HojasDePresupuestoHojaIdAnalisisGet as pedirAnalisis } from '@/api/generado/hojas-de-presupuesto/hojas-de-presupuesto';
import type { CambiarRenglonPeticion, ConceptoConVersionesRespuesta, ConceptoGlobalRespuesta, RenglonDeHojaRespuesta } from '@/api/generado/modelo';
import { BuscarConcepto } from '@/catalogo-global/BuscarConcepto';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN } from '@/lib/formato';
import { PdfOExcel } from '@/lib/PdfOExcel';
import { Sheet } from '@/lib/Sheet';
import { destinosDe, nombreDe } from './reglas';

interface Props {
  readonly hojaId: string;
  readonly renglon: RenglonDeHojaRespuesta;
  readonly renglones: readonly RenglonDeHojaRespuesta[];
  readonly catalogo: readonly ConceptoGlobalRespuesta[];
  readonly edita: boolean;
  readonly ocupado: boolean;
  readonly onGuardar: (cambios: CambiarRenglonPeticion) => void;
  readonly onQuitar: () => void;
  readonly onCerrar: () => void;
}

export function EditarRenglon({ hojaId, renglon: r, renglones, catalogo, edita, ocupado, onGuardar, onQuitar, onCerrar }: Props) {
  // De lo que llegó en la lista de un cliente se corrige lo que él lee; la descripción del catálogo es del catálogo.
  const delCliente = r.descripcion_cliente != null;
  const texto = r.descripcion_cliente ?? r.descripcion;
  const [padre, setPadre] = useState(r.parent_id ?? '');
  const [descripcion, setDescripcion] = useState(texto);
  const [version, setVersion] = useState(r.version_id ?? '');
  const [confirma, setConfirma] = useState(false);
  const concepto = useVerConceptoDelCatalogoGlobalApiV1CatalogoGlobalConceptoIdGet<ConceptoConVersionesRespuesta, ErrorApi>(r.concepto_id ?? '', {
    query: { enabled: r.concepto_id != null },
  });
  const activas = (concepto.data?.versiones ?? []).filter((v) => v.estado === 'activa' && Number(v.precio_unitario) > 0);
  const suMatriz = concepto.data?.versiones.find((v) => v.id === r.version_id)?.renglones;
  const esPartida = r.tipo === 'partida';
  const dentro = esPartida ? renglones.filter((x) => x.numero.startsWith(`${r.numero}.`)).length : 0;
  const sinDescripcion = descripcion.trim() === '';
  const deSuLugar: CambiarRenglonPeticion = {
    ...(padre !== (r.parent_id ?? '') && { parent_id: padre || null }),
    ...(descripcion.trim() !== texto && !sinDescripcion && { descripcion: descripcion.trim() }),
  };
  const cambios: CambiarRenglonPeticion = { ...deSuLugar, ...(version !== (r.version_id ?? '') && version !== '' && { version_id: version }) };

  return (
    <Sheet titulo={nombreDe(r)} subtitulo={[r.numero, r.clave_cliente].filter(Boolean).join(' · ')} onCerrar={onCerrar}>
      <div className="sheet__body col gap-12">
        <form
          className="col gap-12"
          onSubmit={(e) => {
            e.preventDefault();
            onGuardar(cambios);
          }}
        >
          {r.concepto_id && <p className="text-sm">{r.descripcion}</p>}
          {(delCliente || !r.concepto_id) && (
            <label className="field">
              <span className="field__label">{esPartida ? 'Nombre' : delCliente ? 'Descripción del cliente' : 'Descripción'}</span>
              {esPartida ? (
                <input className="input" disabled={!edita} value={descripcion} onChange={(e) => setDescripcion(e.target.value)} />
              ) : (
                <textarea className="textarea" rows={5} disabled={!edita} value={descripcion} onChange={(e) => setDescripcion(e.target.value)} />
              )}
              {r.concepto_id && <span className="field__hint">Es la que lleva su cotización.</span>}
            </label>
          )}
          <label className="field">
            <span className="field__label">Dentro de</span>
            <select className="select" disabled={!edita} value={padre} onChange={(e) => setPadre(e.target.value)}>
              <option value="">La raíz</option>
              {destinosDe(renglones, r).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.numero} {nombreDe(p)}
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
          {r.concepto_id && (
            <Link className="text-sm" to={`/catalogo-global?concepto=${r.concepto_id}`}>
              Ver su matriz en el catálogo
            </Link>
          )}
          {r.precio_unitario != null && suMatriz != null && suMatriz.length > 0 && (
            <div className="field">
              <span className="field__label">Análisis de su precio</span>
              <PdfOExcel pedir={(formato) => pedirAnalisis(hojaId, { formato, renglon_id: r.id })} />
            </div>
          )}
          {edita && (
            <div className="row gap-8" style={{ flexWrap: 'wrap' }}>
              <button type="submit" className="btn btn--primary" disabled={ocupado || Object.keys(cambios).length === 0 || sinDescripcion}>
                Guardar
              </button>
              <button type="button" className="btn btn--danger" disabled={ocupado} onClick={() => (dentro > 0 && !confirma ? setConfirma(true) : onQuitar())}>
                {confirma ? `Sí, quitar con sus ${dentro} renglones` : 'Quitar'}
              </button>
            </div>
          )}
        </form>
        {edita && !esPartida && (
          <section className="col gap-8" aria-label="Concepto del catálogo">
            <span className="field__label">{r.concepto_id ? 'Cambiarlo por otro concepto del catálogo' : 'Ligarlo con un concepto del catálogo'}</span>
            <BuscarConcepto
              catalogo={catalogo}
              etiqueta="Buscar en el catálogo"
              ocupado={ocupado}
              onElegir={(c) => onGuardar({ ...deSuLugar, concepto_id: c.concepto_id })}
            />
            <span className="field__hint">Conserva su cantidad y toma el precio del catálogo. Debe medirse en {r.unidad}.</span>
            {r.concepto_id && delCliente && (
              <button type="button" className="btn btn--sm" style={{ alignSelf: 'flex-start' }} disabled={ocupado} onClick={() => onGuardar({ ...deSuLugar, concepto_id: null })}>
                Dejarlo fuera de catálogo
              </button>
            )}
          </section>
        )}
      </div>
    </Sheet>
  );
}
