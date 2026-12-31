/**
 * «Cómo se coloca» el vano (cerebro D-635): por **punto** (un clic y cae donde dice la rejilla de nueve puntos) o por
 * **línea** (dos clics y una altura); el **tipo** (puerta, ventana, cancel, arco, paso) y su **versión** del catálogo
 * (P-01 0.9 × 2.1…), que se edita y se guarda al escribir —cambia el catálogo para todas las obras; los vanos ya puestos
 * conservan sus medidas—. Se coloca solo sobre un tramo de muro de la red (fase 2.3). Cada tipo trae su concepto por pieza (puerta o ventana: se cuenta en piezas) y puede pedir
 * castillos en sus jambas; un vano concreto puede cambiar ambos desde su panel.
 */

import { useEffect, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  getListarVersionesApiV1VanosVersionGetQueryKey,
  useCambiarVersionApiV1VanosVersionVersionIdPatch,
  useProponerConceptoDelTipoApiV1VanosVersionVersionIdProponerConceptoPost,
  useProponerConceptosInicialesApiV1VanosVersionProponerConceptosPost,
  useCrearVersionApiV1VanosVersionPost,
  useListarVersionesApiV1VanosVersionGet,
  useQuitarVersionApiV1VanosVersionVersionIdDelete,
} from '@/api/generado/vanos-catalogo/vanos-catalogo';
import type { VersionDeVanoRespuesta } from '@/api/generado/modelo';
import { useListarElementosParametricosApiV1ElementosParametricosGet } from '@/api/generado/elementos-parametricos/elementos-parametricos';
import { queryClient } from '@/app/queryClient';

import { CampoDecimal } from './CampoDecimal';
import { LoQueLlevaElVano } from './LoQueLlevaElVano';
import { numeroTecleado } from './volumen';
import { FORMAS_DE_ABRIR_POR_TIPO, NOMBRE_DE_COMO_ABRE, TIPOS_DE_VANO, llevaAntepecho, type TipoDeVano } from './vanos';

/** Dónde del vano cae el clic: a lo largo del muro (i/c/d) y a lo ancho (i = una cara, c = centro, d = la otra). */
export interface AnclaDeVano {
  readonly h: 'i' | 'c' | 'd';
  readonly v: 'i' | 'c' | 'd';
}

export interface OpcionesDelVano {
  readonly modo: 'punto' | 'linea';
  readonly tipo: TipoDeVano;
  readonly versionId: string | null;
  readonly ancla: AnclaDeVano;
  /** Por línea: la altura (y el antepecho de una ventana). */
  readonly alturaLinea: number;
  readonly antepechoLinea: number;
  readonly piezas: number;
  /** Solo castillos: la clave del K del catálogo que se siembra. Vacío = el de la plantilla del muro. */
  readonly elementoRef: string;
  /** Con cuál de los tipos del artefacto (con o sin marco) se colocan las siguientes; vacío: el primero. */
  readonly tipoDeArtefacto: string;
}

export const OPCIONES_DE_VANO_INICIALES: OpcionesDelVano = {
  modo: 'punto',
  tipo: 'puerta',
  versionId: null,
  ancla: { h: 'c', v: 'c' },
  alturaLinea: 2.1,
  antepechoLinea: 0.9,
  piezas: 1,
  elementoRef: '',
  tipoDeArtefacto: '',
};

const NOMBRE_DEL_EJE: Readonly<Record<'i' | 'c' | 'd', string>> = { i: 'izquierda', c: 'centro', d: 'derecha' };
const TIPOS = Object.keys(TIPOS_DE_VANO) as TipoDeVano[];

interface Props {
  readonly opciones: OpcionesDelVano;
  readonly onCambiar: (cambio: Partial<OpcionesDelVano>) => void;
  readonly puedeDefinir: boolean;
  readonly hayObjetivo: boolean;
  readonly onAviso: (texto: string) => void;
  readonly onError: (texto: string) => void;
  readonly obraId: string;
  readonly onPonerEnLosQueEstan: (tipo: string | null) => void;
}

