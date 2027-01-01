/**
 * Visor de planos: un lienzo SVG con zoom y arrastre, sobre el que se pintan los
 * trazos ya hechos y se captura el que está en curso.
 *
 * ## Por qué SVG y no una librería de mapas
 *
 * Las coordenadas son de plano (SRID 0), no geográficas: no hay proyección, ni
 * teselas, ni CRS. Un `viewBox` de SVG *es* un sistema de coordenadas de plano,
 * y el navegador resuelve solo el zoom, el recorte y el clic. Leaflet/OpenLayers
 * traerían cientos de kB para hacer, con `CRS.Simple`, lo que aquí es un atributo.
 *
 * ## Qué es un clic y qué es un arrastre
 *
 * El mismo gesto sirve para mover el plano y para poner un vértice. Se distingue
 * por la distancia recorrida entre `pointerdown` y `pointerup`: menos de
 * `UMBRAL_ARRASTRE` px es un clic; más, un arrastre que mueve la vista. Sin esto
 * cada vez que alguien arrastrara el plano con la herramienta de polígono
 * activa dejaría un vértice suelto.
 *
 * El visor no sabe de la API: recibe los trazos ya cargados y avisa qué pasó
 * (`onPunto`, `onSeleccionar`). Quien lo usa decide qué hacer con cada cosa.
 *
 * ## Mover la vista
 *
 * La rueda acerca y aleja (centrada en el cursor), y arrastrar con el botón derecho o el del
 * medio mueve el plano con cualquier herramienta, y con la herramienta Mano también el izquierdo.
 * Con Seleccionar, arrastrar con el izquierdo (ratón o lápiz) dibuja una ventana de selección: hacia abajo
 * elige lo que cubre por completo; hacia arriba, lo que toca. En una pantalla táctil, un dedo arrastra el plano y dos dedos
 * lo acercan o alejan (pellizco) con el punto medio como centro. Con la herramienta Zoom un clic acerca y Mayús/Alt + clic aleja.
 */

import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';

import { renglonesDeRotulos, type CastilloEnPlanta } from './castillosDeLaRed';
import { DetalleNitido } from './DetalleNitido';
import type { Cota, EtiquetaDeMedida } from './etiquetas';
import { vaAlLado } from './artefactos/marcas';
import type { Forma as FormaPrevia } from './dibujo';
import { CapaDeDibujo } from './dibujo/CapaDeDibujo';
import type { DatosDelDibujo } from './dibujo/datos';
import type { Categoria } from './dibujo/mostrar';
import { armarEscena, figuraDeCastillo, figuraDeVano } from './dibujo/escena';
import { useCircuitoAbierto } from './salidas/circuitoAbierto';
import { LUGAR_DE_SIEMPRE, pildoraEnEsquina, type LugarDePildora } from './dibujo/esquinas';
import { g as grupo } from './dibujo/nodo';
import type { ComoAbre } from './dibujo/vanos';
import type { HojaPdf } from './pdf';
import { NOMBRE_DE_REFERENCIA, type Referencia } from './referencias';
import { cajaTransformada, encuadreLibre, transformacionDeVista, VISTA_NORMAL, vistaDeCaja, type Transformacion, type VistaDelPlano } from './vista';

import {
  VISTA_VACIA,
  cajaDePuntos,
  desplazar,
  direccionDeLaLinea,
  proyectarEnPolilinea,
  marcadoresDe,
  puntosDe,
  rutaSvg,
  notaEnPunto,
  partesDe,
  piezaEnPunto,
  trazoEnPunto,
  trazosEnVentana,
  vistaQueEncuadra,
  zoomEn,
  type GeometriaGeoJson,
  type Herramienta,
  type Punto,
  type TrazoParaVentana,
  type Vista,
} from './geometria';

const UMBRAL_ARRASTRE = 4;
/** Cuánto zoom da cada píxel de rueda: una muesca (100) ≈ 6 %. Antes era un 15 % fijo por evento. */
const SENSIBILIDAD_RUEDA = 0.0006;
const SENSIBILIDAD_PELLIZCO = 0.01;
const MAXIMO_POR_EVENTO = 250;
/** Radio de captura del clic, en píxeles de pantalla. */
const TOLERANCIA_PX = 8;

/** Un vano (puerta, ventana…) sobre un muro: dónde va, hacia dónde corre el muro ahí y cuánto mide de ancho (unidades de plano). */
export interface VanoVisible {
  readonly id: string;
  /** El muro, línea o área donde está: por su geometría el asa central se pega a él. */
  readonly trazoId?: string;
  readonly x: number;
  readonly y: number;
  readonly angulo: number;
  readonly anchoPlano: number;
  readonly clave: string;
  readonly tipo: string;
  readonly piezas: number;
  /** La hoja de una puerta (D-632): extremo de las bisagras (1 inicial, -1 el otro), lado hacia donde abre y grados abierta. */
  readonly bisagra?: number;
  readonly ladoHoja?: number;
  readonly aperturaGrados?: number;
  /** De qué cara del muro se colocó (-1, 0, 1) y su grosor en unidades de plano, para dibujarlo con su cuerpo. */
  readonly ladoMuro?: number;
  readonly grosorPlano?: number;
  /** Medidas en metros y cómo abre su tipo, para dibujarlo y rotularlo. */
  readonly anchoM?: number;
  readonly altoM?: number;
  readonly comoAbre?: ComoAbre | null;
}

/** Un castillo de la red dibujado a escala sobre su muro (ver `CastilloEnPlanta` en `castillosDeLaRed.ts`). */
export type CastilloVisible = CastilloEnPlanta;

export interface TrazoVisible {
  readonly id: string;
  readonly geometry: GeometriaGeoJson;
  /** Hecho sobre una versión anterior del plano: se dibuja distinto. */
  readonly porRevisar: boolean;
  /** Aprobado por Control de obra: se dibuja en verde. */
  readonly aprobado: boolean;
  /** El color de su medición; sin medición se dibuja con el color de acento. */
  readonly color?: string;
  /** Es de la medición activa (la capa sombra): se dibuja con un halo. */
  readonly resaltado?: boolean;
  /** Su concepto está elegido en el árbol: el muro dibujado se tiñe de su color (también el de la medición activa). */
  readonly conColor?: boolean;
  /** El cuerpo de una línea con grosor (un muro), ya como anillo en coordenadas de plano. */
  readonly banda?: readonly Punto[];
  /** Tramo de una línea principal (agua o drenaje): se dibuja más grueso y con su color. */
  readonly lineaPrincipal?: string;
}

/** Un trazo de la versión anterior del plano, dibujado como fantasma (empalme de versiones). */
export interface TrazoFantasma {
  readonly id: string;
  readonly geometry: GeometriaGeoJson;
}

/** Una propuesta por revisar (conteo o takeoff automático): se ve en naranja y no suma nada. */
export interface PropuestaVisible {
  readonly id: string;
  readonly geometry: GeometriaGeoJson;
  /** Está elegida para aceptarse o rechazarse; una descartada se ve atenuada. */
  readonly elegida: boolean;
}

/** Una zona de la hoja que lleva a otra hoja (enlace entre hojas). */
export interface EnlaceVisible {
  readonly id: string;
  readonly x: number;
  readonly y: number;
  readonly ancho: number;
  readonly alto: number;
  readonly etiqueta: string;
  readonly destinoId: string;
}

export interface NotaVisible {
  readonly id: string;
  readonly punto: Punto;
  readonly texto: string;
  readonly porRevisar: boolean;
  /** `nota` es el rombo; `texto` un rótulo; `flecha` y `llamada` apuntan a `destino`. */
  readonly tipo?: 'nota' | 'texto' | 'flecha' | 'llamada';
  readonly destino?: Punto | null;
}

/** Lo elegido en el plano: un trazo o una nota, nunca los dos. */
export interface Seleccion {
  readonly tipo: 'trazo' | 'nota';
  readonly id: string;
}

