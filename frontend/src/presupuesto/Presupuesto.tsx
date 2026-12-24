/**
 * Presupuesto de obras — presupuestado contra ejecutado (§5.1, §7.3).
 *
 * Un área entera del §5.1 que tenía sus tablas con RLS desde la migración 0006
 * y ni un endpoint que las leyera.
 *
 * ## Virtualizada (regla 4, §12.9)
 *
 * Es una fila por obra en el alcance, y el §12.1 habla de 60–80 activas. Mismo
 * umbral y mismo mecanismo que la Torre: espaciadores en vez de posicionamiento
 * absoluto, porque un `<tr>` absoluto sale del algoritmo de tabla y las celdas
 * dejan de alinearse con el encabezado.
 *
 * ## El presupuesto no se captura aquí
 *
 * Entra por carga de Excel y se versiona ahí (§10.8). Una
 * pantalla de captura abriría un segundo camino de alta para el mismo dato, con
 * otro versionado y otra reversa.
 */

import { Download } from 'lucide-react';
import { useMemo, useState } from 'react';

import { TipoCarga } from '@/api/generado/modelo';
import {
  getPresupuestoDeObraApiV1ObrasObraIdPresupuestoGetQueryKey,
  getPresupuestoDeObrasApiV1PresupuestosObrasGetQueryKey,
  getRendimientosDeObraApiV1ObrasObraIdRendimientosGetQueryKey,
  getVerUmbralDeDesviacionApiV1ConfiguracionUmbralDeDesviacionGetQueryKey,
} from '@/api/generado/presupuesto/presupuesto';
import { queryClient } from '@/app/queryClient';
import { SubirCarga } from '@/cargas/SubirCarga';
import { CambiarPrototipo } from '@/proyectos/CambiarPrototipo';

import { usePresupuestoDeObrasApiV1PresupuestosObrasGet } from '@/api/generado/presupuesto/presupuesto';
import type { ResumenDeObraRespuesta } from '@/api/generado/modelo';
import type { ErrorApi } from '@/api/cliente';
import { useSesion } from '@/app/sesion';
import { descargarCsv } from '@/lib/csv';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN, fmtPct } from '@/lib/formato';
import { FilasVirtuales, useTablaVirtual } from '@/lib/tablaVirtual';
import { ControlUmbral } from './ControlUmbral';
import { PanelRendimientos } from './PanelRendimientos';
import {
  ORDENES,
  estadoDeObra,
  filtrarObras,
  obrasACsv,
  ordenarObras,
  resumirPresupuesto,
  soloDesviadas,
  textoPorcentaje,
  type OrdenDeObras,
} from './reglas';

