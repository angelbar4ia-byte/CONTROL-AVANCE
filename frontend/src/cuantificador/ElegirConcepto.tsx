/**
 * «Elegir concepto»: la guía para medir cuando todavía no hay un concepto en mano.
 *
 * Dos caminos: elegir uno que ya existe en el catálogo COMPLETO o pedir uno nuevo. Elegir uno que la obra aún no
 * tiene le pone su partida (sin cantidad) y eso lo hacen solo Control de obra y Costos (P4); los demás roles eligen
 * entre lo que la obra ya tiene y, para lo demás, piden el concepto. Pedirlo NO lo mete al catálogo: es una solicitud
 * que Control de obra autoriza (con su clave definitiva) o rechaza; mientras tanto se mide con la clave provisional y
 * lo medido queda ligado a la solicitud. Si la rechaza, la partida queda «por reasignar» y `ReasignarConcepto` le pone
 * el concepto correcto del catálogo sin perder lo medido.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useBuscarConceptosApiV1CuantificadorCatalogoDeConceptosGet,
  useOpcionesDeSolicitudApiV1CuantificadorOpcionesDeSolicitudGet,
  usePonerConceptoEnLaObraApiV1ObrasObraIdCuantificadorConceptosConceptoIdActividadPost,
  useReasignarConceptoApiV1ObrasObraIdCuantificadorActividadesActividadIdReasignarConceptoPost,
  useSolicitarConceptoNuevoApiV1CuantificadorSolicitudesDeConceptoPost,
} from '@/api/generado/catalogo-guia/catalogo-guia';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { Sheet } from '@/lib/Sheet';

export type ModoDeElegir = 'catalogo' | 'crear';

interface Props {
  readonly obraId: string;
  readonly modoInicial: ModoDeElegir;
  /** Todos los roles que trazan piden conceptos nuevos (P4: también supervisor y super intendente); el servidor lo impone con 403. */
  readonly puedeSolicitar: boolean;
  /** Solo Control de obra y Costos ponen en la obra un concepto del catálogo que aún no tiene (P4); los demás piden uno con «Crear concepto». El servidor responde 403. */
  readonly puedePonerEnLaObra: boolean;
  readonly onCerrar: () => void;
  /** La partida con la que se mide desde ahora (existente, recién puesta o la de la solicitud). */
  readonly onElegido: (actividadId: string, aviso: string) => void;
}

export function ElegirConcepto({ obraId, modoInicial, puedeSolicitar, puedePonerEnLaObra, onCerrar, onElegido }: Props) {
  const [modo, setModo] = useState<ModoDeElegir>(puedeSolicitar ? modoInicial : 'catalogo');
  return (
    <Sheet titulo="Elegir concepto" subtitulo="Catálogo de conceptos" onCerrar={onCerrar}>
      <div className="sheet__body" style={{ display: 'grid', gap: 10 }}>
        <div role="tablist" aria-label="Cómo elegir el concepto" className="row" style={{ gap: 6 }}>
          <button
            type="button"
            role="tab"
            aria-selected={modo === 'catalogo'}
            className={`btn btn--sm ${modo === 'catalogo' ? 'btn--primary' : ''}`}
            onClick={() => setModo('catalogo')}
          >
            Elegir del catálogo
          </button>
          {puedeSolicitar && (
            <button
              type="button"
              role="tab"
              aria-selected={modo === 'crear'}
              className={`btn btn--sm ${modo === 'crear' ? 'btn--primary' : ''}`}
              onClick={() => setModo('crear')}
            >
              Crear concepto
            </button>
          )}
        </div>
        {modo === 'catalogo' ? (
          <BuscarEnElCatalogo obraId={obraId} puedePonerEnLaObra={puedePonerEnLaObra} puedeSolicitar={puedeSolicitar} onElegido={onElegido} />
        ) : (
          <SolicitarConcepto obraId={obraId} onElegido={onElegido} />
        )}
      </div>
    </Sheet>
  );
}

function mensajeDe(err: unknown, porDefecto: string): string {
  return err instanceof Error && err.message ? err.message : porDefecto;
}