interface Props {
  /** URL de la imagen de fondo, o `null` si no hay (o no es una imagen). */
  readonly fondoUrl: string | null;
  /** Si el fondo es un PDF: su tamaño en unidades de plano manda sobre el de la imagen, y al acercar se redibuja lo visible. */
  readonly hojaPdf?: HojaPdf | null;
  /** Qué dibujar encima de los trazos (muros, puertas, muebles…); `null` sin escala calibrada: el plano se ve como siempre. */
  readonly dibujo?: DatosDelDibujo | null;
  /** Lo apagado en «Mostrar». */
  readonly ocultas?: ReadonlySet<Categoria>;
  /** Trazos con algo que no suma: se marcan con «–», que al pasar o pulsar dice qué parte y por qué. */
  readonly noSuman?: readonly { readonly id: string; readonly punto: Punto; readonly texto: string }[];
  readonly onNoSuma?: (texto: string) => void;
  readonly trazos: readonly TrazoVisible[];
  readonly notas: readonly NotaVisible[];
  readonly seleccion: Seleccion | null;
  readonly herramienta: Herramienta;
  /** Vértices del trazo en curso. */
  readonly borrador: readonly Punto[];
  /** Huecos ya cerrados del polígono en curso: lo que se descuenta. */
  readonly huecos?: readonly (readonly Punto[])[];
  /** El hueco que se está dibujando ahora. */
  readonly huecoEnCurso?: readonly Punto[];
  /** Un clic de dibujo; `tolerancia` es el radio de captura (8 px de pantalla) en unidades de plano. */
  readonly onPunto: (p: Punto, tolerancia: number) => void;
  /** `agregar`: con Mayús o Ctrl, suma o quita el trazo de la selección en vez de reemplazarla. */
  readonly onSeleccionar: (seleccion: Seleccion | null, agregar?: boolean) => void;
  /** Los demás trazos elegidos (multiselección), además de `seleccion`. */
  readonly seleccionados?: ReadonlySet<string>;
  /** Selección por ventana: los trazos que cubre (arrastrando hacia abajo) o toca (hacia arriba). `agregar`: con Mayús o Ctrl. */
  readonly onSeleccionarVarios?: (ids: readonly string[], agregar: boolean) => void;
  /** El cuerpo de la línea que se está dibujando, si lleva grosor. */
  readonly bandaEnCurso?: readonly Punto[];
  /** La forma que se estamparía bajo el cursor (punto con forma). */
  readonly fantasma?: readonly Punto[];
  /** Puntos numerados, áreas y huecos («Mostrar medidas»). */
  readonly etiquetas?: readonly EtiquetaDeMedida[];
  /** Cotas de cada tramo («Cota»). */
  readonly cotas?: readonly Cota[];
  /** Dónde está el cursor sobre el plano (ya asistido); `null` al salir. Solo si alguien lo pide. */
  readonly onMover?: (p: Punto | null) => void;
  /** Los vanos del plano, dibujados sobre sus muros. */
  readonly vanos?: readonly VanoVisible[];
  /** El vano elegido (Seleccionar): lleva asas para correrlo por su muro y para cambiarle el ancho. */
  readonly vanoElegidoId?: string | null;
  readonly onElegirVano?: (id: string | null) => void;
  /** Se soltó un asa: `desplazamiento` (unidades de plano, a lo largo del muro) o el nuevo `anchoPlano`. */
  readonly onAjustarVano?: (
    id: string,
    cambio: { distanciaPlano?: number; anchoPlano?: number; corrimientoPlano?: number },
  ) => void;
  /** Los castillos de la red, a escala sobre su muro: se eligen con un clic y se arrastran a lo largo del muro (como un vano). */
  readonly castillos?: readonly CastilloVisible[];
  /** Los que lleva el dibujo del plano, con cualquier herramienta. Sin él, los mismos que se tocan. */
  readonly castillosDibujados?: readonly CastilloVisible[];
  readonly castilloElegidoId?: string | null;
  /** El muro elegido: sus castillos se ven con más fuerza. */
  readonly muroDeCastillosId?: string | null;
  /** Si un clic sobre un castillo lo elige y deja arrastrarlo (Seleccionar y Trazar muro, sin trazo en curso). */
  readonly castillosInteractivos?: boolean;
  readonly onElegirCastillo?: (id: string) => void;
  /** Arrastrar la marca de un artefacto puesto en un punto (con Seleccionar): cuánto se movió, en unidades del plano. */
  readonly onMoverMarca?: (trazoId: string, dx: number, dy: number) => void;
  /** Un clic sobre un mueble propuesto (aún sin guardar) lo quita. */
  readonly onQuitarPropuesta?: (clave: string) => void;
  readonly onMoverCastillo?: (id: string, donde: { readonly trazoId: string; readonly distanciaPlano: number }) => void;
  /** Con «Mover…» del menú del vano: el siguiente clic en el plano es el lugar nuevo del vano elegido. */
  readonly onSoltarVano?: ((p: Punto) => void) | null;
  /** Con la herramienta Borrar, un clic sobre un vano lo quita (no el muro que lo lleva). */
  readonly onBorrarVano?: (id: string) => void;
  /** Clic derecho (sin arrastre) sobre un vano: dónde, en pantalla, para abrir su menú. */
  readonly onMenuVano?: (id: string, x: number, y: number) => void;
  /** Dónde está el cursor (plano, sin asistir) para mostrar sus coordenadas; no vuelve a pintar nada por sí mismo. */
  readonly onCoordenadas?: (p: Punto | null) => void;
  /**
   * Clic derecho **sin arrastre** (el arrastre con el derecho mueve el plano): el trazo bajo el cursor, o `null`, y dónde
   * está el cursor en pantalla, para abrir el menú del trazo.
   */
  readonly onMenu?: (trazoId: string | null, x: number, y: number) => void;
  /**
   * La ayuda de dibujo: recibe el punto bajo el cursor y cuánto vale un píxel en el plano, y devuelve
   * el punto al que se pega (ortogonal, referencia a objetos) y a qué referencia. Con ella el visor
   * dibuja la marca de la referencia y pone vértices en el punto ya asistido.
   */
  readonly asistir?: (p: Punto, porPixel: number) => { punto: Punto; referencia: Referencia | null };
  /** La forma que resultaría del trazo en curso (círculo, rectángulo, arco…): vista previa. */
  readonly previa?: FormaPrevia | null;
  /** Los clics del trazo en curso, como marcas sueltas (sin unirlos con una línea). */
  readonly marcas?: readonly Punto[];
  /** Cambia cuando hay que volver a encuadrar (otro plano). */
  readonly claveDePlano: string;
  /** Cómo se ve el plano: girado y/o en espejo. Solo presentación. */
  readonly vistaDelPlano?: VistaDelPlano;
  /** La versión anterior del plano, como fantasma bajo los trazos (empalme de versiones). */
  readonly empalme?: readonly TrazoFantasma[];
  /** Cuánto se corre el fantasma para alinearlo con la versión nueva (unidades de plano). */
  readonly empalmeDesfase?: Punto;
  readonly empalmeElegidoId?: string | null;
  /** Opacidad del fantasma, de 0 a 1. */
  readonly empalmeOpacidad?: number;
  /** Clic en un fantasma con Seleccionar: es el que se va a traer. */
  readonly onElegirFantasma?: (id: string | null) => void;
  /** Zonas que llevan a otra hoja. Con Seleccionar un clic salta; con Borrar, lo quita. */
  readonly enlaces?: readonly EnlaceVisible[];
  readonly onUsarEnlace?: (enlace: EnlaceVisible, accion: 'abrir' | 'quitar') => void;
  /** Trazos propuestos por una herramienta automática. Un clic (con Seleccionar) los descarta o los elige. */
  readonly propuestas?: readonly PropuestaVisible[];
  readonly onAlternarPropuesta?: (id: string) => void;
  /** Las líneas de pendiente y los hilos de nivel punteados del relleno dinámico de azotea (los genera el servidor). */
  readonly guiasDeRelleno?: readonly GuiaDeRellenoVisible[];
  /** Las bajadas pluviales de esos rellenos, marcadas sobre su punto. */
  readonly bajadasDeRelleno?: readonly BajadaDeRellenoVisible[];
  /** La cara de un muro que se está mirando en el panel (sus acabados): se marca con una línea gruesa del color de acento. */
  readonly caraMarcada?: readonly Punto[] | null;
}

/** Una guía del relleno dinámico de azotea: la línea de pendiente (hacia la bajada) o un hilo de nivel (maestra punteada, espesor constante). Unidades del plano. */
export interface GuiaDeRellenoVisible {
  readonly id: string;
  readonly tipo: 'pendiente' | 'hilo';
  readonly origen: 'trazada' | 'generada';
  readonly puntos: readonly Punto[];
  /** De un hilo de nivel: el espesor de la arenilla sobre él (m). */
  readonly espesorM?: number | null;
}

/** Una bajada pluvial del relleno dinámico de azotea. */
export interface BajadaDeRellenoVisible {
  readonly id: string;
  readonly punto: Punto;
  readonly rotulo: string | null;
}

/** El trazo de una flecha de `desde` a `hasta`: el cuerpo y la cabeza (de `cabeza` unidades de largo). */
function flechaHacia(desde: Punto, hasta: Punto, cabeza: number): string {
  const ang = Math.atan2(hasta[1] - desde[1], hasta[0] - desde[0]);
  const lado = (delta: number): string =>
    `L${hasta[0] - cabeza * Math.cos(ang + delta)} ${hasta[1] - cabeza * Math.sin(ang + delta)}`;
  return `M${desde[0]} ${desde[1]}L${hasta[0]} ${hasta[1]}${lado(0.45)}M${hasta[0]} ${hasta[1]}${lado(-0.45)}`;
}

interface Gesto {
  readonly pantallaX: number;
  readonly pantallaY: number;
  readonly vista: Vista;
  movido: boolean;
  /** Botón derecho o del medio: solo mueve la vista, nunca pone un punto. */
  soloMueve: boolean;
  /** El arrastre con Seleccionar dibuja una ventana de selección en vez de mover el plano. */
  ventana?: boolean;
}

