/**
 * Las cotas por nivel del prototipo (0185, fase 4.2; pantalla de los pendientes menores de la Ola 4).
 *
 * Cada nivel del prototipo guarda su cota de piso, su altura de entrepiso y el espesor de su losa. Esas cotas VIAJAN EN LA VERSIÓN: al publicar se copian a la versión y de
 * ahí a la obra, que las toma **solo si le faltan** (una cota que la obra ya capturó no se pisa). Guardar aquí no toca a las casas: llega con publicar la versión y
 * actualizar la casa. Solo Control de obra escribe; los demás roles leen.
 *
 * No calcula: pinta lo que responde el servidor (la altura libre sale de él) y arma el borrador que se teclea con las mismas reglas del engrane del nivel de la obra
 * (`niveles.ts`). Cimentación = nivel 0, plantas desde 1, el espesor de la losa menor que el entrepiso: lo demás lo valida el servidor.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { queryClient } from '@/app/queryClient';
import { useListarNivelesApiV1NivelesGet } from '@/api/generado/catalogos/catalogos';
import {
  useCotasDelPrototipoApiV1PrototiposPrototipoIdCotasGet,
  useGuardarCotaDelPrototipoApiV1PrototiposPrototipoIdCotasNivelIdPut,
  useQuitarCotaDelPrototipoApiV1PrototiposPrototipoIdCotasNivelIdDelete,
} from '@/api/generado/versiones-de-prototipo/versiones-de-prototipo';
import type { CotaDeNivel } from '@/api/generado/modelo';
import { alturaLibreDelBorrador, NOMBRE_DE_TIPO_DE_NIVEL, peticionDeNivel, type BorradorDeNivel } from './niveles';
import type { TipoDeNivel } from './paletas';

interface Comunes {
  readonly puedeEditar: boolean;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

interface NivelDelCatalogo {
  readonly id: string;
  readonly clave: string;
  readonly descripcion?: string | null;
  readonly numero_de_nivel?: number | null;
}

function mensaje(err: unknown, defecto: string): string {
  return err instanceof Error ? err.message : defecto;
}

/** Las cotas llegan a milímetro («3.000»): se muestran sin ceros de más. */
function texto(valor: string | number | null | undefined): string {
  if (valor === null || valor === undefined || valor === '') return '';
  const n = Number(valor);
  return Number.isFinite(n) ? String(n) : String(valor);
}

/** El borrador de una fila: lo guardado en el prototipo o, si el nivel aún no tiene cotas, una planta (cimentación si el catálogo lo numera 0). */
export function borradorDeLaCota(nivel: NivelDelCatalogo, cota: CotaDeNivel | null): BorradorDeNivel {
  const numero = cota?.numero_de_nivel ?? nivel.numero_de_nivel ?? null;
  return {
    tipo: (cota?.tipo as TipoDeNivel | undefined) ?? (numero === 0 ? 'cimentacion' : 'planta'),
    numero: numero === null ? '' : String(numero),
    cotaPiso: texto(cota?.cota_piso_m),
    alturaEntrepiso: texto(cota?.altura_entrepiso_m),
    espesorLosa: texto(cota?.espesor_losa_m),
  };
}

