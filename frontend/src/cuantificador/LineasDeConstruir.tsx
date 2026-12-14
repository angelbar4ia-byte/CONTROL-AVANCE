/**
 * Las líneas que se construyen desde la paleta Construir (retiro de los «Usar como…», plan 3.1): **escalera**,
 * **cimiento** (muro de cimentación de piedra), **zapata corrida** y **muro de concreto**.
 *
 * Antes, un trazo ya dibujado se «asignaba» a uno de estos usos desde su detalle. Ahora se elige la herramienta en
 * Construir, se capturan sus datos (losa, cota de desplante, espesor…) y la línea que se trace nace ya como ese elemento:
 * se guarda el trazo y se llama al MISMO endpoint que usaba la asignación, con el mismo cuerpo. Las cantidades las sigue
 * calculando solo el servidor (`domain/cuantificacion/aportes.py`); aquí no se calcula nada.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { queryClient } from '@/app/queryClient';
import type { ZonaDeLosa } from '@/api/generado/modelo';
import { useAgregarCimientoApiV1ZonasDeLosaZonaIdCimientosPost } from '@/api/generado/cimientos/cimientos';
import { useAgregarEscaleraApiV1ZonasDeLosaZonaIdEscalerasPost } from '@/api/generado/escaleras/escaleras';
import { useAgregarMuroDeConcretoApiV1ZonasDeLosaZonaIdMurosDeConcretoPost } from '@/api/generado/muros-de-concreto/muros-de-concreto';
import { useAgregarZapataCorridaApiV1ZonasDeLosaZonaIdZapatasCorridasPost } from '@/api/generado/zapatas-corridas/zapatas-corridas';
import { cotaOpcional, refrescarCimientos } from './CimientosDeLaZona';
import { refrescarMurosDeConcreto } from './MurosDeConcretoDeLaZona';
import { refrescarZapatasCorridas } from './ZapatasCorridasDeLaZona';
import type { TipoDeNivel } from './paletas';

/** Lo que pide el plano cuando se está construyendo una línea con concepto: la losa y los datos del tipo. */
export type LineaPorConstruir =
  | { readonly tipo: 'escalera'; readonly zonaId: string; readonly nombre: string }
  | { readonly tipo: 'cimiento'; readonly zonaId: string; readonly nombre: string; readonly cotaDesplanteM?: number; readonly puntoNivelId?: string }
  | {
      readonly tipo: 'zapata_corrida';
      readonly zonaId: string;
      readonly nombre: string;
      readonly cotaDesplanteM?: number;
      readonly puntoNivelId?: string;
      readonly anchoCm?: number;
      readonly peralteCm?: number;
    }
  | { readonly tipo: 'muro_concreto'; readonly zonaId: string; readonly nombre: string; readonly espesorCm?: number };

export type TipoDeLinea = LineaPorConstruir['tipo'];

export function esLineaPorConstruir(c: { readonly tipo: string } | null): c is LineaPorConstruir {
  return c !== null && (c.tipo === 'escalera' || c.tipo === 'cimiento' || c.tipo === 'zapata_corrida' || c.tipo === 'muro_concreto');
}

interface Descripcion {
  readonly nombre: string;
  /** Cómo se llama el trazo en el aviso: «escalera», «cimiento»… */
  readonly objeto: string;
  /** «del cimiento», «de la zapata corrida»…: para rotular los campos. */
  readonly de: string;
  readonly niveles: readonly TipoDeNivel[];
}

/**
 * Qué líneas ofrece cada nivel de la hoja. El muro de concreto de la cimentación es un tipo de tramo de la red
 * (`CimentacionDeRed`), no esta herramienta. Una hoja sin nivel las ofrece todas.
 */
export const LINEAS_DE_CONSTRUIR: Readonly<Record<TipoDeLinea, Descripcion>> = {
  escalera: { nombre: 'Escalera', objeto: 'escalera', de: 'de la escalera', niveles: ['planta', 'azotea'] },
  cimiento: { nombre: 'Cimiento', objeto: 'cimiento', de: 'del cimiento', niveles: ['cimentacion', 'planta'] },
  zapata_corrida: { nombre: 'Zapata corrida', objeto: 'zapata corrida', de: 'de la zapata corrida', niveles: ['cimentacion', 'planta'] },
  muro_concreto: { nombre: 'Muro de concreto', objeto: 'muro de concreto', de: 'del muro de concreto', niveles: ['planta', 'azotea'] },
};