export function Visor({
  caraMarcada = null,
  empalme = [],
  empalmeDesfase = [0, 0],
  empalmeElegidoId = null,
  empalmeOpacidad = 0.55,
  onElegirFantasma,
  enlaces = [],
  onUsarEnlace,
  propuestas = [],
  onAlternarPropuesta,
  fondoUrl,
  hojaPdf = null,
  dibujo = null,
  ocultas,
  noSuman,
  onNoSuma,
  trazos,
  notas,
  seleccion,
  seleccionados,
  onSeleccionarVarios,
  herramienta,
  borrador,
  huecos = [],
  huecoEnCurso = [],
  onPunto,
  onSeleccionar,
  bandaEnCurso = [],
  fantasma = [],
  etiquetas = [],
  cotas = [],
  onMover,
  vanos = [],
  vanoElegidoId = null,
  onElegirVano,
  onAjustarVano,
  onMenuVano,
  onBorrarVano,
  onSoltarVano = null,
  castillos = [],
  castillosDibujados,
  castilloElegidoId = null,
  muroDeCastillosId = null,
  castillosInteractivos = false,
  onElegirCastillo,
  onMoverCastillo,
  onMoverMarca,
  onQuitarPropuesta,
  onCoordenadas,
  onMenu,
  asistir,
  previa = null,
  marcas = [],
  claveDePlano,
  vistaDelPlano = VISTA_NORMAL,
  guiasDeRelleno = [],
  bajadasDeRelleno = [],
}: Props) {
  const svg = useRef<SVGSVGElement>(null);
  const gesto = useRef<Gesto | null>(null);
  /** La ventana de selección en curso, en coordenadas de vista (las del SVG). */
  const [ventana, setVentana] = useState<{ x0: number; y0: number; x1: number; y1: number; abajo: boolean } | null>(null);
  // Dedos sobre la pantalla (o el ratón): con dos, el gesto es un pellizco que acerca y aleja.
  const punteros = useRef(new Map<number, { x: number; y: number }>());
  const pinza = useRef<{ d0: number; v0: Vista; p0: Punto; m0: { x: number; y: number } } | null>(null);
  const [vista, setVista] = useState<Vista>(VISTA_VACIA);
  const [imagen, setImagen] = useState<{ ancho: number; alto: number } | null>(null);
  const [fondoRoto, setFondoRoto] = useState(false);
  const [anchoPantalla, setAnchoPantalla] = useState(1000);
  const [referencia, setReferencia] = useState<Referencia | null>(null);
  const cuadro = useRef<number | null>(null);

  // El fondo manda en el encuadre: si hay imagen, el plano *es* la imagen. Sin
  // ella (PDF, o R2 sin configurar) se encuadran los trazos.
  const { rotacionGrados, volteoH, volteoV } = vistaDelPlano;
  const T = useMemo(
    () => transformacionDeVista({ rotacionGrados, volteoH, volteoV }),
    [rotacionGrados, volteoH, volteoV],
  );
  const encuadre = useMemo<Vista>(() => {
    if (imagen) {
      return vistaDeCaja(cajaTransformada({ minX: 0, minY: 0, maxX: imagen.ancho, maxY: imagen.alto }, T));
    }
    const caja = cajaDePuntos(trazos.flatMap((t) => puntosDe(t.geometry)));
    if (!caja) return VISTA_VACIA;
    const v = vistaQueEncuadra(caja);
    return vistaDeCaja(
      cajaTransformada({ minX: v.x, minY: v.y, maxX: v.x + v.ancho, maxY: v.y + v.alto }, T),
    );
  }, [imagen, trazos, T]);

  // Re-encuadrar al cambiar de plano y cuando llega lo que define el encuadre
  // (la imagen, o los primeros trazos: al abrir un plano los trazos llegan *después*
  // de montar el visor, y sin esto quedarían fuera de cuadro). No se re-encuadra
  // si quien trazaba ya movió la vista o ya pulsó en el plano (`vistaTocada`):
  // saltarle bajo las manos al guardar el primer trazo sería peor que no encuadrar.
  const encuadreActual = useRef(encuadre);
  encuadreActual.current = encuadre;
  const vistaTocada = useRef(false);
  const hayTrazos = trazos.length > 0;
  /** El encuadre de siempre, salvo que deje trazos debajo de una paleta: entonces cabe en lo que queda libre. */
  const sinPaletasEncima = useCallback(
    (base: Vista): Vista => {
      const lienzo = svg.current?.getBoundingClientRect();
      const caja = cajaDePuntos(trazos.flatMap((t) => puntosDe(t.geometry)));
      if (!lienzo || !caja) return base;
      const paletas = [...(svg.current?.closest('.estacion__lienzo')?.querySelectorAll('.paleta') ?? [])].map((p) => {
        const r = p.getBoundingClientRect();
        return { x1: r.left - lienzo.left, y1: r.top - lienzo.top, x2: r.right - lienzo.left, y2: r.bottom - lienzo.top };
      });
      return encuadreLibre(base, cajaTransformada(caja, T), { ancho: lienzo.width, alto: lienzo.height }, paletas);
    },
    [trazos, T],
  );
  const apartar = useRef(sinPaletasEncima);
  apartar.current = sinPaletasEncima;
  useEffect(() => {
    vistaTocada.current = false;
  }, [claveDePlano, rotacionGrados, volteoH, volteoV]);
  // «Listo» observable: la vista ya se encuadró sobre contenido (la imagen o los trazos). Antes de eso los vanos y las marcas
  // existen pero en otro lugar y con otro tamaño: quien pulse una marca (o una prueba) espera a `data-encuadre="listo"`.
  const [encuadrado, setEncuadrado] = useState(false);
  useEffect(() => {
    if (!vistaTocada.current) setVista(apartar.current(encuadreActual.current));
    setEncuadrado(hayTrazos || imagen !== null);
  }, [claveDePlano, imagen, hayTrazos, rotacionGrados, volteoH, volteoV]);

  useEffect(() => {
    setImagen(null);
    setFondoRoto(false);
  }, [fondoUrl]);

  useEffect(() => {
    if (!fondoUrl) return;
    const cargando = new Image();
    cargando.onload = () =>
      setImagen({ ancho: hojaPdf?.ancho ?? (cargando.naturalWidth || 1), alto: hojaPdf?.alto ?? (cargando.naturalHeight || 1) });
    cargando.onerror = () => setFondoRoto(true);
    cargando.src = fondoUrl;
    return () => {
      cargando.onload = null;
      cargando.onerror = null;
    };
  }, [fondoUrl, hojaPdf]);

  useEffect(() => {
    const el = svg.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const obs = new ResizeObserver(() => setAnchoPantalla(el.clientWidth || 1000));
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  /** Pantalla → coordenadas del `viewBox` (la vista, ya girada si el plano lo está). */
  const aVista = useCallback((clientX: number, clientY: number): Punto => {
    const el = svg.current;
    const matriz = el?.getScreenCTM();
    if (!el || !matriz) return [0, 0];
    const punto = el.createSVGPoint();
    punto.x = clientX;
    punto.y = clientY;
    const p = punto.matrixTransform(matriz.inverse());
    return [p.x, p.y];
  }, []);
  /** Pantalla → coordenadas de plano: la vista, deshecho el giro y el espejo. */
  const aPlano = useCallback(
    (clientX: number, clientY: number): Punto => T.invertir(aVista(clientX, clientY)),
    [aVista, T],
  );

  // Unidades de plano por píxel de pantalla: lo que mantiene los marcadores y la
  // tolerancia del clic del mismo tamaño visual a cualquier zoom.
  const porPixel = vista.ancho / anchoPantalla;

  // Las asas de un vano: lo que se arrastra se ve al instante y se manda al soltar.
  //  · centro: el vano se pega al muro (puede pasar de un tramo a otro);
  //  · extremo: el otro extremo queda fijo y el centro se corre con el ancho.
  const [arrastreVano, setArrastreVano] = useState<{
    id: string;
    modo: 'mover' | 'ini' | 'fin';
    /** Mover: dónde queda (plano) y hacia dónde corre el muro ahí. Extremos: corrimiento del centro y ancho nuevo. */
    x: number;
    y: number;
    angulo: number;
    distancia: number;
    corrimiento: number;
    ancho: number;
  } | null>(null);
  function lineaDelVano(trazoId: string | undefined): Punto[] | null {
    const t = trazoId === undefined ? undefined : trazos.find((x) => x.id === trazoId);
    const coords = (t?.geometry as { coordinates?: unknown } | undefined)?.coordinates;
    if (!t || !Array.isArray(coords)) return null;
    const anillo = String(t.geometry.type) === 'Polygon' ? (coords[0] as number[][]) : (coords as number[][]);
    return Array.isArray(anillo) ? anillo.map((c) => [c[0], c[1]] as Punto) : null;
  }
  function empezarArrastreVano(e: React.PointerEvent, v: VanoVisible, modo: 'mover' | 'ini' | 'fin') {
    if (e.button !== 0) return;
    e.stopPropagation();
    e.preventDefault();
    const rad = (v.angulo * Math.PI) / 180;
    const [ux, uy] = [Math.cos(rad), Math.sin(rad)];
    const linea = lineaDelVano(v.trazoId);
    const minimo = 4 * porPixel;
    const origen = aPlano(e.clientX, e.clientY);
    let ultimo: NonNullable<typeof arrastreVano> | null = null;
    const alMover = (ev: PointerEvent) => {
      const q = aPlano(ev.clientX, ev.clientY);
      if (modo === 'mover') {
        const sobre = linea ? proyectarEnPolilinea(q, linea) : null;
        if (!sobre || !linea) return;
        const dir = direccionDeLaLinea(linea, sobre.distancia);
        ultimo = {
          id: v.id,
          modo,
          x: sobre.punto[0],
          y: sobre.punto[1],
          angulo: (Math.atan2(dir[1], dir[0]) * 180) / Math.PI,
          distancia: sobre.distancia,
          corrimiento: 0,
          ancho: v.anchoPlano,
        };
      } else {
        const signo = modo === 'ini' ? -1 : 1;
        // Delta desde donde se agarró el asa: el ancho no salta aunque el asa esté corrida hacia afuera.
        const along = v.anchoPlano + signo * ((q[0] - origen[0]) * ux + (q[1] - origen[1]) * uy);
        const ancho = Math.max(minimo, along);
        const corrimiento = signo * (ancho - v.anchoPlano) / 2;
        ultimo = { id: v.id, modo, x: v.x, y: v.y, angulo: v.angulo, distancia: 0, corrimiento, ancho };
      }
      setArrastreVano(ultimo);
    };
    const alSoltar = () => {
      window.removeEventListener('pointermove', alMover);
      window.removeEventListener('pointerup', alSoltar);
      setArrastreVano(null);
      const u = ultimo;
      if (!u) return;
      if (u.modo === 'mover') {
        if (Math.hypot(u.x - v.x, u.y - v.y) > 1e-9) onAjustarVano?.(v.id, { distanciaPlano: u.distancia });
      } else if (Math.abs(u.ancho - v.anchoPlano) > 1e-9) {
        onAjustarVano?.(v.id, { anchoPlano: u.ancho, corrimientoPlano: u.corrimiento });
      }
    };
    window.addEventListener('pointermove', alMover);
    window.addEventListener('pointerup', alSoltar);
  }

  // Un castillo se arrastra a lo largo de su muro con el mismo mecanismo de los vanos: se ve en su lugar nuevo, dice a cuánto queda del anterior y del siguiente, y Esc lo suelta donde estaba.
  const [arrastreCastillo, setArrastreCastillo] = useState<{ id: string; x: number; y: number; distancia: number } | null>(null);
  function empezarArrastreCastillo(e: React.PointerEvent, c: CastilloVisible) {
    if (e.button !== 0) return;
    if (pasaAlPlano(e, castilloElegidoId === c.id)) {
      toqueEnCastillo.current = { dedo: e.pointerId, id: c.id };
      return;
    }
    e.stopPropagation();
    e.preventDefault();
    const dedo = apartarElDedo(e);
    onElegirCastillo?.(c.id);
    const linea = lineaDelVano(c.trazoId);
    if (!linea) return;
    const origen = aPlano(e.clientX, e.clientY);
    const umbral = 4 * porPixel;
    let ultimo: { id: string; x: number; y: number; distancia: number } | null = null;
    let cancelado = false;
    const alMover = (ev: PointerEvent) => {
      if (dedo.esOtro(ev)) return;
      const q = aPlano(ev.clientX, ev.clientY);
      if (ultimo === null && Math.hypot(q[0] - origen[0], q[1] - origen[1]) < umbral) return;
      const sobre = proyectarEnPolilinea(q, linea);
      if (!sobre) return;
      ultimo = { id: c.id, x: sobre.punto[0], y: sobre.punto[1], distancia: sobre.distancia };
      setArrastreCastillo(ultimo);
    };
    const alTeclear = (ev: KeyboardEvent) => {
      if (ev.key !== 'Escape') return;
      cancelado = true;
      alSoltar();
    };
    const cancelar = () => {
      cancelado = true;
      alSoltar();
    };
    const alSoltar = (ev?: PointerEvent) => {
      if (ev && dedo.esOtro(ev)) return;
      dedo.dejar();
      window.removeEventListener('pointermove', alMover);
      window.removeEventListener('pointerup', alSoltar);
      window.removeEventListener('keydown', alTeclear);
      setArrastreCastillo(null);
      const u = ultimo;
      if (!u || cancelado) return;
      if (Math.abs(u.distancia - c.distanciaPlano) > 1e-9) onMoverCastillo?.(c.id, { trazoId: c.trazoId, distanciaPlano: u.distancia });
    };
    window.addEventListener('pointermove', alMover);
    window.addEventListener('pointerup', alSoltar);
    window.addEventListener('keydown', alTeclear);
    dedo.alSumarseOtro(cancelar);
  }

  // Con el dedo, lo que no está elegido no se agarra: el gesto es del plano (desplaza o pellizca) y un toque corto lo elige. Lo elegido sí se arrastra,
  // y un segundo dedo antes de soltar cancela sin moverlo y sigue el pellizco. Con ratón y con lápiz no cambia nada.
  const toqueEnCastillo = useRef<{ dedo: number; id: string } | null>(null);
  const pasaAlPlano = (e: React.PointerEvent, elegido: boolean) => e.pointerType === 'touch' && (!elegido || punteros.current.size > 0);
  function apartarElDedo(e: React.PointerEvent) {
    const { pointerId, pointerType, clientX, clientY } = e;
    const tactil = pointerType === 'touch';
    // El plano tiene que saber de este dedo para pellizcar con el segundo.
    if (tactil) punteros.current.set(pointerId, { x: clientX, y: clientY });
    let quitar = () => {};
    return {
      esOtro: (ev: PointerEvent) => tactil && ev.pointerId !== pointerId,
      alSumarseOtro(cancelar: () => void) {
        if (!tactil) return;
        const alBajar = (ev: PointerEvent) => {
          if (ev.pointerType === 'touch' && ev.pointerId !== pointerId) cancelar();
        };
        const alPerderlo = (ev: PointerEvent) => {
          if (ev.pointerId !== pointerId) return;
          punteros.current.delete(pointerId);
          cancelar();
        };
        window.addEventListener('pointerdown', alBajar, true);
        window.addEventListener('pointercancel', alPerderlo);
        quitar = () => {
          window.removeEventListener('pointerdown', alBajar, true);
          window.removeEventListener('pointercancel', alPerderlo);
        };
      },
      dejar: () => quitar(),
    };
  }

  // La marca de un artefacto se arrastra como un castillo: se ve en su lugar nuevo, se manda al soltar y Esc la deja donde estaba. Sin moverla, elige su trazo.
  const [arrastreMarca, setArrastreMarca] = useState<{ trazoId: string; dx: number; dy: number } | null>(null);
  function empezarArrastreMarca(e: React.PointerEvent, trazoId: string) {
    if (e.button !== 0 || pasaAlPlano(e, elegidosDelPlano.has(trazoId))) return;
    e.stopPropagation();
    e.preventDefault();
    const dedo = apartarElDedo(e);
    const origen = aPlano(e.clientX, e.clientY);
    const umbral = 4 * porPixel;
    const agregar = e.shiftKey || e.ctrlKey || e.metaKey;
    let ultimo: { trazoId: string; dx: number; dy: number } | null = null;
    let cancelado = false;
    const alMover = (ev: PointerEvent) => {
      if (dedo.esOtro(ev)) return;
      const q = aPlano(ev.clientX, ev.clientY);
      const dx = q[0] - origen[0];
      const dy = q[1] - origen[1];
      if (ultimo === null && Math.hypot(dx, dy) < umbral) return;
      ultimo = { trazoId, dx, dy };
      setArrastreMarca(ultimo);
    };
    const alTeclear = (ev: KeyboardEvent) => {
      if (ev.key !== 'Escape') return;
      cancelado = true;
      alSoltar();
    };
    const cancelar = () => {
      cancelado = true;
      alSoltar();
    };
    const alSoltar = (ev?: PointerEvent) => {
      if (ev && dedo.esOtro(ev)) return;
      dedo.dejar();
      window.removeEventListener('pointermove', alMover);
      window.removeEventListener('pointerup', alSoltar);
      window.removeEventListener('keydown', alTeclear);
      setArrastreMarca(null);
      if (cancelado) return;
      if (ultimo) onMoverMarca?.(trazoId, ultimo.dx, ultimo.dy);
      else onSeleccionar({ tipo: 'trazo', id: trazoId }, agregar);
    };
    window.addEventListener('pointermove', alMover);
    window.addEventListener('pointerup', alSoltar);
    window.addEventListener('keydown', alTeclear);
    dedo.alSumarseOtro(cancelar);
  }

  // El dibujo del plano. La escena se rehace al cambiar los datos, la escala de la vista o lo elegido; no al moverla ni al mover el cursor.
  // Mientras quien traza acerca o aleja, se queda como estaba (crece y encoge con el plano) y se rehace al detenerse.
  const [escalaAsentada, setEscalaAsentada] = useState(porPixel);
  useEffect(() => {
    if (!vistaTocada.current) {
      setEscalaAsentada(porPixel);
      return;
    }
    const reloj = window.setTimeout(() => setEscalaAsentada(porPixel), ESPERA_DEL_DIBUJO_MS);
    return () => window.clearTimeout(reloj);
  }, [porPixel]);
  const escalaDeLaCapa = vistaTocada.current ? escalaAsentada : porPixel;
  const radio = 5 * porPixel;
  const capaDeTrazos = useMemo(
    () => trazos.map((t) => {
        const elegido = (seleccion?.tipo === 'trazo' && t.id === seleccion.id) || (seleccionados?.has(t.id) ?? false);
        const clase = [
          'visor__trazo',
          elegido && 'is-selected',
          t.porRevisar && 'is-por-revisar',
          t.aprobado && 'is-aprobado',
          t.resaltado && 'is-medicion',
          t.lineaPrincipal && `is-linea-principal is-linea-${t.lineaPrincipal}`,
          dibujo?.dibujados.has(t.id) && 'is-dibujado',
          // Una línea abierta no se rellena: con 3 o más puntos SVG la cerraría y pintaría un triángulo.
          ['LineString', 'MultiLineString'].includes(String(t.geometry.type)) && 'is-linea',
        ]
          .filter(Boolean)
          .join(' ');
        return (
          <g key={t.id} className={clase} data-trazo-id={t.id} style={t.color ? { ['--c-trazo' as string]: t.color } : undefined}>
            {t.banda && t.banda.length > 2 && (
              <polygon
                className="visor__banda"
                points={t.banda.map((q) => `${q[0]},${q[1]}`).join(' ')}
                vectorEffect="non-scaling-stroke"
              />
            )}
            <path d={rutaSvg(t.geometry)} vectorEffect="non-scaling-stroke" />
            {marcadoresDe(t.geometry).map((m, i) => (
              <circle key={i} cx={m[0]} cy={m[1]} r={radio} />
            ))}
          </g>
        );
      }),
    [trazos, seleccion, seleccionados, radio, dibujo?.dibujados],
  );
  const idDeTramas = `trama-${useId().replace(/[^a-zA-Z0-9]/g, '')}`;
  const estados = useMemo(
    () => new Map(trazos.map((t) => [t.id, { porRevisar: t.porRevisar, aprobado: t.aprobado, ...(t.color && (t.resaltado || t.conColor) ? { color: t.color } : {}) }])),
    [trazos],
  );
  const elegidosDelPlano = useMemo(
    () => new Set([...(seleccionados ?? []), ...(seleccion?.tipo === 'trazo' ? [seleccion.id] : [])]),
    [seleccion, seleccionados],
  );
  // Las píldoras de las losas ocupan su esquina: ningún rótulo del plano cae encima. Como texto, para no rehacer la escena si no cambian.
  const esquinas = JSON.stringify(
    etiquetas.filter((e) => e.esquina).map((e) => [e.esquina, tamanoDeRotulo(e).ancho, tamanoDeRotulo(e).alto, e.deTrazo]),
  );
  const pildorasDeLaCapa = useMemo(
    () => (JSON.parse(esquinas) as [Punto[], number, number, string?][]).map(([anillo, ancho, alto, trazoId]) => ({ anillo, ancho, alto, trazoId })),
    [esquinas],
  );
  /** Las que tienen esquina, en el orden en que se le pidieron a la escena. */
  const conEsquina = etiquetas.filter((e) => e.esquina);
  const circuitoAbierto = useCircuitoAbierto((s) => s.numero);
  const escena = useMemo(
    () =>
      // Antes del encuadre no se arma: se rehacería entera en cuanto la vista llega a su lugar.
      dibujo && encuadrado && escalaDeLaCapa > 0
        ? armarEscena(dibujo, {
            porPixel: escalaDeLaCapa, vista: T, idDeTramas, trazos: estados, elegidos: elegidosDelPlano, vanos, vanoElegidoId, castillos: castillosDibujados ?? castillos, castilloElegidoId, pildoras: pildorasDeLaCapa, ocultas, circuitoAbierto,
          })
        : null,
    [dibujo, encuadrado, escalaDeLaCapa, T, idDeTramas, estados, elegidosDelPlano, vanos, vanoElegidoId, castillos, castillosDibujados, castilloElegidoId, pildorasDeLaCapa, ocultas, circuitoAbierto],
  );
  // Lo que se arrastra se redibuja solo, sin rehacer la escena.
  const arrastrado = arrastreVano?.id ?? arrastreCastillo?.id ?? arrastreMarca?.trazoId ?? null;
  const arrastreDeLaCapa =
    // Sin arrastre no hay nada que cambiar: así la capa no se vuelve a pintar al mover el cursor.
    escena === null || dibujo === null || arrastrado === null
      ? null
      : {
          id: arrastrado,
          pieza: (p: { readonly clave: string; readonly nodo: Parameters<typeof grupo>[1][number] }) => {
            if (arrastreVano && p.clave.startsWith('vano-')) {
              const v = vanos.find((x) => x.id === arrastreVano.id);
              if (!v) return p.nodo;
              const rad = (v.angulo * Math.PI) / 180;
              const movido =
                arrastreVano.modo === 'mover'
                  ? { ...v, x: arrastreVano.x, y: arrastreVano.y, angulo: arrastreVano.angulo }
                  : { ...v, x: v.x + arrastreVano.corrimiento * Math.cos(rad), y: v.y + arrastreVano.corrimiento * Math.sin(rad), anchoPlano: arrastreVano.ancho };
              return figuraDeVano(movido, dibujo, escalaDeLaCapa, dibujo.muros.find((m) => m.id === v.trazoId)?.corrimiento ?? 0, true);
            }
            if (arrastreCastillo && p.clave.startsWith('castillo-')) {
              const c = castillos.find((x) => x.id === arrastreCastillo.id);
              return c ? figuraDeCastillo({ ...c, x: arrastreCastillo.x, y: arrastreCastillo.y }, escalaDeLaCapa) : p.nodo;
            }
            return arrastreMarca ? grupo({ transform: `translate(${arrastreMarca.dx / escalaDeLaCapa} ${arrastreMarca.dy / escalaDeLaCapa})` }, [p.nodo]) : p.nodo;
          },
        };

  function alPresionar(e: React.PointerEvent<SVGSVGElement>) {
    if (e.button > 2) return;
    // Quien ya pulsó en el plano está trabajando sobre esta vista: guardar su primer trazo no la reencuadra (acercaba a ese
    // único punto, con dos castillos puestos uno tras otro el segundo clic caía en otra escala y el primero quedaba fuera de la vista).
    vistaTocada.current = true;
    e.currentTarget.setPointerCapture?.(e.pointerId);
    punteros.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (punteros.current.size === 2) {
      // El segundo dedo convierte el gesto en pellizco: lo que había empezado ya no es un clic.
      const [a, b] = [...punteros.current.values()] as [{ x: number; y: number }, { x: number; y: number }];
      const m0 = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      pinza.current = {
        d0: Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)),
        v0: vista,
        p0: aVista(m0.x, m0.y),
        m0,
      };
      if (gesto.current) gesto.current.movido = true;
      return;
    }
    gesto.current = {
      pantallaX: e.clientX,
      pantallaY: e.clientY,
      vista,
      movido: false,
      soloMueve: e.button !== 0,
    };
  }

  function alMover(e: React.PointerEvent<SVGSVGElement>) {
    if (punteros.current.has(e.pointerId)) {
      punteros.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    }
    const pz = pinza.current;
    if (pz && punteros.current.size >= 2) {
      const [a, b] = [...punteros.current.values()] as [{ x: number; y: number }, { x: number; y: number }];
      const d = Math.max(1, Math.hypot(a.x - b.x, a.y - b.y));
      const m = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      vistaTocada.current = true;
      // Separar los dedos acerca (la vista se hace más chica); el punto que estaba bajo los
      // dedos al empezar sigue bajo ellos aunque se muevan.
      const acercada = zoomEn(pz.v0, pz.d0 / d, pz.p0);
      const k = acercada.ancho / anchoPantalla;
      setVista(desplazar(acercada, (m.x - pz.m0.x) * k, (m.y - pz.m0.y) * k));
      return;
    }
    const g = gesto.current;
    if (!g) {
      // Una sola actualización por cuadro: el cursor manda decenas de eventos por segundo.
      const x = e.clientX;
      const y = e.clientY;
      if (cuadro.current === null) {
        cuadro.current = requestAnimationFrame(() => {
          cuadro.current = null;
          const bruto = aPlano(x, y);
          const asistido = asistir?.(bruto, porPixel);
          setReferencia(asistido?.referencia ?? null);
          onMover?.(asistido ? asistido.punto : bruto);
          onCoordenadas?.(bruto);
        });
      }
      return;
    }
    const dx = e.clientX - g.pantallaX;
    const dy = e.clientY - g.pantallaY;
    if (!g.movido && Math.hypot(dx, dy) < UMBRAL_ARRASTRE) return;
    g.movido = true;
    // Con Seleccionar, el arrastre del botón izquierdo (ratón o lápiz) dibuja una ventana; el plano se mueve con el
    // botón derecho o el del medio, con la herramienta Mano o con un dedo.
    if (onSeleccionarVarios && herramienta === 'seleccionar' && !g.soloMueve && e.pointerType !== 'touch') {
      g.ventana = true;
      const a = aVista(g.pantallaX, g.pantallaY);
      const b = aVista(e.clientX, e.clientY);
      setVentana({ x0: a[0], y0: a[1], x1: b[0], y1: b[1], abajo: e.clientY > g.pantallaY });
      return;
    }
    vistaTocada.current = true;
    const escala = g.vista.ancho / anchoPantalla;
    setVista(desplazar(g.vista, dx * escala, dy * escala));
  }

  function alSoltarPuntero(e: React.PointerEvent<SVGSVGElement>) {
    punteros.current.delete(e.pointerId);
    if (pinza.current) {
      if (punteros.current.size < 2) pinza.current = null;
      gesto.current = null; // el dedo que queda no pone un vértice al levantarse
      return true;
    }
    return false;
  }

  function alSoltar(e: React.PointerEvent<SVGSVGElement>) {
    if (alSoltarPuntero(e)) return;
    const g = gesto.current;
    gesto.current = null;
    const castillo = toqueEnCastillo.current;
    toqueEnCastillo.current = null;
    if (g && !g.movido && !g.soloMueve && castillo?.dedo === e.pointerId) {
      onElegirCastillo?.(castillo.id);
      return;
    }
    if (g && !g.movido && g.soloMueve && e.button === 2 && onMenuVano) {
      // Un vano bajo el cursor tiene su propio menú (hoja, mover, quitar).
      const q = aPlano(e.clientX, e.clientY);
      const sobreVano = [...vanos].reverse().find((v) => {
        const rad = (v.angulo * Math.PI) / 180;
        const dx = q[0] - v.x;
        const dy = q[1] - v.y;
        const along = dx * Math.cos(rad) + dy * Math.sin(rad);
        const across = -dx * Math.sin(rad) + dy * Math.cos(rad);
        const tol = TOLERANCIA_PX * porPixel;
        return Math.abs(along) <= v.anchoPlano / 2 + tol && Math.abs(across) <= Math.max(10 * porPixel, v.grosorPlano ?? 0) / 2 + tol;
      });
      if (sobreVano) {
        onMenuVano(sobreVano.id, e.clientX, e.clientY);
        return;
      }
    }
    if (g && !g.movido && g.soloMueve && e.button === 2 && herramienta === 'zoom') {
      // Con Zoom el clic derecho aleja (el izquierdo acerca).
      vistaTocada.current = true;
      setVista((v) => zoomEn(v, 1.5, T.aplicar(aPlano(e.clientX, e.clientY))));
      return;
    }
    if (g && !g.movido && g.soloMueve && e.button === 2 && onMenu) {
      const donde = aPlano(e.clientX, e.clientY);
      const sobre = piezaDibujadaEn(donde, TOLERANCIA_PX * porPixel) ?? trazoEnPunto(trazos, donde, TOLERANCIA_PX * porPixel);
      onMenu(sobre, e.clientX, e.clientY);
      return;
    }
    if (g?.ventana && onSeleccionarVarios) {
      const a = aVista(g.pantallaX, g.pantallaY);
      const b = aVista(e.clientX, e.clientY);
      const caja = { minX: Math.min(a[0], b[0]), minY: Math.min(a[1], b[1]), maxX: Math.max(a[0], b[0]), maxY: Math.max(a[1], b[1]) };
      // Los puntos de cada trazo, en coordenadas de vista (con el giro y el espejo aplicados).
      const candidatos: TrazoParaVentana[] = trazos.flatMap((t) =>
        partesDe(t.geometry)
          .filter((parte) => !parte.hueco)
          .map((parte) => ({ id: t.id, puntos: parte.puntos.map((q) => T.aplicar(q)), cerrada: parte.tipo === 'anillo' })),
      );
      const ids = [...new Set(trazosEnVentana(candidatos, caja, e.clientY > g.pantallaY))];
      setVentana(null);
      onSeleccionarVarios(ids, e.shiftKey || e.ctrlKey || e.metaKey);
      return;
    }
    if (!g || g.movido || g.soloMueve) return;
    const bruto = aPlano(e.clientX, e.clientY);
    const p = asistir && !['seleccionar', 'borrar', 'mano', 'zoom'].includes(herramienta) ? asistir(bruto, porPixel).punto : bruto;
    if (herramienta === 'mano') return;
    if (herramienta === 'zoom') {
      vistaTocada.current = true;
      const factor = e.shiftKey || e.altKey ? 1.5 : 1 / 1.5;
      setVista((v) => zoomEn(v, factor, T.aplicar(p)));
      return;
    }
    if (herramienta === 'seleccionar' || herramienta === 'borrar') {
      const tolerancia = TOLERANCIA_PX * porPixel;
      // Una nota es un punto diminuto sobre trazos que suelen ser polígonos
      // grandes: si se probara el trazo primero, dentro de un polígono siempre
      // ganaría el trazo y la nota nunca se podría elegir.
      if (onSoltarVano) {
        onSoltarVano(p);
        return;
      }
      if (herramienta === 'seleccionar') onElegirVano?.(null);
      const nota = notaEnPunto(notas, p, tolerancia);
      const trazo = nota === null ? (piezaDibujadaEn(p, tolerancia) ?? trazoEnPunto(trazos, p, tolerancia)) : null;
      onSeleccionar(
        nota !== null
          ? { tipo: 'nota', id: nota }
          : trazo !== null
            ? { tipo: 'trazo', id: trazo }
            : null,
        herramienta === 'seleccionar' && (e.shiftKey || e.ctrlKey || e.metaKey),
      );
    } else {
      onPunto(p, TOLERANCIA_PX * 1.75 * porPixel);
    }
  }

  /** La pieza del dibujo en ese punto: el punto de un artefacto a la mano o, si no, la huella de un mueble. */
  function piezaDibujadaEn(p: Punto, tolerancia: number): string | null {
    if (!escena) return null;
    const puntos = etiquetas.flatMap((x) => (x.tipo === 'artefacto' && x.estado === undefined && x.trazoId !== undefined ? [{ trazoId: x.trazoId, punto: x.punto }] : []));
    return piezaEnPunto(p, puntos, escena.huellas, tolerancia);
  }

  // La rueda acerca o aleja con el cursor como centro. Se registra a mano, no con `onWheel` de
  // React: React la registra como pasiva y entonces `preventDefault` no frena el desplazamiento
  // de la página, que es lo que haría saltar el plano al hacer zoom.
  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    function alRodar(e: WheelEvent) {
      e.preventDefault();
      vistaTocada.current = true;
      // El zoom sigue a lo que se rueda, no a cuántos eventos llegan: una muesca del ratón
      // (deltaY ≈ 100) acerca o aleja ~6 %, y un trackpad, que manda muchos eventos chicos,
      // se siente continuo. El pellizco del trackpad llega como Ctrl + rueda, con deltas más
      // chicos todavía, y se amplifica.
      const pixeles = e.deltaMode === 1 ? e.deltaY * 33 : e.deltaMode === 2 ? e.deltaY * 400 : e.deltaY;
      const sensibilidad = e.ctrlKey ? SENSIBILIDAD_PELLIZCO : SENSIBILIDAD_RUEDA;
      const factor = Math.exp(Math.max(-MAXIMO_POR_EVENTO, Math.min(MAXIMO_POR_EVENTO, pixeles)) * sensibilidad);
      setVista((v) => zoomEn(v, factor, aVista(e.clientX, e.clientY)));
    }
    el.addEventListener('wheel', alRodar, { passive: false });
    return () => el.removeEventListener('wheel', alRodar);
  }, [aVista]);

  const cursor =
    herramienta === 'seleccionar'
      ? 'default' // la flecha: seleccionar no es arrastrar el plano
      : herramienta === 'mano'
        ? 'grab'
      : herramienta === 'zoom'
        ? 'zoom-in'
        : herramienta === 'borrar'
          ? 'pointer'
          : 'crosshair'; // el resto captura un punto con el clic (incluida la nota)
  const px = porPixel;
  // Los rótulos de castillos cercanos se escalonan para no encimarse (una letra de 10 px mide unos 6 px de ancho).
  const renglonesDeRotulo = renglonesDeRotulos(
    castillos.map((c) => ({ id: c.id, x: c.x, y: c.y, letras: c.tipo.length + (c.ajuste ? 3 + c.ajuste.length : 0) })),
    6 * px,
    12 * px,
  );

  return (
    <svg
      ref={svg}
      className="visor"
      data-herramienta={herramienta}
      data-encuadre={encuadrado ? 'listo' : 'pendiente'}
      viewBox={`${vista.x} ${vista.y} ${vista.ancho} ${vista.alto}`}
      preserveAspectRatio="xMidYMid meet"
      role="img"
      aria-label="Plano con sus trazos"
      onPointerDown={alPresionar}
      onPointerMove={alMover}
      onPointerUp={alSoltar}
      onPointerCancel={(e) => {
        alSoltarPuntero(e);
        gesto.current = null;
        setVentana(null);
      }}
      onPointerLeave={() => {
        setReferencia(null);
        onMover?.(null);
        onCoordenadas?.(null);
      }}
      onContextMenu={(e) => e.preventDefault()}
      style={{ cursor }}
    >
      <g transform={T.svg} data-testid="plano-girado" data-rotacion={rotacionGrados} data-volteo={`${volteoH ? 'h' : ''}${volteoV ? 'v' : ''}`}>
      {fondoUrl && imagen && !fondoRoto && (
        <>
          <rect className="visor__papel" x={0} y={0} width={imagen.ancho} height={imagen.alto} />
          {/* En un grupo: la base y el detalle se atenúan e invierten juntos, sin verse más oscuros donde se enciman. */}
          <g className={escena && escena.piezas.length > 0 ? 'visor__hoja visor__hoja--atenuada' : 'visor__hoja'}>
            <image href={fondoUrl} x={0} y={0} width={imagen.ancho} height={imagen.alto} preserveAspectRatio={hojaPdf ? 'none' : undefined} />
            {hojaPdf && <DetalleNitido key={fondoUrl} hoja={hojaPdf} vista={vista} T={T} lienzo={svg} ocupado={() => gesto.current?.movido === true || pinza.current !== null} />}
          </g>
        </>
      )}

      {empalme.length > 0 && (
        <g
          className="visor__empalme"
          transform={`translate(${empalmeDesfase[0]} ${empalmeDesfase[1]})`}
          data-testid="empalme"
          style={{ opacity: empalmeOpacidad }}
        >
          {empalme.map((f) => (
            <g
              key={f.id}
              className={f.id === empalmeElegidoId ? 'visor__fantasma is-elegido' : 'visor__fantasma'}
              data-fantasma-id={f.id}
              onPointerDown={(e) => {
                // El visor captura el puntero al presionar y el clic ya no llega al fantasma: se elige aquí.
                if (herramienta !== 'seleccionar' || e.button !== 0) return;
                e.stopPropagation();
                onElegirFantasma?.(f.id === empalmeElegidoId ? null : f.id);
              }}
            >
              <path className="visor__fantasma-zona" d={rutaSvg(f.geometry)} vectorEffect="non-scaling-stroke" />
              <path d={rutaSvg(f.geometry)} vectorEffect="non-scaling-stroke" />
              {marcadoresDe(f.geometry).map((m, i) => (
                <circle key={i} cx={m[0]} cy={m[1]} r={radio} />
              ))}
            </g>
          ))}
        </g>
      )}

      {propuestas.map((pr) => (
        <g
          key={pr.id}
          className={pr.elegida ? 'visor__propuesta' : 'visor__propuesta is-descartada'}
          data-propuesta-id={pr.id}
          onPointerDown={(ev) => {
            if (ev.button !== 0 || herramienta !== 'seleccionar') return;
            ev.stopPropagation();
            onAlternarPropuesta?.(pr.id);
          }}
        >
          <path className="visor__propuesta-zona" d={rutaSvg(pr.geometry)} vectorEffect="non-scaling-stroke" />
          <path d={rutaSvg(pr.geometry)} vectorEffect="non-scaling-stroke" />
          {marcadoresDe(pr.geometry).map((m, i) => (
            <circle key={i} cx={m[0]} cy={m[1]} r={radio * 1.2} />
          ))}
        </g>
      ))}

      {enlaces.map((e) => (
        <g
          key={e.id}
          className="visor__enlace"
          data-enlace-id={e.id}
          onPointerDown={(ev) => {
            // Un clic en la zona salta a la otra hoja (Seleccionar) o la quita (Borrar).
            if (ev.button !== 0 || (herramienta !== 'seleccionar' && herramienta !== 'borrar')) return;
            ev.stopPropagation();
            onUsarEnlace?.(e, herramienta === 'borrar' ? 'quitar' : 'abrir');
          }}
        >
          <title>{e.etiqueta}</title>
          <rect x={e.x} y={e.y} width={e.ancho} height={e.alto} vectorEffect="non-scaling-stroke" />
          <text x={e.x + 4 * px} y={e.y + 14 * px} fontSize={12 * px} transform={T.contragiro(e.x + 4 * px, e.y + 14 * px)}>
            {e.etiqueta} ↗
          </text>
        </g>
      ))}

      {capaDeTrazos}

      {escena && dibujo && <CapaDeDibujo escena={escena} porPixel={escalaDeLaCapa} vista={T} idDeTramas={idDeTramas} arrastre={arrastreDeLaCapa} />}

      {/* La huella de cada mueble dibujado, para elegirlo y arrastrarlo donde se ve. Debajo de todo lo demás que se toca: las salidas quedan encima. */}
      {escena && onMoverMarca && herramienta === 'seleccionar' && (
        <g>
          {zonasDeMueble(etiquetas, escena.huellas).map(({ trazoId, huella }) => {
            const [dx, dy] = arrastreMarca?.trazoId === trazoId ? [arrastreMarca.dx, arrastreMarca.dy] : [0, 0];
            return (
              <polygon
                key={trazoId}
                className="visor__mueble-zona"
                data-testid="zona-de-mueble"
                data-zona-de={trazoId}
                points={huella.map((q) => `${q[0] + dx},${q[1] + dy}`).join(' ')}
                onPointerDown={(ev) => empezarArrastreMarca(ev, trazoId)}
              />
            );
          })}
        </g>
      )}

      {caraMarcada && caraMarcada.length > 1 && (
        <polyline
          className="visor__cara-marcada"
          data-testid="cara-marcada"
          points={caraMarcada.map((p) => `${p[0]},${p[1]}`).join(' ')}
          vectorEffect="non-scaling-stroke"
        />
      )}

      <g className="visor__vanos" data-testid="vanos">
        {vanos.map((v) => {
          const alto = Math.max(10 * px, v.grosorPlano ?? 0);
          // Con el ancla transversal el vano se corre hacia la cara donde cayó el clic (el eje local y sigue al muro).
          const direccion = Math.cos((v.angulo * Math.PI) / 180);
          const haciaDerecha = direccion > 1e-9 || (Math.abs(direccion) <= 1e-9 && Math.sin((v.angulo * Math.PI) / 180) > 0);
          const corrimiento = (v.ladoMuro ?? 0) * ((v.grosorPlano ?? 0) / 2) * (haciaDerecha ? 1 : -1);
          const elegido = vanoElegidoId === v.id;
          const enArrastre = arrastreVano?.id === v.id ? arrastreVano : null;
          // Mientras se arrastra, el vano ya se ve en su lugar nuevo (pegado al muro) o con el ancho nuevo.
          const moviendo = enArrastre?.modo === 'mover' ? enArrastre : null;
          const posX = moviendo ? moviendo.x : v.x;
          const posY = moviendo ? moviendo.y : v.y;
          const anguloV = moviendo ? moviendo.angulo : v.angulo;
          const desvio = enArrastre && enArrastre.modo !== 'mover' ? enArrastre.corrimiento : 0;
          const ancho = enArrastre && enArrastre.modo !== 'mover' ? enArrastre.ancho : v.anchoPlano;
          return (
            <g
              key={v.id}
              data-vano-id={v.id}
              data-tipo={v.tipo}
              className={['visor__vano-grupo', elegido && 'is-elegido', escena?.vanosDibujados.has(v.id) && 'is-dibujado'].filter(Boolean).join(' ')}
              onPointerDown={(e) => {
                if (e.button !== 0) return;
                if (herramienta === 'borrar') {
                  e.stopPropagation();
                  onBorrarVano?.(v.id);
                  return;
                }
                if (herramienta !== 'seleccionar') return;
                e.stopPropagation();
                onElegirVano?.(v.id);
              }}
            >
              <g transform={`translate(${posX} ${posY}) rotate(${anguloV}) translate(${desvio} ${corrimiento})`}>
                <rect className="visor__vano-zona" x={-ancho / 2} y={-alto / 2} width={ancho} height={alto} />
                <rect
                  className={v.tipo === 'ventana' || v.tipo === 'ventanal' ? 'visor__vano visor__vano--ventana' : v.tipo === 'castillo' ? 'visor__vano visor__vano--castillo' : 'visor__vano'}
                  x={-ancho / 2}
                  y={-alto / 2}
                  width={ancho}
                  height={alto}
                  vectorEffect="non-scaling-stroke"
                />
                {v.tipo === 'puerta' && (v.aperturaGrados ?? 90) > 0 && (() => {
                  // La hoja: del eje de las bisagras gira `apertura` hacia el lado en que abre, con el arco que barre.
                  const w = ancho;
                  const sentido = (v.bisagra ?? 1) === 1 ? 1 : -1;
                  const lado = (v.ladoHoja ?? 1) === 1 ? 1 : -1;
                  const rad = ((v.aperturaGrados ?? 90) * Math.PI) / 180;
                  const bx = -sentido * (w / 2);
                  const fx = bx + sentido * w * Math.cos(rad);
                  const fy = lado * w * Math.sin(rad);
                  const cerrada = bx + sentido * w;
                  const barrido = sentido * lado > 0 ? 1 : 0;
                  return (
                    <g data-hoja={v.id} fill="none">
                      <line className="visor__vano" x1={bx} y1={0} x2={fx} y2={fy} vectorEffect="non-scaling-stroke" />
                      <path className="visor__vano" d={`M ${cerrada} 0 A ${w} ${w} 0 0 ${barrido} ${fx} ${fy}`} vectorEffect="non-scaling-stroke" strokeDasharray="3 3" />
                    </g>
                  );
                })()}
                {elegido && herramienta === 'seleccionar' && (
                  <g className="visor__asas">
                    <circle className="visor__asa" data-asa="ini" cx={-Math.max(ancho / 2, 10 * px)} cy={0} r={5 * px} vectorEffect="non-scaling-stroke" onPointerDown={(e) => empezarArrastreVano(e, v, 'ini')} />
                    <circle className="visor__asa" data-asa="fin" cx={Math.max(ancho / 2, 10 * px)} cy={0} r={5 * px} vectorEffect="non-scaling-stroke" onPointerDown={(e) => empezarArrastreVano(e, v, 'fin')} />
                    <circle className="visor__asa visor__asa--centro" data-asa="mover" cx={0} cy={0} r={3.5 * px} vectorEffect="non-scaling-stroke" onPointerDown={(e) => empezarArrastreVano(e, v, 'mover')} />
                  </g>
                )}
              </g>
              <text
                className="visor__rotulo"
                style={{ strokeWidth: 3 * px }}
                x={v.x}
                y={v.y - 9 * px}
                textAnchor="middle"
                fontSize={10 * px}
                transform={T.contragiro(v.x, v.y - 9 * px)}
              >
                {v.piezas > 1 ? `${v.piezas}× ` : ''}
                {v.clave}
              </text>
            </g>
          );
        })}
      </g>

      {castillos.length > 0 && (
        <g className="visor__castillos" data-testid="castillos-en-planta">
          {castillos.map((c) => {
            const renglon = renglonesDeRotulo.get(c.id) ?? 0;
            const enArrastre = arrastreCastillo?.id === c.id ? arrastreCastillo : null;
            const x = enArrastre ? enArrastre.x : c.x;
            const y = enArrastre ? enArrastre.y : c.y;
            const elegido = castilloElegidoId === c.id;
            const delMuro = muroDeCastillosId !== null && c.trazoId === muroDeCastillosId;
            const alto = Math.max(c.grosorPlano, 6 * px);
            const ancho = Math.max(c.anchoPlano, 3 * px);
            // A cuánto queda del castillo anterior y del siguiente de su muro (o del extremo, si no hay otro).
            let lectura: string | null = null;
            if (enArrastre) {
              const otros = castillos.filter((o) => o.trazoId === c.trazoId && o.id !== c.id).map((o) => o.distanciaPlano);
              const antes = Math.max(0, ...otros.filter((d) => d <= enArrastre.distancia));
              const despues = Math.min(c.largoPlano, ...otros.filter((d) => d > enArrastre.distancia));
              const m = (u: number) => (u * c.metrosPorUnidad).toFixed(2);
              lectura = `${m(enArrastre.distancia - antes)} m al anterior · ${m(despues - enArrastre.distancia)} m al siguiente`;
            }
            const ajuste = c.ajuste;
            return (
              <g
                key={c.id}
                data-castillo-id={c.id}
                data-tipo={c.tipo}
                data-elegido={elegido ? 'si' : 'no'}
                className={['visor__castillo', elegido && 'is-elegido', delMuro && 'is-del-muro', ajuste && 'is-ajustado', escena && 'is-dibujado'].filter(Boolean).join(' ')}
                onPointerDown={castillosInteractivos ? (e) => empezarArrastreCastillo(e, c) : undefined}
              >
                <g transform={`translate(${x} ${y}) rotate(${c.angulo})`}>
                  <rect className="visor__castillo-zona" x={-Math.max(ancho, 12 * px) / 2} y={-Math.max(alto, 12 * px) / 2} width={Math.max(ancho, 12 * px)} height={Math.max(alto, 12 * px)} />
                  <rect className="visor__castillo-pieza" x={-ancho / 2} y={-alto / 2} width={ancho} height={alto} vectorEffect="non-scaling-stroke" />
                </g>
                <text className="visor__rotulo" style={{ strokeWidth: 3 * px }} x={x} y={y - (9 + 12 * renglon) * px} textAnchor="middle" fontSize={10 * px} transform={T.contragiro(x, y - (9 + 12 * renglon) * px)}>
                  {c.tipo}
                  {ajuste ? ` · ${ajuste}` : ''}
                </text>
                {lectura && (
                  <text className="visor__rotulo visor__lectura" style={{ strokeWidth: 3 * px }} x={x} y={y + 16 * px} textAnchor="middle" fontSize={11 * px} data-testid="lectura-de-castillo" transform={T.contragiro(x, y + 16 * px)}>
                    {lectura}
                  </text>
                )}
              </g>
            );
          })}
        </g>
      )}

      {notas.map((n) => {
        const clase = [
          'visor__nota',
          seleccion?.tipo === 'nota' && n.id === seleccion.id && 'is-selected',
          n.porRevisar && 'is-por-revisar',
        ]
          .filter(Boolean)
          .join(' ');
        const r = radio * 1.6;
        const tipo = n.tipo ?? 'nota';
        if (tipo !== 'nota') {
          const cuerpo = n.destino ? flechaHacia(n.punto, n.destino, 11 * px) : null;
          return (
            <g key={n.id} className={`${clase} visor__anotacion`} data-nota-id={n.id} data-tipo={tipo}>
              <title>{n.texto || 'Flecha'}</title>
              {cuerpo && <path d={cuerpo} className="visor__flecha" />}
              {tipo !== 'flecha' && n.texto && (
                <text x={n.punto[0]} y={n.punto[1]} fontSize={13 * px} className="visor__rotulo" style={{ strokeWidth: 3 * px }} transform={T.contragiro(n.punto[0], n.punto[1])}>
                  {n.texto}
                </text>
              )}
            </g>
          );
        }
        return (
          <g key={n.id} className={clase} data-nota-id={n.id}>
            <title>{n.texto}</title>
            {/* Rombo: se distingue de los marcadores redondos de los puntos. */}
            <path
              d={`M${n.punto[0]} ${n.punto[1] - r}L${n.punto[0] + r} ${n.punto[1]}L${n.punto[0]} ${n.punto[1] + r}L${n.punto[0] - r} ${n.punto[1]}Z`}
            />
          </g>
        );
      })}

      {(huecos.length > 0 || huecoEnCurso.length > 0) && (
        <g className="visor__hueco" data-testid="huecos">
          {huecos.map((h, i) => (
            <polygon
              key={i}
              points={h.map((p) => `${p[0]},${p[1]}`).join(' ')}
              vectorEffect="non-scaling-stroke"
            />
          ))}
          {huecoEnCurso.length > 0 && (
            <polyline
              points={huecoEnCurso.map((p) => `${p[0]},${p[1]}`).join(' ')}
              vectorEffect="non-scaling-stroke"
            />
          )}
          {[...huecos.flat(), ...huecoEnCurso].map((p, i) => (
            <circle key={i} cx={p[0]} cy={p[1]} r={radio} />
          ))}
        </g>
      )}

      {bandaEnCurso.length > 2 && (
        <polygon
          className="visor__banda is-borrador"
          points={bandaEnCurso.map((q) => `${q[0]},${q[1]}`).join(' ')}
          vectorEffect="non-scaling-stroke"
        />
      )}

      {fantasma.length > 2 && (
        <polygon
          className="visor__fantasma"
          data-testid="fantasma"
          points={fantasma.map((q) => `${q[0]},${q[1]}`).join(' ')}
          vectorEffect="non-scaling-stroke"
        />
      )}

      {(guiasDeRelleno.length > 0 || bajadasDeRelleno.length > 0) && (
        <g className="visor__guias-de-relleno" data-testid="guias-de-relleno" fontSize={10 * px}>
          {guiasDeRelleno.map((g) => {
            const puntos = g.puntos.map((q) => `${q[0]},${q[1]}`).join(' ');
            if (g.tipo === 'hilo') {
              const medio = g.puntos[Math.floor(g.puntos.length / 2)]!;
              const cm = g.espesorM == null ? null : (g.espesorM * 100).toFixed(1);
              return (
                <g key={g.id} data-testid="hilo-de-nivel" data-origen={g.origen} data-espesor-cm={cm ?? undefined}>
                  <polyline className="visor__hilo-de-nivel" points={puntos} vectorEffect="non-scaling-stroke" />
                  {cm !== null && (
                    <text x={medio[0]} y={medio[1]} textAnchor="middle" className="visor__hilo-rotulo" style={{ strokeWidth: 3 * px }} transform={T.contragiro(medio[0], medio[1])}>
                      {cm} cm
                    </text>
                  )}
                </g>
              );
            }
            const fin = g.puntos[g.puntos.length - 1]!;
            const antes = g.puntos[g.puntos.length - 2]!;
            return (
              <g key={g.id} data-testid="linea-de-pendiente" data-origen={g.origen}>
                <polyline className={g.origen === 'trazada' ? 'visor__linea-de-pendiente is-trazada' : 'visor__linea-de-pendiente'} points={puntos} vectorEffect="non-scaling-stroke" />
                <path className="visor__linea-de-pendiente" d={flechaHacia(antes, fin, 10 * px)} vectorEffect="non-scaling-stroke" />
              </g>
            );
          })}
          {bajadasDeRelleno.map((b) => (
            <g key={b.id} data-testid="bajada-de-relleno" data-bajada-id={b.id}>
              <circle className="visor__bajada" cx={b.punto[0]} cy={b.punto[1]} r={8 * px} vectorEffect="non-scaling-stroke" />
              <circle className="visor__bajada-centro" cx={b.punto[0]} cy={b.punto[1]} r={3 * px} />
              {b.rotulo && (
                <text x={b.punto[0]} y={b.punto[1]} dy={-12 * px} textAnchor="middle" className="visor__bajada-rotulo" style={{ strokeWidth: 3 * px }} transform={T.contragiro(b.punto[0], b.punto[1])}>
                  {b.rotulo}
                </text>
              )}
            </g>
          ))}
        </g>
      )}

      {cotas.length > 0 && (
        <g className="visor__cotas" data-testid="cotas" fontSize={11 * px}>
          {cotas.map((c, i) => {
            const dx = c.b[0] - c.a[0];
            const dy = c.b[1] - c.a[1];
            const largo = Math.hypot(dx, dy) || 1;
            // La cota va desplazada del trazo para no taparlo: 12 px hacia la izquierda del tramo.
            const nx = (dy / largo) * 12 * px;
            const ny = (-dx / largo) * 12 * px;
            const a = [c.a[0] + nx, c.a[1] + ny];
            const b = [c.b[0] + nx, c.b[1] + ny];
            const mx = (a[0]! + b[0]!) / 2;
            const my = (a[1]! + b[1]!) / 2;
            const ang = T.anguloEnPantalla(c.a, c.b);
            const demasiadoCorta = largo < 28 * px;
            return (
              <g key={i}>
                <line x1={c.a[0]} y1={c.a[1]} x2={a[0]} y2={a[1]} vectorEffect="non-scaling-stroke" />
                <line x1={c.b[0]} y1={c.b[1]} x2={b[0]} y2={b[1]} vectorEffect="non-scaling-stroke" />
                <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} vectorEffect="non-scaling-stroke" />
                {!demasiadoCorta && (
                  <text x={mx} y={my} textAnchor="middle" dy={-3 * px} transform={T.contragiro(mx!, my!, ang)}>
                    {c.texto}
                  </text>
                )}
              </g>
            );
          })}
        </g>
      )}

      {etiquetas.length > 0 && (
        <g className="visor__etiquetas" data-testid="etiquetas" fontSize={11 * px}>
          {etiquetas.map((e, i) =>
            e.tipo === 'artefacto' ? (
              <MarcaDeArtefacto
                key={i}
                e={e}
                px={px}
                dibujado={escena !== null && e.estado === undefined && (e.eje !== undefined || (e.trazoId !== undefined && (dibujo?.dibujados.has(e.trazoId) ?? false)))}
                contragiro={T.contragiro(e.punto[0], e.punto[1])}
                aLado={vaAlLado(e.eje, T.anguloEnPantalla)}
                arrastre={arrastreMarca !== null && arrastreMarca.trazoId === e.trazoId ? arrastreMarca : null}
                onEmpezar={onMoverMarca && herramienta === 'seleccionar' && e.trazoId !== undefined && e.estado === undefined ? empezarArrastreMarca : null}
                onQuitar={onQuitarPropuesta && e.estado === 'propuesta' && e.trazoId !== undefined ? () => onQuitarPropuesta(e.trazoId!) : null}
              />
            ) : e.tipo === 'punto' ? (
              <g key={i} className="visor__vertice" data-testid="punto-numerado">
                <circle cx={e.punto[0]} cy={e.punto[1]} r={7 * px} />
                <text x={e.punto[0]} y={e.punto[1]} textAnchor="middle" dominantBaseline="central" fontSize={9 * px} transform={T.contragiro(e.punto[0], e.punto[1])}>
                  {e.texto}
                </text>
              </g>
            ) : e.titulo ? (
              e.esquina && escena?.esquinasDeLosa[conEsquina.indexOf(e)] === null ? null : (
                <RotuloDeMedida key={i} e={e} px={px} T={T} lugar={escena?.esquinasDeLosa[conEsquina.indexOf(e)] ?? LUGAR_DE_SIEMPRE} />
              )
            ) : (
              <text
                key={i}
                className={`visor__etiqueta visor__etiqueta--${e.tipo}`}
                x={e.punto[0]}
                y={e.punto[1]}
                textAnchor="middle"
                dominantBaseline="central"
                style={{ strokeWidth: 3 * px }}
                transform={T.contragiro(e.punto[0], e.punto[1])}
              >
                {e.texto}
              </text>
            ),
          )}
        </g>
      )}

      {previa && previa.puntos.length > 1 && (
        <g className="visor__previa" data-testid="previa">
          {previa.tipo === 'poligono' ? (
            <polygon points={previa.puntos.map((q) => `${q[0]},${q[1]}`).join(' ')} vectorEffect="non-scaling-stroke" />
          ) : (
            <polyline points={previa.puntos.map((q) => `${q[0]},${q[1]}`).join(' ')} vectorEffect="non-scaling-stroke" />
          )}
        </g>
      )}

      {marcas.length > 0 && (
        <g className="visor__borrador" data-testid="marcas">
          {marcas.map((p, i) => (
            <circle key={i} cx={p[0]} cy={p[1]} r={radio * (i === 0 ? 1.4 : 1)} />
          ))}
        </g>
      )}

      {referencia && (
        <g className="visor__referencia" data-testid="referencia" data-tipo={referencia.tipo}>
          {marcaDeReferencia(referencia, 7 * porPixel)}
          <text x={referencia.punto[0] + 10 * porPixel} y={referencia.punto[1] - 10 * porPixel} fontSize={11 * porPixel} style={{ strokeWidth: 3 * porPixel }} transform={T.contragiro(referencia.punto[0] + 10 * porPixel, referencia.punto[1] - 10 * porPixel)}>
            {NOMBRE_DE_REFERENCIA[referencia.tipo]}
          </text>
        </g>
      )}

      {borrador.length > 0 && (
        <g className="visor__borrador" data-testid="borrador">
          <polyline
            points={borrador.map((p) => `${p[0]},${p[1]}`).join(' ')}
            vectorEffect="non-scaling-stroke"
          />
          {borrador.map((p, i) => (
            <circle key={i} cx={p[0]} cy={p[1]} r={radio * (i === 0 ? 1.4 : 1)} />
          ))}
        </g>
      )}
      {/* La marca de «no suma», encima de todo lo del plano: con un clic dice por qué. */}
      {noSuman?.map((m) => {
        const [x, y] = [m.punto[0], m.punto[1]];
        return (
          <g key={m.id} className="visor__no-suma" data-testid="marca-no-suma" data-trazo={m.id} transform={T.contragiro(x, y)} onPointerDown={(e) => e.stopPropagation()} onClick={() => onNoSuma?.(m.texto)}>
            <title>{m.texto}</title>
            <circle cx={x - 14 * porPixel} cy={y - 14 * porPixel} r={9.5 * porPixel} />
            <path d={`M${x - 18.5 * porPixel} ${y - 14 * porPixel}h${9 * porPixel}`} />
          </g>
        );
      })}
      </g>
      {ventana && (
        <rect
          className={ventana.abajo ? 'visor__ventana' : 'visor__ventana visor__ventana--toca'}
          data-testid="ventana-de-seleccion"
          x={Math.min(ventana.x0, ventana.x1)}
          y={Math.min(ventana.y0, ventana.y1)}
          width={Math.abs(ventana.x1 - ventana.x0)}
          height={Math.abs(ventana.y1 - ventana.y0)}
          vectorEffect="non-scaling-stroke"
        />
      )}
    </svg>
  );
}

