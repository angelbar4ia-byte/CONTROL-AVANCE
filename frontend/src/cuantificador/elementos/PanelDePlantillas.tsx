/**
 * El panel izquierdo de la pestaña «Artefacto»: las plantillas de muro vigentes y, aparte, los prototipos del muro confinado (una
 * plantilla por prototipo y planta, y las globales de 1 y 2 plantas). La que se elige se edita en el área de trabajo; un prototipo
 * sin plantilla es estructura vacía que se captura con «Capturar».
 */

import {
  useCatalogoDelArtefactoApiV1MuroArtefactoCatalogoGet,
  useListarPlantillasApiV1MuroPlantillasGet,
  usePrototiposDeMuroApiV1MuroArtefactoPrototiposGet,
} from '@/api/generado/artefacto-de-muros/artefacto-de-muros';
import { useListarArtefactosApiV1ArtefactosGet } from '@/api/generado/artefactos/artefactos';

import { useState } from 'react';

import { DesdeRama } from '../artefactos/DesdeRama';
import { GENERAL, GENERAL_NUEVO, NOMBRE_DE_LA_FORMA } from '../artefactos/reglas';
import { descriptorDelArtefacto, estadoDelArtefacto } from './nombreDelArtefacto';
import { esPlantillaNueva, PLANTILLA_NUEVA, plantillaNuevaDe, type Planta } from './plantillaDeMuro';

export { PLANTILLA_NUEVA };

interface Props {
  readonly elegida: string | null;
  readonly onElegir: (id: string) => void;
  readonly puedeCrear: boolean;
  /** Para armar uno desde una rama de su presupuesto. */
  readonly obraId: string;
}

