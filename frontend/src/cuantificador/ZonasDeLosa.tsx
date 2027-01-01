/**
 * Zonas de losa (Fase 1: geometría y cotas; la matriz de conceptos de cada zona es la fase 2, en `MatrizDeLaZona`).
 *
 * - `PanelDeZonasDeLosa`: las zonas del plano (nombre, nivel, cota del piso, altura libre al nivel bajo de la losa y espesor), con
 *   «Dibujar losa» (el polígono que se trace nace como losa de esa zona) y «Colocar punto de nivel exterior» (cota y rótulo).
 *   Cotas relativas al piso terminado de la planta baja = 0. **Solo Control de obra edita; los demás leen.**
 * - `ZonaDeLosaDelTrazo`: en el detalle del trazo elegido: un polígono (a qué zona pertenece, espesor propio de subzona), un punto
 *   (su cota y su rótulo) o un muro (qué zona, altura, enrase y cara aplicarían, por tramo). Lo del muro es una sugerencia: solo se
 *   aplica al pulsar «Aplicar al muro». Una línea (una trabe, una nervadura) se puede **medir como elemento de la losa** de una zona: su longitud
 *   deriva de la línea y de la escala del plano.
 * - La capa «espacio» (0143): el panel muestra los espacios de la obra y el detalle del trazo asigna un polígono de losa o un muro a su espacio (un muro
 *   también se comparte entre dos); la matriz de cada zona reparte sus elementos por espacio.
 */

import { useState, type ReactNode } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { queryClient } from '@/app/queryClient';
import {
  getResolverMuroApiV1TrazosTrazoIdZonasDeLosaGetQueryKey,
  getZonasDelPlanoApiV1PlanosPlanoIdZonasDeLosaGetQueryKey,
  useAplicarZonaAlMuroApiV1TrazosTrazoIdZonasDeLosaAplicarPost,
  useBorrarZonaApiV1ZonasDeLosaZonaIdDelete,
  useCambiarZonaApiV1ZonasDeLosaZonaIdPut,
  useCrearZonaApiV1PlanosPlanoIdZonasDeLosaPost,
  useFijarLosaApiV1TrazosTrazoIdLosaPut,
  useFijarNivelExteriorApiV1TrazosTrazoIdNivelExteriorPut,
  useResolverMuroApiV1TrazosTrazoIdZonasDeLosaGet,
  useZonasDelPlanoApiV1PlanosPlanoIdZonasDeLosaGet,
} from '@/api/generado/zonas-de-losa/zonas-de-losa';
import type { ZonaDeLosa } from '@/api/generado/modelo';
import {
  useCalculoDeLasEscalerasApiV1ZonasDeLosaZonaIdEscalerasCalculoGet,
  useCambiarDescansosApiV1EscalerasDeZonaEscaleraIdDescansosPut,
} from '@/api/generado/escaleras/escaleras';
import {
  useAgregarElementoApiV1ZonasDeLosaZonaIdElementosPost,
  useDefinicionDeLaLosaApiV1BibliotecaDeElementosLosaClaveGet,
} from '@/api/generado/losas/losas';
import { EspacioDelTrazo, useEspaciosDeLaObra } from './EspaciosDeLaObra';
import { MatrizDeLaZona } from './MatrizDeLaZona';
import { CimientosDeLaZona } from './CimientosDeLaZona';
import { MurosDeConcretoDeLaZona } from './MurosDeConcretoDeLaZona';
import { ZapatasCorridasDeLaZona } from './ZapatasCorridasDeLaZona';
import { InstalacionesElectricasDeLaZona } from './InstalacionesElectricasDeLaZona';
import { RecorridoElectricoDeLaLinea, SalidaElectricaDelPunto } from './InstalacionesElectricasDelTrazo';
import { AlineacionDeLaHoja } from './alineacion/AlineacionDeLaHoja';
import { PanelDeCircuitos } from './salidas/Circuitos';
import { OrigenDelPunto, OrigenesDeInstalacion } from './salidas/OrigenesDeInstalacion';
import { InstalacionesDeGasDeLaZona } from './InstalacionesDeGasDeLaZona';
import { InstalacionesHidrosanitariasDeLaZona } from './InstalacionesHidrosanitariasDeLaZona';
import { RecorridoDeGasDeLaLinea, SalidaDeGasDelPunto } from './InstalacionesDeGasDelTrazo';
import { RecorridoDeTuberiaDeLaLinea, SalidaDeAparatoDelPunto } from './InstalacionesHidrosanitariasDelTrazo';
import { indicacionDeLinea, type LineaPorConstruir } from './LineasDeConstruir';
import { descansosConPoligono } from './DescansosYAbanicos';
import { EscalerasDeLaZona } from './EscalerasDeLaZona';
import { RellenosDeLaZona } from './RellenosDeLaZona';
import { NOMBRE_DE_CARA, NOMBRE_DE_ORIGEN_DE_ALTURA, NOMBRE_DE_ORIGEN_DE_LADO, textoDeCota, textoDeMetros } from './zonasDeLosa';

function mensaje(err: unknown, defecto: string): string {
  return err instanceof Error ? err.message : defecto;
}

/** Lo que el plano pide cuando se está colocando algo: una losa de una zona o un punto de nivel. */
export type PorColocar =
  | { readonly tipo: 'losa'; readonly zonaId: string; readonly nombre: string }
  | { readonly tipo: 'nivel'; readonly cotaM: string; readonly rotulo: string }
  /** Relleno dinámico de azotea: un punto del plano por cada bajada pluvial del relleno. */
  | { readonly tipo: 'bajada'; readonly rellenoId: string }
  /** Relleno dinámico de azotea: la línea (hacia la bajada) que marca hacia dónde van las pendientes. */
  | { readonly tipo: 'pendiente'; readonly bajadaId: string; readonly rotulo: string | null }
  /** Escalera, cimiento, zapata corrida o muro de concreto: la línea que se trace nace como ese elemento (paleta Construir). */
  | LineaPorConstruir;

