/**
 * «Capas de la organización»: el catálogo de capas de acabado. Editan Costos y Control de obra; los demás solo ven. Cambiar una capa no cambia
 * lo que ya guardaron los artefactos y los muros (son copias). No se borra: se desactiva.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  getListarCapasApiV1CapasDeAcabadoGetQueryKey,
  getVerSemillaDeCapasApiV1SemillaDeCapasGetQueryKey,
  useCambiarCapaApiV1CapasDeAcabadoCapaIdPut,
  useCargarSemillaDeCapasApiV1SemillaDeCapasPost,
  useCrearCapaApiV1CapasDeAcabadoPost,
  useListarCapasApiV1CapasDeAcabadoGet,
} from '@/api/generado/acabados-del-muro-por-capas/acabados-del-muro-por-capas';
import { useBuscarConceptosApiV1CuantificadorCatalogoDeConceptosGet } from '@/api/generado/catalogo-guia/catalogo-guia';
import type { CapaDeAcabado, CapaDeAcabadoPeticion, SemillaDeCapasCargada } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { Sheet } from '@/lib/Sheet';

import type { CaraDeCapa } from './capas';

const DIBUJOS = [
  ['repello', 'Repello'],
  ['fina', 'Fina'],
  ['pintura', 'Pintura'],
  ['piedra', 'Piedra'],
  ['azulejo', 'Azulejo'],
  ['otro', 'Otro'],
] as const;
const CARAS: readonly [CaraDeCapa, string][] = [
  ['interior', 'Interior'],
  ['fachada', 'Fachada'],
];

interface ConceptoEnForma {
  readonly cara: CaraDeCapa;
  readonly concepto_id: string;
  readonly clave: string;
  readonly descripcion: string;
  readonly desde: string;
  readonly hasta: string;
}

interface Forma {
  readonly id: string | null;
  readonly nombre: string;
  readonly dibujo: (typeof DIBUJOS)[number][0];
  readonly sigue: boolean;
  readonly orden: string;
  readonly activa: boolean;
  readonly conceptos: readonly ConceptoEnForma[];
}

const metros = (t: string) => Number(t.replace(',', '.'));
const sinCeros = (t: string) => String(Number(t));

function formaDe(c: CapaDeAcabado): Forma {
  return {
    id: c.id,
    nombre: c.nombre,
    dibujo: c.dibujo,
    sigue: c.sigue_bajo_azulejo,
    orden: String(c.orden),
    activa: c.activa,
    conceptos: c.conceptos.map((x) => ({
      cara: x.cara,
      concepto_id: x.concepto_id,
      clave: x.clave,
      descripcion: x.descripcion,
      desde: sinCeros(x.desde_m ?? '0'),
      hasta: x.hasta_m == null ? '' : sinCeros(x.hasta_m),
    })),
  };
}

/** La banda de un concepto como se lee: «toda la altura», «0 a 3 m», «desde 3 m». */
export function textoDeBanda(desde: string | undefined, hasta: string | null | undefined): string {
  const d = Number(desde ?? 0);
  if (hasta == null) return d === 0 ? 'toda la altura' : `desde ${d} m`;
  return `${d} a ${Number(hasta)} m`;
}

