/**
 * El catálogo de conceptos guía, como tabla desplegable: nivel → etapa → concepto (D-565). Columnas: clave, descripción corta, unidad y cantidad (la
 * medida de la obra). Un clic elige el concepto que se mide; el doble clic abre el siguiente nivel de su matriz (también con la flecha de la fila).
 *
 * Se elige con la casilla de cada concepto (o la de una carpeta, que elige todo lo
 * que contiene) y lo elegido alimenta la herramienta «Solo los trazos de los
 * conceptos elegidos». Las carpetas se abren y se cierran; la búsqueda abre lo que
 * coincide. Cada concepto muestra lo medido contra lo base y, si hace falta,
 * sus matrices internas (D-583).
 */

import { colorDeConcepto } from './mediciones';
import { ChevronRight, Layers, Folder, FolderOpen } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';

import { useMemoriaDelCuantificador } from './memoria';

import { fmtNum } from '@/lib/formato';
import { idsDeEtapa, idsDeNivel, type HojaDelArbol, type NivelDelArbol } from './arbol';
import { MatricesDeActividad } from './MatricesDeActividad';

interface Props {
  readonly arbol: readonly NivelDelArbol[];
  readonly elegidos: ReadonlySet<string>;
  readonly onElegir: (ids: readonly string[], marcar: boolean) => void;
  readonly actividadFocoId?: string;
  /** Clic en un concepto: es el que se va a medir. Otro clic lo suelta. */
  readonly onActivar?: (id: string) => void;
  /** La matriz interna que se está midiendo (`concepto_id`), y el clic que activa una. */
  readonly matrizActivaId?: string | null;
  readonly onActivarMatriz?: (actividadId: string, matriz: { id: string; clave: string; unidad: string | null }) => void;
  /** Control de obra y Costos agregan y quitan matrices (composición del catálogo). */
  readonly puedeEditarMatrices?: boolean;
  /** La obra: con ella el desglose (niveles y etapas cerrados, matrices abiertas) se recuerda al volver. */
  readonly memoriaId?: string;
  /**
   * Manera 3 (por elemento): los conceptos que toman del elemento que se eligió trazar. Sus filas (y sus matrices) se marcan con una raya a la izquierda; no se agrega texto
   * a la tabla: clave, descripción corta, unidad y cantidad.
   */
  readonly delElemento?: ReadonlySet<string>;
  /** Reasignar el concepto de una partida «por reasignar» (solicitud rechazada): abre la guía con el catálogo. Sin él no hay botón. */
  readonly onReasignar?: (partida: { readonly id: string; readonly clave: string; readonly unidad: string }) => void;
}

const norm = (t: string) => t.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

function Casilla({
  ids,
  elegidos,
  etiqueta,
  onElegir,
}: {
  readonly ids: readonly string[];
  readonly elegidos: ReadonlySet<string>;
  readonly etiqueta: string;
  readonly onElegir: (ids: readonly string[], marcar: boolean) => void;
}) {
  const n = ids.filter((id) => elegidos.has(id)).length;
  const todos = ids.length > 0 && n === ids.length;
  return (
    <input
      type="checkbox"
      className="arbol__casilla"
      aria-label={`Elegir ${etiqueta}`}
      checked={todos}
      ref={(el) => {
        if (el) el.indeterminate = n > 0 && !todos;
      }}
      onChange={() => onElegir(ids, !todos)}
    />
  );
}