/** El símbolo de cada referencia, como en un programa de dibujo: cuadro, triángulo, círculo, equis… */
function marcaDeReferencia(r: Referencia, t: number) {
  const [x, y] = r.punto;
  switch (r.tipo) {
    case 'extremo':
      return <rect x={x - t} y={y - t} width={2 * t} height={2 * t} vectorEffect="non-scaling-stroke" />;
    case 'medio':
      return <polygon points={`${x},${y - t} ${x + t},${y + t} ${x - t},${y + t}`} vectorEffect="non-scaling-stroke" />;
    case 'centro':
      return <circle cx={x} cy={y} r={t} vectorEffect="non-scaling-stroke" />;
    case 'interseccion':
      return <path d={`M${x - t} ${y - t}L${x + t} ${y + t}M${x - t} ${y + t}L${x + t} ${y - t}`} vectorEffect="non-scaling-stroke" />;
    case 'perpendicular':
      return <path d={`M${x - t} ${y + t}L${x - t} ${y - t}L${x + t} ${y - t}M${x - t} ${y}L${x} ${y}L${x} ${y - t}`} vectorEffect="non-scaling-stroke" />;
    case 'cercano':
      return <path d={`M${x - t} ${y - t}L${x + t} ${y - t}L${x - t} ${y + t}L${x + t} ${y + t}Z`} vectorEffect="non-scaling-stroke" />;
  }
}