export function CatalogoDeCapas({ puedeEditar, onCerrar }: { readonly puedeEditar: boolean; readonly onCerrar: () => void }) {
  const lista = useListarCapasApiV1CapasDeAcabadoGet();
  const cargar = useCargarSemillaDeCapasApiV1SemillaDeCapasPost<ErrorApi>();
  const [forma, setForma] = useState<Forma | null>(null);
  const [cargada, setCargada] = useState<(SemillaDeCapasCargada & { readonly puestas: readonly string[] }) | null>(null);
  const [error, setError] = useState<string | null>(null);
  const capas = lista.data ?? [];

  function refrescar() {
    void queryClient.invalidateQueries({ queryKey: getListarCapasApiV1CapasDeAcabadoGetQueryKey() });
    void queryClient.invalidateQueries({ queryKey: getVerSemillaDeCapasApiV1SemillaDeCapasGetQueryKey() });
  }

  async function poner() {
    setError(null);
    try {
      const r = await cargar.mutateAsync();
      // Con el catálogo vacío, «ya está» después de cargar es lo que se acaba de poner.
      setCargada({ ...r, puestas: r.capas.filter((c) => c.estado === 'ya_esta').map((c) => c.nombre) });
      refrescar();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudieron poner las capas de la casa.');
    }
  }

  return (
    <Sheet titulo="Capas de la organización" subtitulo="Acabados del muro" onCerrar={onCerrar}>
      <div className="sheet__body capas-catalogo">
        {forma ? (
          <FormaDeCapa forma={forma} onForma={setForma} onCerrar={() => setForma(null)} onGuardada={refrescar} />
        ) : (
          <>
            {!puedeEditar && <p className="text-mute text-sm">Solo Costos y Control de obra cambian las capas.</p>}
            {error && <ErrorBanner mensaje={error} />}
            {cargada && (
              <div role="status" className="text-sm capas-catalogo__cargada">
                <p>{cargada.puestas.length > 0 ? `Se pusieron: ${cargada.puestas.join(', ')}.` : 'No se puso ninguna capa.'}</p>
                {cargada.avisos.map((a) => (
                  <p key={a} className="mct__aviso">
                    {a}
                  </p>
                ))}
              </div>
            )}
            {lista.isLoading && <p className="text-mute text-sm">Cargando las capas…</p>}
            {lista.isError && <ErrorBanner mensaje="No se pudo leer el catálogo de capas." />}
            {lista.isSuccess && capas.length === 0 && (
              <>
                <p className="text-mute text-sm">Todavía no hay capas.</p>
                {puedeEditar && (
                  <button type="button" className="btn btn--primary" disabled={cargar.isPending} onClick={() => void poner()}>
                    Poner las capas de la casa
                  </button>
                )}
              </>
            )}
            <ul className="capas-catalogo__lista" aria-label="Capas de acabado">
              {capas.map((c) => (
                <li key={c.id} data-capa={c.nombre}>
                  <div className="capas-catalogo__titulo">
                    <strong>{c.nombre}</strong>
                    <span className={c.activa ? 'badge badge--ok' : 'badge badge--outline'}>{c.activa ? 'Activa' : 'Desactivada'}</span>
                    {c.sigue_bajo_azulejo && <span className="badge badge--info">Sigue bajo azulejo</span>}
                    {puedeEditar && (
                      <button type="button" className="btn btn--sm" aria-label={`Editar ${c.nombre}`} onClick={() => setForma(formaDe(c))}>
                        Editar
                      </button>
                    )}
                  </div>
                  {CARAS.map(([cara, nombre]) => {
                    const suyos = c.conceptos.filter((x) => x.cara === cara);
                    if (suyos.length === 0) return null;
                    return (
                      <p key={cara} className="text-xs">
                        {nombre}: {suyos.map((x) => `${x.clave} (${textoDeBanda(x.desde_m, x.hasta_m)})`).join(', ')}
                      </p>
                    );
                  })}
                </li>
              ))}
            </ul>
            {puedeEditar && (
              <button
                type="button"
                className="btn"
                onClick={() => setForma({ id: null, nombre: '', dibujo: 'otro', sigue: false, orden: String(capas.length), activa: true, conceptos: [] })}
              >
                Nueva capa
              </button>
            )}
          </>
        )}
      </div>
    </Sheet>
  );
}