interface PanelProps {
  readonly planoId: string;
  /** La obra del plano (0143): con ella el panel muestra los espacios y la matriz de cada zona se reparte por espacio. */
  readonly obraId?: string;
  readonly puedeEditar: boolean;
  /** El rol de quien mira: Costos y Control de obra proponen los conceptos nuevos de la matriz. */
  readonly rol?: string | null;
  readonly colocando: PorColocar | null;
  readonly onColocar: (c: PorColocar | null) => void;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

/** Las tres cotas de una zona son AJUSTES sobre su nivel: vacío = la del nivel (la losa hereda; solo se teclea lo que cambia por un desnivel). */
interface Borrador {
  nombre: string;
  cota: string;
  altura: string;
  espesor: string;
  /** Vacío del nivel (doble altura, cubo de escalera): sus polígonos no son losa y descuentan su área de la losa del nivel. */
  sinLosa: boolean;
  /** Losa inclinada (0162): vacío = losa plana. */
  inclinacion: BorradorDeInclinacion;
}

/** Los modos de capturar una losa inclinada (bordes, pendiente, aguas y cuatro aguas); todo en texto hasta guardar. */
interface BorradorDeInclinacion {
  activa: boolean;
  modo: 'bordes' | 'pendiente' | 'aguas' | 'cuatro_aguas';
  /** Hacia dónde sube la losa en el plano: 0 = derecha, 90 = abajo, 180 = izquierda, 270 = arriba. */
  direccion: string;
  arranque: string;
  opuesta: string;
  pendiente: string;
  /** Cumbreras: «altura» o «altura@posición», separadas por coma (la posición se mide desde el borde de arranque). */
  cumbreras: string;
  /** Cuatro aguas: altura libre de la cumbrera (alternativa a la pendiente); el alero va en `arranque`. */
  cumbreraM: string;
}
const INCLINACION_VACIA: BorradorDeInclinacion = { activa: false, modo: 'bordes', direccion: '0', arranque: '', opuesta: '', pendiente: '', cumbreras: '', cumbreraM: '' };
const BORRADOR_VACIO: Borrador = { nombre: '', cota: '', altura: '', espesor: '', sinLosa: false, inclinacion: INCLINACION_VACIA };

function inclinacionDe(i: BorradorDeInclinacion) {
  if (!i.activa) return null;
  if (i.modo === 'cuatro_aguas') {
    // Cuatro aguas: el alero es uniforme en el perímetro y la pendiente (o la altura de la cumbrera) la misma en todos los faldones.
    const alero = { modo: i.modo, altura_alero_m: i.arranque.trim() };
    return i.pendiente.trim() !== '' ? { ...alero, pendiente_pct: i.pendiente.trim() } : { ...alero, altura_cumbrera_m: i.cumbreraM.trim() };
  }
  const base = { modo: i.modo, direccion_grados: i.direccion.trim() || '0', altura_arranque_m: i.arranque.trim() };
  if (i.modo === 'bordes') return { ...base, altura_opuesta_m: i.opuesta.trim() || null };
  if (i.modo === 'pendiente') return { ...base, pendiente_pct: i.pendiente.trim() };
  const cumbreras = i.cumbreras
    .split(',')
    .map((t) => t.trim())
    .filter((t) => t !== '')
    .map((t) => {
      const [altura, posicion] = t.split('@');
      return { altura_m: (altura ?? '').trim(), posicion_m: posicion?.trim() || null };
    });
  return { ...base, altura_opuesta_m: i.opuesta.trim() || null, cumbreras };
}

function datosDe(b: Borrador) {
  return {
    inclinacion: inclinacionDe(b.inclinacion),
    nombre: b.nombre,
    cota_piso_m: b.cota.trim() || null,
    altura_libre_m: b.altura.trim() || null,
    espesor_m: b.espesor.trim() || null,
    sin_losa: b.sinLosa,
  };
}

function borradorDeInclinacion(c: unknown): BorradorDeInclinacion {
  if (c == null || typeof c !== 'object') return INCLINACION_VACIA;
  const d = c as Record<string, unknown>;
  const texto = (v: unknown) => (v == null ? '' : String(v));
  const cumbreras = Array.isArray(d.cumbreras)
    ? (d.cumbreras as Record<string, unknown>[]).map((x) => (x.posicion_m == null ? texto(x.altura_m) : `${texto(x.altura_m)}@${texto(x.posicion_m)}`)).join(', ')
    : '';
  return {
    activa: true,
    modo: (d.modo as BorradorDeInclinacion['modo']) ?? 'bordes',
    direccion: texto(d.direccion_grados),
    arranque: texto(d.modo === 'cuatro_aguas' ? d.altura_alero_m : d.altura_arranque_m),
    opuesta: texto(d.altura_opuesta_m),
    pendiente: texto(d.pendiente_pct),
    cumbreras,
    cumbreraM: texto(d.altura_cumbrera_m),
  };
}

export function PanelDeZonasDeLosa({ planoId, obraId = '', puedeEditar, rol = null, colocando, onColocar, onCambio, onError }: PanelProps) {
  const consulta = useZonasDelPlanoApiV1PlanosPlanoIdZonasDeLosaGet(planoId, { query: { enabled: planoId !== '' } });
  const espacios = useEspaciosDeLaObra(obraId);
  const crear = useCrearZonaApiV1PlanosPlanoIdZonasDeLosaPost<ErrorApi>();
  const cambiar = useCambiarZonaApiV1ZonasDeLosaZonaIdPut<ErrorApi>();
  const borrar = useBorrarZonaApiV1ZonasDeLosaZonaIdDelete<ErrorApi>();
  const [editando, setEditando] = useState<string | 'nueva' | null>(null);
  const [borrador, setBorrador] = useState<Borrador>(BORRADOR_VACIO);
  const [cotaNivel, setCotaNivel] = useState('0');
  const [rotuloNivel, setRotuloNivel] = useState('');
  const zonas = consulta.data?.zonas ?? [];
  const puntos = consulta.data?.puntos_de_nivel ?? [];

  function refrescar() {
    void queryClient.invalidateQueries({ queryKey: getZonasDelPlanoApiV1PlanosPlanoIdZonasDeLosaGetQueryKey(planoId) });
    void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/trazos') });
    void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('zonas-de-losa') });
    void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('fachada-por-bandas') });
  }

  async function guardar() {
    try {
      if (editando === 'nueva') {
        await crear.mutateAsync({ planoId, data: datosDe(borrador) });
        onCambio(`Losa «${borrador.nombre.trim()}» creada.`);
      } else if (editando) {
        await cambiar.mutateAsync({ zonaId: editando, data: datosDe(borrador) });
        onCambio(`Losa «${borrador.nombre.trim()}» guardada.`);
      }
      setEditando(null);
      refrescar();
    } catch (err) {
      onError(mensaje(err, 'No se pudo guardar la losa.'));
    }
  }

  function empezarAEditar(z: ZonaDeLosa) {
    setBorrador({
      nombre: z.nombre,
      cota: z.ajusta_cota_piso ? z.cota_piso_m : '',
      altura: z.ajusta_altura_libre ? (z.altura_libre_m ?? '') : '',
      espesor: z.ajusta_espesor ? (z.espesor_m ?? '') : '',
      sinLosa: z.sin_losa,
      inclinacion: borradorDeInclinacion(z.inclinacion),
    });
    setEditando(z.id);
  }

  async function quitar(z: ZonaDeLosa) {
    try {
      await borrar.mutateAsync({ zonaId: z.id });
      if (colocando?.tipo === 'losa' && colocando.zonaId === z.id) onColocar(null);
      refrescar();
      onCambio(`Losa «${z.nombre}» borrada: sus polígonos quedan como trazos comunes y sus elementos (escaleras, rellenos, cimientos…) quedan sin losa.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo borrar la losa.'));
    }
  }

  const campo = (clave: 'nombre' | 'cota' | 'altura' | 'espesor', etiqueta: string, ayuda?: string, heredado?: string) => (
    <label className="mct__campo" title={ayuda}>
      {etiqueta}
      <input
        className="input"
        aria-label={etiqueta}
        placeholder={heredado}
        value={borrador[clave]}
        onChange={(e) => setBorrador({ ...borrador, [clave]: e.target.value })}
      />
    </label>
  );

  const campoDeInclinacion = (clave: 'direccion' | 'arranque' | 'opuesta' | 'pendiente' | 'cumbreras' | 'cumbreraM', etiqueta: string, ayuda?: string) => (
    <label className="mct__campo" title={ayuda}>
      {etiqueta}
      <input
        className="input"
        aria-label={etiqueta}
        value={borrador.inclinacion[clave]}
        onChange={(e) => setBorrador({ ...borrador, inclinacion: { ...borrador.inclinacion, [clave]: e.target.value } })}
      />
    </label>
  );

  return (
    <>
    {planoId !== '' && <OrigenesDeInstalacion planoId={planoId} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />}
    {planoId !== '' && <PanelDeCircuitos planoId={planoId} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />}
    {planoId !== '' && obraId !== '' && <AlineacionDeLaHoja planoId={planoId} obraId={obraId} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />}
    <section aria-label="Losas del nivel" data-testid="zonas-de-losa">
    <details className="losas-del-nivel" open data-testid="losas-del-nivel">
      <summary>Losas del nivel{zonas.length > 0 ? ` (${zonas.length})` : ''}</summary>
    <div className="zonas-losa">
      <div className="estacion__subencabezado">
        {puedeEditar && (
          <button
            type="button"
            className="btn btn--sm"
            disabled={consulta.data?.nivel_de_obra_id == null}
            onClick={() => {
              setBorrador(BORRADOR_VACIO);
              setEditando('nueva');
            }}
          >
            Nueva losa
          </button>
        )}
      </div>
      <p className="text-mute text-xs">
        La losa es una subdivisión del nivel de la hoja: hereda sus cotas y solo se ajusta lo que cambia por un desnivel (una doble altura es una losa más alta sobre la sala). Una losa marcada «sin losa» es un vacío del nivel. Cotas en metros,
        relativas al piso terminado de planta baja = 0. La altura libre va del piso terminado al nivel bajo de la losa (es la altura que
        toma el muro); el espesor es la cota que sigue.
        {!puedeEditar && ' Solo Control de obra las edita.'}
      </p>
      {consulta.data && consulta.data.nivel_de_obra_id == null && (
        <p className="text-mute text-xs" data-testid="hoja-sin-nivel">
          Esta hoja no tiene nivel: asígnale uno en Planos para crear losas (la losa es una subdivisión del nivel).
        </p>
      )}
      {consulta.data && !consulta.data.escala_definida && (
        <p className="text-mute text-xs">El plano no tiene escala calibrada: se toma 1 unidad de plano = 1 m.</p>
      )}
      {zonas.length === 0 && editando === null && <div className="text-mute text-sm">Este plano no tiene losas.</div>}
      {zonas.map((z) => (
        <div key={z.id} className="zonas-losa__zona" data-testid="zona-de-losa">
          <div className="row">
            <strong>{z.nombre}</strong>
            {z.nivel && <span className="badge badge--outline">{z.nivel}</span>}
            {z.sin_losa && (
              <span className="badge badge--warn" data-testid="zona-sin-losa" title="Un vacío del nivel: no es losa y su área se descuenta de la losa que lo contiene">
                sin losa (vacío)
              </span>
            )}
          </div>
          <div className="text-xs mono">
            piso {textoDeCota(z.cota_piso_m)}
            {z.ajusta_cota_piso ? '' : ' (del nivel)'} · libre {textoDeMetros(z.altura_libre_m)}
            {z.ajusta_altura_libre ? '' : ' (del nivel)'} · losa {textoDeCota(z.cota_inferior_m)} a {textoDeCota(z.cota_superior_m)} (e{' '}
            {textoDeMetros(z.espesor_m)}
            {z.ajusta_espesor ? '' : ', del nivel'})
          </div>
          {z.inclinacion != null && (
            <div className="text-xs mono" data-testid="losa-inclinada">
              inclinada ({String((z.inclinacion as { modo?: string }).modo)}):{' '}
              {(z.faldones ?? []).length === 0
                ? (z.aviso_de_inclinacion ?? 'sin polígonos todavía')
                : (z.faldones ?? []).map((f) => `${f.forma != null ? `${f.forma} ` : ''}${f.pendiente_pct.toFixed(1)} % (${f.altura_desde_m.toFixed(2)} a ${f.altura_hasta_m.toFixed(2)} m)`).join(' · ')}
            </div>
          )}
          <div className="text-mute text-xs">
            {z.losas.length} {z.losas.length === 1 ? 'losa' : 'losas'}
            {z.losas.some((l) => l.espesor_propio_m != null) && ` · con espesor propio: ${z.losas.filter((l) => l.espesor_propio_m != null).length}`}
          </div>
          {!z.sin_losa && <MatrizDeLaZona zona={z} puedeEditar={puedeEditar} rol={rol ?? (puedeEditar ? 'control_obra' : null)} espacios={espacios} onCambio={onCambio} onError={onError} />}
          <RellenosDeLaZona zona={z} puedeEditar={puedeEditar} rol={rol ?? (puedeEditar ? 'control_obra' : null)} espacios={espacios} colocando={colocando} onColocar={onColocar} onCambio={onCambio} onError={onError} />
          <CimientosDeLaZona zona={z} puntos={puntos} puedeEditar={puedeEditar} espacios={espacios} onCambio={onCambio} onError={onError} />
          <ZapatasCorridasDeLaZona zona={z} puntos={puntos} puedeEditar={puedeEditar} puedeProponer={puedeEditar || rol === 'costos'} espacios={espacios} onCambio={onCambio} onError={onError} />
          <InstalacionesHidrosanitariasDeLaZona zona={z} puedeEditar={puedeEditar} puedeProponer={puedeEditar || rol === 'costos'} espacios={espacios} onCambio={onCambio} onError={onError} />
          <InstalacionesElectricasDeLaZona zona={z} puedeEditar={puedeEditar} puedeProponer={puedeEditar || rol === 'costos'} espacios={espacios} onCambio={onCambio} onError={onError} />
          <InstalacionesDeGasDeLaZona zona={z} puedeEditar={puedeEditar} puedeProponer={puedeEditar || rol === 'costos'} espacios={espacios} onCambio={onCambio} onError={onError} />
          <MurosDeConcretoDeLaZona zona={z} puedeEditar={puedeEditar} puedeProponer={puedeEditar || rol === 'costos'} espacios={espacios} onCambio={onCambio} onError={onError} />
          <EscalerasDeLaZona zona={z} zonas={zonas} puedeEditar={puedeEditar} rol={rol ?? (puedeEditar ? 'control_obra' : null)} espacios={espacios} onCambio={onCambio} onError={onError} />
          {puedeEditar && (
            <div className="row">
              <button
                type="button"
                className={colocando?.tipo === 'losa' && colocando.zonaId === z.id ? 'btn btn--sm is-active' : 'btn btn--sm'}
                aria-pressed={colocando?.tipo === 'losa' && colocando.zonaId === z.id}
                onClick={() => onColocar(colocando?.tipo === 'losa' && colocando.zonaId === z.id ? null : { tipo: 'losa', zonaId: z.id, nombre: z.nombre })}
              >
                Dibujar losa
              </button>
              <button type="button" className="btn btn--sm" onClick={() => empezarAEditar(z)}>
                Editar
              </button>
              <button type="button" className="btn btn--sm" aria-label={`Borrar la losa ${z.nombre}`} onClick={() => void quitar(z)}>
                Borrar
              </button>
            </div>
          )}
        </div>
      ))}
      {puedeEditar && editando !== null && (
        <div className="zonas-losa__form" role="group" aria-label="Datos de la losa">
          {campo('nombre', 'Nombre de la losa')}
          {campo('cota', 'Cota del piso terminado (m)', 'Piso terminado de PB = 0; vacío = la del nivel', 'la del nivel')}
          {campo('altura', 'Altura libre (m)', 'Del piso terminado al nivel bajo de la losa; vacío = la del nivel', 'la del nivel')}
          {campo('espesor', 'Espesor de la losa (m)', 'Vacío = el del nivel', 'el del nivel')}
          <label className="mct__campo" title="Un vacío del nivel (el hueco sobre una doble altura, el cubo de una escalera): sus polígonos no son losa y descuentan su área de la losa del nivel que los contiene">
            <input
              type="checkbox"
              aria-label="Sin losa (vacío)"
              checked={borrador.sinLosa}
              onChange={(e) => setBorrador({ ...borrador, sinLosa: e.target.checked })}
            />{' '}
            Sin losa (vacío del nivel: doble altura o cubo de escalera)
          </label>
          {!borrador.sinLosa && (
            <fieldset data-testid="inclinacion-de-la-losa">
              <label className="mct__campo" title="La losa marca la altura de piso a techo; una inclinada la cambia de un borde al otro y los muros de abajo toman esa altura">
                <input
                  type="checkbox"
                  aria-label="Losa inclinada"
                  checked={borrador.inclinacion.activa}
                  onChange={(e) => setBorrador({ ...borrador, inclinacion: { ...borrador.inclinacion, activa: e.target.checked } })}
                />{' '}
                Losa inclinada
              </label>
              {borrador.inclinacion.activa && (
                <>
                  <label className="mct__campo">
                    Cómo se captura
                    <select
                      className="input"
                      aria-label="Modo de la inclinación"
                      value={borrador.inclinacion.modo}
                      onChange={(e) => setBorrador({ ...borrador, inclinacion: { ...borrador.inclinacion, modo: e.target.value as BorradorDeInclinacion['modo'] } })}
                    >
                      <option value="bordes">Altura en el borde bajo y en el alto</option>
                      <option value="pendiente">Altura en un borde, pendiente % y dirección</option>
                      <option value="aguas">Dos aguas o varias caídas (cumbreras)</option>
                      <option value="cuatro_aguas">Cuatro aguas (faldones en esquina)</option>
                    </select>
                  </label>
                  {borrador.inclinacion.modo === 'cuatro_aguas' && (
                    <>
                      {campoDeInclinacion('arranque', 'Altura del alero en todo el perímetro (m)', 'Del piso terminado al nivel bajo de la losa; bajo un testero el muro es de esta altura')}
                      {campoDeInclinacion('pendiente', 'Pendiente de los faldones (%)', 'Si la dejas vacía, se calcula con la altura de la cumbrera')}
                      {borrador.inclinacion.pendiente.trim() === '' && campoDeInclinacion('cumbreraM', 'Altura de la cumbrera (m)', 'La cumbrera queda más corta que la losa; el contorno tiene que ser convexo (sin entrantes)')}
                    </>
                  )}
                  {borrador.inclinacion.modo !== 'cuatro_aguas' && campoDeInclinacion('direccion', 'Dirección hacia donde sube (grados)', '0 = derecha, 90 = abajo, 180 = izquierda, 270 = arriba; el borde de arranque es el de atrás')}
                  {borrador.inclinacion.modo !== 'cuatro_aguas' &&
                    campoDeInclinacion('arranque', 'Altura en el borde de arranque (m)', 'Del piso terminado al nivel bajo de la losa, en el borde de arranque')}
                  {borrador.inclinacion.modo !== 'pendiente' && borrador.inclinacion.modo !== 'cuatro_aguas' &&
                    campoDeInclinacion('opuesta', 'Altura en el borde opuesto (m)', borrador.inclinacion.modo === 'aguas' ? 'Vacío = la del arranque (aleros iguales)' : undefined)}
                  {borrador.inclinacion.modo === 'pendiente' && campoDeInclinacion('pendiente', 'Pendiente (%)', 'Hacia donde sube la losa')}
                  {borrador.inclinacion.modo === 'aguas' &&
                    campoDeInclinacion('cumbreras', 'Cumbreras (altura o altura@posición, separadas por coma)', 'Una sola sin posición queda a la mitad; varias llevan su posición en m desde el borde de arranque')}
                </>
              )}
            </fieldset>
          )}
          <div className="row">
            <button type="button" className="btn btn--sm btn--primary" disabled={crear.isPending || cambiar.isPending} onClick={() => void guardar()}>
              Guardar losa
            </button>
            <button type="button" className="btn btn--sm" onClick={() => setEditando(null)}>
              Cancelar
            </button>
          </div>
        </div>
      )}
      <div className="estacion__subencabezado">
        <span className="estacion__subtitulo">Puntos de nivel exterior</span>
      </div>
      {puntos.length === 0 && <div className="text-mute text-sm">Sin puntos de nivel exterior.</div>}
      {puntos.map((p) => (
        <div key={p.trazo_id} className="text-xs mono" data-testid="punto-de-nivel">
          {p.rotulo ?? 'Sin rótulo'} · {textoDeCota(p.cota_m)}
        </div>
      ))}
      {puedeEditar && (
        <div className="zonas-losa__form" role="group" aria-label="Punto de nivel exterior">
          <label className="mct__campo">
            Cota del punto (m)
            <input className="input" aria-label="Cota del punto de nivel" value={cotaNivel} onChange={(e) => setCotaNivel(e.target.value)} />
          </label>
          <label className="mct__campo">
            Rótulo
            <input className="input" aria-label="Rótulo del punto de nivel" value={rotuloNivel} onChange={(e) => setRotuloNivel(e.target.value)} />
          </label>
          <button
            type="button"
            className={colocando?.tipo === 'nivel' ? 'btn btn--sm is-active' : 'btn btn--sm'}
            aria-pressed={colocando?.tipo === 'nivel'}
            onClick={() => onColocar(colocando?.tipo === 'nivel' ? null : { tipo: 'nivel', cotaM: cotaNivel, rotulo: rotuloNivel })}
          >
            Colocar punto de nivel exterior
          </button>
        </div>
      )}
      {colocando && (
        <p className="text-xs" role="status">
          {colocando.tipo === 'losa'
            ? `Traza el área de la losa de «${colocando.nombre}» (polígono o rectángulo). Esc termina.`
            : colocando.tipo === 'pendiente'
              ? 'Traza la línea de pendiente hacia la bajada (herramienta Línea). Esc termina.'
              : colocando.tipo === 'escalera' || colocando.tipo === 'cimiento' || colocando.tipo === 'zapata_corrida' || colocando.tipo === 'muro_concreto'
                ? indicacionDeLinea(colocando)
                : colocando.tipo === 'bajada'
                ? 'Haz clic en el plano por cada bajada pluvial del relleno (herramienta Punto). Esc termina.'
                : 'Haz clic en el plano para poner el punto (herramienta Punto). Esc termina.'}
        </p>
      )}
    </div>
    </details>
    </section>
    </>
  );
}

interface TrazoProps {
  readonly trazoId: string;
  readonly planoId: string;
  /** La obra del plano (0143): con ella el detalle del trazo ofrece asignarlo a un espacio. */
  readonly obraId?: string;
  readonly tipoDeGeometria: string;
  readonly esMuro: boolean;
  /** El trazo es una línea con grosor, o sea un muro: solo un muro se asigna a un espacio o se comparte entre dos. */
  readonly conGrosor?: boolean;
  readonly losaZonaId: string | null;
  readonly losaEspesorM: string | null;
  readonly nivelExteriorM: string | null;
  readonly rotulo: string | null;
  readonly puedeEditar: boolean;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
  /** En un punto: «Poner un mueble». Recibe lo que se ofrece cuando no hay muebles validados. */
  readonly ponerMueble?: (sinMuebles: ReactNode) => ReactNode;
}

/** En el detalle del trazo elegido: su rol de losa, su punto de nivel o lo que las zonas dicen de su muro. */
export function ZonaDeLosaDelTrazo(p: TrazoProps) {
  const zonasConsulta = useZonasDelPlanoApiV1PlanosPlanoIdZonasDeLosaGet(p.planoId, { query: { enabled: p.planoId !== '' } });
  const zonas = zonasConsulta.data?.zonas ?? [];
  const hayZonas = zonas.length > 0;
  const obraId = p.obraId ?? '';
  if (p.tipoDeGeometria === 'Polygon') {
    return (
      <>
        <RolDeLosa {...p} zonas={zonas} />
        {p.puedeEditar && !p.losaZonaId && hayZonas && (
          <AsignarTrazo resumen="Usar este polígono como descanso de una escalera">
            <DescansoDelPoligono {...p} zonas={zonas} />
          </AsignarTrazo>
        )}
        {p.losaZonaId && obraId !== '' && (
          <EspacioDelTrazo obraId={obraId} trazoId={p.trazoId} esMuro={false} puedeEditar={p.puedeEditar} onCambio={p.onCambio} onError={p.onError} />
        )}
      </>
    );
  }
  if (p.tipoDeGeometria === 'Point') {
    return (
      <>
        <PuntoDeNivel {...p} />
        {(() => {
            const salidas = p.puedeEditar && hayZonas && (
            <AsignarTrazo resumen="Asignar este punto a una salida de instalación">
              <SalidaDeAparatoDelPunto trazoId={p.trazoId} zonas={zonas} onCambio={p.onCambio} onError={p.onError} />
              <SalidaElectricaDelPunto trazoId={p.trazoId} zonas={zonas} onCambio={p.onCambio} onError={p.onError} />
              <SalidaDeGasDelPunto trazoId={p.trazoId} zonas={zonas} onCambio={p.onCambio} onError={p.onError} />
            </AsignarTrazo>
            );
            return p.ponerMueble ? p.ponerMueble(salidas) : salidas;
          })()}
        {p.puedeEditar && p.planoId !== '' && <OrigenDelPunto planoId={p.planoId} trazoId={p.trazoId} onCambio={p.onCambio} onError={p.onError} />}
      </>
    );
  }
  if (p.tipoDeGeometria === 'LineString' && p.conGrosor && obraId !== '' && !hayZonas) {
    return <EspacioDelTrazo obraId={obraId} trazoId={p.trazoId} esMuro puedeEditar={p.puedeEditar} onCambio={p.onCambio} onError={p.onError} />;
  }
  if (p.tipoDeGeometria === 'LineString' && hayZonas) {
    return (
      <>
        {p.esMuro && <ZonaDelMuro {...p} />}
        {p.conGrosor && obraId !== '' && (
          <EspacioDelTrazo obraId={obraId} trazoId={p.trazoId} esMuro puedeEditar={p.puedeEditar} onCambio={p.onCambio} onError={p.onError} />
        )}
        {p.puedeEditar && <ElementoDeLosaDeLaLinea {...p} zonas={zonas} />}
        {p.puedeEditar && (
          <AsignarTrazo resumen="Asignar esta línea a un recorrido de instalación">
            <RecorridoDeTuberiaDeLaLinea trazoId={p.trazoId} zonas={zonas} onCambio={p.onCambio} onError={p.onError} />
            <RecorridoElectricoDeLaLinea trazoId={p.trazoId} zonas={zonas} onCambio={p.onCambio} onError={p.onError} />
            <RecorridoDeGasDeLaLinea trazoId={p.trazoId} zonas={zonas} onCambio={p.onCambio} onError={p.onError} />
          </AsignarTrazo>
        )}
      </>
    );
  }
  return null;
}

/**
 * Lo que un trazo ya dibujado puede volverse y NO se construye desde Construir: el descanso de una escalera (polígono), la
 * salida de una instalación (punto) o su recorrido (línea). La escalera, el cimiento, la zapata corrida y el muro de concreto
 * ya no se asignan aquí: se trazan desde la paleta Construir (`LineasDeConstruir`). Va plegado y cada uso lo rotula.
 */
function AsignarTrazo({ resumen, children }: { readonly resumen: string; readonly children: ReactNode }) {
  return (
    <details className="objeto__conectar" data-testid="asignar-trazo">
      <summary>{resumen}</summary>
      {children}
    </details>
  );
}

function refrescarTodo() {
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('zonas-de-losa') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/trazos') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/muro') });
}

function RolDeLosa(p: TrazoProps & { readonly zonas: readonly ZonaDeLosa[] }) {
  const fijar = useFijarLosaApiV1TrazosTrazoIdLosaPut<ErrorApi>();
  const [espesor, setEspesor] = useState(p.losaEspesorM ?? '');
  const zona = p.zonas.find((z) => z.id === p.losaZonaId);
  if (p.zonas.length === 0 && !p.losaZonaId) return null;
  async function poner(zonaId: string | null, espesorM: string | null) {
    try {
      await fijar.mutateAsync({ trazoId: p.trazoId, data: { zona_id: zonaId, espesor_m: espesorM } });
      refrescarTodo();
      p.onCambio(zonaId ? 'Polígono marcado como parte de la losa.' : 'El polígono ya no es una losa.');
    } catch (err) {
      p.onError(mensaje(err, 'No se pudo marcar la losa.'));
    }
  }
  return (
    <div className="zonas-losa__trazo" data-testid="losa-del-trazo">
      <div className="opciones__titulo">Losa del polígono</div>
      <label className="mct__campo">
        Losa
        <select className="input" aria-label="Losa del polígono" value={p.losaZonaId ?? ''} disabled={!p.puedeEditar || fijar.isPending} onChange={(e) => void poner(e.target.value || null, null)}>
          <option value="">No es una losa</option>
          {p.zonas.map((z) => (
            <option key={z.id} value={z.id}>
              {z.nombre} · libre {z.altura_libre_m} m
            </option>
          ))}
        </select>
      </label>
      {zona && (
        <>
          <label className="mct__campo" title="Espesor estructural propio de este polígono dentro de la losa">
            Espesor propio de esta losa (m)
            <input className="input" aria-label="Espesor propio de la losa" placeholder={`el de la losa: ${zona.espesor_m ?? ''}`} value={espesor} disabled={!p.puedeEditar} onChange={(e) => setEspesor(e.target.value)} />
          </label>
          {p.puedeEditar && (
            <button type="button" className="btn btn--sm" onClick={() => void poner(zona.id, espesor.trim() || null)}>
              Guardar espesor
            </button>
          )}
          <p className="text-mute text-xs">
            Espesor que aplica: {textoDeMetros(p.losaEspesorM ?? zona.espesor_m)}
            {p.losaEspesorM ? ' (espesor propio, por razón estructural)' : ' (el de la losa)'}.
          </p>
        </>
      )}
    </div>
  );
}

function PuntoDeNivel(p: TrazoProps) {
  const fijar = useFijarNivelExteriorApiV1TrazosTrazoIdNivelExteriorPut<ErrorApi>();
  const [cota, setCota] = useState(p.nivelExteriorM ?? '0');
  const [rotulo, setRotulo] = useState(p.rotulo ?? '');
  async function guardar(quitar: boolean) {
    try {
      await fijar.mutateAsync({ trazoId: p.trazoId, data: { cota_m: quitar ? null : cota, rotulo: quitar ? null : rotulo.trim() || null } });
      refrescarTodo();
      p.onCambio(quitar ? 'Punto de nivel exterior quitado.' : 'Punto de nivel exterior guardado.');
    } catch (err) {
      p.onError(mensaje(err, 'No se pudo guardar el punto de nivel.'));
    }
  }
  if (p.nivelExteriorM == null && !p.puedeEditar) return null;
  return (
    <div className="zonas-losa__trazo" data-testid="nivel-del-trazo">
      <div className="opciones__titulo">Punto de nivel exterior</div>
      <label className="mct__campo">
        Cota (m)
        <input className="input" aria-label="Cota del punto de nivel exterior" value={cota} disabled={!p.puedeEditar} onChange={(e) => setCota(e.target.value)} />
      </label>
      <label className="mct__campo">
        Rótulo
        <input className="input" aria-label="Rótulo del punto de nivel exterior" value={rotulo} disabled={!p.puedeEditar} onChange={(e) => setRotulo(e.target.value)} />
      </label>
      {p.puedeEditar && (
        <div className="row">
          <button type="button" className="btn btn--sm" onClick={() => void guardar(false)}>
            {p.nivelExteriorM == null ? 'Marcar como punto de nivel exterior' : 'Guardar punto de nivel'}
          </button>
          {p.nivelExteriorM != null && (
            <button type="button" className="btn btn--sm" onClick={() => void guardar(true)}>
              Quitar la marca
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function ZonaDelMuro(p: TrazoProps) {
  const consulta = useResolverMuroApiV1TrazosTrazoIdZonasDeLosaGet(p.trazoId);
  const aplicarAlMuro = useAplicarZonaAlMuroApiV1TrazosTrazoIdZonasDeLosaAplicarPost<ErrorApi>();
  const r = consulta.data;
  if (!r || !r.con_zona) return null;
  const unico = r.tramos.length === 1 ? r.tramos[0] : undefined;
  // Un muro que trae su altura la conserva (manda sobre la de la zona): no hay nada que aplicar.
  const aplicable = r.altura_explicita_m == null;
  async function aplicar() {
    if (!r) return;
    try {
      const res = await aplicarAlMuro.mutateAsync({ trazoId: p.trazoId });
      void queryClient.invalidateQueries({ queryKey: getResolverMuroApiV1TrazosTrazoIdZonasDeLosaGetQueryKey(p.trazoId) });
      refrescarTodo();
      const conEnrase = (unico?.partes.length ?? 0) > 1;
      p.onCambio(
        unico
          ? `Altura de la losa aplicada al muro: ${textoDeMetros(unico.altura_m)}${conEnrase ? ' con enrase y altura por cara' : ''}.`
          : `Altura de la losa aplicada al muro: cuenta por ${res.tramos.length} tramos dentro del mismo trazo (${res.enlaces_aplicados} enlace${res.enlaces_aplicados === 1 ? '' : 's'}).`,
      );
    } catch (err) {
      p.onError(mensaje(err, 'No se pudo aplicar la losa al muro.'));
    }
  }
  return (
    <div className="zonas-losa__trazo" data-testid="zona-del-muro">
      <div className="opciones__titulo">Losa de este muro</div>
      <p className="text-mute text-xs">Lo que sigue es lo que la losa sugiere; no cambia el muro hasta que lo apliques.</p>
      {r.parte_el_muro && (
        <span className="badge badge--warn" data-testid="muro-por-partir">
          Cruza losas de distinta altura: cuenta por {r.tramos.length} tramos dentro del mismo trazo (no se parte; los vanos van al tramo donde caen).
        </span>
      )}
      <table className="table" aria-label="Tramos del muro por losa">
        <thead>
          <tr>
            <th>Tramo</th>
            <th>Altura</th>
            <th>Cara A</th>
            <th>Cara B</th>
          </tr>
        </thead>
        <tbody>
          {r.tramos.map((t, i) => (
            <tr key={i} data-testid="tramo-de-zona">
              <td className="mono">
                {textoDeMetros(t.desde_m)}–{textoDeMetros(t.hasta_m)}
              </td>
              <td>
                {textoDeMetros(t.altura_m)}
                <div className="text-mute text-xs">{NOMBRE_DE_ORIGEN_DE_ALTURA[t.origen_de_altura]}</div>
                {t.enrase && (
                  <div className="text-xs" data-testid="enrase-del-tramo">
                    enrase {textoDeMetros(t.enrase.desde_m)}–{textoDeMetros(t.enrase.hasta_m)}
                  </div>
                )}
                {t.partes.length > 1 && (
                  <ul className="text-xs" aria-label="Altura por cara" data-testid="partes-por-cara">
                    {t.partes.map((x) => (
                      <li key={x.nombre} data-testid="parte-por-cara">
                        {x.nombre} {textoDeMetros(x.desde_m)}–{textoDeMetros(x.hasta_m)} · A {NOMBRE_DE_CARA[x.cara_a ?? ''] ?? 'sin losa'} · B {NOMBRE_DE_CARA[x.cara_b ?? ''] ?? 'sin losa'}
                      </li>
                    ))}
                  </ul>
                )}
                {(r.vanos_por_tramo[i] ?? []).length > 0 && (
                  <div className="text-mute text-xs" data-testid="vanos-del-tramo">
                    Vanos: {(r.vanos_por_tramo[i] ?? []).map((v) => v.clave).join(', ')}
                  </div>
                )}
              </td>
              {[t.lado_a, t.lado_b].map((l) => (
                <td key={l.lado}>
                  <strong>{l.cara ?? 'sin losa'}</strong>
                  <div className="text-mute text-xs">
                    {l.zona ?? NOMBRE_DE_ORIGEN_DE_LADO[l.origen]}
                    {l.altura_m != null && ` · ${textoDeMetros(l.altura_m)}`}
                    {l.rotulo_del_punto && ` · ${l.rotulo_del_punto} ${textoDeCota(l.nivel_exterior_m ?? 0)}`}
                  </div>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {r.altura_guardada_m != null && Number(r.altura_guardada_m) !== Number(unico?.altura_m ?? r.altura_guardada_m) && (
        <p className="text-mute text-xs">Hoy mide con {textoDeMetros(r.altura_guardada_m)}; lo guardado no cambia solo.</p>
      )}
      {r.advertencias.map((a) => (
        <p key={a} className="text-mute text-xs">
          {a}
        </p>
      ))}
      {aplicable && r.tramos.some((t) => t.origen_de_altura === 'zona') && (
        <button type="button" className="btn btn--sm" disabled={aplicarAlMuro.isPending} onClick={() => void aplicar()}>
          Aplicar al muro
        </button>
      )}
    </div>
  );
}

/** En el detalle de una línea: medirla como un elemento (trabe, contratrabe, nervadura) de la losa de una zona; su longitud deriva de la línea. */
function ElementoDeLosaDeLaLinea(p: TrazoProps & { readonly zonas: readonly ZonaDeLosa[] }) {
  const ficha = useDefinicionDeLaLosaApiV1BibliotecaDeElementosLosaClaveGet('LOSA-MACIZA');
  const agregar = useAgregarElementoApiV1ZonasDeLosaZonaIdElementosPost<ErrorApi>();
  const [zonaId, setZonaId] = useState('');
  const [clave, setClave] = useState('');
  const [modo, setModo] = useState<'ml' | 'pieza'>('ml');
  const [pago, setPago] = useState<'en_la_losa' | 'propio'>('en_la_losa');
  const permitidos = ficha.data?.elementos_permitidos ?? [];
  const zona = p.zonas.find((z) => z.id === zonaId) ?? p.zonas[0];
  const elemento = clave || permitidos[0]?.clave || '';
  if (!zona) return null;
  async function medir() {
    if (!zona || elemento === '') return;
    try {
      await agregar.mutateAsync({ zonaId: zona.id, data: { elemento_clave: elemento, modo, pago, trazo_id: p.trazoId } });
      refrescarTodo();
      p.onCambio(`${elemento} medido con esta línea en la matriz de «${zona.nombre}».`);
    } catch (err) {
      p.onError(mensaje(err, 'No se pudo medir el elemento con la línea.'));
    }
  }
  return (
    <div className="zonas-losa__trazo" data-testid="elemento-de-losa-de-la-linea">
      <div className="opciones__titulo">Medir un elemento de losa</div>
      <p className="text-mute text-xs">La longitud de esta línea (con la escala del plano) es la medida del elemento: si la línea cambia, la matriz cambia.</p>
      <label className="mct__campo">
        Losa
        <select className="input" aria-label="Losa del elemento de losa" value={zona.id} onChange={(e) => setZonaId(e.target.value)}>
          {p.zonas.map((z) => (
            <option key={z.id} value={z.id}>
              {z.nombre}
            </option>
          ))}
        </select>
      </label>
      <label className="mct__campo">
        Elemento
        <select className="input" aria-label="Elemento de losa de la línea" value={elemento} onChange={(e) => setClave(e.target.value)}>
          {permitidos.map((x) => (
            <option key={x.clave} value={x.clave}>
              {x.clave}
            </option>
          ))}
        </select>
      </label>
      <label className="mct__campo">
        Se mide por
        <select className="input" aria-label="Se mide por la línea" value={modo} onChange={(e) => setModo(e.target.value as 'ml' | 'pieza')}>
          <option value="ml">ml de la línea</option>
          <option value="pieza">una pieza del largo de la línea</option>
        </select>
      </label>
      <label className="mct__campo">
        Pago
        <select className="input" aria-label="Pago del elemento de la línea" value={pago} onChange={(e) => setPago(e.target.value as 'en_la_losa' | 'propio')}>
          <option value="en_la_losa">paga la losa</option>
          <option value="propio">paga su concepto por ml</option>
        </select>
      </label>
      <button type="button" className="btn btn--sm" disabled={agregar.isPending} onClick={() => void medir()}>
        Medir con esta línea
      </button>
    </div>
  );
}

/**
 * En el detalle de un polígono que no es una losa: tomarlo como el área de un descanso de una escalera (Fase 4d). Se elige la zona de la escalera, la escalera y la posición
 * (entre qué rampas va); un descanso que ya existe en esa posición conserva su giro y su espesor. El polígono manda sobre largo × ancho. El servidor impide un polígono que ya
 * es losa o que ya da el área de otro descanso.
 */
function DescansoDelPoligono(p: TrazoProps & { readonly zonas: readonly ZonaDeLosa[] }) {
  const [zonaId, setZonaId] = useState('');
  const [escaleraId, setEscaleraId] = useState('');
  const [posicion, setPosicion] = useState('');
  const [giro, setGiro] = useState('90');
  const cambiar = useCambiarDescansosApiV1EscalerasDeZonaEscaleraIdDescansosPut<ErrorApi>();
  const zona = p.zonas.find((z) => z.id === zonaId) ?? p.zonas[0];
  const consulta = useCalculoDeLasEscalerasApiV1ZonasDeLosaZonaIdEscalerasCalculoGet(zona?.id ?? '', undefined, { query: { enabled: zona !== undefined, retry: false } });
  if (!zona) return null;
  const conRampas = (consulta.data?.escaleras ?? []).filter((x) => (x.calculo?.parametros.rampas ?? 1) >= 2);
  const escalera = conRampas.find((x) => x.id === escaleraId) ?? conRampas[0];
  const rampas = escalera?.calculo?.parametros.rampas ?? 1;
  const posiciones = Array.from({ length: Math.max(rampas - 1, 0) }, (_, i) => i + 1);
  const posicionElegida = posiciones.includes(Number(posicion)) ? Number(posicion) : (posiciones[0] ?? 0);
  const yaEnLaPosicion = escalera?.descansos?.find((d) => d.posicion === posicionElegida);
  async function asignar() {
    if (!escalera || posicionElegida === 0) return;
    try {
      await cambiar.mutateAsync({ escaleraId: escalera.id, data: { descansos: descansosConPoligono(escalera, posicionElegida, Number(giro) as 0 | 90 | 180, p.trazoId) } });
      refrescarTodo();
      void consulta.refetch();
      p.onCambio(`Este polígono da el área del descanso entre las rampas ${posicionElegida} y ${posicionElegida + 1} de la escalera.`);
    } catch (err) {
      p.onError(mensaje(err, 'No se pudo usar el polígono como descanso.'));
    }
  }
  return (
    <div className="zonas-losa__trazo" data-testid="descanso-del-poligono">
      <div className="opciones__titulo">Descanso de una escalera</div>
      <p className="text-mute text-xs">
        El área de este polígono (con la escala del plano) es la del descanso entre dos rampas: si el polígono cambia, el descanso cambia. No sirve un polígono que ya es una losa ni uno que ya
        da el área de otro descanso.
      </p>
      <label className="mct__campo">
        Losa de la escalera
        <select className="input" aria-label="Losa de la escalera del descanso" value={zona.id} onChange={(e) => { setZonaId(e.target.value); setEscaleraId(''); }}>
          {p.zonas.map((z) => (
            <option key={z.id} value={z.id}>
              {z.nombre}
            </option>
          ))}
        </select>
      </label>
      {conRampas.length === 0 ? (
        <p className="text-mute text-xs">Esta losa no tiene una escalera con dos rampas o más: un descanso va entre dos rampas.</p>
      ) : (
        <>
          <label className="mct__campo">
            Escalera
            <select className="input" aria-label="Escalera del descanso" value={escalera?.id ?? ''} onChange={(e) => setEscaleraId(e.target.value)}>
              {conRampas.map((x, i) => (
                <option key={x.id} value={x.id}>
                  Escalera {i + 1} ({x.calculo?.parametros.rampas} rampas)
                </option>
              ))}
            </select>
          </label>
          <label className="mct__campo">
            Posición
            <select className="input" aria-label="Posición del descanso del polígono" value={posicionElegida} onChange={(e) => setPosicion(e.target.value)}>
              {posiciones.map((n) => (
                <option key={n} value={n}>
                  Entre la rampa {n} y la {n + 1}
                  {escalera?.descansos?.some((d) => d.posicion === n) ? ' (ya tiene descanso propio)' : ''}
                </option>
              ))}
            </select>
          </label>
          {!yaEnLaPosicion && (
            <label className="mct__campo">
              Giro
              <select className="input" aria-label="Giro del descanso del polígono" value={giro} onChange={(e) => setGiro(e.target.value)}>
                <option value="0">Recto (0°)</option>
                <option value="90">Cambio de dirección (90°)</option>
                <option value="180">Vuelta (180°)</option>
              </select>
            </label>
          )}
          <button type="button" className="btn btn--sm" disabled={cambiar.isPending} onClick={() => void asignar()}>
            Usar este polígono como descanso
          </button>
        </>
      )}
    </div>
  );
}