export const ORDEN_DE_LINEAS: readonly TipoDeLinea[] = ['escalera', 'cimiento', 'zapata_corrida', 'muro_concreto'];

export function lineasDelNivel(nivel: TipoDeNivel | null): readonly TipoDeLinea[] {
  return ORDEN_DE_LINEAS.filter((t) => nivel === null || LINEAS_DE_CONSTRUIR[t].niveles.includes(nivel));
}

/** Pasa un texto numérico (admite coma) a número; vacío = `undefined`, lo que no es número = `null`. */
function numeroOpcional(texto: string): number | undefined | null {
  if (texto.trim() === '') return undefined;
  const n = Number(texto.trim().replace(',', '.'));
  return Number.isFinite(n) ? n : null;
}

export interface DatosDeLinea {
  readonly zonaId: string;
  readonly desplante: string;
  readonly punto: string;
  readonly ancho: string;
  readonly peralte: string;
  readonly espesor: string;
}

/** Valida lo capturado con las mismas reglas que tenían los formularios «Usar como…»; devuelve lo que se pide o el error. */
export function pedirLinea(tipo: TipoDeLinea, zona: ZonaDeLosa, d: DatosDeLinea): { readonly pedida: LineaPorConstruir } | { readonly error: string } {
  const base = { zonaId: zona.id, nombre: zona.nombre };
  if (tipo === 'escalera') return { pedida: { tipo, ...base } };
  if (tipo === 'muro_concreto') {
    const e = numeroOpcional(d.espesor);
    if (e === null || (e !== undefined && !(e >= 8 && e <= 100))) return { error: 'El espesor del muro de concreto va de 8 a 100 cm (vacío = 12 cm).' };
    return { pedida: { tipo, ...base, ...(e === undefined ? {} : { espesorCm: e }) } };
  }
  const desp = cotaOpcional(d.desplante);
  if (desp === null || (desp === undefined && d.punto === '')) {
    return { error: 'Teclea la cota de desplante (un número en metros, negativo bajo el piso de PB) o elige un punto de nivel exterior.' };
  }
  const cota = { ...(desp === undefined ? {} : { cotaDesplanteM: desp }), ...(d.punto ? { puntoNivelId: d.punto } : {}) };
  if (tipo === 'cimiento') return { pedida: { tipo, ...base, ...cota } };
  const an = numeroOpcional(d.ancho);
  const pe = numeroOpcional(d.peralte);
  if ((an !== undefined && !(an !== null && an >= 20 && an <= 300)) || (pe !== undefined && !(pe !== null && pe >= 10 && pe <= 100))) {
    return { error: 'El ancho de la zapata va de 20 a 300 cm y el peralte de 10 a 100 cm (vacío = 60 × 20 cm).' };
  }
  return { pedida: { tipo, ...base, ...cota, ...(an === undefined ? {} : { anchoCm: an }), ...(pe === undefined ? {} : { peralteCm: pe }) } };
}

/** El texto de lo que se pide al plano mientras se traza. */
export function indicacionDeLinea(c: LineaPorConstruir): string {
  return `Traza la línea del ${LINEAS_DE_CONSTRUIR[c.tipo].objeto} de «${c.nombre}» (herramienta Línea; cada trazo es uno). Esc termina.`;
}

function refrescarTrazos() {
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('zonas-de-losa') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/trazos') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/muro') });
}

/**
 * Marca un trazo recién guardado como lo que se está construyendo: llama al mismo endpoint de siempre con el id del
 * trazo. Devuelve el aviso de lo hecho; si el servidor rechaza, lanza su mensaje.
 */