/**
 * La etiqueta de una medida con lo que se mide: arriba, en chico, «clave y concepto · matriz · medición»; debajo,
 * la medida. Una píldora con el color de la medición a la izquierda, para leerla sin abrir nada.
 */
/** El símbolo de un artefacto puesto: un círculo de tamaño fijo en pantalla (se ve igual al alejarse), su nombre corto y la raya que dice hacia dónde apunta. */
function MarcaDeArtefacto({
  e,
  px,
  contragiro,
  aLado,
  arrastre,
  onEmpezar,
  onQuitar,
  dibujado,
}: {
  /** El dibujo del plano ya lo enseña: la marca se queda para tocarla, sin verse. */
  readonly dibujado: boolean;
  readonly aLado: boolean;
  readonly onQuitar: (() => void) | null;
  readonly e: EtiquetaDeMedida;
  readonly px: number;
  readonly contragiro: string | undefined;
  readonly arrastre: { readonly dx: number; readonly dy: number } | null;
  readonly onEmpezar: ((evento: React.PointerEvent, trazoId: string) => void) | null;
}) {
  const [x, y] = [e.punto[0] + (arrastre?.dx ?? 0), e.punto[1] + (arrastre?.dy ?? 0)];
  const movible = onEmpezar !== null && e.trazoId !== undefined;
  return (
    <g
      className={`visor__artefacto${movible || onQuitar ? ' visor__artefacto--movible' : ''}${e.estado ? ` visor__artefacto--${e.estado}` : ''}${dibujado ? ' visor__artefacto--dibujado' : ''}`}
      data-testid={e.estado === 'propuesta' ? 'marca-propuesta' : 'marca-de-artefacto'}
      onPointerDown={
        onQuitar
          ? (ev) => {
              ev.stopPropagation();
              onQuitar();
            }
          : movible
            ? (ev) => onEmpezar(ev, e.trazoId!)
            : undefined
      }
    >
      {e.giro !== undefined && <line x1={x} y1={y} x2={x + 10 * px} y2={y} transform={`rotate(${e.giro} ${x} ${y})`} vectorEffect="non-scaling-stroke" />}
      <circle cx={x} cy={y} r={5 * px} vectorEffect="non-scaling-stroke" />
      <text
        x={aLado ? x + 10 * px : x}
        y={aLado ? y : y - 13 * px}
        textAnchor={aLado ? 'start' : 'middle'}
        dominantBaseline={aLado ? 'central' : undefined}
        fontSize={11 * px}
        style={{ strokeWidth: 3 * px }}
        transform={contragiro}
      >
        {e.texto}
      </text>
    </g>
  );
}