function BuscarEnElCatalogo({ obraId, puedePonerEnLaObra, puedeSolicitar, onElegido }: Pick<Props, 'obraId' | 'onElegido' | 'puedePonerEnLaObra' | 'puedeSolicitar'>) {
  const qc = useQueryClient();
  const [q, setQ] = useState('');
  const [error, setError] = useState<string | null>(null);
  const resultados = useBuscarConceptosApiV1CuantificadorCatalogoDeConceptosGet({ q: q.trim() || null, obra_id: obraId, limite: 40 });
  const poner = usePonerConceptoEnLaObraApiV1ObrasObraIdCuantificadorConceptosConceptoIdActividadPost<ErrorApi>();

  async function elegir(conceptoId: string, clave: string, actividadId: string | null | undefined) {
    setError(null);
    try {
      let id = actividadId ?? null;
      if (id === null) {
        const creada = await poner.mutateAsync({ obraId, conceptoId });
        id = creada.actividad_id;
        void qc.invalidateQueries({ predicate: (k) => /actividades|cuantificacion|catalogo-de-conceptos/.test(JSON.stringify(k.queryKey)) });
      }
      onElegido(id, `Midiendo con ${clave}.`);
    } catch (err) {
      setError(mensajeDe(err, 'No se pudo poner el concepto en la obra.'));
    }
  }

  return (
    <>
      <label className="text-sm">
        Buscar en el catálogo completo
        <input
          autoFocus
          value={q}
          placeholder="Clave o descripción…"
          aria-label="Buscar concepto en el catálogo"
          onChange={(e) => setQ(e.target.value)}
        />
      </label>
      {!puedePonerEnLaObra && (
        <p className="text-mute text-sm" data-testid="aviso-sin-poner" style={{ margin: 0 }}>
          Solo Control de obra y Costos ponen en la obra un concepto del catálogo. Aquí eliges los que la obra ya tiene
          {puedeSolicitar ? '; si falta uno, pídelo con «Crear concepto» y Control de obra lo revisa.' : '.'}
        </p>
      )}
      {error && <ErrorBanner mensaje={error} />}
      <ul aria-label="Conceptos del catálogo" style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 4 }}>
        {(resultados.data ?? []).map((c) => (
          <li key={c.concepto_id}>
            <button
              type="button"
              className="btn btn--ghost"
              style={{ width: '100%', textAlign: 'left', display: 'grid', gridTemplateColumns: 'minmax(70px,auto) 1fr auto', gap: 8 }}
              disabled={poner.isPending || (!puedePonerEnLaObra && !c.actividad_id)}
              title={!puedePonerEnLaObra && !c.actividad_id ? 'La obra aún no tiene este concepto: solo Control de obra y Costos lo ponen; tú puedes pedirlo.' : undefined}
              onClick={() => void elegir(c.concepto_id, c.clave, c.actividad_id)}
            >
              <span className="mono">{c.clave}</span>
              <span>{c.descripcion_corta ?? c.descripcion}</span>
              <span className="text-mute text-xs">
                {c.unidad ?? ''}
                {c.actividad_id ? ' · en la obra' : puedePonerEnLaObra ? '' : ' · no está en la obra'}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {resultados.isSuccess && (resultados.data ?? []).length === 0 && (
        <p className="text-mute text-sm" style={{ margin: 0 }}>
          Ningún concepto del catálogo coincide.
        </p>
      )}
    </>
  );
}

function SolicitarConcepto({ obraId, onElegido }: Pick<Props, 'obraId' | 'onElegido'>) {
  const qc = useQueryClient();
  const opciones = useOpcionesDeSolicitudApiV1CuantificadorOpcionesDeSolicitudGet();
  const solicitar = useSolicitarConceptoNuevoApiV1CuantificadorSolicitudesDeConceptoPost<ErrorApi>();
  const [clave, setClave] = useState('');
  const [descripcion, setDescripcion] = useState('');
  const [unidadId, setUnidadId] = useState('');
  const [familiaId, setFamiliaId] = useState('');
  const [error, setError] = useState<string | null>(null);
  const completo = clave.trim() !== '' && descripcion.trim() !== '' && unidadId !== '';

  async function enviar() {
    setError(null);
    try {
      const r = await solicitar.mutateAsync({
        data: {
          clave: clave.trim(),
          descripcion: descripcion.trim(),
          unidad_id: unidadId,
          familia_id: familiaId || null,
          obra_id: obraId,
        },
      });
      void qc.invalidateQueries({ predicate: (k) => /actividades|cuantificacion|propuestas-de-estructura/.test(JSON.stringify(k.queryKey)) });
      const aviso = `Solicitud de concepto ${r.clave_provisional} enviada a Control de obra; se mide con la clave provisional.`;
      if (r.actividad_id) onElegido(r.actividad_id, aviso);
      else setError('La solicitud se envió, pero no se pudo ligar a la obra.');
    } catch (err) {
      setError(mensajeDe(err, 'No se pudo enviar la solicitud.'));
    }
  }

  return (
    <form
      aria-label="Solicitud de concepto"
      style={{ display: 'grid', gap: 8 }}
      onSubmit={(e) => {
        e.preventDefault();
        if (completo) void enviar();
      }}
    >
      <p className="text-mute text-sm" style={{ margin: 0 }}>
        El concepto nuevo no entra al catálogo: Control de obra lo autoriza y le da su clave definitiva, o lo rechaza. Mientras tanto se mide con
        esta clave.
      </p>
      <label>
        Clave propuesta
        <input value={clave} maxLength={60} onChange={(e) => setClave(e.target.value)} />
      </label>
      <label>
        Descripción
        <input value={descripcion} onChange={(e) => setDescripcion(e.target.value)} />
      </label>
      <label>
        Unidad
        <select value={unidadId} onChange={(e) => setUnidadId(e.target.value)}>
          <option value="">Elige la unidad…</option>
          {(opciones.data?.unidades ?? []).map((u) => (
            <option key={u.id} value={u.id}>
              {u.clave} · {u.nombre}
            </option>
          ))}
        </select>
      </label>
      <label>
        Familia
        <select value={familiaId} onChange={(e) => setFamiliaId(e.target.value)}>
          <option value="">Sin familia</option>
          {(opciones.data?.familias ?? []).map((f) => (
            <option key={f.id} value={f.id}>
              {f.clave} · {f.nombre}
            </option>
          ))}
        </select>
      </label>
      {error && <ErrorBanner mensaje={error} />}
      <button type="submit" className="btn btn--primary" disabled={!completo || solicitar.isPending}>
        Enviar solicitud a Control de obra
      </button>
    </form>
  );
}

interface PropsDeReasignar {
  readonly obraId: string;
  /** La partida «por reasignar»: su clave provisional y la unidad en que se midió (el concepto correcto la comparte). */
  readonly partida: { readonly id: string; readonly clave: string; readonly unidad: string };
  readonly onCerrar: () => void;
  readonly onReasignada: (aviso: string) => void;
}

const mismaUnidad = (a: string, b: string | null | undefined) => a.trim().toLowerCase() === (b ?? '').trim().toLowerCase();

/** Reasignar: a la partida de una solicitud RECHAZADA se le pone el concepto correcto del catálogo. Es la misma partida: lo medido se conserva. */
export function ReasignarConcepto({ obraId, partida, onCerrar, onReasignada }: PropsDeReasignar) {
  const qc = useQueryClient();
  const [q, setQ] = useState('');
  const [error, setError] = useState<string | null>(null);
  const resultados = useBuscarConceptosApiV1CuantificadorCatalogoDeConceptosGet({ q: q.trim() || null, obra_id: obraId, limite: 40 });
  const reasignar = useReasignarConceptoApiV1ObrasObraIdCuantificadorActividadesActividadIdReasignarConceptoPost<ErrorApi>();

  async function elegir(conceptoId: string) {
    setError(null);
    try {
      const r = await reasignar.mutateAsync({ obraId, actividadId: partida.id, data: { concepto_id: conceptoId } });
      void qc.invalidateQueries({ predicate: (k) => /actividades|cuantificacion|catalogo-de-conceptos/.test(JSON.stringify(k.queryKey)) });
      onReasignada(`Partida reasignada a ${r.clave}; lo medido se conservó.`);
    } catch (err) {
      setError(mensajeDe(err, 'No se pudo reasignar el concepto.'));
    }
  }

  return (
    <Sheet titulo="Reasignar concepto" subtitulo={`Partida ${partida.clave} · solicitud rechazada`} onCerrar={onCerrar}>
      <div className="sheet__body" style={{ display: 'grid', gap: 10 }}>
        <p className="text-mute text-sm" style={{ margin: 0 }}>
          Control de obra rechazó este concepto. Elige el correcto del catálogo: lo medido en la partida se conserva y pasa a contar con él. Debe medirse en {partida.unidad || 'la misma unidad'}{' '}
          y la obra no debe medirlo ya en otra partida.
        </p>
        <label className="text-sm">
          Buscar en el catálogo completo
          <input autoFocus value={q} placeholder="Clave o descripción…" aria-label="Buscar el concepto correcto" onChange={(e) => setQ(e.target.value)} />
        </label>
        {error && <ErrorBanner mensaje={error} />}
        <ul aria-label="Conceptos del catálogo para reasignar" style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 4 }}>
          {(resultados.data ?? []).map((c) => {
            const otraUnidad = partida.unidad !== '' && !mismaUnidad(partida.unidad, c.unidad);
            const yaEnLaObra = !!c.actividad_id;
            const motivo = otraUnidad ? `Se mide en ${c.unidad ?? 'otra unidad'}, no en ${partida.unidad}.` : yaEnLaObra ? 'La obra ya lo mide en otra partida.' : undefined;
            return (
              <li key={c.concepto_id}>
                <button
                  type="button"
                  className="btn btn--ghost"
                  style={{ width: '100%', textAlign: 'left', display: 'grid', gridTemplateColumns: 'minmax(70px,auto) 1fr auto', gap: 8 }}
                  disabled={reasignar.isPending || motivo !== undefined}
                  title={motivo}
                  onClick={() => void elegir(c.concepto_id)}
                >
                  <span className="mono">{c.clave}</span>
                  <span>{c.descripcion_corta ?? c.descripcion}</span>
                  <span className="text-mute text-xs">
                    {c.unidad ?? ''}
                    {motivo ? ` · ${otraUnidad ? 'otra unidad' : 'ya en la obra'}` : ''}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
        {resultados.isSuccess && (resultados.data ?? []).length === 0 && (
          <p className="text-mute text-sm" style={{ margin: 0 }}>
            Ningún concepto del catálogo coincide.
          </p>
        )}
      </div>
    </Sheet>
  );
}