export function useAgregarLineaConstruida(): (pedida: LineaPorConstruir, trazoId: string) => Promise<string> {
  const escalera = useAgregarEscaleraApiV1ZonasDeLosaZonaIdEscalerasPost<ErrorApi>();
  const cimiento = useAgregarCimientoApiV1ZonasDeLosaZonaIdCimientosPost<ErrorApi>();
  const zapata = useAgregarZapataCorridaApiV1ZonasDeLosaZonaIdZapatasCorridasPost<ErrorApi>();
  const muro = useAgregarMuroDeConcretoApiV1ZonasDeLosaZonaIdMurosDeConcretoPost<ErrorApi>();
  return async (p, trazoId) => {
    switch (p.tipo) {
      case 'escalera':
        await escalera.mutateAsync({ zonaId: p.zonaId, data: { trazo_id: trazoId } });
        refrescarTrazos();
        return `Escalera agregada a «${p.nombre}» con el recorrido de esta línea.`;
      case 'cimiento':
        await cimiento.mutateAsync({
          zonaId: p.zonaId,
          data: { trazo_id: trazoId, ...(p.cotaDesplanteM === undefined ? {} : { cota_desplante_m: p.cotaDesplanteM }), ...(p.puntoNivelId ? { punto_nivel_id: p.puntoNivelId } : {}) },
        });
        refrescarCimientos();
        return `Cimiento agregado a «${p.nombre}» con la longitud de esta línea.`;
      case 'zapata_corrida':
        await zapata.mutateAsync({
          zonaId: p.zonaId,
          data: {
            trazo_id: trazoId,
            ...(p.cotaDesplanteM === undefined ? {} : { cota_desplante_m: p.cotaDesplanteM }),
            ...(p.puntoNivelId ? { punto_nivel_id: p.puntoNivelId } : {}),
            ...(p.anchoCm === undefined ? {} : { ancho_cm: p.anchoCm }),
            ...(p.peralteCm === undefined ? {} : { peralte_cm: p.peralteCm }),
          },
        });
        refrescarZapatasCorridas();
        return `Zapata corrida agregada a «${p.nombre}» con la longitud de esta línea.`;
      case 'muro_concreto':
        await muro.mutateAsync({ zonaId: p.zonaId, data: { trazo_id: trazoId, ...(p.espesorCm === undefined ? {} : { espesor_cm: p.espesorCm }) } });
        refrescarMurosDeConcreto();
        return `Muro de concreto agregado a «${p.nombre}» con el largo de esta línea.`;
    }
  };
}

interface PuntoDeNivel {
  readonly trazo_id: string;
  readonly cota_m: string;
  readonly rotulo?: string | null;
}

interface Props {
  readonly nivel: TipoDeNivel | null;
  readonly zonas: readonly ZonaDeLosa[];
  readonly puntos: readonly PuntoDeNivel[];
  readonly colocando: LineaPorConstruir | null;
  readonly onColocar: (c: LineaPorConstruir | null) => void;
  readonly onError: (mensaje: string) => void;
}

/**
 * La sección «Líneas con concepto» de la paleta Construir: elige el tipo, la losa y sus datos, y «Trazar» deja lo que se
 * trace con la herramienta Línea marcado como ese elemento. Sin losas en el plano no hay a qué agregarlas y no se ofrece.
 */