/** Las huellas de los muebles que tienen marca, de la más grande a la más chica: la chica queda encima y es la que se toca. */
function zonasDeMueble(etiquetas: readonly EtiquetaDeMedida[], huellas: ReadonlyMap<string, readonly Punto[]>) {
  const area = (h: readonly Punto[]) => Math.abs(h.reduce((s, p, i) => s + p[0] * h[(i + 1) % h.length]![1] - h[(i + 1) % h.length]![0] * p[1], 0));
  const con = new Set(etiquetas.flatMap((e) => (e.tipo === 'artefacto' && e.estado === undefined && e.trazoId !== undefined ? [e.trazoId] : [])));
  return [...huellas]
    .filter(([trazoId]) => con.has(trazoId))
    .map(([trazoId, huella]) => ({ trazoId, huella }))
    .sort((a, b) => area(b.huella) - area(a.huella));
}

/** Lo que se espera, sin más acercamientos, antes de rehacer el dibujo del plano. */
const ESPERA_DEL_DIBUJO_MS = 140;

/** El tamaño de la píldora de una medida, en píxeles de pantalla. */
const tamanoDeRotulo = (e: EtiquetaDeMedida) => ({ ancho: Math.max((e.titulo ?? '').length * 0.92, e.texto.length * 1.25) * 6.2 + 22, alto: 33 });