function FormaDeCapa({
  forma,
  onForma,
  onCerrar,
  onGuardada,
}: {
  readonly forma: Forma;
  readonly onForma: (f: Forma) => void;
  readonly onCerrar: () => void;
  readonly onGuardada: () => void;
}) {
  const crear = useCrearCapaApiV1CapasDeAcabadoPost<ErrorApi>();
  const cambiar = useCambiarCapaApiV1CapasDeAcabadoCapaIdPut<ErrorApi>();
  const [error, setError] = useState<string | null>(null);
  const [buscando, setBuscando] = useState<CaraDeCapa | null>(null);

  const cambiarConcepto = (i: number, c: Partial<ConceptoEnForma>) =>
    onForma({ ...forma, conceptos: forma.conceptos.map((x, k) => (k === i ? { ...x, ...c } : x)) });

  async function guardar() {
    setError(null);
    const data: CapaDeAcabadoPeticion = {
      nombre: forma.nombre.trim(),
      dibujo: forma.dibujo,
      sigue_bajo_azulejo: forma.sigue,
      orden: Math.trunc(Number(forma.orden) || 0),
      activa: forma.activa,
      conceptos: forma.conceptos.map((c) => ({
        cara: c.cara,
        concepto_id: c.concepto_id,
        desde_m: metros(c.desde || '0'),
        hasta_m: c.hasta.trim() === '' ? null : metros(c.hasta),
      })),
    };
    try {
      if (forma.id === null) await crear.mutateAsync({ data });
      else await cambiar.mutateAsync({ capaId: forma.id, data });
      onGuardada();
      onCerrar();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo guardar la capa.');
    }
  }

  return (
    <form
      className="capas-catalogo__forma"
      aria-label={forma.id === null ? 'Capa nueva' : 'Cambiar la capa'}
      onSubmit={(e) => {
        e.preventDefault();
        if (forma.nombre.trim()) void guardar();
      }}
    >
      <label className="mct__campo">
        Nombre
        <input className="input" autoFocus maxLength={60} value={forma.nombre} onChange={(e) => onForma({ ...forma, nombre: e.target.value })} />
      </label>
      <label className="mct__campo">
        Dibujo
        <select className="input" value={forma.dibujo} onChange={(e) => onForma({ ...forma, dibujo: e.target.value as Forma['dibujo'] })}>
          {DIBUJOS.map(([v, n]) => (
            <option key={v} value={v}>
              {n}
            </option>
          ))}
        </select>
      </label>
      {CARAS.map(([cara, nombre]) => (
        <fieldset key={cara} className="capas-catalogo__cara">
          <legend>{nombre}</legend>
          {forma.conceptos.every((c) => c.cara !== cara) && <p className="text-mute text-xs">Sin conceptos.</p>}
          {forma.conceptos.map((c, i) =>
            c.cara !== cara ? null : (
              <div key={`${c.concepto_id}-${i}`} className="capas-catalogo__concepto" data-concepto={c.clave}>
                <span className="capas-catalogo__clave" title={c.descripcion}>
                  <strong className="mono">{c.clave}</strong> {c.descripcion}
                </span>
                <label className="text-xs">
                  Desde (m)
                  <input
                    className="input"
                    inputMode="decimal"
                    aria-label={`Desde de ${c.clave} en ${nombre.toLowerCase()}`}
                    value={c.desde}
                    onChange={(e) => /^[0-9]*[.,]?[0-9]*$/.test(e.target.value) && cambiarConcepto(i, { desde: e.target.value })}
                  />
                </label>
                <label className="text-xs">
                  Hasta (m)
                  <input
                    className="input"
                    inputMode="decimal"
                    placeholder="sin tope"
                    aria-label={`Hasta de ${c.clave} en ${nombre.toLowerCase()}`}
                    value={c.hasta}
                    onChange={(e) => /^[0-9]*[.,]?[0-9]*$/.test(e.target.value) && cambiarConcepto(i, { hasta: e.target.value })}
                  />
                </label>
                <button
                  type="button"
                  className="btn btn--sm"
                  aria-label={`Quitar ${c.clave} de ${nombre.toLowerCase()}`}
                  onClick={() => onForma({ ...forma, conceptos: forma.conceptos.filter((_, k) => k !== i) })}
                >
                  ×
                </button>
              </div>
            ),
          )}
          {buscando === cara ? (
            <BuscarConcepto
              cara={nombre.toLowerCase()}
              onElegido={(x) => {
                onForma({ ...forma, conceptos: [...forma.conceptos, { ...x, cara, desde: '0', hasta: '' }] });
                setBuscando(null);
              }}
            />
          ) : (
            <button type="button" className="btn btn--sm" aria-label={`Agregar concepto de ${nombre.toLowerCase()}`} onClick={() => setBuscando(cara)}>
              + Concepto
            </button>
          )}
        </fieldset>
      ))}
      <label className="mct__manual">
        <input type="checkbox" checked={forma.sigue} onChange={(e) => onForma({ ...forma, sigue: e.target.checked })} />
        Sigue bajo azulejo
      </label>
      <label className="mct__manual">
        <input type="checkbox" checked={forma.activa} onChange={(e) => onForma({ ...forma, activa: e.target.checked })} />
        Activa
      </label>
      <label className="mct__campo">
        Orden
        <input className="input" inputMode="numeric" value={forma.orden} onChange={(e) => /^[0-9]*$/.test(e.target.value) && onForma({ ...forma, orden: e.target.value })} />
      </label>
      {error && <ErrorBanner mensaje={error} />}
      <div className="row" style={{ gap: 8 }}>
        <button type="submit" className="btn btn--primary" disabled={!forma.nombre.trim() || crear.isPending || cambiar.isPending}>
          Guardar capa
        </button>
        <button type="button" className="btn" onClick={onCerrar}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

function BuscarConcepto({
  cara,
  onElegido,
}: {
  readonly cara: string;
  readonly onElegido: (c: { concepto_id: string; clave: string; descripcion: string }) => void;
}) {
  const [q, setQ] = useState('');
  const resultados = useBuscarConceptosApiV1CuantificadorCatalogoDeConceptosGet({ q: q.trim() || null, limite: 20 });
  return (
    <div className="capas-catalogo__busqueda">
      <input className="input" autoFocus value={q} placeholder="Clave o descripción…" aria-label={`Buscar concepto de ${cara}`} onChange={(e) => setQ(e.target.value)} />
      <ul aria-label={`Conceptos para ${cara}`}>
        {(resultados.data ?? []).map((c) => (
          <li key={c.concepto_id}>
            <button type="button" className="btn btn--ghost" onClick={() => onElegido({ concepto_id: c.concepto_id, clave: c.clave, descripcion: c.descripcion_corta ?? c.descripcion })}>
              <span className="mono">{c.clave}</span>
              <span>{c.descripcion_corta ?? c.descripcion}</span>
              <span className="text-mute text-xs">{c.unidad}</span>
            </button>
          </li>
        ))}
      </ul>
      {resultados.isSuccess && resultados.data.length === 0 && <p className="text-mute text-xs">Ningún concepto del catálogo coincide.</p>}
    </div>
  );
}