export function PanelDePlantillas({ elegida, onElegir, puedeCrear, obraId }: Props) {
  const generales = useListarArtefactosApiV1ArtefactosGet();
  const [busca, setBusca] = useState('');
  const [familia, setFamilia] = useState('');
  const [desdeRama, setDesdeRama] = useState(false);
  const consulta = useListarPlantillasApiV1MuroPlantillasGet();
  const catalogo = useCatalogoDelArtefactoApiV1MuroArtefactoCatalogoGet();
  const prototipos = usePrototiposDeMuroApiV1MuroArtefactoPrototiposGet();
  if (consulta.isLoading)
    return (
      <p className="text-mute text-sm" style={{ padding: 10 }}>
        Cargando las plantillas…
      </p>
    );
  if (consulta.isError)
    return (
      <p className="text-sm" style={{ padding: 10 }} role="alert">
        No se pudieron cargar las plantillas de muro.
      </p>
    );
  const coincide = (nombre: string, clave: string | null | undefined, suFamilia: string | null | undefined) =>
    `${clave ?? ''} ${nombre}`.toLowerCase().includes(busca.trim().toLowerCase()) && (familia === '' || suFamilia === familia);
  const todas = consulta.data ?? [];
  const plantillas = todas.filter((p) => coincide(p.nombre, p.clave, p.familia));
  const conjuntos = (generales.data ?? []).filter((a) => coincide(a.nombre, a.clave, a.familia));
  const familias = [...new Set([...todas, ...(generales.data ?? [])].flatMap((a) => (a.familia ? [a.familia] : [])))].sort();
  return (
    <nav aria-label="Plantillas de muro" style={{ padding: 10, display: 'grid', gap: 8, alignContent: 'start' }}>
      {puedeCrear && (
        <div role="group" aria-label="Nuevo artefacto" className="artefacto-general__nuevo">
          <span className="opciones__titulo" style={{ width: '100%' }}>
            Nuevo artefacto
          </span>
          <button
            type="button"
            className={elegida === PLANTILLA_NUEVA ? 'btn is-active' : 'btn'}
            aria-pressed={elegida === PLANTILLA_NUEVA}
            onClick={() => onElegir(PLANTILLA_NUEVA)}
          >
            Muro
          </button>
          <button
            type="button"
            className={elegida === GENERAL_NUEVO ? 'btn is-active' : 'btn'}
            aria-pressed={elegida === GENERAL_NUEVO}
            onClick={() => onElegir(GENERAL_NUEVO)}
          >
            Otro conjunto
          </button>
          <button type="button" className="btn" disabled={obraId === ''} onClick={() => setDesdeRama(true)}>
            Desde una rama del presupuesto
          </button>
        </div>
      )}
      {desdeRama && (
        <DesdeRama
          obraId={obraId}
          onCerrar={() => setDesdeRama(false)}
          onCreado={(id) => {
            setDesdeRama(false);
            void generales.refetch();
            onElegir(`${GENERAL}${id}`);
          }}
        />
      )}
      <input className="input artefacto-campo" type="search" aria-label="Buscar artefacto" placeholder="Buscar…" value={busca} onChange={(e) => setBusca(e.target.value)} />
      {familias.length > 0 && (
        <select className="select artefacto-campo" aria-label="Filtrar por familia" value={familia} onChange={(e) => setFamilia(e.target.value)}>
          <option value="">Todas las familias</option>
          {familias.map((f) => (
            <option key={f}>{f}</option>
          ))}
        </select>
      )}
      {todas.length === 0 && <p className="text-mute text-sm">Aún no hay plantillas de muro.</p>}
      {conjuntos.length > 0 && (
        <ul aria-label="Otros conjuntos" style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 4 }}>
          {conjuntos.map((a) => (
            <li key={a.id}>
              <button
                type="button"
                className={elegida === `${GENERAL}${a.id}` ? 'chip is-active artefacto-en-lista' : 'chip artefacto-en-lista'}
                style={{ width: '100%', justifyContent: 'space-between', display: 'flex', gap: 8, borderRadius: 10, height: 'auto', alignItems: 'flex-start' }}
                aria-current={elegida === `${GENERAL}${a.id}` ? 'true' : undefined}
                onClick={() => onElegir(`${GENERAL}${a.id}`)}
              >
                <span style={{ display: 'grid', textAlign: 'left', minWidth: 0 }}>
                  <span>{a.nombre}</span>
                  <span className="text-mute text-xs">
                    {a.clave ?? 'Sin clave'} · {NOMBRE_DE_LA_FORMA[a.forma]}
                  </span>
                </span>
                <span style={{ display: 'flex', gap: 4, alignItems: 'flex-start', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                  <span className="badge badge--outline">v{a.version}</span>
                  <span className={a.validacion === 'validada' ? 'badge badge--ok' : 'badge badge--warn'}>
                    {a.validacion === 'validada' ? 'Validado' : 'Por validar'}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 4 }}>
        {plantillas.map((p) => (
          <li key={p.id}>
            <button
              type="button"
              className={elegida === p.id ? 'chip is-active' : 'chip'}
              style={{ width: '100%', justifyContent: 'space-between', display: 'flex', gap: 8, borderRadius: 10, height: 'auto', alignItems: 'flex-start' }}
              aria-current={elegida === p.id ? 'true' : undefined}
              onClick={() => onElegir(p.id)}
            >
              <span style={{ display: 'grid', textAlign: 'left', minWidth: 0 }}>
                <span>{p.nombre}</span>
                <span className="text-mute text-xs">{descriptorDelArtefacto(p, (c) => catalogo.data?.materiales.find((m) => m.clave === c)?.nombre)}</span>
              </span>
              <span style={{ display: 'flex', gap: 4, alignItems: 'flex-start', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                {p.por_confirmar && <span className="badge badge--outline">por confirmar</span>}
                <span className="badge badge--outline">v{p.version}</span>
                <span className={p.validacion === 'validada' ? 'badge badge--ok' : 'badge badge--warn'}>{estadoDelArtefacto(p)}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>

      <div role="group" aria-label="Prototipos del muro confinado" style={{ display: 'grid', gap: 6, marginTop: 6 }}>
        <div className="opciones__titulo">Prototipos (muro confinado)</div>
        <p className="text-mute text-xs" style={{ margin: 0 }}>
          Sin plano estructural, la plantilla del prototipo propone los castillos. Las plantas se infieren del subcapítulo «planta alta» del Excel, que es solo referencia: cada plantilla se captura a mano.
        </p>
        {(prototipos.data ?? []).map((pr) => (
          <div key={pr.clave} data-prototipo={pr.clave} style={{ display: 'grid', gap: 3 }}>
            <strong className="text-sm">
              {pr.nombre} <span className="text-mute text-xs">{pr.plantas === 1 ? '1 planta' : '2 plantas'}</span>
            </strong>
            {pr.plantillas.map((x) => {
              const rotulo = x.planta ?? (pr.es_global ? 'Global' : '');
              return x.plantilla_id ? (
                <button
                  key={x.planta ?? 'global'}
                  type="button"
                  className={elegida === x.plantilla_id ? 'chip is-active' : 'chip'}
                  style={{ width: '100%', justifyContent: 'space-between', display: 'flex', gap: 8 }}
                  aria-current={elegida === x.plantilla_id ? 'true' : undefined}
                  aria-label={`${pr.nombre} ${rotulo}: abrir la plantilla`}
                  onClick={() => onElegir(x.plantilla_id as string)}
                >
                  <span>{rotulo}</span>
                  {x.por_confirmar && <span className="badge badge--outline">por confirmar</span>}
                </button>
              ) : (
                <div key={x.planta ?? 'global'} style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
                  <span className="text-mute text-xs">{rotulo || 'Global'} · sin capturar</span>
                  {puedeCrear && (
                    <button
                      type="button"
                      className={esPlantillaNueva(elegida) && elegida === plantillaNuevaDe(pr.clave, (x.planta ?? null) as Planta | null) ? 'btn btn--sm is-active' : 'btn btn--sm'}
                      aria-label={`Capturar ${pr.nombre} ${rotulo}`}
                      onClick={() => onElegir(plantillaNuevaDe(pr.clave, (x.planta ?? null) as Planta | null))}
                    >
                      Capturar
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </nav>
  );
}