function RotuloDeMedida({ e, px, T, lugar }: { readonly e: EtiquetaDeMedida; readonly px: number; readonly T: Transformacion; readonly lugar: LugarDePildora }) {
  const titulo = e.titulo ?? '';
  const tamano = tamanoDeRotulo(e);
  const ancho = tamano.ancho * px;
  const alto = tamano.alto * px;
  // La de una losa queda hacia adentro, en la esquina que le tocó; las demás, centradas en su punto.
  const caja = e.esquina ? pildoraEnEsquina(e.esquina.map((p) => T.aplicar(p)), lugar.esquina, ancho, alto, lugar.margen * px) : null;
  const punto = caja ? T.invertir([(caja.x1 + caja.x2) / 2, (caja.y1 + caja.y2) / 2]) : e.punto;
  const contragiro = T.contragiro(punto[0], punto[1], e.giro ?? 0);
  const [cx, cy] = punto;
  const x = cx - ancho / 2;
  const y = cy - alto / 2;
  return (
    <g className={e.esquina ? 'visor__rotulo-medida visor__rotulo-medida--esquina' : 'visor__rotulo-medida'} data-testid="rotulo-de-medida" transform={contragiro} style={e.color ? { ['--c-rotulo' as string]: e.color } : undefined}>
      <rect className="visor__rotulo-caja" x={x} y={y} width={ancho} height={alto} rx={7 * px} ry={7 * px} style={{ strokeWidth: 1.2 * px }} />
      <rect className="visor__rotulo-barra" x={x} y={y} width={5 * px} height={alto} rx={2.5 * px} />
      <text className="visor__rotulo-titulo" x={x + 13 * px} y={y + 12 * px} fontSize={8.6 * px}>
        {titulo}
      </text>
      <text className={`visor__rotulo-valor visor__etiqueta--${e.tipo}`} x={x + 13 * px} y={y + 26 * px} fontSize={12.5 * px}>
        {e.texto}
      </text>
    </g>
  );
}