export function LineasDeConstruir({ nivel, zonas, puntos, colocando, onColocar, onError }: Props) {
  const disponibles = lineasDelNivel(nivel);
  const [tipo, setTipo] = useState<TipoDeLinea | null>(null);
  const [datos, setDatos] = useState<DatosDeLinea>({ zonaId: '', desplante: '', punto: '', ancho: '', peralte: '', espesor: '' });
  if (zonas.length === 0 || disponibles.length === 0) return null;
  const elegido = tipo !== null && disponibles.includes(tipo) ? tipo : null;
  const zona = zonas.find((z) => z.id === datos.zonaId) ?? zonas[0];
  const cambiar = (parte: Partial<DatosDeLinea>) => setDatos({ ...datos, ...parte });
  const pideCota = elegido === 'cimiento' || elegido === 'zapata_corrida';

  function trazar() {
    if (elegido === null || !zona) return;
    if (colocando?.tipo === elegido) {
      onColocar(null);
      return;
    }
    const r = pedirLinea(elegido, zona, { ...datos, zonaId: zona.id });
    if ('error' in r) {
      onError(r.error);
      return;
    }
    onColocar(r.pedida);
  }

  return (
    <div className="paleta__lineas" role="group" aria-label="Líneas con concepto" data-testid="lineas-de-construir">
      <span className="paleta__rotulo">Línea con concepto</span>
      <ul className="paleta__elementos" aria-label="Tipos de línea">
        {disponibles.map((t) => (
          <li key={t}>
            <button
              type="button"
              className={elegido === t ? 'paleta__elemento is-activo' : 'paleta__elemento'}
              aria-pressed={elegido === t}
              aria-label={`Herramienta ${LINEAS_DE_CONSTRUIR[t].nombre}`}
              title={`${LINEAS_DE_CONSTRUIR[t].nombre}: la línea que se trace nace como ${LINEAS_DE_CONSTRUIR[t].objeto} de la losa elegida`}
              onClick={() => {
                if (colocando !== null && colocando.tipo !== t) onColocar(null);
                setTipo(elegido === t ? null : t);
              }}
            >
              {LINEAS_DE_CONSTRUIR[t].nombre}
            </button>
          </li>
        ))}
      </ul>
      {elegido !== null && zona && (
        <div className="zonas-losa__trazo" data-testid={`construir-${elegido}`}>
          <label className="mct__campo">
            Losa
            <select className="input" aria-label={`Losa ${LINEAS_DE_CONSTRUIR[elegido].de}`} value={zona.id} onChange={(e) => cambiar({ zonaId: e.target.value })}>
              {zonas.map((z) => (
                <option key={z.id} value={z.id}>
                  {z.nombre}
                </option>
              ))}
            </select>
          </label>
          {pideCota && (
            <>
              <label className="mct__campo">
                Cota de desplante (m)
                <input className="input" inputMode="decimal" aria-label={`Cota de desplante ${LINEAS_DE_CONSTRUIR[elegido].de}`} placeholder="p. ej. -0.80" value={datos.desplante} onChange={(e) => cambiar({ desplante: e.target.value })} />
              </label>
              <label className="mct__campo">
                o un punto de nivel exterior
                <select className="input" aria-label={`Punto de nivel ${LINEAS_DE_CONSTRUIR[elegido].de}`} value={datos.punto} onChange={(e) => cambiar({ punto: e.target.value })}>
                  <option value="">Ninguno</option>
                  {puntos.map((n) => (
                    <option key={n.trazo_id} value={n.trazo_id}>
                      {n.rotulo ?? 'Sin rótulo'} ({n.cota_m} m)
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
          {elegido === 'zapata_corrida' && (
            <>
              <label className="mct__campo">
                Ancho (cm)
                <input className="input" inputMode="decimal" aria-label="Ancho de la zapata corrida" placeholder="60" value={datos.ancho} onChange={(e) => cambiar({ ancho: e.target.value })} />
              </label>
              <label className="mct__campo">
                Peralte (cm)
                <input className="input" inputMode="decimal" aria-label="Peralte de la zapata corrida" placeholder="20" value={datos.peralte} onChange={(e) => cambiar({ peralte: e.target.value })} />
              </label>
            </>
          )}
          {elegido === 'muro_concreto' && (
            <label className="mct__campo">
              Espesor (cm)
              <input className="input" inputMode="decimal" aria-label="Espesor del muro de concreto" placeholder="12" value={datos.espesor} onChange={(e) => cambiar({ espesor: e.target.value })} />
            </label>
          )}
          <button type="button" className={colocando?.tipo === elegido ? 'btn btn--sm is-active' : 'btn btn--sm'} aria-pressed={colocando?.tipo === elegido} onClick={trazar}>
            {colocando?.tipo === elegido ? `Terminar ${LINEAS_DE_CONSTRUIR[elegido].objeto}` : `Trazar ${LINEAS_DE_CONSTRUIR[elegido].objeto}`}
          </button>
        </div>
      )}
    </div>
  );
}
