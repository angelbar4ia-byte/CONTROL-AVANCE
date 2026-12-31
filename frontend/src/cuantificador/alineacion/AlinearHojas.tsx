/**
 * Alinear la hoja de instalaciones con otra hoja del mismo nivel (`POST /planos/{id}/alineacion`, migración 0197).
 *
 * Las hojas no comparten origen: para que el recorrido de una instalación siga los muros de la hoja de arquitectura hay que decir **cómo se superponen**. Aquí se marcan DOS puntos homólogos
 * (la misma esquina o el mismo eje) en cada hoja; el servidor calcula la semejanza, muestra su error y SOLO deja confirmarla si cuadra con las escalas calibradas de las dos hojas.
 *
 * ## Cómo se ven las dos hojas sin romper el visor de una hoja a la vez
 *
 * El visor del Cuantificador trabaja con UNA hoja y no se toca. Esta pantalla es un cuadro aparte con **dos visores independientes lado a lado** (la hoja de instalaciones y la hoja base), cada
 * uno con su fondo, sus trazos y su zoom: es el mismo `Visor`, instanciado dos veces, sin estado compartido con el del Cuantificador. Un clic pone el punto (pegado al vértice más cercano: una
 * esquina es un vértice de muro); también se pueden teclear las coordenadas. En cuanto hay los cuatro puntos, los muros de la hoja base se dibujan sobre la hoja de instalaciones con el ajuste
 * calculado para VERLO antes de confirmar.
 *
 * **Los planos no se mueven** mientras el cuadro está abierto (si no, el clic cae donde ya no está la esquina): el cuadro se ancla arriba, los puntos, «Quitar los puntos» y el campo para teclear
 * tienen su lugar reservado, y el aviso de error y el resultado van debajo de los planos, en una zona que no se encoge (con el cuerpo desplazado, el navegador recortaría el desplazamiento).
 *
 * Lo mínimo usable: dos puntos por hoja (no tres ni más), sin ajustar los puntos arrastrándolos (se vuelven a marcar) y sin transparencia entre las dos hojas.
 */

import { useEffect, useMemo, useRef, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useArchivoDePlanoApiV1PlanosPlanoIdArchivoGet, useListarPlanosApiV1ObrasObraIdPlanosGet, useTrazosDePlanoApiV1PlanosPlanoIdTrazosGet } from '@/api/generado/cuantificacion/cuantificacion';
import {
  getAlineacionDeLaHojaApiV1PlanosPlanoIdAlineacionGetQueryKey,
  useAlineacionDeLaHojaApiV1PlanosPlanoIdAlineacionGet,
  useCalcularOConfirmarAlineacionApiV1PlanosPlanoIdAlineacionPost,
} from '@/api/generado/alineacion-de-hojas/alineacion-de-hojas';
import { useVerRedApiV1PlanosPlanoIdRedDeMurosGet } from '@/api/generado/red-de-muros/red-de-muros';
import type { PlanoDetalleRespuesta, PropuestaDeAlineacion } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { puntosDe, type Punto } from '../geometria';
import { useImagenDePdf } from '../pdf';
import { refrescarAutotrazo, vertices } from '../salidas/autotrazo';
import { Visor, type TrazoVisible } from '../Visor';
import { murosAlineados, pegarAlVertice, textoDelError } from './alineacion';

const ES_IMAGEN = /\.(png|jpe?g|webp)$/i;
const ES_PDF = /\.pdf$/i;
/** Cuántos píxeles de pantalla se «pega» el clic al vértice más cercano. */
const RADIO_DE_PEGADO_PX = 12;
const COLOR_DE_LOS_MUROS_ALINEADOS = '#d9480f';

interface HojaProps {
  readonly plano: PlanoDetalleRespuesta;
  readonly titulo: string;
  readonly testid: string;
  readonly puntos: readonly Punto[];
  readonly onPuntos: (puntos: Punto[]) => void;
  /** Trazos de otra hoja ya llevados a esta (la vista previa de la alineación). */
  readonly superpuestos?: readonly { readonly id: string; readonly geometry: { readonly type?: unknown; readonly coordinates?: unknown } }[];
}