function FilaDeCota({
  nivel,
  cota,
  prototipoId,
  puedeEditar,
  onCambio,
  onError,
  alTerminar,
}: Comunes & { readonly nivel: NivelDelCatalogo; readonly cota: CotaDeNivel | null; readonly prototipoId: string; readonly alTerminar: () => void }) {
  const [b, setB] = useState<BorradorDeNivel>(() => borradorDeLaCota(nivel, cota));
  const [error, setError] = useState<string | null>(null);
  const guardar = useGuardarCotaDelPrototipoApiV1PrototiposPrototipoIdCotasNivelIdPut<ErrorApi>();
  const quitar = useQuitarCotaDelPrototipoApiV1PrototiposPrototipoIdCotasNivelIdDelete<ErrorApi>();
  const ocupado = guardar.isPending || quitar.isPending;
  const libre = alturaLibreDelBorrador(b);
  const cambiar = (parcial: Partial<BorradorDeNivel>) => setB((x) => ({ ...x, ...parcial }));

  async function hacerGuardar() {
    setError(null);
    const p = peticionDeNivel(b);
    if (!p.ok) {
      setError(p.error);
      return;
    }
    try {
      await guardar.mutateAsync({ prototipoId, nivelId: nivel.id, data: p.datos });
      onCambio(`Cotas de la planta ${nivel.clave} guardadas en el prototipo: llegan a las casas con la próxima versión.`);
      alTerminar();
    } catch (err) {
      const m = mensaje(err, 'No se pudieron guardar las cotas del nivel.');
      setError(m);
      onError(m);
    }
  }

  async function hacerQuitar() {
    setError(null);
    try {
      await quitar.mutateAsync({ prototipoId, nivelId: nivel.id });
      onCambio(`Cotas de la planta ${nivel.clave} quitadas del prototipo (las versiones ya publicadas las conservan).`);
      alTerminar();
    } catch (err) {
      const m = mensaje(err, 'No se pudieron quitar las cotas del nivel.');
      setError(m);
      onError(m);
    }
  }

  const numero = (clave: keyof BorradorDeNivel, etiqueta: string) => (
    <label className="mct__campo">
      {etiqueta}
      <input
        className="input"
        inputMode="decimal"
        aria-label={`${etiqueta} del nivel ${nivel.clave}`}
        value={b[clave]}
        disabled={!puedeEditar || ocupado}
        onChange={(e) => cambiar({ [clave]: e.target.value })}
      />
    </label>
  );

  return (
    <div className="zonas-losa__zona" data-testid="cota-del-prototipo" data-nivel={nivel.clave} data-guardada={cota ? 'si' : 'no'}>
      <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
        <strong>{nivel.clave}</strong>
        {nivel.descripcion && <span className="text-mute text-xs">{nivel.descripcion}</span>}
        {!cota && <span className="badge badge--outline">sin cotas</span>}
      </div>
      <div className="zonas-losa__form" role="group" aria-label={`Cotas del nivel ${nivel.clave}`}>
        <label className="mct__campo">
          Tipo
          <select
            className="input"
            aria-label={`Tipo del nivel ${nivel.clave}`}
            value={b.tipo}
            disabled={!puedeEditar || ocupado}
            onChange={(e) => cambiar({ tipo: e.target.value as TipoDeNivel })}
          >
            {(Object.keys(NOMBRE_DE_TIPO_DE_NIVEL) as TipoDeNivel[]).map((t) => (
              <option key={t} value={t}>
                {NOMBRE_DE_TIPO_DE_NIVEL[t]}
              </option>
            ))}
          </select>
        </label>
        {numero('cotaPiso', 'Cota del piso (m)')}
        {numero('alturaEntrepiso', 'Altura de entrepiso (m)')}
        {numero('espesorLosa', 'Espesor de la losa (m)')}
        <span className="text-xs text-mute" data-testid="altura-libre-del-prototipo">
          Altura libre: {libre === null ? 'falta el entrepiso o el espesor' : `${libre} m`}
        </span>
        {error && (
          <span className="text-xs" role="alert">
            {error}
          </span>
        )}
        {puedeEditar && (
          <div className="row" style={{ gap: 6 }}>
            <button type="button" className="btn btn--sm btn--primary" aria-label={`Guardar cotas del nivel ${nivel.clave}`} disabled={ocupado} onClick={() => void hacerGuardar()}>
              Guardar cotas
            </button>
            {cota && (
              <button type="button" className="btn btn--sm" aria-label={`Quitar cotas del nivel ${nivel.clave}`} disabled={ocupado} onClick={() => void hacerQuitar()}>
                Quitar
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** Las cotas por nivel del prototipo vivo: las que ya tiene, y (Control de obra) agregar un nivel del catálogo. */
export function CotasDelPrototipo({ prototipoId, puedeEditar, onCambio, onError }: Comunes & { readonly prototipoId: string }) {
  const consulta = useCotasDelPrototipoApiV1PrototiposPrototipoIdCotasGet(prototipoId);
  const catalogo = useListarNivelesApiV1NivelesGet({ query: { enabled: puedeEditar } });
  const [agregando, setAgregando] = useState<string[]>([]);
  const [elegido, setElegido] = useState('');
  const cotas = consulta.data;
  if (!cotas) return null;

  const niveles = (catalogo.data ?? []) as readonly NivelDelCatalogo[];
  const conCota = new Set(cotas.map((c) => c.nivel_id));
  const sinCota = niveles.filter((n) => !conCota.has(n.id) && !agregando.includes(n.id));
  const aAgregar = agregando.map((id) => niveles.find((n) => n.id === id)).filter((n): n is NivelDelCatalogo => n !== undefined);

  function refrescar() {
    void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/prototipos') });
  }

  return (
    <div className="zonas-losa__trazo" data-testid="cotas-del-prototipo">
      <div className="opciones__titulo">Cotas por nivel ({cotas.length})</div>
      <p className="text-mute text-xs">
        Las cotas viajan en la versión: se copian al publicarla y la casa las toma solo si le faltan (una cota que la casa ya capturó no se pisa). Guardarlas aquí no
        cambia las casas hasta publicar y actualizar.
        {!puedeEditar && ' Solo Control de obra las cambia.'}
      </p>
      {cotas.length === 0 && aAgregar.length === 0 && <div className="text-mute text-sm">Este prototipo aún no tiene cotas por nivel.</div>}
      {cotas.map((c) => (
        <FilaDeCota
          key={`${c.nivel_id}:${c.tipo}:${c.cota_piso_m}:${c.altura_entrepiso_m}:${c.espesor_losa_m}`}
          nivel={{ id: c.nivel_id, clave: c.clave, descripcion: c.descripcion ?? null, numero_de_nivel: c.numero_de_nivel }}
          cota={c}
          prototipoId={prototipoId}
          puedeEditar={puedeEditar}
          onCambio={onCambio}
          onError={onError}
          alTerminar={refrescar}
        />
      ))}
      {aAgregar.map((n) => (
        <FilaDeCota
          key={`nueva:${n.id}`}
          nivel={n}
          cota={null}
          prototipoId={prototipoId}
          puedeEditar={puedeEditar}
          onCambio={onCambio}
          onError={onError}
          alTerminar={() => {
            setAgregando((a) => a.filter((id) => id !== n.id));
            refrescar();
          }}
        />
      ))}
      {puedeEditar && sinCota.length > 0 && (
        <div className="row" style={{ gap: 6, alignItems: 'center' }}>
          <select className="input" aria-label="Nivel por agregar a las cotas del prototipo" value={elegido} onChange={(e) => setElegido(e.target.value)}>
            <option value="">Elige un nivel…</option>
            {sinCota.map((n) => (
              <option key={n.id} value={n.id}>
                {n.clave}
                {n.descripcion ? ` · ${n.descripcion}` : ''}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn--sm"
            disabled={elegido === ''}
            onClick={() => {
              setAgregando((a) => [...a, elegido]);
              setElegido('');
            }}
          >
            Agregar nivel
          </button>
        </div>
      )}
    </div>
  );
}