export default function Presupuesto() {
  const { sesion } = useSesion();
  const [verDesviadas, setVerDesviadas] = useState(false);
  const [texto, setTexto] = useState('');
  const [proyectoId, setProyectoId] = useState('');
  const [orden, setOrden] = useState<OrdenDeObras>('desviacion');
  // Se guarda el id y no la fila: al cambiar de versión, el panel muestra los montos nuevos.
  const [abiertaId, setAbiertaId] = useState<string | null>(null);
  // La entrada del escenario «Ingeniería» (cerebro §8.9): se crea o se elige la obra aquí, se
  // asocia a su prototipo —o se parte del más parecido— y se carga la ingeniería.
  const [dialogo, setDialogo] = useState<'ingenieria' | 'prototipo' | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);


  const consulta = usePresupuestoDeObrasApiV1PresupuestosObrasGet<
    ResumenDeObraRespuesta[],
    ErrorApi
  >();

  const proyectos = useMemo(
    () =>
      [...new Map((consulta.data ?? []).map((f) => [f.proyecto_id, f.proyecto_clave]))].sort((a, b) =>
        a[1].localeCompare(b[1], 'es', { numeric: true }),
      ),
    [consulta.data],
  );
  const enAlcance = useMemo(
    () => filtrarObras(consulta.data ?? [], { texto, proyectoId }),
    [consulta.data, texto, proyectoId],
  );
  const filas = useMemo(
    () => ordenarObras(verDesviadas ? soloDesviadas(enAlcance) : enAlcance, orden),
    [enAlcance, verDesviadas, orden],
  );
  // Las tarjetas suman el proyecto y la búsqueda; «solo las que se desvían» no cambia los totales.
  const resumen = useMemo(() => resumirPresupuesto(enAlcance), [enAlcance]);
  const abierta = (consulta.data ?? []).find((f) => f.obra_id === abiertaId);

  const virtual = useTablaVirtual(filas);

  if (!sesion) return null;

  function refrescar(obraId?: string) {
    void queryClient.invalidateQueries({
      queryKey: getPresupuestoDeObrasApiV1PresupuestosObrasGetQueryKey(),
    });
    if (obraId !== undefined) {
      void queryClient.invalidateQueries({
        queryKey: getPresupuestoDeObraApiV1ObrasObraIdPresupuestoGetQueryKey(obraId),
      });
      void queryClient.invalidateQueries({
        queryKey: getRendimientosDeObraApiV1ObrasObraIdRendimientosGetQueryKey(obraId),
      });
    }
  }

  return (
    <div className="page">
      <div className="page__header">
        <div className="page__titlewrap">
          <div className="page__eyebrow mono">Presupuesto</div>
          <h1 className="page__title">Presupuesto de obras</h1>
          <div className="page__subtitle">
            Lo ejecutado contra lo que el presupuesto preveía para el avance de cada obra, a precio
            total. Cada obra conserva la versión del presupuesto con la que arrancó.
          </div>
        </div>
      </div>

      {consulta.error && <ErrorBanner mensaje={consulta.error.message} />}
      {aviso && (
        <div className="text-sm mb-8" role="status">
          {aviso}
        </div>
      )}

      {(sesion?.rol === 'control_obra' || sesion?.rol === 'costos') && (
        <div className="row gap-8 mb-8" style={{ flexWrap: 'wrap' }}>
          <button type="button" className="btn btn--sm" onClick={() => setDialogo('ingenieria')}>
            Cargar ingeniería
          </button>
          {sesion?.rol === 'control_obra' && (
            <button type="button" className="btn btn--sm" onClick={() => setDialogo('prototipo')}>
              Cambiar prototipo
            </button>
          )}
        </div>
      )}

      <div className="row gap-12 mb-8" style={{ flexWrap: 'wrap' }}>
        <Tarjeta etiqueta="Obras" valor={String(resumen.obras)} />
        <Tarjeta etiqueta="Presupuestado" valor={fmtMXN(resumen.presupuestado)} />
        <Tarjeta etiqueta="Previsto a su avance" valor={fmtMXN(resumen.alAvance)} />
        <Tarjeta etiqueta="Ejecutado" valor={fmtMXN(resumen.ejecutado)} />
        <Tarjeta
          etiqueta="Desviación"
          valor={fmtMXN(resumen.desviacion)}
          tono={resumen.desviacion > 0 ? 'danger' : undefined}
        />
        <Tarjeta
          etiqueta="Con sobre costo"
          valor={String(resumen.sobreCosto)}
          tono={resumen.sobreCosto > 0 ? 'danger' : undefined}
        />
        {resumen.sinPresupuesto > 0 && (
          <Tarjeta etiqueta="Sin presupuesto (no suman)" valor={String(resumen.sinPresupuesto)} />
        )}
      </div>

      <div className="filterbar" style={{ flexWrap: 'wrap' }}>
        <input
          type="search"
          className="input"
          style={{ flex: 1, minWidth: 180 }}
          placeholder="Buscar obra, cluster o prototipo"
          aria-label="Buscar obra"
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
        />
        <select
          className="select"
          style={{ width: 'auto' }}
          aria-label="Proyecto"
          value={proyectoId}
          onChange={(e) => setProyectoId(e.target.value)}
        >
          <option value="">Todos los proyectos</option>
          {proyectos.map(([id, clave]) => (
            <option key={id} value={id}>
              {clave}
            </option>
          ))}
        </select>
        <select
          className="select"
          style={{ width: 'auto' }}
          aria-label="Ordenar por"
          value={orden}
          onChange={(e) => setOrden(e.target.value as OrdenDeObras)}
        >
          {ORDENES.map((o) => (
            <option key={o.valor} value={o.valor}>
              {o.etiqueta}
            </option>
          ))}
        </select>
        <label className="row gap-4" style={{ alignItems: 'center' }}>
          <input
            type="checkbox"
            checked={verDesviadas}
            onChange={(e) => setVerDesviadas(e.target.checked)}
          />
          <span className="text-sm">Solo las que se desvían</span>
        </label>
        <ControlUmbral
          editable={sesion.rol === 'control_obra' || sesion.rol === 'super_intendente'}
          onCambiado={() => {
            void queryClient.invalidateQueries({
              queryKey: getVerUmbralDeDesviacionApiV1ConfiguracionUmbralDeDesviacionGetQueryKey(),
            });
            // El umbral cambia la clasificación de todas las obras, también la del detalle ya visto.
            void queryClient.invalidateQueries({
              predicate: (q) => String(q.queryKey[0]).endsWith('/rendimientos'),
            });
            refrescar();
          }}
        />
        <button
          type="button"
          className="btn btn--sm"
          disabled={filas.length === 0}
          onClick={() => descargarCsv('presupuesto-de-obras.csv', obrasACsv(filas))}
        >
          <Download size={14} aria-hidden /> Exportar CSV
        </button>
      </div>

      <div className="table-wrap">
        <div className="table-scroll" ref={virtual.ref} style={virtual.estilo}>
          <table className="table">
            <thead>
              <tr>
                <th>Obra</th>
                <th>Proyecto · cluster</th>
                <th>Prototipo</th>
                <th className="is-num">Avance</th>
                <th className="is-num">Presupuestado</th>
                <th className="is-num" title="Lo que el presupuesto preveía para el avance que lleva la obra">
                  Previsto
                </th>
                <th className="is-num">Ejecutado</th>
                <th className="is-num">Desviación</th>
                <th>Estado</th>
                <th className="cell-actions">Detalle</th>
              </tr>
            </thead>
            <tbody>
              {consulta.isLoading ? (
                <tr>
                  <td colSpan={10}>
                    <div className="text-mute text-sm" style={{ padding: '24px 0' }}>
                      Cargando…
                    </div>
                  </td>
                </tr>
              ) : filas.length === 0 ? (
                <tr>
                  <td colSpan={10}>
                    <div className="text-mute text-sm" style={{ padding: '24px 0' }}>
                      {(consulta.data ?? []).length === 0
                        ? 'No hay obras en tu alcance.'
                        : enAlcance.length === 0
                          ? 'Ninguna obra coincide con la búsqueda.'
                          : 'Ninguna de estas obras se desvía del presupuesto.'}
                    </div>
                  </td>
                </tr>
              ) : (
                <FilasVirtuales control={virtual}>
                  {(fila) => (
                    <FilaObra key={fila.obra_id} fila={fila} onAbrir={(f) => setAbiertaId(f.obra_id)} />
                  )}
                </FilasVirtuales>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {dialogo === 'prototipo' && (
        <CambiarPrototipo
          onCerrar={() => setDialogo(null)}
          onCambiado={(texto) => {
            setDialogo(null);
            setAviso(texto);
            refrescar();
          }}
        />
      )}

      {dialogo === 'ingenieria' && (
        <SubirCarga
          tipoInicial={TipoCarga.ingenieria_lote}
          onCerrar={() => setDialogo(null)}
          onAplicada={() => {
            setDialogo(null);
            setAviso('Ingeniería cargada. Si algo no cuadra, abre la obra y mide el renglón.');
            refrescar();
          }}
        />
      )}

      {abierta && (
        <PanelRendimientos
          key={abierta.obra_id}
          obra={abierta}
          puedeElegirVersion={sesion.rol === 'control_obra'}
          onVersionElegida={() => refrescar(abierta.obra_id)}
          onCerrar={() => setAbiertaId(null)}
        />
      )}
    </div>
  );
}

function FilaObra({
  fila,
  onAbrir,
}: {
  readonly fila: ResumenDeObraRespuesta;
  readonly onAbrir: (fila: ResumenDeObraRespuesta) => void;
}) {
  const con = fila.tiene_presupuesto !== false;
  const estado = estadoDeObra(fila);
  return (
    <tr>
      <td className="is-key">{fila.obra_clave}</td>
      <td className="text-sm">
        {fila.proyecto_clave}
        <div className="text-xs text-mute">{fila.cluster_clave}</div>
      </td>
      <td className="text-sm">
        {/* Una obra URBA no tiene prototipo, y por lo tanto no tiene
            presupuesto (§7.2). Se dice, en vez de mostrar un cero mudo. */}
        {fila.es_urba ? <span className="text-mute">URBA</span> : (fila.prototipo_clave ?? '—')}
        {fila.arbol_propio && <div className="text-xs text-mute">árbol propio</div>}
        {con && fila.presupuesto_vigente === false && (
          <div>
            <span
              className="badge badge--info"
              title={`Se compara contra la versión ${fila.presupuesto_version}, con la que arrancó. Ábrela para ver qué cambió.`}
            >
              Hay versión nueva
            </span>
          </div>
        )}
      </td>
      <td className="is-num mono">{fmtPct(Number(fila.avance_pct))}</td>
      <td className="is-num mono">{con ? fmtMXN(fila.monto_presupuestado) : '—'}</td>
      <td className="is-num mono">{con ? fmtMXN(fila.monto_al_avance) : '—'}</td>
      <td className="is-num mono">
        {fmtMXN(fila.monto_ejecutado)}
        {(fila.actividades_sin_precio ?? 0) > 0 && (
          <div className="text-xs text-mute">{fila.actividades_sin_precio} sin precio, no suman</div>
        )}
      </td>
      <td className="is-num mono">
        {con ? (
          <>
            {fmtMXN(fila.desviacion_importe)}
            {fila.desviacion_pct != null && (
              <div className="text-xs text-mute">{textoPorcentaje(fila.desviacion_pct)}</div>
            )}
          </>
        ) : (
          '—'
        )}
      </td>
      <td>
        <span className={`badge badge--${estado.tono}`}>{estado.etiqueta}</span>
      </td>
      <td className="cell-actions">
        <button type="button" className="btn btn--sm" onClick={() => onAbrir(fila)}>
          Abrir
        </button>
      </td>
    </tr>
  );
}

function Tarjeta({
  etiqueta,
  valor,
  tono,
}: {
  readonly etiqueta: string;
  readonly valor: string;
  readonly tono?: string;
}) {
  return (
    <div className="card" style={{ minWidth: 130 }}>
      <div className="card__body col gap-2">
        <span className="text-xs text-mute">{etiqueta}</span>
        <span
          className="is-key mono"
          style={{ fontSize: 18, color: tono ? `var(--c-${tono})` : undefined }}
        >
          {valor}
        </span>
      </div>
    </div>
  );
}