function HojaMarcable({ plano, titulo, testid, puntos, onPuntos, superpuestos = [] }: HojaProps) {
  const esImagen = ES_IMAGEN.test(plano.archivo_url);
  const esPdf = ES_PDF.test(plano.archivo_url);
  const archivo = useArchivoDePlanoApiV1PlanosPlanoIdArchivoGet(plano.id, { query: { enabled: esImagen || esPdf, retry: false, staleTime: 5 * 60_000 } });
  const pdf = useImagenDePdf(esPdf ? (archivo.data?.url ?? null) : null);
  const fondoUrl = esImagen ? (archivo.data?.url ?? null) : esPdf ? pdf.url : null;
  const trazosConsulta = useTrazosDePlanoApiV1PlanosPlanoIdTrazosGet(plano.id);
  const propios = useMemo<TrazoVisible[]>(
    () => (trazosConsulta.data?.features ?? []).filter((f) => !f.properties.propuesta).map((f) => ({ id: f.id, geometry: f.geometry, porRevisar: false, aprobado: false })),
    [trazosConsulta.data],
  );
  const vertices_ = useMemo(() => propios.flatMap((t) => puntosDe(t.geometry)), [propios]);
  const todos = useMemo<TrazoVisible[]>(
    () => [...propios, ...superpuestos.map((s) => ({ id: s.id, geometry: s.geometry, porRevisar: false, aprobado: false, color: COLOR_DE_LOS_MUROS_ALINEADOS, resaltado: true }))],
    [propios, superpuestos],
  );
  const [texto, setTexto] = useState('');
  const escrito = texto.trim() === '' ? null : vertices(texto);

  return (
    <section className="col gap-8" data-testid={testid} aria-label={titulo} style={{ minWidth: 0 }}>
      <strong className="text-sm">{titulo}</strong>
      <div style={{ position: 'relative', height: 360, border: '1px solid var(--c-border, #ccc)', borderRadius: 6, overflow: 'hidden' }}>
        <Visor
          claveDePlano={plano.id}
          fondoUrl={fondoUrl}
          hojaPdf={pdf.hoja}
          trazos={todos}
          notas={[]}
          seleccion={null}
          herramienta="poligono"
          borrador={[]}
          marcas={puntos}
          onSeleccionar={() => undefined}
          onPunto={(p) => onPuntos(puntos.length >= 2 ? [p] : [...puntos, p])}
          asistir={(p, porPixel) => ({ punto: pegarAlVertice(p, vertices_, RADIO_DE_PEGADO_PX * porPixel), referencia: null })}
        />
      </div>
      {/* Alto de dos renglones y el botón siempre en su sitio (oculto sin puntos): marcar o quitar puntos no empuja el plano de abajo cuando las hojas se apilan. */}
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, max-content) max-content', gap: 8, alignItems: 'center', minHeight: '2.8em', lineHeight: 1.4 }}>
        <span className="text-xs" data-testid={`${testid}-puntos`}>
          {puntos.length === 0 ? 'Marca dos puntos (un clic en cada uno).' : puntos.map((p, i) => `Punto ${i + 1}: (${p[0].toFixed(2)}, ${p[1].toFixed(2)})`).join(' · ')}
        </span>
        <button type="button" className="btn btn--sm" style={{ visibility: puntos.length > 0 ? 'visible' : 'hidden' }} onClick={() => onPuntos([])}>
          Quitar los puntos
        </button>
      </div>
      {/* Reserva el renglón del campo: abrirlo no empuja lo de abajo. */}
      <details style={{ minHeight: 56 }}>
        <summary className="text-xs">Teclear las coordenadas</summary>
        <div className="row" style={{ gap: 6, alignItems: 'center' }}>
          <input
            className="input input--mono"
            aria-label={`Coordenadas de los dos puntos (${titulo})`}
            placeholder="x y; x y"
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
          <button
            type="button"
            className="btn btn--sm"
            disabled={escrito === null || escrito.length !== 2}
            aria-label={`Usar las coordenadas (${titulo})`}
            onClick={() => {
              if (escrito !== null && escrito.length === 2) onPuntos(escrito.map(([x, y]) => [x, y] as Punto));
            }}
          >
            Usar
          </button>
        </div>
      </details>
    </section>
  );
}

interface Props {
  readonly obraId: string;
  readonly planoId: string;
  readonly onCerrar: () => void;
  readonly onConfirmada: (aviso: string) => void;
}