/** La versión que se coloca: la elegida o, si no, la primera de su tipo. */
export function versionDelVano(versiones: readonly VersionDeVanoRespuesta[], opciones: OpcionesDelVano): VersionDeVanoRespuesta | undefined {
  const delTipo = versiones.filter((v) => v.tipo === opciones.tipo);
  return delTipo.find((v) => v.id === opciones.versionId) ?? delTipo[0];
}

/** Valores que se piden más seguido: se eligen con un clic en vez de teclearlos. */
const ALTURAS_USUALES = [0.6, 0.9, 1.2, 1.5, 2.1, 2.4] as const;
/** «Del piso a la ventana» es el antepecho: 0 = parte del piso. */
const ANTEPECHOS_USUALES = [0, 0.5, 0.9, 1.0, 1.1, 1.2] as const;

function ValoresUsuales({ etiqueta, valores, actual, onElegir }: { readonly etiqueta: string; readonly valores: readonly number[]; readonly actual: number; readonly onElegir: (n: number) => void }) {
  return (
    <div className="opciones__fila" role="group" aria-label={etiqueta}>
      {valores.map((v) => (
        <button key={v} type="button" className={actual === v ? 'chip is-active' : 'chip'} aria-pressed={actual === v} onClick={() => onElegir(v)}>
          {v}
        </button>
      ))}
    </div>
  );
}