export function ArbolPresupuesto({
  arbol,
  elegidos,
  onElegir,
  actividadFocoId,
  onActivar,
  matrizActivaId,
  onActivarMatriz,
  puedeEditarMatrices = false,
  memoriaId,
  delElemento,
  onReasignar,
}: Props) {
  // Todo abierto al empezar: el árbol de una obra cabe y lo que se busca no debe esconderse.
  // Si el árbol tiene `memoriaId` (la obra), el desglose queda como se dejó al cambiar de menú y volver.
  const memoria = useMemoriaDelCuantificador;
  const [cerradas, setCerradas] = useState<ReadonlySet<string>>(
    () => new Set(memoriaId ? (memoria.getState().cerradasPorObra[memoriaId] ?? []) : []),
  );
  const [conMatrices, setConMatrices] = useState<ReadonlySet<string>>(
    () => new Set(memoriaId ? (memoria.getState().conMatricesPorObra[memoriaId] ?? []) : []),
  );
  useEffect(() => {
    if (memoriaId) memoria.getState().recordarLista('cerradasPorObra', memoriaId, cerradas);
  }, [memoriaId, memoria, cerradas]);
  useEffect(() => {
    if (memoriaId) memoria.getState().recordarLista('conMatricesPorObra', memoriaId, conMatrices);
  }, [memoriaId, memoria, conMatrices]);
  const [busqueda, setBusqueda] = useState('');

  const q = norm(busqueda.trim());
  const coincide = (h: HojaDelArbol) => q === '' || norm(h.etiqueta).includes(q);

  const alternar = (clave: string) =>
    setCerradas((actual) => {
      const siguiente = new Set(actual);
      if (siguiente.has(clave)) siguiente.delete(clave);
      else siguiente.add(clave);
      return siguiente;
    });

  const alternarMatrices = (id: string) =>
    setConMatrices((actual) => {
      const siguiente = new Set(actual);
      if (siguiente.has(id)) siguiente.delete(id);
      else siguiente.add(id);
      return siguiente;
    });

  const todasLasClaves = useMemo(
    () => arbol.flatMap((n) => [n.clave, ...n.etapas.map((e) => `${n.clave}/${e.clave}`)]),
    [arbol],
  );
  const algunaCerrada = todasLasClaves.some((c) => cerradas.has(c));

  return (
    <div className="arbol">
      <div className="arbol__herramientas">
        <input
          className="input arbol__buscar"
          type="search"
          placeholder="Buscar concepto"
          aria-label="Buscar en el presupuesto"
          value={busqueda}
          onChange={(e) => setBusqueda(e.target.value)}
        />
        <button
          type="button"
          className="btn-icono"
          aria-label={algunaCerrada ? 'Expandir todo el árbol' : 'Contraer todo el árbol'}
          title={algunaCerrada ? 'Expandir todo' : 'Contraer todo'}
          onClick={() => setCerradas(algunaCerrada ? new Set() : new Set(todasLasClaves))}
        >
          <Layers size={15} aria-hidden />
        </button>
      </div>

      <div className="arbol__encabezado" aria-hidden>
        <span />
        <span />
        <span>Clave</span>
        <span>Descripción</span>
        <span>Unidad</span>
        <span className="arbol__cantidad">Cantidad</span>
      </div>
      <ul className="arbol__lista" role="tree" aria-label="Árbol de la cuantificación">
        {arbol.map((nivel) => {
          const abierto = q !== '' || !cerradas.has(nivel.clave);
          return (
            <li key={nivel.clave} role="treeitem" aria-label={nivel.etiqueta} aria-expanded={abierto} aria-selected={false}>
              <div className="arbol__fila arbol__fila--carpeta">
                <button
                  type="button"
                  className="arbol__giro"
                  aria-label={`${abierto ? 'Contraer' : 'Expandir'} ${nivel.etiqueta}`}
                  onClick={() => alternar(nivel.clave)}
                >
                  <ChevronRight size={13} className={abierto ? 'is-abierto' : undefined} aria-hidden />
                </button>
                <Casilla ids={idsDeNivel(nivel)} elegidos={elegidos} etiqueta={nivel.etiqueta} onElegir={onElegir} />
                {abierto ? <FolderOpen size={14} aria-hidden /> : <Folder size={14} aria-hidden />}
                <span className="arbol__texto">{nivel.etiqueta}</span>
                <span className="arbol__cuenta">
                  {nivel.medidas} de {nivel.total} medidos
                </span>
              </div>
              {abierto && (
                <ul role="group" className="arbol__hijos">
                  {nivel.etapas.map((etapa) => {
                    const clave = `${nivel.clave}/${etapa.clave}`;
                    const hojas = etapa.hojas.filter(coincide);
                    if (hojas.length === 0) return null;
                    const abiertaEtapa = q !== '' || !cerradas.has(clave);
                    return (
                      <li key={clave} role="treeitem" aria-label={etapa.etiqueta} aria-expanded={abiertaEtapa} aria-selected={false}>
                        <div className="arbol__fila arbol__fila--carpeta">
                          <button
                            type="button"
                            className="arbol__giro"
                            aria-label={`${abiertaEtapa ? 'Contraer' : 'Expandir'} ${etapa.etiqueta}`}
                            onClick={() => alternar(clave)}
                          >
                            <ChevronRight size={13} className={abiertaEtapa ? 'is-abierto' : undefined} aria-hidden />
                          </button>
                          <Casilla ids={idsDeEtapa(etapa)} elegidos={elegidos} etiqueta={etapa.etiqueta} onElegir={onElegir} />
                          {abiertaEtapa ? <FolderOpen size={14} aria-hidden /> : <Folder size={14} aria-hidden />}
                          <span className="arbol__texto">{etapa.etiqueta}</span>
                          <span className="arbol__cuenta">
                            {etapa.medidas} de {etapa.hojas.length}
                          </span>
                        </div>
                        {abiertaEtapa && (
                          <ul role="group" className="arbol__hijos">
                            {hojas.map((hoja) => (
                              <li
                                key={hoja.id}
                                role="treeitem"
                                aria-selected={elegidos.has(hoja.id)}
                                aria-label={hoja.etiqueta}
                              >
                                <div
                                  className={[
                                    'arbol__fila arbol__fila--hoja',
                                    elegidos.has(hoja.id) && 'is-elegida',
                                    hoja.id === actividadFocoId && 'is-foco',
                                    hoja.conceptoId !== null && delElemento?.has(hoja.conceptoId) && 'is-del-elemento',
                                  ]
                                    .filter(Boolean)
                                    .join(' ')}
                                  data-testid="fila-del-concepto"
                                  data-del-elemento={hoja.conceptoId !== null && delElemento?.has(hoja.conceptoId) ? 'si' : undefined}
                                  onClick={(e) => {
                                    // El segundo clic de un doble clic no suelta el concepto: el doble clic lo deja elegido y abre su matriz.
                                    if (e.detail > 1 || (e.target as HTMLElement).closest('input, button')) return;
                                    onActivar?.(hoja.id);
                                  }}
                                  onDoubleClick={(e) => {
                                    // Sobre la casilla o el giro no: ahí el doble clic es de ellos. Sobre la descripción sí.
                                    if ((e.target as HTMLElement).closest('input, .arbol__giro')) return;
                                    if (hoja.id !== actividadFocoId) onActivar?.(hoja.id);
                                    alternarMatrices(hoja.id);
                                  }}
                                >
                                  <button
                                    type="button"
                                    className="arbol__giro"
                                    aria-expanded={conMatrices.has(hoja.id)}
                                    aria-label={`Matrices de ${hoja.etiqueta}`}
                                    title="Matriz del concepto (también con doble clic en la fila)"
                                    onClick={() => alternarMatrices(hoja.id)}
                                  >
                                    <ChevronRight size={13} className={conMatrices.has(hoja.id) ? 'is-abierto' : undefined} aria-hidden />
                                  </button>
                                  <Casilla ids={[hoja.id]} elegidos={elegidos} etiqueta={hoja.etiqueta} onElegir={onElegir} />
                                  <span className="arbol__clave" title={hoja.clave}>
                                    <i className="arbol__color-medicion" data-testid="color-del-concepto" style={{ background: colorDeConcepto(hoja.id) }} aria-hidden />
                                    <span className="arbol__clave-texto">{hoja.clave || '—'}</span>
                                  </span>
                                  {onActivar ? (
                                    <button
                                      type="button"
                                      className="arbol__texto arbol__activar"
                                      title={hoja.etiqueta}
                                      aria-label={hoja.etiqueta}
                                      aria-pressed={hoja.id === actividadFocoId}
                                      onClick={(e) => {
                                        // El segundo clic de un doble clic no suelta el concepto (lo maneja la fila).
                                        if (e.detail > 1) return;
                                        onActivar(hoja.id);
                                      }}
                                    >
                                      {hoja.descripcionCorta}
                                    </button>
                                  ) : (
                                    <span className="arbol__texto" title={hoja.etiqueta}>
                                      {hoja.descripcionCorta}
                                    </span>
                                  )}
                                  <span className="arbol__unidad">{hoja.unidad}</span>
                                  <span
                                    className="arbol__cantidad"
                                    title={
                                      hoja.medido
                                        ? `Medido ${fmtNum(hoja.medida)} de ${fmtNum(hoja.base)} · dif. ${fmtNum(hoja.diferencia)}`
                                        : `Base ${fmtNum(hoja.base)}`
                                    }
                                  >
                                    {hoja.porReasignar ? (
                                      <>
                                        <span
                                          className="badge badge--warn"
                                          data-testid="por-reasignar"
                                          title="Control de obra rechazó la solicitud de concepto: ponle el concepto correcto del catálogo. Lo medido se conserva."
                                        >
                                          Por reasignar
                                        </span>
                                        {onReasignar && (
                                          <button
                                            type="button"
                                            className="btn btn--ghost btn--sm"
                                            aria-label={`Reasignar el concepto de ${hoja.clave}`}
                                            onClick={() => onReasignar({ id: hoja.id, clave: hoja.clave, unidad: hoja.unidad })}
                                          >
                                            Reasignar
                                          </button>
                                        )}
                                      </>
                                    ) : (
                                      hoja.solicitud &&
                                      hoja.solicitud !== 'rechazada' && (
                                        <span
                                          className="badge badge--outline"
                                          title="Concepto en solicitud: se mide con la clave provisional hasta que Control de obra lo autorice."
                                        >
                                          Solicitud
                                        </span>
                                      )
                                    )}
                                    {hoja.porRevisar > 0 && (
                                      <span className="badge badge--warn" title={`${hoja.porRevisar} por revisar`}>
                                        {hoja.porRevisar}
                                      </span>
                                    )}
                                    {hoja.medido ? fmtNum(hoja.medida) : <span className="text-mute">Sin medir</span>}
                                  </span>
                                </div>
                                {conMatrices.has(hoja.id) && (
                                  <div className="arbol__matrices-cuerpo">
                                    <MatricesDeActividad
                                      actividadId={hoja.id}
                                      puedeEditar={puedeEditarMatrices}
                                      matrizActivaId={hoja.id === actividadFocoId ? matrizActivaId : null}
                                      onActivar={onActivarMatriz ? (m) => onActivarMatriz(hoja.id, m) : undefined}
                                      delElemento={delElemento}
                                    />
                                  </div>
                                )}
                              </li>
                            ))}
                          </ul>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