/** La caja crece con lo que trae y ya no se encoge mientras el cuadro siga abierto. */
function useSinEncoger() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const caja = ref.current;
    if (caja === null || typeof ResizeObserver === 'undefined') return;
    const observador = new ResizeObserver(() => {
      caja.style.minHeight = `${caja.offsetHeight}px`;
    });
    observador.observe(caja);
    return () => observador.disconnect();
  }, []);
  return ref;
}

export function AlinearHojas({ obraId, planoId, onCerrar, onConfirmada }: Props) {
  const planos = useListarPlanosApiV1ObrasObraIdPlanosGet<PlanoDetalleRespuesta[], ErrorApi>(obraId, { query: { enabled: obraId !== '' } });
  const estado = useAlineacionDeLaHojaApiV1PlanosPlanoIdAlineacionGet(planoId);
  const calcular = useCalcularOConfirmarAlineacionApiV1PlanosPlanoIdAlineacionPost<ErrorApi>();
  const hoja = (planos.data ?? []).find((p) => p.id === planoId);
  const candidatas = estado.data?.candidatas ?? [];
  const [baseElegida, setBaseElegida] = useState<string>('');
  const baseId = baseElegida !== '' ? baseElegida : (estado.data?.hoja_base_sugerida ?? '');
  const base = (planos.data ?? []).find((p) => p.id === baseId);
  const [puntosHoja, setPuntosHoja] = useState<Punto[]>([]);
  const [puntosBase, setPuntosBase] = useState<Punto[]>([]);
  const [propuesta, setPropuesta] = useState<PropuestaDeAlineacion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const debajoDeLosPlanos = useSinEncoger();

  // Con los dos pares marcados se calcula (sin guardar) y se ve el error y la superposición.
  const listo = baseId !== '' && puntosHoja.length === 2 && puntosBase.length === 2;
  const { mutateAsync } = calcular;
  useEffect(() => {
    setPropuesta(null);
    if (!listo) return;
    let vigente = true;
    setError(null);
    mutateAsync({
      planoId,
      data: { plano_base_id: baseId, puntos_hoja: puntosHoja.map(([x, y]) => [x, y]), puntos_base: puntosBase.map(([x, y]) => [x, y]), confirmar: false },
    }).then(
      (p) => {
        if (vigente) setPropuesta(p);
      },
      (err: unknown) => {
        if (vigente) setError(err instanceof Error ? err.message : 'No se pudo calcular la alineación.');
      },
    );
    return () => {
      vigente = false;
    };
  }, [listo, baseId, planoId, puntosHoja, puntosBase, mutateAsync]);

  const red = useVerRedApiV1PlanosPlanoIdRedDeMurosGet(baseId, base ? { version_plano: base.version } : undefined, { query: { enabled: baseId !== '' && base !== undefined } });
  const superpuestos = useMemo(() => (propuesta?.ajuste && red.data ? murosAlineados(red.data, propuesta.ajuste) : []), [propuesta, red.data]);

  /** Lo marcado, el resultado y el aviso eran de la base anterior: con otra hoja se empieza de nuevo (los puntos de esta hoja se conservan). */
  function elegirBase(id: string) {
    setBaseElegida(id);
    setPuntosBase([]);
    setPropuesta(null);
    setError(null);
  }

  async function confirmar() {
    if (!listo) return;
    setError(null);
    try {
      const r = await calcular.mutateAsync({
        planoId,
        data: { plano_base_id: baseId, puntos_hoja: puntosHoja.map(([x, y]) => [x, y]), puntos_base: puntosBase.map(([x, y]) => [x, y]), confirmar: true },
      });
      void queryClient.invalidateQueries({ queryKey: getAlineacionDeLaHojaApiV1PlanosPlanoIdAlineacionGetQueryKey(planoId) });
      refrescarAutotrazo();
      onConfirmada(`Alineación confirmada con «${r.plano_base_nombre}»: los recorridos automáticos de esta hoja se rehicieron por sus muros.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo confirmar la alineación.');
    }
  }

  return (
    <div className="scrim" onClick={onCerrar}>
      {/* Anclado arriba y no centrado: al crecer o encogerse lo de abajo, los planos se quedan donde están. */}
      <div className="modal" style={{ width: 'min(1240px, 96vw)', marginTop: 16, marginBottom: 'auto' }} onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label="Alinear con otra hoja" data-testid="alinear-hojas">
        <div className="sheet__header">
          <div>
            <h2 className="sheet__title">Alinear con otra hoja</h2>
            <div className="text-mute text-xs mono">POST /planos/{'{id}'}/alineacion · migración 0197</div>
          </div>
          <button type="button" className="btn btn--ghost btn--icon" onClick={onCerrar} aria-label="Cerrar">
            ✕
          </button>
        </div>
        {/* El hueco de la barra de desplazamiento se reserva: si no, al aparecer cambiaría el ancho de los planos. */}
        <div className="sheet__body col gap-12" style={{ scrollbarGutter: 'stable' }}>
          <p className="text-sm">
            Las hojas no comparten origen. Marca <strong>dos puntos homólogos</strong> (la misma esquina o el mismo eje) en esta hoja y en la hoja base, lo más lejos que puedas uno del otro. Si el ajuste cuadra con las
            escalas calibradas de las dos hojas, los recorridos de las instalaciones seguirán los muros de la hoja base.
          </p>
          {candidatas.length === 0 && estado.data !== undefined && (
            <p className="text-mute text-xs" data-testid="alinear-sin-candidatas">
              Esta hoja no tiene otras hojas en su nivel (o no tiene nivel asignado): asigna el mismo nivel a la hoja base para poder alinearlas.
            </p>
          )}
          <label className="field">
            <span className="field__label">Hoja base (por defecto, la de arquitectura del nivel)</span>
            <select className="input" data-testid="alinear-hoja-base" aria-label="Hoja base" value={baseId} onChange={(e) => elegirBase(e.target.value)}>
              {baseId === '' && <option value="">Elige la hoja base…</option>}
              {candidatas.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.nombre}
                  {c.escala_m_por_unidad == null ? ' (sin escala calibrada)' : ''}
                </option>
              ))}
            </select>
          </label>
          {hoja !== undefined && base !== undefined ? (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 12 }}>
              <HojaMarcable plano={hoja} titulo={`Esta hoja: ${hoja.nombre}`} testid="alinear-hoja" puntos={puntosHoja} onPuntos={setPuntosHoja} superpuestos={superpuestos} />
              <HojaMarcable key={base.id} plano={base} titulo={`Hoja base: ${base.nombre}`} testid="alinear-base" puntos={puntosBase} onPuntos={setPuntosBase} />
            </div>
          ) : (
            <p className="text-mute text-xs">{baseId === '' ? 'Elige la hoja base para ver las dos hojas.' : 'Cargando las hojas…'}</p>
          )}
          <div ref={debajoDeLosPlanos} className="col gap-12" style={{ flexShrink: 0 }}>
            {error && <ErrorBanner mensaje={error} />}
            <div data-testid="alinear-resultado" data-aceptable={propuesta ? String(propuesta.aceptable) : 'pendiente'} className="col gap-4">
              {!listo && <span className="text-mute text-xs">Marca dos puntos en cada hoja: el error de ajuste se calcula solo.</span>}
              {propuesta?.ajuste && <span className="text-sm">{textoDelError(propuesta.ajuste)}</span>}
              {propuesta?.ajuste && (
                <span className="text-xs text-mute">
                  Escala del ajuste {propuesta.ajuste.escala.toPrecision(5)} · giro {propuesta.ajuste.giro_grados.toFixed(2)}°. Los muros de la hoja base se ven en naranja sobre esta hoja: si no caen sobre sus muros,
                  revisa los puntos.
                </span>
              )}
              {propuesta?.rechazos.map((r) => (
                <span key={r} className="text-sm" role="alert" style={{ color: 'var(--c-danger, #c92a2a)' }}>
                  {r}
                </span>
              ))}
              {propuesta?.aceptable && (
                <span className="text-sm" data-testid="alinear-aceptable">
                  El ajuste cuadra con las escalas calibradas: se puede confirmar.
                </span>
              )}
            </div>
          </div>
        </div>
        <div className="sheet__footer">
          <button type="button" className="btn" onClick={onCerrar}>
            Cancelar
          </button>
          <button type="button" className="btn btn--primary" data-testid="alinear-confirmar" disabled={!propuesta?.aceptable || calcular.isPending} onClick={() => void confirmar()}>
            {calcular.isPending ? 'Calculando…' : 'Confirmar la alineación'}
          </button>
        </div>
      </div>
    </div>
  );
}