export function OpcionesDeVano({ opciones, onCambiar, puedeDefinir, hayObjetivo, onAviso, onError, obraId, onPonerEnLosQueEstan }: Props) {
  const lista = useListarVersionesApiV1VanosVersionGet();
  const catalogo = useListarElementosParametricosApiV1ElementosParametricosGet();
  const castillos = (catalogo.data ?? []).filter((e) => e.categoria === 'castillos');
  const crear = useCrearVersionApiV1VanosVersionPost<ErrorApi>();
  const cambiar = useCambiarVersionApiV1VanosVersionVersionIdPatch<ErrorApi>();
  const quitar = useQuitarVersionApiV1VanosVersionVersionIdDelete<ErrorApi>();
  const proponer = useProponerConceptoDelTipoApiV1VanosVersionVersionIdProponerConceptoPost<ErrorApi>();
  const proponerJuego = useProponerConceptosInicialesApiV1VanosVersionProponerConceptosPost<ErrorApi>();
  const versiones = lista.data ?? [];
  const delTipo = versiones.filter((v) => v.tipo === opciones.tipo);
  const version = versionDelVano(versiones, opciones);
  const esVentana = llevaAntepecho(opciones.tipo);
  const formasDeAbrir = FORMAS_DE_ABRIR_POR_TIPO[opciones.tipo] ?? [];

  const [clave, setClave] = useState('');
  const [ancho, setAncho] = useState('');
  const [alto, setAlto] = useState('');
  const [antepecho, setAntepecho] = useState('');
  useEffect(() => {
    if (!version) return;
    setClave(version.clave);
    setAncho(String(Number(version.ancho_m)));
    setAlto(String(Number(version.alto_m)));
    setAntepecho(String(Number(version.antepecho_m)));
  }, [version?.id, version?.clave, version?.ancho_m, version?.alto_m, version?.antepecho_m]); // eslint-disable-line react-hooks/exhaustive-deps

  const recargar = () => void queryClient.invalidateQueries({ queryKey: getListarVersionesApiV1VanosVersionGetQueryKey() });

  async function guardar(campo: 'clave' | 'ancho_m' | 'alto_m' | 'antepecho_m') {
    if (!version || !puedeDefinir) return;
    const cambios: Record<string, unknown> = {};
    if (campo === 'clave') {
      const c = clave.trim().toUpperCase();
      if (c === '') {
        onError('La clave no puede quedar vacía.');
        setClave(version.clave);
        return;
      }
      if (c === version.clave) return;
      cambios.clave = c;
    } else {
      const texto = campo === 'ancho_m' ? ancho : campo === 'alto_m' ? alto : antepecho;
      const n = numeroTecleado(texto);
      const actual = Number(version[campo]);
      if (campo !== 'antepecho_m' && !(n > 0)) {
        onError('El ancho y el alto del vano deben ser mayores que cero.');
        return;
      }
      if (n === actual) return;
      cambios[campo] = n;
    }
    try {
      await cambiar.mutateAsync({ versionId: version.id, data: cambios });
      recargar();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo guardar la versión.');
      recargar();
    }
  }

  async function pedirJambas(pide: boolean) {
    if (!version || !puedeDefinir) return;
    try {
      await cambiar.mutateAsync({ versionId: version.id, data: { jambas: pide } });
      recargar();
      void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/castillos') });
      onAviso(pide ? `Los vanos ${version.clave} llevan castillos en las jambas.` : `Los vanos ${version.clave} ya no piden castillos en las jambas.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo guardar las jambas.');
      recargar();
    }
  }

  /** Cómo abre el tipo: cambia el dibujo de los vanos puestos, ninguna medida. Elegir la activa la quita. */
  async function elegirComoAbre(forma: (typeof formasDeAbrir)[number]) {
    if (!version || !puedeDefinir) return;
    try {
      await cambiar.mutateAsync({ versionId: version.id, data: { como_abre: version.como_abre === forma ? null : forma } });
      recargar();
      void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/vanos') });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo guardar cómo abre.');
      recargar();
    }
  }

  async function proponerConcepto() {
    if (!version) return;
    try {
      const r = await proponer.mutateAsync({ versionId: version.id });
      recargar();
      onAviso(`Concepto ${r.propuesta_clave} propuesto: queda pendiente en la bandeja de Control de obra, que le da su clave. Mientras no se autorice, ${version.clave} no suma piezas.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo proponer el concepto.');
    }
  }

  async function proponerJuegoInicial() {
    try {
      const r = await proponerJuego.mutateAsync();
      recargar();
      onAviso(
        r.nuevas > 0
          ? `Se propusieron ${r.nuevas} conceptos por la bandeja de Control de obra (${r.piezas.length} por pieza y ${r.subcontratos.length} de subcontrato por m²): ahí reciben su clave definitiva.`
          : 'Los conceptos de ventanas, canceles y domos ya estaban propuestos.',
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudieron proponer los conceptos.');
    }
  }

  async function nueva() {
    try {
      const v = await crear.mutateAsync({ data: { tipo: opciones.tipo, copiar_de: version?.id ?? null } });
      recargar();
      onCambiar({ versionId: v.id });
      onAviso(`Versión ${v.clave} creada: ${TIPOS_DE_VANO[opciones.tipo].nombre} ${Number(v.ancho_m)} × ${Number(v.alto_m)} m. Queda en el catálogo para todas las obras.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo crear la versión.');
    }
  }

  async function eliminar() {
    if (!version) return;
    try {
      await quitar.mutateAsync({ versionId: version.id });
      recargar();
      onCambiar({ versionId: null });
      onAviso(`Versión ${version.clave} eliminada del catálogo.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo quitar la versión.');
    }
  }

  const enEnter = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') e.currentTarget.blur();
  };
  const chip = (activo: boolean, texto: React.ReactNode, onClick: () => void, clave: string, titulo?: string) => (
    <button key={clave} type="button" className={activo ? 'btn btn--sm btn--primary' : 'btn btn--sm'} aria-pressed={activo} title={titulo} onClick={onClick}>
      {texto}
    </button>
  );

  return (
    <section className="opciones" aria-label="Opciones del vano" style={{ display: 'grid', gap: 8, minWidth: 240 }}>
      <div className="text-xs text-mute">Cómo se coloca</div>
      <div className="row" style={{ gap: 4 }}>
        {chip(opciones.modo === 'punto', 'Por punto', () => onCambiar({ modo: 'punto' }), 'punto')}
        {chip(opciones.modo === 'linea', 'Por línea', () => onCambiar({ modo: 'linea' }), 'linea')}
      </div>

      <div className="text-xs text-mute">Tipo</div>
      <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
        {TIPOS.map((t) =>
          chip(opciones.tipo === t, TIPOS_DE_VANO[t].nombre, () => onCambiar({ tipo: t, versionId: null }), t, t === 'paso' ? 'vano sin puerta' : undefined),
        )}
      </div>

      {opciones.tipo === 'castillo' && (
        <label className="text-xs" style={{ display: 'grid', gap: 2 }}>
          Castillo que se siembra (tipo K)
          <select
            className="input"
            aria-label="Castillo que se siembra"
            value={opciones.elementoRef}
            onChange={(e) => onCambiar({ elementoRef: e.target.value })}
          >
            <option value="">El de la plantilla del muro</option>
            {castillos.map((e) => (
              <option key={e.clave} value={e.clave}>
                {e.clave} · {e.nombre}
              </option>
            ))}
          </select>
        </label>
      )}

      {opciones.modo === 'punto' && (
        <div className="row" style={{ gap: 10, alignItems: 'center' }}>
          <div
            role="group"
            aria-label="Punto de partida del vano"
            style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 22px)', gridTemplateRows: 'repeat(3, 22px)', gap: 3, padding: 5, border: '1px solid var(--c-line-strong)', borderRadius: 7 }}
          >
            {(['i', 'c', 'd'] as const).flatMap((v) =>
              (['i', 'c', 'd'] as const).map((h) => {
                const activo = opciones.ancla.h === h && opciones.ancla.v === v;
                return (
                  <button
                    key={`${h}${v}`}
                    type="button"
                    className={activo ? 'ancla is-activa' : 'ancla'}
                    aria-pressed={activo}
                    aria-label={`Punto de partida: ${NOMBRE_DEL_EJE[h]} · cara ${NOMBRE_DEL_EJE[v]}`}
                    title={h === 'c' && v === 'c' ? 'Centro' : `A lo largo: ${NOMBRE_DEL_EJE[h]} · A lo ancho: ${NOMBRE_DEL_EJE[v]}`}
                    style={{ width: 22, height: 22, padding: 0, borderRadius: 4, border: '1px solid var(--c-line-strong)', background: activo ? 'var(--c-accent)' : 'transparent' }}
                    onClick={() => onCambiar({ ancla: { h, v } })}
                  />
                );
              }),
            )}
          </div>
          <span className="text-xs text-mute">Punto que cae en tu clic</span>
        </div>
      )}

      {opciones.modo === 'punto' ? (
        <>
          <div className="text-xs text-mute">Versión</div>
          <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
            {delTipo.map((v) =>
              chip(
                version?.id === v.id,
                <>
                  {v.clave} <span className="text-mute">{Number(v.ancho_m)}×{Number(v.alto_m)}{Number(v.antepecho_m) > 0 ? ` ↑${Number(v.antepecho_m)}` : ''}</span>
                </>,
                () => onCambiar({ versionId: v.id }),
                v.id,
                `${v.clave} · ${Number(v.ancho_m)} × ${Number(v.alto_m)} m`,
              ),
            )}
            {puedeDefinir && (
              <button type="button" className="btn btn--sm" title="Nueva versión copiando la elegida" disabled={crear.isPending} onClick={() => void nueva()}>
                + Nueva
              </button>
            )}
            {puedeDefinir && delTipo.length > 1 && version && (
              <button type="button" className="btn btn--sm" aria-label={`Eliminar la versión ${version.clave}`} title={`Eliminar la versión ${version.clave} del catálogo`} onClick={() => void eliminar()}>
                🗑
              </button>
            )}
          </div>
          {opciones.tipo !== 'castillo' && version && (
            <div className="col gap-4" data-testid="concepto-del-tipo">
              <div className="text-xs text-mute">
                Concepto por pieza:{' '}
                {version.concepto_clave ? (
                  <span className="mono">{version.concepto_clave}</span>
                ) : version.propuesta_clave ? (
                  <span>propuesto ({version.propuesta_clave}), {version.propuesta_estado ?? 'pendiente'}</span>
                ) : (
                  <span>ninguno: no suma piezas</span>
                )}
              </div>
              <div className="text-xs text-mute" data-testid="subcontrato-del-tipo">
                Subcontrato por m²:{' '}
                {version.subcontrato_clave ? (
                  <span className="mono">{version.subcontrato_clave}</span>
                ) : version.propuesta_subcontrato_clave ? (
                  <span>propuesto ({version.propuesta_subcontrato_clave}), {version.propuesta_subcontrato_estado ?? 'pendiente'}</span>
                ) : (
                  <span>ninguno: no suma m²</span>
                )}
              </div>
              {puedeDefinir && (
                <button type="button" className="btn btn--sm" disabled={proponerJuego.isPending} title="Propone por la bandeja de conceptos nuevos una pieza por tipo y medida, y un subcontrato por m² por tipo" onClick={() => void proponerJuegoInicial()}>
                  Proponer conceptos iniciales
                </button>
              )}
              {!version.concepto_clave && !version.propuesta_clave && puedeDefinir && (
                <button type="button" className="btn btn--sm" disabled={proponer.isPending} onClick={() => void proponerConcepto()}>
                  Proponer concepto (bandeja)
                </button>
              )}
              <label className="text-xs row" style={{ gap: 6, alignItems: 'center' }} title="Pone un castillo a cada lado del vano, con la regla de colocación de la hoja">
                <input type="checkbox" aria-label="Castillos en las jambas de este tipo" checked={version.jambas === true} disabled={!puedeDefinir} onChange={(e) => void pedirJambas(e.target.checked)} />
                Castillos en las jambas
              </label>
            </div>
          )}
          <div className="text-xs text-mute">Versión · se guarda al escribir</div>
          <div className="row" style={{ gap: 6 }}>
            <label className="text-xs">
              Clave
              <input aria-label="Clave de la versión" style={{ width: 60 }} value={clave} disabled={!puedeDefinir} onChange={(e) => setClave(e.target.value)} onBlur={() => void guardar('clave')} onKeyDown={enEnter} />
            </label>
            <label className="text-xs">
              Ancho
              <input aria-label="Ancho de la versión (m)" inputMode="decimal" style={{ width: 52 }} value={ancho} disabled={!puedeDefinir} onChange={(e) => setAncho(e.target.value)} onBlur={() => void guardar('ancho_m')} onKeyDown={enEnter} />
            </label>
            <label className="text-xs">
              Alto
              <input aria-label="Alto de la versión (m)" inputMode="decimal" style={{ width: 52 }} value={alto} disabled={!puedeDefinir} onChange={(e) => setAlto(e.target.value)} onBlur={() => void guardar('alto_m')} onKeyDown={enEnter} />
            </label>
            {esVentana && (
              <label className="text-xs" title="Altura del piso al borde inferior de la ventana">
                Antep.
                <input aria-label="Antepecho de la versión (m)" inputMode="decimal" style={{ width: 52 }} value={antepecho} disabled={!puedeDefinir} onChange={(e) => setAntepecho(e.target.value)} onBlur={() => void guardar('antepecho_m')} onKeyDown={enEnter} />
              </label>
            )}
            <label className="text-xs" title="Cantidad idéntica">
              Cant.
              <input
                aria-label="Cantidad idéntica"
                inputMode="numeric"
                style={{ width: 40 }}
                value={String(opciones.piezas)}
                onChange={(e) => onCambiar({ piezas: Math.max(1, Math.round(numeroTecleado(e.target.value)) || 1) })}
              />
            </label>
          </div>
          {version && formasDeAbrir.length > 0 && (
            <>
              <div className="text-xs text-mute">Cómo abre{version.como_abre ? '' : ' · Sin elegir'}</div>
              <div className="row" role="group" aria-label="Cómo abre" style={{ gap: 4, flexWrap: 'wrap' }}>
                {formasDeAbrir.map((forma) => (
                  <button
                    key={forma}
                    type="button"
                    className={version.como_abre === forma ? 'btn btn--sm btn--primary' : 'btn btn--sm'}
                    aria-pressed={version.como_abre === forma}
                    disabled={!puedeDefinir || cambiar.isPending}
                    onClick={() => void elegirComoAbre(forma)}
                  >
                    {NOMBRE_DE_COMO_ABRE[forma]}
                  </button>
                ))}
              </div>
            </>
          )}
        </>
      ) : (
        <div style={{ display: 'grid', gap: 6 }}>
          <div className="row" style={{ gap: 8, alignItems: 'end' }}>
            <label className="text-xs">
              Altura (m)
              <CampoDecimal etiqueta="Altura del vano por línea (m)" valor={opciones.alturaLinea} onValor={(n) => onCambiar({ alturaLinea: n })} />
            </label>
            {esVentana && (
              <label className="text-xs">
                Del piso a la ventana (m) · AN
                <CampoDecimal etiqueta="Del piso a la ventana (m)" valor={opciones.antepechoLinea} onValor={(n) => onCambiar({ antepechoLinea: n })} />
              </label>
            )}
            {esVentana && (
              <label className="text-xs" title="La altura del cerramiento que marca el plano (CE): la altura de la ventana sale de CE menos el antepecho AN.">
                Cerramiento CE (m)
                <CampoDecimal
                  etiqueta="Altura del cerramiento CE (m)"
                  valor={Math.round((opciones.alturaLinea + opciones.antepechoLinea) * 1000) / 1000}
                  onValor={(ce) => onCambiar({ alturaLinea: Math.max(0, Math.round((ce - opciones.antepechoLinea) * 1000) / 1000) })}
                />
              </label>
            )}
          </div>
          {esVentana && (
            <div className="text-xs text-mute">
              Como en el plano: altura de la ventana = CE − AN. Con AN = {opciones.antepechoLinea} y CE ={' '}
              {Math.round((opciones.alturaLinea + opciones.antepechoLinea) * 1000) / 1000}, la ventana mide {opciones.alturaLinea} m.
            </div>
          )}
          <ValoresUsuales etiqueta="Alturas usuales" valores={ALTURAS_USUALES} actual={opciones.alturaLinea} onElegir={(n) => onCambiar({ alturaLinea: n })} />
          {esVentana && (
            <>
              <div className="text-xs text-mute">Del piso a la ventana (antepecho)</div>
              <ValoresUsuales etiqueta="Antepechos usuales" valores={ANTEPECHOS_USUALES} actual={opciones.antepechoLinea} onElegir={(n) => onCambiar({ antepechoLinea: n })} />
            </>
          )}
        </div>
      )}
      {version && !['castillo', 'domo', 'cancel_bano'].includes(opciones.tipo) && (
        <LoQueLlevaElVano
          obraId={obraId}
          version={version}
          tipo={opciones.tipoDeArtefacto}
          onTipo={(tipoDeArtefacto) => onCambiar({ tipoDeArtefacto })}
          puedeDefinir={puedeDefinir}
          onPonerEnLosQueEstan={onPonerEnLosQueEstan}
          onAviso={onAviso}
          onError={onError}
        />
      )}
      <div
        className="text-xs text-mute"
        title={`Descuenta ancho × alto de cada cara. ${TIPOS_DE_VANO[opciones.tipo].llegaAlPiso ? 'Parte del piso: también resta del largo.' : 'Se mide del antepecho hasta antepecho + alto; no resta del largo.'} Editar la versión cambia el catálogo; los vanos ya puestos conservan sus medidas.`}
      >
        {!hayObjetivo ? 'Traza un muro con «Trazar muro»: el vano se coloca sobre un tramo.' : opciones.modo === 'punto' ? 'Clic en el plano para colocar.' : 'Fija la altura y marca inicio y fin con 2 clics.'}
      </div>
    </section>
  );
}
