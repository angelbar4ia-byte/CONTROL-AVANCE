/**
 * Cuantificador — el plano, los trazos y lo que cada uno aporta a la obra
 * (cerebro MODELO.md §1b: `plano → trazo → enlace → cantidad`).
 *
 * Pantalla compartida (§5.3): los cuatro roles trazan, y RLS decide qué obras y
 * planos ve cada uno. Lo que se mide aquí **informa y no corrige**: sobre una
 * actividad, la cantidad medida se compara con `cant_base` y la diferencia es
 * candidata de desviación — nunca reemplaza el presupuesto.
 *
 * ## Todo pasa por el servidor
 *
 * El visor dibuja y captura; no calcula cantidades. La medida del trazo en
 * pantalla es una vista previa en unidades de plano. La que cuenta la calcula
 * PostGIS al guardar, y esa es la que vuelve en la tabla de estado.
 *
 * ## Teclado mientras se dibuja
 *
 * Enter cierra el trazo, Retroceso quita el último vértice, Esc lo descarta.
 * Se ignoran si el foco está en un campo de formulario o hay un cajón abierto:
 * escribir «0.5» en un factor no debe borrar vértices.
 */

import { useEspaciosDeLaObra } from './EspaciosDeLaObra';
import { PanelLeft, PanelRight, Upload } from 'lucide-react';
import { useIsMutating, useQueries } from '@tanstack/react-query';
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey,
  getListarPlanosApiV1ObrasObraIdPlanosGetQueryKey,
  getNotasDePlanoApiV1PlanosPlanoIdNotasGetQueryKey,
  getTrazosDePlanoApiV1PlanosPlanoIdTrazosGetQueryKey,
  useAgregarHuecoApiV1TrazosTrazoIdHuecosPost,
  useFijarClasificacionDeMuroApiV1TrazosTrazoIdMuroClasificacionPut,
  useQuitarHuecoApiV1TrazosTrazoIdHuecosHuecoIdDelete,
  useRegistrarTrazoApiV1PlanosPlanoIdTrazosPost,
  useTraerTrazoApiV1TrazosTrazoIdTraerPost,
  useEliminarTrazoApiV1TrazosTrazoIdDelete,
  useEliminarTrazosApiV1TrazosEliminarPost,
  useTransformarTrazosApiV1TrazosTransformarPost,
  useColocarVanoApiV1TrazosTrazoIdVanosPost,
  useVerMuroApiV1TrazosTrazoIdMuroGet,
  usePonerMatrizQueCuentaApiV1ActividadesActividadIdMatrizQueCuentaPut,
  useMatricesDeLaActividadApiV1ActividadesActividadIdMatricesGet,
  useVanosDelPlanoApiV1PlanosPlanoIdVanosGet,
  useAprobarTrazoApiV1TrazosTrazoIdAprobarPost,
  useArchivoDePlanoApiV1PlanosPlanoIdArchivoGet,
  useEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGet,
  useListarPlanosApiV1ObrasObraIdPlanosGet,
  useFijarVistaApiV1PlanosPlanoIdVistaPut,
  useNotasDePlanoApiV1PlanosPlanoIdNotasGet,
  useTrazosDePlanoApiV1PlanosPlanoIdTrazosGet,
  getMatricesDeLaActividadApiV1ActividadesActividadIdMatricesGetQueryOptions,
} from '@/api/generado/cuantificacion/cuantificacion';
import {
  getListarMedicionesApiV1PlanosPlanoIdMedicionesGetQueryKey,
  usePonerTrazoEnMedicionApiV1TrazosTrazoIdMedicionPut,
  useListarElementosApiV1ElementosGet,
  useListarMedicionesApiV1PlanosPlanoIdMedicionesGet,
} from '@/api/generado/mediciones/mediciones';
import { getDiferenciasDePartesApiV1ObrasObraIdPartesDiferenciasGetQueryKey } from '@/api/generado/partes/partes';
import type {
  FuenteTrazo,
  Artefacto,
  Juego,
  CuadrillaRespuesta,
  ElementoRespuesta,
  MedicionRespuesta,
  TrazoPeticion,
  ActividadRespuesta,
  ArchivoDePlanoRespuesta,
  EscalaRespuesta,
  NodoCuantificadoRespuesta,
  NodoPrototipoRespuesta,
  NotaPlanoDetalleRespuesta,
  PlanoDetalleRespuesta,
  PlantillaDeMuro,
  TrazoRespuesta,
  ObraRespuesta,
  TrabajoDeObraRespuesta,
  TrazosDePlanoRespuesta,
  VanoPeticion,
  FilaSinSumar,
} from '@/api/generado/modelo';
import {
  getListarEnlacesDeHojaApiV1PlanosPlanoIdEnlacesGetQueryKey,
  useEliminarEnlaceDeHojaApiV1EnlacesDeHojaEnlaceIdDelete,
  useListarEnlacesDeHojaApiV1PlanosPlanoIdEnlacesGet,
} from '@/api/generado/enlaces-de-hoja/enlaces-de-hoja';
import { useListarObrasApiV1ObrasGet } from '@/api/generado/obras/obras';
import { useTrabajosDeObraApiV1ObrasObraIdTrabajosGet } from '@/api/generado/torre/torre';
import { useListarConceptosApiV1ConceptosGet, useListarCuadrillasApiV1CuadrillasGet } from '@/api/generado/catalogos/catalogos';
import {
  useAceptarPropuestasApiV1PlanosPlanoIdPropuestasAceptarPost,
  useRechazarPropuestasApiV1PlanosPlanoIdPropuestasRechazarPost,
} from '@/api/generado/propuestas/propuestas';
import {
  useListarClustersApiV1ClustersGet,
  useListarNodosDePrototipoApiV1PrototiposPrototipoIdNodosGet,
  useListarProyectosApiV1ProyectosGet,
} from '@/api/generado/proyectos/proyectos';
import {
  useActividadesDeObraApiV1ObrasObraIdActividadesGet,
} from '@/api/generado/torre/torre';
import { queryClient } from '@/app/queryClient';
import { useSesion } from '@/app/sesion';
import { CambiarPrototipo } from '@/proyectos/CambiarPrototipo';
import { Link, useSearchParams } from 'react-router-dom';
import { fmtFecha, fmtNum } from '@/lib/formato';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { SelectorObra } from '@/lib/SelectorObra';
import { AltaNota } from './AltaNota';
import { EditorDeTrabajo } from './EditorDeTrabajo';
import { AltaDeTrabajo } from './AltaDeTrabajo';
import { cuadrillasDeLosTrabajos, type TrabajoElegido } from './PanelDeTrabajos';
import { admiteGeometria, asignacionesEfectivas, colorDeConcepto, coloresDeMediciones, idsDeRama } from './mediciones';
import { OpcionesDeContorno } from './OpcionesDeContorno';
import { OpcionesDeNota, type ClaseDeNota } from './OpcionesDeNota';
import { bloqueDeTipo, NOMBRE_DE_TIPO, tipoDeMedicion } from './tipos';
import { girar, rotacionValida, type VistaDelPlano } from './vista';
import { AltaPlano } from './AltaPlano';
import { ArtefactosDelPresupuesto } from './panel-lateral/ArtefactosDelPresupuesto';
import { PANEL_DE_ARTEFACTOS_INICIAL, PanelDeArtefactos } from './panel-lateral/PanelDeArtefactos';
import { ElegirConcepto, type ModoDeElegir, ReasignarConcepto } from './ElegirConcepto';
import { AltaTrazo, type NodoDePrototipo } from './AltaTrazo';
import {
  conversionDeMuro,
  factorDeLaMedida,
  medidaDirecta,
  CARAS_POR_DEFECTO,
  opcionesDeMuroIniciales,
  textoDeMuro,
  trazoPeticion,
  type OpcionesDeMuro,
} from './trazoPeticion';
import { motivoDeIncompatibilidad } from './mediciones';
import { CalibrarEscala } from './CalibrarEscala';
import { useAjuste, useAnchoAjustable } from '@/lib/useAjuste';
import { SeparadorDeAncho } from './SeparadorDeAncho';
import { arbolDeCuantificacion, trazosDeConceptos } from './arbol';
import { Modal } from '@/lib/Modal';
import { BarraDeFunciones, BarraDeTrazo, type ClaveDeInterruptor, type Interruptor } from './BarraDeHerramientas';
import { CuadroDeDatos } from './CuadroDeDatos';
import { crearColaDeTramos } from './colaDeTramos';
import { crearHistorial } from './historial';
import { BotonDeAyudas } from './AyudasDeDibujo';
import {
  CLICS_DE_FORMA,
  contornoCerrado,
  siguienteTramo,
  type ModoDeContorno,
  type TramoDeContorno,
  GEOMETRIA_DE,
  ajustarAngulo,
  formaDe,
  type HerramientaDeDibujo,
} from './dibujo';
import { medidasDeCirculo } from './geometria';
import { centroide, cotasDe, etiquetasDeMedidas, fmtMedida, sinCierre } from './etiquetas';
import {
  REFERENCIAS_POR_DEFECTO,
  buscarReferencia,
  type ReferenciasActivas,
} from './referencias';
import {
  alargarExtremos,
  bandaDeLinea,
  caraDelMuro,
  poligonoDeForma,
  normalizarContorno,
  NOMBRE_DE_FORMA,
  type Alineacion,
  type Forma,
} from './formas';
import { ATAJOS, useAtajosDeHerramienta, useTeclasDeAyudas } from './atajos';
import { useHerramientas } from './useHerramientas';
import { PanelLateral } from './panel-lateral/PanelLateral';
import { PestanaArbol } from './panel-lateral/PestanaArbol';
import { PestanaArtefacto } from './panel-lateral/PestanaArtefacto';
import { PestanaElementos } from './panel-lateral/PestanaElementos';
import { PestanaMediciones } from './panel-lateral/PestanaMediciones';
import { PestanaEspacios } from './panel-lateral/PestanaEspacios';
import { PestanaPlanos } from './panel-lateral/PestanaPlanos';
import { PestanaPresupuesto } from './panel-lateral/PestanaPresupuesto';
import { PestanaTrabajos } from './panel-lateral/PestanaTrabajos';
import { PestanaTrazos } from './panel-lateral/PestanaTrazos';
import type { MatrizActiva, Pestana } from './panel-lateral/pestanas';
import { PestanaSolicitud } from './solicitud/PestanaSolicitud';
import {
  ALTURA_INICIAL_TEXTO,
  alturaTecleada,
  factorDeLaMarca,
  faltaParaMarcar,
  herramientasEnSolicitud,
  medidaDeLaMarca,
  motivoDeLaFigura,
  OBJETIVO_VACIO,
  peticionDeMarca,
  puedeMarcarEnSolicitud,
  tipoDeLoPedido,
  type ObjetivoElegido,
} from './solicitud/reglas';
import {
  getBorradorDeLaObraApiV1ObrasObraIdSolicitudBorradorGetQueryKey,
  getMarcasDelPlanoApiV1PlanosPlanoIdMarcasDeSolicitudGetQueryKey,
  useBorradorDeLaObraApiV1ObrasObraIdSolicitudBorradorGet,
  useMarcarEnSolicitudApiV1PlanosPlanoIdMarcasDeSolicitudPost,
  useMarcasDelPlanoApiV1PlanosPlanoIdMarcasDeSolicitudGet,
} from '@/api/generado/solicitud-en-plano/solicitud-en-plano';
import { OpcionesDeHerramienta } from './OpcionesDeHerramienta';
import { useMemoriaDelCuantificador } from './memoria';
import { avisosSinSumar, categoriasPresentes, porPrender, recienColocados, sinApagados, sinLoApagado, trazosOcultos, type Categoria } from './dibujo/mostrar';
import { MostrarDelPlano } from './MostrarDelPlano';
import { LaminaDelVano } from './LaminaDelVano';
import { desfaseDeTexto, porTraer, versionesAnteriores } from './empalme';
import { AltaEnlaceDeHoja } from './AltaEnlaceDeHoja';
import { ConteoAutomatico } from './ConteoAutomatico';
import { TakeoffAutomatico } from './TakeoffAutomatico';
import { OpcionesDeEmpalme } from './OpcionesDeEmpalme';
import { PanelDePropuestas } from './PanelDePropuestas';
import { ProponerEscala } from './ProponerEscala';
import { PropuestaAutomaticaDeEscala } from './PropuestaAutomaticaDeEscala';
import { ElementoDelTrazo } from './ElementoDelTrazo';
import { avisoDelCircuito } from './salidas/autotrazo';
import { CircuitoDeLaSalida } from './salidas/Circuitos';
import { getCuadroDeCircuitosApiV1PlanosPlanoIdCircuitosGetQueryKey } from '@/api/generado/instalaciones-electricas/instalaciones-electricas';
import { MarcasDeUnidadDelTrazo } from './MarcasDeUnidadDelTrazo';
import { ConversionDelEnlace } from './ConversionDelEnlace';
import { OpcionesDeVano, versionDelVano } from './OpcionesDeVano';
import {
  useColocarCancelDeBanoApiV1PlanosPlanoIdCancelesDeBanoPost,
  useColocarDomoApiV1PlanosPlanoIdDomosPost,
} from '@/api/generado/carpintería-y-cancelería/carpintería-y-cancelería';
import { useListarVersionesApiV1VanosVersionGet } from '@/api/generado/vanos-catalogo/vanos-catalogo';
import { UnionesDelMuro } from './UnionesDelMuro';
import {
  useColocarPlantillaEnElMuroApiV1TrazosTrazoIdMuroPlantillaColocarPost,
  useElegirPlantillaDelTrazoApiV1TrazosTrazoIdMuroPlantillaPut,
} from '@/api/generado/artefacto-de-muros/artefacto-de-muros';
import { ALTURA_DE_HERRAMIENTA_M, alturaBaseDeLaPlantilla } from './alturaDeHerramienta';
import { useListarPlantillasApiV1MuroPlantillasGet } from '@/api/generado/artefacto-de-muros/artefacto-de-muros';
import { useOrigenesDeLaHojaApiV1PlanosPlanoIdOrigenesDeInstalacionGet } from '@/api/generado/instalaciones-autotrazadas/instalaciones-autotrazadas';
import {
  getVerRedApiV1PlanosPlanoIdRedDeMurosGetQueryKey,
  useMoverNodoApiV1RedDeMurosNodosNodoIdPatch,
  usePartirTramoApiV1RedDeMurosTramosTrazoIdPartirPost,
  useTrazarTramoApiV1PlanosPlanoIdRedDeMurosTramosPost,
  useVerRedApiV1PlanosPlanoIdRedDeMurosGet,
} from '@/api/generado/red-de-muros/red-de-muros';
import {
  getVerCastillosApiV1PlanosPlanoIdCastillosGetQueryKey,
  useColocarCastilloApiV1PlanosPlanoIdCastillosPost,
  useMoverCastilloApiV1CastillosCastilloIdPatch,
  useVerCastillosApiV1PlanosPlanoIdCastillosGet,
} from '@/api/generado/castillos-de-la-red/castillos-de-la-red';
import { CastillosDeLaRed } from './CastillosDeLaRed';
import { CastillosDelMuro } from './CastillosDelMuro';
import { CimentacionDeRed } from './CimentacionDeRed';
import { getVerCimentacionApiV1PlanosPlanoIdCimentacionGetQueryKey, useVerCimentacionApiV1PlanosPlanoIdCimentacionGet } from '@/api/generado/cimentación-en-red/cimentación-en-red';
import { castilloBajoElClic, castillosEnPlanta, tramoBajoElClic } from './castillosDeLaRed';
import { RevestimientosDelMuro } from './RevestimientosDelMuro';
import { ClasificacionDelMuro } from './ClasificacionDeMuro';
import { VanosDelTrazo } from './VanosDelTrazo';
import { VanoElegido } from './VanoElegido';
import {
  getListarElementosParametricosApiV1ElementosParametricosGetQueryKey,
  useConceptosDelElementoApiV1ElementosParametricosElementoIdConceptosGet,
  useListarElementosParametricosApiV1ElementosParametricosGet,
  usePonerElementoEnTrazoApiV1TrazosTrazoIdElementoParametricoPut,
  useSincronizarTomasApiV1ObrasObraIdTomasSincronizarPost,
  useVersionesDelConceptoApiV1ConceptosConceptoIdVersionesPorParametroGet,
} from '@/api/generado/elementos-parametricos/elementos-parametricos';
import { useAsignarNivelAlPlanoApiV1PlanosPlanoIdNivelPut, useNivelesDeLaObraApiV1ObrasObraIdNivelesGet } from '@/api/generado/niveles-de-obra/niveles-de-obra';
import { useListarNivelesApiV1NivelesGet } from '@/api/generado/catalogos/catalogos';
import { AltaDeNivel, BarraDeNivelesDePisoATecho, DatosDelNivel, refrescarNivelesDePisoATecho, useNivelesDeLaObra } from './NivelesDePisoATecho';
import { nivelActivo, textoDeMetros as metrosDelNivel } from './nivelesDePisoATecho';
import { CotasDelNivel, refrescarNiveles } from './CotasDelNivel';
import { filasDeNiveles } from './niveles';
import { PaletaFlotante } from './PaletaFlotante';
import { useCapasDelArbolApiV1ObrasObraIdCapasDelArbolGet } from '@/api/generado/parametrico/parametrico';
import { PieDeConstruir } from './PieDeConstruir';
import {
  avisoDeTrazoPorElemento,
  estadoDelTrazoPorElemento,
  idsDeConceptosDelElemento,
} from './elementos/porElemento';
import { versionVigente } from './VersionesDelConcepto';
import { esLineaPorConstruir, indicacionDeLinea, LINEAS_DE_CONSTRUIR, useAgregarLineaConstruida, type LineaPorConstruir } from './LineasDeConstruir';
import { nombreDelObjeto, ResumenDelObjeto } from './ResumenDelObjeto';
import { HERRAMIENTAS, herramientasDelNivel, type TipoDeNivel } from './paletas';
import { TIPOS_DE_MURO } from './ClasificacionDeMuro';
import { useAccionesDeVano } from './accionesDeVano';
import {
  OPCIONES_DE_CARPINTERIA_INICIALES,
  OpcionesDeCarpinteria,
  versionDeLaPieza,
} from './OpcionesDeCarpinteria';
import { TIPOS_DE_VANO, claveSiguiente, llevaAntepecho, type DatosDeVano } from './vanos';
import { alternarEnSeleccion, trazosElegidos } from './seleccion';
import { PanelVolumen } from './PanelVolumen';
import { useListarArtefactosApiV1ArtefactosGet } from '@/api/generado/artefactos/artefactos';
import { ColocadoElegido } from './artefactos/ColocadoElegido';
import { EditorDeArtefacto } from './artefactos/EditorDeArtefacto';
import { anclaDe, marcasDeArtefactos, trazosDeLineas } from './artefactos/marcas';
import { esGeneral, esPorLargo, GEOMETRIA_DE_LA_FORMA, HERRAMIENTA_DE_LA_FORMA, herramientaDeArtefacto, rotuloEnElPlano } from './artefactos/reglas';
import { LargoDeLaLinea } from './artefactos/LargoDeLaLinea';
import { useColocacion } from './artefactos/useColocacion';
import { GuardarComoJuego } from './artefactos/GuardarComoJuego';
import { POR_LLAMADA, borrarPorPartes, guardarPorPartes, resumirAvisos, sinLoPuesto } from './artefactos/propuestas';
import { PonerMueble } from './artefactos/PonerMueble';
import { PaletaDeInstalaciones } from './artefactos/PaletaDeInstalaciones';
import { PropuestosDeMueble } from './artefactos/PropuestosDeMueble';
import { esDeInstalacion, sePuedePoner } from './artefactos/instalaciones';
import { PantallaDeArtefacto } from './elementos/PantallaDeArtefacto';
import { ZonaDeLosaDelTrazo } from './ZonasDeLosa';
import { useTrazarDivisoriaApiV1PlanosPlanoIdLineasDivisoriasPost } from '@/api/generado/recintos/recintos';
import { etiquetasDeZonas } from './zonasDeLosa';
import { useFijarLosaApiV1TrazosTrazoIdLosaPut, useFijarNivelExteriorApiV1TrazosTrazoIdNivelExteriorPut, useZonasDelPlanoApiV1PlanosPlanoIdZonasDeLosaGet } from '@/api/generado/zonas-de-losa/zonas-de-losa';
import {
  useAgregarBajadaApiV1RellenosDeZonaRellenoIdBajadasPost,
  useCambiarBajadaApiV1BajadasDeRellenoBajadaIdPut,
  useGuiasDeRellenoDelPlanoApiV1PlanosPlanoIdGuiasDeRellenoGet,
} from '@/api/generado/rellenos/rellenos';
import { PantallaDeElementos } from './elementos/PantallaDeElementos';
import { PantallaParametrica } from './elementos/PantallaParametrica';
import { resumenDePantalla, type TrazoParaResumen } from './resumen';
import { confirmarSiYaEsSalida, puntosDeSalida } from './salidas/unaSolaVez';
import { ReemplazarEnlace } from './ReemplazarEnlace';
import { Visor, type NotaVisible, type Seleccion, type TrazoVisible } from './Visor';
import { datosDelDibujo, type TrazoDeDatos } from './dibujo/datos';
import { esperaLaPrimera } from './dibujo/espera';
import {
  PUNTOS_MINIMOS_DE_HUECO,
  aWkt,
  cajaDePuntos,
  gradosDeGiro,
  direccionDeLaLinea,
  largoDe,
  proyectarEnPolilinea,
  puntoDentro,
  trasladar,
  geojsonAWkt,
  areaDeGeometria,
  type GeometriaBase,
  herramientaDeGeometria,
  partesDe,
  type GeometriaGeoJson,
  puntosDe,
  trazoCompleto,
  type Herramienta,
  type HerramientaDeTrazo,
  type Punto,
} from './geometria';
import { useImagenDePdf } from './pdf';
import { etiquetaMedida } from './reglas';

const VentanaDeLaminas = lazy(() => import('./laminas/VentanaDeLaminas'));

/** El color de las marcas de la solicitud: distinto al de cualquier concepto, para que no se confundan con trazos del proyecto. */
const COLOR_DE_MARCA_DE_SOLICITUD = '#d6336c';
/** El grosor con que se arma el muro al elegir un artefacto en el catálogo si aún no se eligió uno (uno de los usuales del panel de opciones). */
const GROSOR_DE_MURO_POR_DEFECTO_M = 0.15;

/** Las herramientas que miden una línea o un área: sin escala calibrada no se traza con ellas (decisión del usuario, 2026-11-22). El punto (conteo de piezas) no mide y siempre se puede. */
const HERRAMIENTAS_QUE_MIDEN: readonly Herramienta[] = [
  'linea',
  'polilinea',
  'muro',
  'arco',
  'poligono',
  'rectangulo',
  'circulo',
  'elipse',
  'contorno',
  'rectangulo_l',
  'circulo_l',
  'elipse_l',
  'cancel_bano',
  'domo',
];

const AVISO_SIN_ESCALA =
  'Este plano no tiene escala calibrada: sin ella lo que se traza no está en metros. Calibra la escala primero (herramienta «Calibrar escala», tecla E); el conteo de piezas (punto) sí se puede marcar.';

/** Anotar el plano es solo de Residente y Supervisor (MODELO.md §1b); el
 *  servidor lo impone con 403, esto solo evita ofrecer un botón que fallaría. */
const HERRAMIENTA_NOTA: Herramienta = 'nota';

/** Qué se da clic, en orden, en las herramientas que se cierran solas. */
const PASOS_DE_LA_FORMA: Readonly<Record<HerramientaDeDibujo, string>> = {
  linea: 'Clic en el inicio y en el final',
  rectangulo: 'Clic en una esquina y en la opuesta',
  circulo: 'Clic en el centro y en un punto del borde',
  elipse: 'Clic en el centro, en el extremo de un eje y en un punto del otro',
  arco: 'Clic en el inicio, en un punto del arco y en el final',
  polilinea: '',
  poligono: '',
  contorno: '',
  rectangulo_l: 'Clic en una esquina y en la opuesta (recorrido cerrado)',
  circulo_l: 'Clic en el centro y en un punto del borde (recorrido cerrado)',
  elipse_l: 'Clic en el centro, en el extremo de un eje y en un punto del otro (recorrido cerrado)',
};

const NOMBRE_DE_ANOTACION: Readonly<Record<ClaseDeNota, string>> = {
  nota: 'Nota',
  texto: 'Texto',
  flecha: 'Flecha',
  llamada: 'Llamada',
};

/** Un `Point` GeoJSON como punto de plano, o `null`. */
function puntoDeGeoJson(g: { coordinates?: unknown } | null | undefined): Punto | null {
  const c = g?.coordinates;
  return Array.isArray(c) && typeof c[0] === 'number' && typeof c[1] === 'number' ? ([c[0], c[1]] as Punto) : null;
}

/** El centro de una pieza (un punto, o el contorno de una forma estampada). */
/**
 * La medición de un trazo ya guardado. **Sin botón**: al elegir otra, el cambio llega a la API en ese
 * momento. Solo ofrece las mediciones donde el trazo cabe (su tipo y su plano).
 */
function SelectorDeMedicion({
  trazo,
  mediciones,
  ocupado,
  onCambiar,
}: {
  readonly trazo: {
    readonly geometry: GeometriaGeoJson;
    readonly properties: { readonly medicion_id?: string | null; readonly forma?: unknown };
  };
  readonly mediciones: readonly MedicionRespuesta[];
  readonly ocupado: boolean;
  readonly onCambiar: (medicionId: string | null) => void;
}) {
  const base = herramientaDeGeometria(trazo.geometry);
  const esPieza = trazo.properties.forma != null;
  const caben = mediciones.filter((m) => base !== null && admiteGeometria(m.tipo, base, esPieza));
  if (mediciones.length === 0) return null;
  return (
    <div className="field">
      <label className="field__label" htmlFor="trazo-medicion">
        Medición
      </label>
      <select
        id="trazo-medicion"
        className="select"
        value={trazo.properties.medicion_id ?? ''}
        disabled={ocupado}
        onChange={(e) => onCambiar(e.target.value === '' ? null : e.target.value)}
      >
        <option value="">Suelto (sin medición)</option>
        {caben.map((m) => (
          <option key={m.id} value={m.id}>
            {m.nombre}
          </option>
        ))}
      </select>
    </div>
  );
}

function centroDeLaPieza(geometria: GeometriaGeoJson): Punto | null {
  const primero = partesDe(geometria)[0];
  if (!primero) return null;
  if (primero.tipo === 'punto') return primero.puntos[0] as Punto;
  if (primero.tipo === 'anillo') return centroide(primero.puntos);
  return null;
}

const ES_IMAGEN = /\.(png|jpe?g|webp)$/i;
const ES_PDF = /\.pdf$/i;

function etiquetaActividad(a: ActividadRespuesta | undefined, id: string): string {
  if (!a) return id.slice(0, 8);
  const donde = [a.nivel_clave, a.etapa_clave].filter(Boolean).join(' · ');
  const que = a.concepto_clave ?? a.descripcion ?? 'Actividad';
  return donde ? `${que} — ${donde}` : String(que);
}

interface PropsEspacio {
  readonly obraId: string;
  /** Plano con el que abre; si no se manda, el primero de la obra. */
  readonly planoInicial?: string;
  /**
   * La actividad sobre la que se trabaja (la herramienta puntual, D-532): su
   * renglón queda a la vista y se actualiza al guardar cada trazo, y el
   * formulario de enlaces la trae ya elegida.
   */
  readonly actividadFocoId?: string;
  /** Una sola columna y un visor más bajo: es lo que cabe en la ventana flotante. */
  readonly compacto?: boolean;
  /** Avisa qué plano se está viendo, para que «Abrir en el módulo» lleve el mismo. */
  readonly onPlanoCambiado?: (planoId: string) => void;
  /** Lo que va al inicio de la barra de filtros (el módulo pone aquí el selector de obra). */
  readonly cabecera?: ReactNode;
  /**
   * Las marcas de una solicitud de cambio a la vista, **solo lectura** (S2.5): Control de obra
   * llega aquí desde su bandeja con «Ver en el plano». Con `lineaId` solo se ven las de esa línea.
   * No son trazos ni se pueden editar; no cambian nada del proyecto.
   */
  readonly solicitudEnVista?: { readonly solicitudId: string; readonly lineaId?: string };
}

/**
 * El motor del cuantificador: plano, herramientas, trazos y estado de la obra.
 * Lo usan las dos entradas (D-532): el módulo (`Cuantificador`) y la ventana
 * flotante (`VentanaCuantificador`). Es **el mismo motor y los mismos datos**:
 * lo que se traza en una se ve en la otra porque las dos leen y escriben lo
 * mismo, sin estado propio de la entrada.
 *
 * La obra es un parámetro y no un estado: cambiar de obra es montar otro
 * `EspacioDeTrazo` (`key={obraId}`), lo que limpia solo todo lo que dependía
 * de la anterior.
 */
export function EspacioDeTrazo({
  obraId,
  planoInicial,
  actividadFocoId,
  compacto = false,
  onPlanoCambiado,
  cabecera,
  solicitudEnVista,
}: PropsEspacio) {
  const { sesion } = useSesion();
  const puedeAnotar = sesion?.rol === 'residente' || sesion?.rol === 'supervisor';
  /** `aprobar_trazo` es solo de Control de obra (MODELO.md §1b); el servidor lo impone con 403. */
  const puedeAprobar = sesion?.rol === 'control_obra';
  /** Pedir un concepto nuevo (solicitud a Control de obra): residente, Costos y Control; el servidor lo impone. */
  // P4: todos los roles que trazan piden conceptos nuevos (también supervisor y super intendente); poner en la obra un concepto del catálogo es solo de
  // Control de obra y Costos (el servidor lo impone con 403: los demás piden el concepto con una solicitud).
  const puedeSolicitarConcepto =
    sesion?.rol === 'residente' || sesion?.rol === 'supervisor' || sesion?.rol === 'super_intendente' || sesion?.rol === 'costos' || sesion?.rol === 'control_obra';
  const puedePonerConcepto = sesion?.rol === 'costos' || sesion?.rol === 'control_obra';
  const puedeEnlazarPrototipo = sesion?.rol === 'control_obra' || sesion?.rol === 'super_intendente';
  const [planoElegido, setPlanoElegido] = useState(
    planoInicial ?? useMemoriaDelCuantificador.getState().planoPorObra[obraId] ?? '',
  );
  // La herramienta activa y lo que se espera colocar con ella (muro nuevo, vano, revestimiento, elemento, zona);
  // el largo de un revestimiento, «Dibujar losa» y «Colocar este elemento» terminan con Esc.
  const {
    herramienta,
    setHerramienta,
    muroNuevo,
    setMuroNuevo,
    opcionesVano,
    setOpcionesVano,
    revestimientoPorColocar,
    setRevestimientoPorColocar,
    elementoPorColocar,
    setElementoPorColocar,
    zonaPorColocar,
    setZonaPorColocar,
  } = useHerramientas();
  const [borrador, setBorrador] = useState<readonly Punto[]>([]);
  // El contorno mezcla tramos rectos y arcos: cómo se llegó a cada clic después del primero, y cómo es el siguiente.
  const [tramosContorno, setTramosContorno] = useState<readonly TramoDeContorno[]>([]);
  const [modoContorno, setModoContorno] = useState<ModoDeContorno>('recto');
  /** El concepto que se está midiendo (clic en el árbol): manda el tipo de medición y es el que trae el cajón de guardar. */
  const [conceptoActivo, setConceptoActivo] = useState<string | null>(null);
  /** El cajón «Elegir concepto» (catálogo completo o solicitud de concepto nuevo), si está abierto. */
  const [elegirConcepto, setElegirConcepto] = useState<ModoDeElegir | null>(null);
  /** La partida «por reasignar» (solicitud rechazada) a la que se le está eligiendo el concepto correcto. */
  const [reasignando, setReasignando] = useState<{ readonly id: string; readonly clave: string; readonly unidad: string } | null>(null);
  /** Si lo que se mide es una matriz interna del concepto activo (nervaduras, trabes…): su id, clave y unidad. */
  const [matrizActiva, setMatrizActiva] = useState<MatrizActiva | null>(null);
  // El hueco que se está dibujando sobre el área elegida (la ventana de un muro, el cubo de una
  // escalera). Se descuenta del área al cerrarlo con Enter.
  const [huecoEnCurso, setHuecoEnCurso] = useState<readonly Punto[]>([]);
  // Opciones de las herramientas: el grosor y la alineación de una línea, la forma de un punto.
  const [grosorM, setGrosorM] = useState<number | null>(null);
  /** Pendiente en % de la línea que se traza (un tramo inclinado); `null` = horizontal. */
  const [pendientePct, setPendientePct] = useState<number | null>(null);
  const [alineacion, setAlineacion] = useState<Alineacion>('centro');
  const [cambiosDeMuro, setCambiosDeMuro] = useState<Partial<OpcionesDeMuro>>({});
  /** El tipo de muro con que nace el siguiente muro (F-22): el trazo se guarda ya clasificado. */
  // La altura que propone el plano al trazar un muro NO sale del driver `altura_estandar`: la fija el ARTEFACTO (la altura base de la
  // plantilla elegida para el muro nuevo) y, sin plantilla o sin altura en ella, la HERRAMIENTA (3.00 m). Se ve y se corrige en el panel de
  // la línea; con una zona de losa manda la de la zona. Un trazo ya guardado conserva la suya (Q1).
  const plantillasDeMuro = useListarPlantillasApiV1MuroPlantillasGet({ query: { enabled: muroNuevo.plantillaId != null } });
  const alturaBase = useMemo(
    () =>
      alturaBaseDeLaPlantilla(plantillasDeMuro.data?.find((p) => p.id === muroNuevo.plantillaId)?.altura_m) ?? ALTURA_DE_HERRAMIENTA_M,
    [plantillasDeMuro.data, muroNuevo.plantillaId],
  );
  const opcionesMuro = useMemo<OpcionesDeMuro>(
    () => ({ ...opcionesDeMuroIniciales(alturaBase), ...cambiosDeMuro }),
    [alturaBase, cambiosDeMuro],
  );
  const elegirPlantillaDelMuro = useElegirPlantillaDelTrazoApiV1TrazosTrazoIdMuroPlantillaPut<ErrorApi>();
  const colocarPlantillaDelMuro = useColocarPlantillaEnElMuroApiV1TrazosTrazoIdMuroPlantillaColocarPost<ErrorApi>();
  const clasificarMuro = useFijarClasificacionDeMuroApiV1TrazosTrazoIdMuroClasificacionPut<ErrorApi>();
  const [formaPunto, setFormaPunto] = useState<Forma | null>(null);
  /** La forma con la que se está guardando el trazo (solo cuando nació de un punto con forma). */
  const [formaEstampada, setFormaEstampada] = useState<Forma | null>(null);
  const [cursor, setCursor] = useState<Punto | null>(null);
  // Ayudas de dibujo: ortogonal (por defecto a 90°, que da 0° y 180° y las verticales) y referencia a objetos.
  const [ortogonal, setOrtogonal] = useState(true);
  const [pasoGrados, setPasoGrados] = useState(90);
  const [baseGrados, setBaseGrados] = useState(0);
  const [referenciasOn, setReferenciasOn] = useState(true);
  const [referencias, setReferencias] = useState<ReferenciasActivas>(REFERENCIAS_POR_DEFECTO);
  /** Mayús apretada: invierte el ortogonal mientras se mantiene. */
  const mayus = useRef(false);
  /** Cuántas copias lleva la pieza que se repite con «Copiar en lote». */
  const copias = useRef(0);
  const [ayudasAbiertas, setAyudasAbiertas] = useState(false);
  // Deshacer y rehacer: la pila vive en esta sesión y se vacía al cambiar de plano. Un trazo que se
  // recrea (deshacer un borrado, rehacer un trazo) nace con id nuevo: `alias` lleva del viejo al nuevo
  // para que las acciones anteriores sigan encontrándolo.
  const [historial] = useState(() => crearHistorial());
  const [, setVersionHistorial] = useState(0);
  const [trabajandoHistorial, setTrabajandoHistorial] = useState(false);
  const alias = useRef(new Map<string, string>());
  /** Lo que se está por guardar: la geometría final (un círculo ya es un polígono de muchos lados). */
  const [aGuardar, setAGuardar] = useState<{ tipo: GeometriaBase; puntos: readonly Punto[] } | null>(null);
  /** El trazo que se está por borrar, a la espera de que se confirme. */
  const [porBorrar, setPorBorrar] = useState<string | null>(null);
  /** El menú del trazo (clic derecho sin arrastre): qué trazo y dónde se abrió en pantalla. */
  const [menuDelTrazo, setMenuDelTrazo] = useState<{ id: string; x: number; y: number } | null>(null);
  /** El rótulo de coordenadas se escribe directo en el DOM: el cursor manda decenas de eventos por segundo. */
  const coordenadasRef = useRef<HTMLSpanElement | null>(null);
  const [mostrarMedidas, setMostrarMedidas] = useState(false);
  const [mostrarCotas, setMostrarCotas] = useState(false);
  const [datosAbiertos, setDatosAbiertos] = useState(false);
  // Empalme de versiones: la versión anterior como fantasma, su desfase y lo que ya se trajo.
  const [empalmeAbierto, setEmpalmeAbierto] = useState(false);
  const [empalmeVersionId, setEmpalmeVersionId] = useState('');
  const [empalmeDx, setEmpalmeDx] = useState('0');
  const [empalmeDy, setEmpalmeDy] = useState('0');
  const [fantasmaElegido, setFantasmaElegido] = useState<string | null>(null);
  const [traidos, setTraidos] = useState<ReadonlySet<string>>(new Set());
  const [trayendo, setTrayendo] = useState(false);
  const [empalmeOpacidad, setEmpalmeOpacidad] = useState(55);
  const [proponiendoEscala, setProponiendoEscala] = useState(false);
  const sincronizarTomas = useSincronizarTomasApiV1ObrasObraIdTomasSincronizarPost<ErrorApi>();
  // Enlaces entre hojas: la zona que se marca con dos clics y a dónde lleva.
  const [zonaDeEnlace, setZonaDeEnlace] = useState<readonly [Punto, Punto] | null>(null);
  // Conteo automático: el símbolo que se marcó con dos clics y las coincidencias que se ven de antemano.
  const [zonaDePlantilla, setZonaDePlantilla] = useState<readonly [Punto, Punto] | null>(null);
  const [previasAuto, setPreviasAuto] = useState<readonly GeometriaGeoJson[]>([]);
  const verCoincidencias = useCallback(
    (centros: readonly Punto[]) => setPreviasAuto(centros.map((c) => ({ type: 'Point', coordinates: [c[0], c[1]] }) as GeometriaGeoJson)),
    [],
  );
  const [takeoffAbierto, setTakeoffAbierto] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [subiendoPlano, setSubiendoPlano] = useState(false);
  const [seleccion, setSeleccion] = useState<Seleccion | null>(null);
  const [panelDeArtefactos, setPanelDeArtefactos] = useState(PANEL_DE_ARTEFACTOS_INICIAL);
  /** Los demás trazos de una multiselección (Mayús o Ctrl + clic), además de `seleccion`. */
  const [extras, setExtras] = useState<ReadonlySet<string>>(new Set());
  const [notaPunto, setNotaPunto] = useState<Punto | null>(null);
  /** Qué se anota con la herramienta Nota, y a dónde apunta si es una flecha o una llamada. */
  const [claseDeNota, setClaseDeNota] = useState<ClaseDeNota>('nota');
  const [notaDestino, setNotaDestino] = useState<Punto | null>(null);
  const [reemplazando, setReemplazando] = useState<string | null>(null);
  const [calibrando, setCalibrando] = useState(false);
  const [aviso, setAviso] = useState<string | null>(null);
  /** El artefacto general con el que se traza y los puestos en la hoja (A2). */
  const colocacion = useColocacion(planoElegido, setAviso);
  /** «Buscar los iguales» de un mueble: propuestos en pantalla; nada se guarda hasta aceptar. */
  const [propuestos, setPropuestos] = useState<{ mueble: Artefacto; tipo: string; puntos: readonly Punto[] } | null>(null);
  const [aceptando, setAceptando] = useState(false);
  useEffect(() => setPropuestos(null), [planoElegido]);
  const [elegidos, setElegidos] = useState<ReadonlySet<string>>(
    () => new Set(useMemoriaDelCuantificador.getState().elegidosPorObra[obraId] ?? []),
  );
  useEffect(() => {
    useMemoriaDelCuantificador.getState().recordarLista('elegidosPorObra', obraId, elegidos);
  }, [obraId, elegidos]);
  const [soloElegidos, setSoloElegidos] = useState(false);
  const [volumenAbierto, setVolumenAbierto] = useState(false);
  /** La hoja cuyas láminas se están viendo. */
  const [laminasDe, setLaminasDe] = useState<string | null>(null);
  const [arbolAbierto, setArbolAbierto] = useAjuste('arbol', !compacto);
  // La segunda pestaña del panel lateral: el navegador de planos (el presupuesto es la primera).
  const [pestana, setPestana] = useState<Pestana>(
    () => (useMemoriaDelCuantificador.getState().pestanaPorObra[obraId] as Pestana | undefined) ?? 'presupuesto',
  );
  useEffect(() => {
    useMemoriaDelCuantificador.getState().recordarPestana(obraId, pestana);
  }, [obraId, pestana]);
  /** La medición activa (la capa sombra): lo que se dibuja entra a ella. */
  const [medicionActivaId, setMedicionActivaId] = useState<string | null>(null);
  const [detalleAbierto, setDetalleAbierto] = useAjuste('detalle', !compacto);
  // El ancho de los dos paneles laterales se ajusta arrastrando su borde y se recuerda.
  const anchoArbol = useAnchoAjustable('ancho-arbol', 300, 200, 560);
  const anchoDetalle = useAnchoAjustable('ancho-detalle', 320, 240, 640);

  const planos = useListarPlanosApiV1ObrasObraIdPlanosGet<
    PlanoDetalleRespuesta[],
    ErrorApi
  >(obraId, { query: { enabled: obraId !== '' } });
  const listaDePlanos = useMemo(() => planos.data ?? [], [planos.data]);
  const medicionesConsulta = useListarMedicionesApiV1PlanosPlanoIdMedicionesGet<MedicionRespuesta[], ErrorApi>(
    planoElegido,
    { query: { enabled: planoElegido !== '' } },
  );
  const listaDeMediciones = useMemo(() => medicionesConsulta.data ?? [], [medicionesConsulta.data]);
  /** Cada medición lleva su color: el plano, el panel y la etiqueta de medida lo comparten. */
  const coloresDeMedicion = useMemo(() => coloresDeMediciones(listaDeMediciones), [listaDeMediciones]);
  // Todo cambio llega a la API en el momento: no hay botón de guardar. Esto solo dice si algo va en camino.
  const guardandoAhora = useIsMutating() > 0;
  const meterEnMedicion = usePonerTrazoEnMedicionApiV1TrazosTrazoIdMedicionPut<ErrorApi>();
  const elementosConsulta = useListarElementosApiV1ElementosGet<ElementoRespuesta[], ErrorApi>();
  const listaDeElementos = useMemo(() => elementosConsulta.data ?? [], [elementosConsulta.data]);
  /** El peso de un elemento cambia cantidades de presupuesto (kg y ton): lo ponen Control de obra y Costos. */
  const puedePonerPeso = sesion?.rol === 'control_obra' || sesion?.rol === 'costos';
  // Trabajos: el costo de una cuadrilla es del catálogo de costos, así que lo ven Control de obra, Super
  // intendente y Costos; solo Control de obra lo edita (las rutas de edición son suyas).
  const puedeVerTrabajos = sesion?.rol === 'control_obra' || sesion?.rol === 'super_intendente' || sesion?.rol === 'costos';
  const puedeEditarTrabajos = sesion?.rol === 'control_obra';
  const [trabajoElegido, setTrabajoElegido] = useState<TrabajoElegido | null>(null);
  const medicionActiva = medicionActivaId ? (listaDeMediciones.find((m) => m.id === medicionActivaId) ?? null) : null;

  // Al llegar la lista, se abre el primer plano para no dejar al usuario frente
  // a un vacío.
  useEffect(() => {
    if (planoElegido === '' && listaDePlanos[0]) setPlanoElegido(listaDePlanos[0].id);
  }, [listaDePlanos, planoElegido]);
  useEffect(() => {
    if (planoElegido !== '') {
      onPlanoCambiado?.(planoElegido);
      useMemoriaDelCuantificador.getState().recordarPlano(obraId, planoElegido);
    }
  }, [planoElegido, onPlanoCambiado, obraId]);

  const plano = listaDePlanos.find((p) => p.id === planoElegido);

  // Modo Solicitud (S2, D-660): con la pestaña «Solicitud» abierta, lo que se marca en el plano se PIDE, no cambia el proyecto.
  const puedeSolicitar = puedeMarcarEnSolicitud(sesion?.rol);
  const modoSolicitud = puedeSolicitar && pestana === 'solicitud';
  const [objetivoSolicitud, setObjetivoSolicitud] = useState<ObjetivoElegido>(OBJETIVO_VACIO);
  const [alturaSolicitud, setAlturaSolicitud] = useState(ALTURA_INICIAL_TEXTO);
  const borradorSolicitud = useBorradorDeLaObraApiV1ObrasObraIdSolicitudBorradorGet(obraId, {
    query: { enabled: puedeSolicitar && !!obraId },
  });
  const marcasSolicitud = useMarcasDelPlanoApiV1PlanosPlanoIdMarcasDeSolicitudGet(planoElegido ?? '', undefined, {
    query: { enabled: modoSolicitud && !!planoElegido && !!borradorSolicitud.data },
  });
  const marcasDeLaVista = useMarcasDelPlanoApiV1PlanosPlanoIdMarcasDeSolicitudGet(
    planoElegido ?? '',
    { solicitud_id: solicitudEnVista?.solicitudId },
    { query: { enabled: !!solicitudEnVista && !!planoElegido } },
  );
  const marcarEnSolicitud = useMarcarEnSolicitudApiV1PlanosPlanoIdMarcasDeSolicitudPost<ErrorApi>();
  function invalidarSolicitud() {
    void queryClient.invalidateQueries({ queryKey: getBorradorDeLaObraApiV1ObrasObraIdSolicitudBorradorGetQueryKey(obraId) });
    if (planoElegido) {
      void queryClient.invalidateQueries({
        queryKey: getMarcasDelPlanoApiV1PlanosPlanoIdMarcasDeSolicitudGetQueryKey(planoElegido),
      });
    }
  }

  // Cómo se ve el plano (girado, en espejo). Se guarda con el plano; mientras llega la respuesta se
  // muestra lo que se acaba de pedir.
  const fijarVista = useFijarVistaApiV1PlanosPlanoIdVistaPut<ErrorApi>();
  const [vistaPedida, setVistaPedida] = useState<{ planoId: string; vista: VistaDelPlano } | null>(null);
  const vistaGuardada: VistaDelPlano = {
    rotacionGrados: rotacionValida(plano?.rotacion_grados),
    volteoH: plano?.volteo_horizontal ?? false,
    volteoV: plano?.volteo_vertical ?? false,
  };
  const vistaDelPlano = vistaPedida && vistaPedida.planoId === planoElegido ? vistaPedida.vista : vistaGuardada;
  // Los cambios de vista se mandan de uno en uno y en orden: dos clics seguidos (girar y voltear) viajan como dos
  // PUT que reemplazan la vista entera, y si el servidor los atendiera al revés quedaría guardada la vista vieja.
  const colaDeVista = useRef<Promise<unknown>>(Promise.resolve());
  function cambiarVista(nueva: VistaDelPlano) {
    setVistaPedida({ planoId: planoElegido, vista: nueva });
    const planoDeLaVista = planoElegido;
    colaDeVista.current = colaDeVista.current.then(async () => {
      try {
        await fijarVista.mutateAsync({
          planoId: planoDeLaVista,
          data: {
            rotacion_grados: nueva.rotacionGrados,
            volteo_horizontal: nueva.volteoH,
            volteo_vertical: nueva.volteoV,
          },
        });
        void queryClient.invalidateQueries({ queryKey: getListarPlanosApiV1ObrasObraIdPlanosGetQueryKey(obraId) });
      } catch (err) {
        setVistaPedida(null);
        setAviso(`No se pudo cambiar la vista del plano: ${err instanceof Error ? err.message : 'error desconocido'}`);
      }
    });
  }
  const esImagen = plano !== undefined && ES_IMAGEN.test(plano.archivo_url);
  const esPdf = plano !== undefined && ES_PDF.test(plano.archivo_url);

  const espaciosDeLaObra = useEspaciosDeLaObra(obraId);
  const trazosConsulta = useTrazosDePlanoApiV1PlanosPlanoIdTrazosGet<
    TrazosDePlanoRespuesta,
    ErrorApi
  >(planoElegido, { query: { enabled: planoElegido !== '' } });
  const estado = useEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGet<
    NodoCuantificadoRespuesta[],
    ErrorApi
  >(obraId, { query: { enabled: obraId !== '' } });
  const trabajosConsulta = useTrabajosDeObraApiV1ObrasObraIdTrabajosGet<TrabajoDeObraRespuesta[], ErrorApi>(
    obraId,
    { query: { enabled: obraId !== '' && puedeVerTrabajos } },
  );
  const listaDeTrabajos = useMemo(() => trabajosConsulta.data ?? [], [trabajosConsulta.data]);
  const cuadrillasConsulta = useListarCuadrillasApiV1CuadrillasGet<CuadrillaRespuesta[], ErrorApi>(undefined, {
    query: { enabled: puedeEditarTrabajos && pestana === 'trabajos' },
  });
  const cuadrillasDelCatalogo = useMemo(() => cuadrillasConsulta.data ?? [], [cuadrillasConsulta.data]);
  const cuadrillasDeLaObra = useMemo(() => cuadrillasDeLosTrabajos(listaDeTrabajos, cuadrillasDelCatalogo), [listaDeTrabajos, cuadrillasDelCatalogo]);
  /** Lo medido de cada actividad: con la cantidad presupuestada, da la del concepto en Trabajos. */
  const medidaPorActividad = useMemo(
    () => new Map((estado.data ?? []).filter((n) => n.tipo_nodo === 'actividad').map((n) => [n.nodo_id, n.cantidad_medida])),
    [estado.data],
  );
  const actividadesConsulta = useActividadesDeObraApiV1ObrasObraIdActividadesGet<
    ActividadRespuesta[],
    ErrorApi
  >(obraId, undefined, { query: { enabled: obraId !== '' } });
  const actividades = useMemo(() => actividadesConsulta.data ?? [], [actividadesConsulta.data]);

  // Los nodos del prototipo de la obra, solo para quien puede enlazarlos. Se
  // ofrecen los conceptos: son los que llevan cantidad (`prototipo_nodo.cantidad`).
  const obras = useListarObrasApiV1ObrasGet();
  const prototipoId = obras.data?.find((o) => o.id === obraId)?.prototipo_id ?? '';
  const nodosConsulta = useListarNodosDePrototipoApiV1PrototiposPrototipoIdNodosGet<
    NodoPrototipoRespuesta[],
    ErrorApi
  >(prototipoId, { query: { enabled: puedeEnlazarPrototipo && prototipoId !== '' } });
  const nodosDePrototipo = useMemo<NodoDePrototipo[]>(
    () =>
      (nodosConsulta.data ?? [])
        .filter((n) => n.tipo === 'concepto')
        .map((n) => ({ id: n.id, etiqueta: [n.clave, n.nombre].filter(Boolean).join(' · ') })),
    [nodosConsulta.data],
  );

  // La URL firmada solo se pide si el archivo es algo que el visor sabe pintar:
  // una imagen, o un PDF que se rasteriza (`useImagenDePdf`). Una caducidad corta no es problema: se carga una vez al abrir el
  // plano y la imagen queda en memoria del navegador.
  const archivo = useArchivoDePlanoApiV1PlanosPlanoIdArchivoGet<
    ArchivoDePlanoRespuesta,
    ErrorApi
  >(planoElegido, { query: { enabled: planoElegido !== '' && (esImagen || esPdf), retry: false, staleTime: 5 * 60_000 } });

  const pdf = useImagenDePdf(esPdf ? (archivo.data?.url ?? null) : null);
  const fondoUrl = esImagen ? (archivo.data?.url ?? null) : esPdf ? pdf.url : null;

  // Las propuestas por revisar no son medidas: se ven aparte y nada de lo que se mide las toca.
  const todosLosTrazos = useMemo(() => trazosConsulta.data?.features ?? [], [trazosConsulta.data]);
  const features = useMemo(() => todosLosTrazos.filter((f) => !f.properties.propuesta), [todosLosTrazos]);
  const propuestasDelPlano = useMemo(() => todosLosTrazos.filter((f) => f.properties.propuesta), [todosLosTrazos]);
  const [propuestasDescartadas, setPropuestasDescartadas] = useState<ReadonlySet<string>>(new Set());
  const propuestasElegidas = propuestasDelPlano.filter((f) => !propuestasDescartadas.has(f.id));
  const aceptarPropuestas = useAceptarPropuestasApiV1PlanosPlanoIdPropuestasAceptarPost<ErrorApi>();
  const rechazarPropuestas = useRechazarPropuestasApiV1PlanosPlanoIdPropuestasRechazarPost<ErrorApi>();
  const resumenDePropuestas = useMemo(() => {
    const por = new Map<string, { concepto: string; n: number; origen: string }>();
    for (const f of propuestasDelPlano) {
      const a = actividades.find((x) => x.id === f.properties.propuesta_actividad_id);
      const concepto = String(a?.concepto_clave ?? a?.descripcion ?? 'un concepto');
      const origen = String(f.properties.propuesta_origen ?? '');
      const clave = `${concepto}|${origen}`;
      por.set(clave, { concepto, origen, n: (por.get(clave)?.n ?? 0) + 1 });
    }
    return [...por.values()];
  }, [propuestasDelPlano, actividades]);
  async function resolverPropuestas(accion: 'aceptar' | 'rechazar') {
    const ids = propuestasElegidas.map((f) => f.id);
    if (ids.length === 0) return;
    try {
      if (accion === 'aceptar') {
        await aceptarPropuestas.mutateAsync({ planoId: planoElegido, data: { trazo_ids: ids } });
        setAviso(`${ids.length} ${ids.length === 1 ? 'propuesta aceptada' : 'propuestas aceptadas'}: ya miden su concepto.`);
      } else {
        await rechazarPropuestas.mutateAsync({ planoId: planoElegido, data: { trazo_ids: ids } });
        setAviso(`${ids.length} ${ids.length === 1 ? 'propuesta rechazada' : 'propuestas rechazadas'}.`);
      }
      setPropuestasDescartadas(new Set());
    } catch (err) {
      setAviso(`No se pudo ${accion} las propuestas: ${err instanceof Error ? err.message : 'error'}`);
    } finally {
      invalidarTrazos();
    }
  }
  const versionesPrevias = useMemo(() => versionesAnteriores(listaDePlanos, planoElegido), [listaDePlanos, planoElegido]);
  const empalmeVersion = versionesPrevias.find((v) => v.id === empalmeVersionId) ?? versionesPrevias[0];
  const trazosAnteriores = useTrazosDePlanoApiV1PlanosPlanoIdTrazosGet<TrazosDePlanoRespuesta, ErrorApi>(
    empalmeVersion?.id ?? '',
    { query: { enabled: empalmeAbierto && empalmeVersion !== undefined } },
  );
  const fantasmasPorTraer = useMemo(
    () => porTraer(trazosAnteriores.data?.features ?? [], traidos),
    [trazosAnteriores.data, traidos],
  );
  const traerTrazo = useTraerTrazoApiV1TrazosTrazoIdTraerPost<ErrorApi>();
  const enlacesConsulta = useListarEnlacesDeHojaApiV1PlanosPlanoIdEnlacesGet(planoElegido, {
    query: { enabled: planoElegido !== '' },
  });
  const quitarEnlace = useEliminarEnlaceDeHojaApiV1EnlacesDeHojaEnlaceIdDelete<ErrorApi>();
  const enlacesVisibles = useMemo(
    () =>
      (enlacesConsulta.data ?? []).map((e) => ({
        id: e.id,
        x: e.x,
        y: e.y,
        ancho: e.ancho,
        alto: e.alto,
        etiqueta: e.etiqueta,
        destinoId: e.destino_plano_id,
      })),
    [enlacesConsulta.data],
  );
  const hojasDeDestino = useMemo(() => listaDePlanos.filter((p) => p.id !== planoElegido), [listaDePlanos, planoElegido]);
  function usarEnlace(enlace: { id: string; destinoId: string; etiqueta: string }, accion: 'abrir' | 'quitar') {
    if (accion === 'abrir') {
      setPlanoElegido(enlace.destinoId);
      setBorrador([]);
      setSeleccion(null);
      return;
    }
    quitarEnlace.mutate(
      { enlaceId: enlace.id },
      {
        onSuccess: () => {
          setAviso(`Enlace «${enlace.etiqueta}» quitado.`);
          void queryClient.invalidateQueries({
            queryKey: getListarEnlacesDeHojaApiV1PlanosPlanoIdEnlacesGetQueryKey(planoElegido),
          });
        },
        onError: (err) => setAviso(`No se pudo quitar el enlace: ${err.message}`),
      },
    );
  }
  // Otro plano: el empalme y lo elegido no se arrastran.
  useEffect(() => {
    setEmpalmeAbierto(false);
    setFantasmaElegido(null);
    setTraidos(new Set());
    setEmpalmeVersionId('');
  }, [planoElegido]);
  async function traerFantasmas(ids: readonly string[]) {
    if (ids.length === 0 || trayendo) return;
    setTrayendo(true);
    let hechos = 0;
    let distintos = 0;
    try {
      for (const id of ids) {
        const traido = await traerTrazo.mutateAsync({
          trazoId: id,
          data: { plano_destino_id: planoElegido, dx: String(desfaseDeTexto(empalmeDx)), dy: String(desfaseDeTexto(empalmeDy)) },
        });
        hechos += 1;
        if (traido.cambio_la_medida) distintos += 1;
        setTraidos((t) => new Set(t).add(id));
      }
      setFantasmaElegido(null);
      setAviso(
        (hechos === 1 ? 'Trazo traído a esta versión.' : `${hechos} trazos traídos a esta versión.`) +
          (distintos > 0 ? ` ${distintos} cambió su medida respecto a la versión anterior: revísalo.` : ''),
      );
    } catch (err) {
      setAviso(
        `${hechos > 0 ? `Se trajeron ${hechos}; ` : ''}no se pudo traer el siguiente: ${err instanceof Error ? err.message : 'error'}`,
      );
    } finally {
      setTrayendo(false);
      invalidarTrazos();
      if (empalmeVersion) {
        void queryClient.invalidateQueries({
          queryKey: getTrazosDePlanoApiV1PlanosPlanoIdTrazosGetQueryKey(empalmeVersion.id),
        });
      }
    }
  }
  // Los trazos de la medición activa (y de sus submediciones), para resaltarlos en el plano.
  const trazosDeLaMedicion = useMemo(() => {
    if (!medicionActiva) return new Set<string>();
    const ids = idsDeRama(listaDeMediciones, medicionActiva.id);
    return new Set(
      features.filter((f) => f.properties.medicion_id && ids.has(f.properties.medicion_id)).map((f) => f.id),
    );
  }, [medicionActiva, listaDeMediciones, features]);
  // «Solo los trazos de los conceptos elegidos»: sin conceptos elegidos no hay nada
  // que filtrar, y se ve todo.
  const escalaDelPlano = plano?.escala_m_por_unidad != null ? Number(plano.escala_m_por_unidad) : null;
  /** Unidades de plano por metro: lo que convierte un grosor o un tamaño en metros a coordenadas. */
  /** El plano ya cargó y no tiene escala calibrada: no se traza (el conteo de piezas sí). Lo ya trazado no se toca. */
  const sinEscala = plano !== undefined && escalaDelPlano === null;
  const unidadesPorMetro = escalaDelPlano !== null && escalaDelPlano > 0 ? 1 / escalaDelPlano : 1;
  const filtrando = soloElegidos && elegidos.size > 0;
  const featuresVisibles = useMemo(
    () => (filtrando ? trazosDeConceptos(features, elegidos) : features),
    [features, elegidos, filtrando],
  );
  const marcasDelPlanoSolicitud = useMemo(() => {
    // La vista de Control (solo lectura) manda sobre el borrador del residente.
    if (solicitudEnVista) {
      return (marcasDeLaVista.data ?? []).filter((m) => !solicitudEnVista.lineaId || m.linea_id === solicitudEnVista.lineaId);
    }
    return modoSolicitud && borradorSolicitud.data ? (marcasSolicitud.data ?? []) : [];
  }, [solicitudEnVista, marcasDeLaVista.data, modoSolicitud, borradorSolicitud.data, marcasSolicitud.data]);
  const trazosVisibles = useMemo<TrazoVisible[]>(
    () =>
      featuresVisibles.map((f) => ({
        id: f.id,
        geometry: f.geometry,
        porRevisar: f.properties.por_revisar,
        aprobado: f.properties.aprobado_en != null,
        resaltado: trazosDeLaMedicion.has(f.id),
        conColor: filtrando,
        // El color de su medición; sin medición, el de su concepto (para distinguir los trazos de cada concepto).
        ...(() => {
          const deMedicion = f.properties.medicion_id ? coloresDeMedicion.get(f.properties.medicion_id) : undefined;
          const concepto = f.properties.enlaces.find((e) => e.vigente && e.tipo_nodo !== 'prototipo_nodo')?.nodo_id;
          const color = deMedicion ?? (concepto ? colorDeConcepto(concepto) : undefined);
          return color ? { color } : {};
        })(),
        // El cuerpo de una línea con grosor (un muro), pintado con su alineación.
        banda:
          f.properties.grosor_m != null && f.properties.alineacion
            ? bandaDeLinea(
                alargarExtremos(
                  puntosDe(f.geometry),
                  (Number(f.properties.grosor_m) * unidadesPorMetro) / 2,
                  (f.properties.conexiones ?? []).some((c) => c.extremo === 'ini'),
                  (f.properties.conexiones ?? []).some((c) => c.extremo === 'fin'),
                ),
                Number(f.properties.grosor_m) * unidadesPorMetro,
                f.properties.alineacion,
              )
            : undefined,
      })),
    [featuresVisibles, unidadesPorMetro, trazosDeLaMedicion, coloresDeMedicion, filtrando],
  );
  // Las marcas de la solicitud se pintan como una capa propia con su color: no son trazos del proyecto.
  const lineasDelPlano = useMemo(() => trazosDeLineas(colocacion.colocados), [colocacion.colocados]);
  const trazosConMarcas = useMemo<TrazoVisible[]>(
    () => [
      ...trazosVisibles.map((t) => {
        const lineaPrincipal = lineasDelPlano.get(t.id);
        return lineaPrincipal ? { ...t, lineaPrincipal } : t;
      }),
      ...marcasDelPlanoSolicitud.map((m) => ({
        id: `marca-${m.id}`,
        geometry: m.geometry as unknown as TrazoVisible['geometry'],
        porRevisar: false,
        aprobado: false,
        color: COLOR_DE_MARCA_DE_SOLICITUD,
        resaltado: true,
      })),
    ],
    [trazosVisibles, marcasDelPlanoSolicitud, lineasDelPlano],
  );
  // El dibujo del plano (muros, muebles, salidas, tuberías…). Sin escala calibrada no hay metros con qué dibujarlo: se ve como siempre.
  const origenesDeLaHoja = useOrigenesDeLaHojaApiV1PlanosPlanoIdOrigenesDeInstalacionGet(planoElegido, { query: { enabled: planoElegido !== '' } });
  // El muro sin material propio toma el de su plantilla (la misma consulta de arriba, que aquí se pide si algún muro la necesita).
  const plantillasDelDibujo = useListarPlantillasApiV1MuroPlantillasGet({
    query: { enabled: features.some((f) => f.properties.muro_plantilla_id != null && !f.properties.muro_material) },
  });
  const materialDePlantilla = useMemo(() => new Map((plantillasDelDibujo.data ?? []).map((p) => [p.id, p.material])), [plantillasDelDibujo.data]);
  const dibujo = useMemo(
    () =>
      escalaDelPlano !== null && escalaDelPlano > 0
        ? datosDelDibujo(featuresVisibles as unknown as readonly TrazoDeDatos[], colocacion.colocados, {
            unidadesPorMetro, materialDePlantilla, origenes: origenesDeLaHoja.data,
          })
        : null,
    [escalaDelPlano, featuresVisibles, colocacion.colocados, unidadesPorMetro, materialDePlantilla, origenesDeLaHoja.data],
  );
  // «–»: solo mientras la lista «Sin sumar» está a la vista; no se pide el rastro para esto.
  const [filasSinSumar, setFilasSinSumar] = useState<readonly FilaSinSumar[] | null>(null);
  // «Mostrar»: lo apagado se recuerda por usuario en este navegador.
  const usuarioId = sesion?.usuarioId ?? '';
  const apagado = useMemoriaDelCuantificador((s) => s.ocultoPorUsuario?.[usuarioId]);
  const ocultas = useMemo(() => new Set((apagado ?? []) as readonly Categoria[]), [apagado]);
  const trazosApagados = useMemo(() => (dibujo ? trazosOcultos(dibujo.categorias, ocultas) : new Set<string>()), [dibujo, ocultas]);
  /** La misma lista mientras no cambie: los trazos no se vuelven a armar al mover el plano. */
  const trazosALaVista = useMemo(
    () => sinApagados(trazosConMarcas, trazosApagados) as TrazoVisible[],
    [trazosApagados, trazosConMarcas],
  );
  const featuresEnPantalla = useMemo(
    () => sinApagados(featuresVisibles, trazosApagados) as typeof featuresVisibles,
    [featuresVisibles, trazosApagados],
  );
  /** Con lo que engancha al trazar: lo apagado no cuenta; muros y vanos, que solo se atenúan, sí. */
  const geometriasVisibles = useMemo(() => featuresEnPantalla.map((f) => f.geometry), [featuresEnPantalla]);
  const noSuman = useMemo(() => {
    if (!filasSinSumar) return [];
    const avisos = avisosSinSumar(filasSinSumar);
    return featuresEnPantalla.flatMap((f) => {
      const texto = avisos.get(String(f.id));
      const punto = texto ? anclaDe(f.geometry) : null;
      return texto && punto ? [{ id: String(f.id), punto, texto }] : [];
    });
  }, [filasSinSumar, featuresEnPantalla]);
  const notasConsulta = useNotasDePlanoApiV1PlanosPlanoIdNotasGet<
    NotaPlanoDetalleRespuesta[],
    ErrorApi
  >(planoElegido, { query: { enabled: planoElegido !== '' } });
  const listaDeNotas = useMemo(() => notasConsulta.data ?? [], [notasConsulta.data]);
  const notasVisibles = useMemo<NotaVisible[]>(
    () =>
      listaDeNotas.flatMap((n) => {
        const c = n.ubicacion.coordinates;
        return Array.isArray(c) && typeof c[0] === 'number' && typeof c[1] === 'number'
          ? [
              {
                id: n.id,
                punto: [c[0], c[1]] as Punto,
                texto: n.texto,
                porRevisar: n.por_revisar,
                tipo: n.tipo,
                destino: puntoDeGeoJson(n.destino),
              },
            ]
          : [];
      }),
    [listaDeNotas],
  );

  const seleccionado =
    seleccion?.tipo === 'trazo' ? (features.find((f) => f.id === seleccion.id) ?? null) : null;
  /** Todos los trazos elegidos (multiselección), el principal primero; los que ya no existen se descartan. */
  const idsElegidos =
    seleccionado === null
      ? []
      : trazosElegidos(String(seleccionado.id), extras).filter((id) => features.some((f) => String(f.id) === id));
  useEffect(() => {
    if (seleccion === null && extras.size > 0) setExtras(new Set());
  }, [seleccion, extras]);

  /** «Mostrar»: al apagar una clase, lo elegido de ella se suelta, para que no se pueda borrar ni mover sin verlo. */
  function alternarCategoria(c: Categoria) {
    if (dibujo && !ocultas.has(c)) {
      const quedan = sinLoApagado(idsElegidos, dibujo.categorias, c);
      if (quedan.length < idsElegidos.length) {
        setSeleccion(quedan[0] ? { tipo: 'trazo', id: quedan[0] } : null);
        setExtras(new Set(quedan.slice(1)));
        setMenuDelTrazo(null);
      }
    }
    useMemoriaDelCuantificador.getState().alternarOculto(usuarioId, c);
  }
  // Y lo que se elige desde una lista (o con «Ubicar»), o se acaba de colocar, prende su clase: si no, parece que no está.
  const trazosConocidos = useRef<{ readonly plano: string; readonly ids: ReadonlySet<string> } | null>(null);
  const porVerse = useRef(new Set<string>());
  const hayTrazos = trazosConsulta.data !== undefined;
  useEffect(() => {
    if (!hayTrazos) return;
    const antes = trazosConocidos.current;
    if (antes?.plano === planoElegido) for (const id of recienColocados(features, antes.ids)) porVerse.current.add(id);
    else porVerse.current.clear();
    trazosConocidos.current = { plano: planoElegido, ids: new Set(features.map((f) => String(f.id))) };
  }, [hayTrazos, features, planoElegido]);
  useEffect(() => {
    if (!dibujo) return;
    const elegidosAhora = seleccion?.tipo === 'trazo' ? [seleccion.id, ...extras] : [];
    for (const c of porPrender([...elegidosAhora, ...porVerse.current], dibujo.categorias, ocultas)) {
      useMemoriaDelCuantificador.getState().alternarOculto(usuarioId, c);
    }
    // Ya se sabe de qué clase es: no se vuelve a mirar, aunque después se apague.
    for (const id of porVerse.current) if (dibujo.categorias.has(id)) porVerse.current.delete(id);
  }, [dibujo, seleccion, extras, ocultas, usuarioId]);
  const notaElegida =
    seleccion?.tipo === 'nota' ? (listaDeNotas.find((n) => n.id === seleccion.id) ?? null) : null;
  const enlaceAReemplazar = seleccionado?.properties.enlaces.find((e) => e.enlace_id === reemplazando);

  const aprobar = useAprobarTrazoApiV1TrazosTrazoIdAprobarPost<ErrorApi>({
    mutation: {
      onSuccess: () => {
        setAviso('Trazo aprobado.');
        void queryClient.invalidateQueries({
          queryKey: getTrazosDePlanoApiV1PlanosPlanoIdTrazosGetQueryKey(planoElegido),
        });
      },
      onError: (err) => setAviso(`No se pudo aprobar el trazo: ${err.message}`),
    },
  });

  const forma: HerramientaDeTrazo | null = [
    'poligono',
    'rectangulo',
    'circulo',
    'elipse',
    'contorno',
    'rectangulo_l',
    'circulo_l',
    'elipse_l',
    'arco',
    'linea',
    'polilinea',
    'punto',
  ].includes(herramienta)
    ? (herramienta as HerramientaDeTrazo)
    : null;
  /** Las que se cierran solas al dar el último clic; las demás terminan con Enter. */
  const clicsDeLaForma = forma && forma !== 'punto' ? CLICS_DE_FORMA[forma] : undefined;
  /** Dónde funcionan las ayudas: al dibujar, abrir un hueco, estampar un punto y calibrar. */
  const asistida = forma !== null || herramienta === 'muro' || herramienta === 'hueco' || herramienta === 'escala' || herramienta === 'copiar' || herramienta === 'mover';
  /** Solo los tramos rectos se alinean a un ángulo (no las curvas ni los rectángulos, ni la calibración, que mide una distancia cualquiera). */
  const usaOrtogonal =
    herramienta === 'poligono' ||
    herramienta === 'polilinea' ||
    herramienta === 'linea' ||
    herramienta === 'muro' ||
    herramienta === 'hueco' ||
    // El contorno solo alinea sus tramos rectos, no el punto por donde pasa un arco.
    (herramienta === 'contorno' && modoContorno === 'recto' && tramosContorno[tramosContorno.length - 1] !== 'am');

  /** Un hueco solo se abre sobre un área (un polígono trazado, no una línea con grosor). */
  const areaElegida =
    seleccionado !== null && areaDeGeometria(seleccionado.geometry) > 0 ? seleccionado : null;

  /**
   * La pieza que se repite con «Copiar en lote»: un punto, o una forma estampada (un castillo, una
   * columna). Es lo que se cuenta, y lo que se quiere poner en muchos lugares sin volver a llenar
   * sus enlaces.
   */
  const piezaElegida =
    seleccionado !== null &&
    (seleccionado.geometry.type === 'Point' || seleccionado.properties.forma != null)
      ? seleccionado
      : null;

  const agregarHueco = useAgregarHuecoApiV1TrazosTrazoIdHuecosPost<ErrorApi>();
  const eliminar = useEliminarTrazoApiV1TrazosTrazoIdDelete<ErrorApi>();
  const eliminarVarios = useEliminarTrazosApiV1TrazosEliminarPost<ErrorApi>();
  const registrarTrazo = useRegistrarTrazoApiV1PlanosPlanoIdTrazosPost<ErrorApi>();
  const trazarTramo = useTrazarTramoApiV1PlanosPlanoIdRedDeMurosTramosPost<ErrorApi>();
  const moverNodoDeRed = useMoverNodoApiV1RedDeMurosNodosNodoIdPatch<ErrorApi>();
  const trazarDivisoria = useTrazarDivisoriaApiV1PlanosPlanoIdLineasDivisoriasPost<ErrorApi>();
  // La red de muros del plano (2.1): los nodos que se enganchan al trazar y se mueven. Se pide con cualquier herramienta: el dibujo pone los castillos sobre sus tramos.
  const redDeMuros = useVerRedApiV1PlanosPlanoIdRedDeMurosGet(planoElegido, plano ? { version_plano: plano.version } : undefined, {
    query: { enabled: planoElegido !== '' && plano !== undefined },
  });
  const nodosDeLaRed = useMemo(() => redDeMuros.data?.nodos ?? [], [redDeMuros.data]);
  const tramosDeLaRed = useMemo(() => redDeMuros.data?.tramos ?? [], [redDeMuros.data]);
  // Cimentación en red (2.5): la hoja del nivel 0 traza la misma red, con tipo por tramo; la herramienta se llama «Trazar cimentación» ahí.
  const cimentacionDeRed = useVerCimentacionApiV1PlanosPlanoIdCimentacionGet(planoElegido, plano ? { version_plano: plano.version } : undefined, {
    query: { enabled: planoElegido !== '' && plano !== undefined },
  });
  const enCimentacion = cimentacionDeRed.data?.es_cimentacion === true;
  // Castillos de la red (2.2): como la red, con cualquier herramienta.
  const castillosDeLaRed = useVerCastillosApiV1PlanosPlanoIdCastillosGet(planoElegido, plano ? { version_plano: plano.version } : undefined, {
    query: { enabled: planoElegido !== '' && plano !== undefined },
  });
  const partirTramoDeRed = usePartirTramoApiV1RedDeMurosTramosTrazoIdPartirPost<ErrorApi>();
  const colocarCastillo = useColocarCastilloApiV1PlanosPlanoIdCastillosPost<ErrorApi>();
  const moverCastillo = useMoverCastilloApiV1CastillosCastilloIdPatch<ErrorApi>();
  const [partirAlColocar, setPartirAlColocar] = useState(false);
  // Los castillos a escala sobre su muro: el dibujo los lleva siempre; se tocan con «Seleccionar» y con «Trazar muro».
  const tramoElegidoDeLaRed = useMemo(
    () => (seleccion?.tipo === 'trazo' ? tramosDeLaRed.find((t) => t.trazo_id === seleccion.id) : undefined),
    [seleccion, tramosDeLaRed],
  );
  /** Lo que pide el artefacto del muro elegido y sus dos puntas en la planta (para el panel de sus castillos). */
  const pedidoDelMuroElegido = useMemo(
    () => (tramoElegidoDeLaRed ? castillosDeLaRed.data?.pedidos?.find((p) => p.tramo_id === tramoElegidoDeLaRed.trazo_id) : undefined),
    [castillosDeLaRed.data, tramoElegidoDeLaRed],
  );
  const ejeDelMuroElegido = useMemo(() => {
    if (!tramoElegidoDeLaRed) return undefined;
    const ini = nodosDeLaRed.find((n) => n.id === tramoElegidoDeLaRed.nodo_ini_id);
    const fin = nodosDeLaRed.find((n) => n.id === tramoElegidoDeLaRed.nodo_fin_id);
    return ini && fin ? { ini: [ini.x, ini.y] as const, fin: [fin.x, fin.y] as const, largoM: Number(tramoElegidoDeLaRed.largo_m) } : undefined;
  }, [nodosDeLaRed, tramoElegidoDeLaRed]);
  const castillosDelDibujo = useMemo(
    () => castillosEnPlanta(castillosDeLaRed.data?.castillos ?? [], nodosDeLaRed, tramosDeLaRed),
    [castillosDeLaRed.data, nodosDeLaRed, tramosDeLaRed],
  );
  const castillosEnLaPlanta = useMemo(
    () => (herramienta === 'muro' || herramienta === 'seleccionar' ? castillosDelDibujo : []),
    [herramienta, castillosDelDibujo],
  );
  /** El castillo elegido en la planta: sobre él se cambia el tipo, se mueve, se elimina o se restaura. */
  const [castilloElegido, setCastilloElegido] = useState<string | null>(null);
  /** Trazar muro: la cadena de puntos clicados y la fila de tramos por guardar (`colaDeTramos`). */
  const [colaDeMuros] = useState(crearColaDeTramos);
  const muros = useSyncExternalStore(colaDeMuros.suscribir, colaDeMuros.estado);
  /** Trazar muro tiene dos modos: trazar tramos o mover un nodo (dos clics: el nodo y su destino). */
  const [modoDeMuro, setModoDeMuro] = useState<'trazar' | 'mover' | 'divisoria' | 'partir' | 'castillo'>('trazar');
  const [nodoPorMover, setNodoPorMover] = useState<string | null>(null);
  const [divisoriaDesde, setDivisoriaDesde] = useState<{ nodo_id: string } | { x: number; y: number } | null>(null);
  /** Trazando tramos de muro: lo que se ve en curso y a lo que se alinea sale de la fila, no del borrador. */
  const trazandoLaRed = herramienta === 'muro' && modoDeMuro === 'trazar';
  const quitarHueco = useQuitarHuecoApiV1TrazosTrazoIdHuecosHuecoIdDelete<ErrorApi>();
  const transformar = useTransformarTrazosApiV1TrazosTransformarPost<ErrorApi>();
  const colocarVano = useColocarVanoApiV1TrazosTrazoIdVanosPost<ErrorApi>();
  // Fase 2.6: el cancel de baño (una línea dentro de un baño) y el domo (una pieza sobre la losa).
  const colocarCancelDeBano = useColocarCancelDeBanoApiV1PlanosPlanoIdCancelesDeBanoPost<ErrorApi>();
  const colocarDomo = useColocarDomoApiV1PlanosPlanoIdDomosPost<ErrorApi>();
  const [opcionesCarpinteria, setOpcionesCarpinteria] = useState<OpcionesDeCarpinteria>(OPCIONES_DE_CARPINTERIA_INICIALES);
  const versionesDeCarpinteria = useListarVersionesApiV1VanosVersionGet(undefined, { query: { enabled: herramienta === 'cancel_bano' || herramienta === 'domo' } });
  const [vanoElegidoId, setVanoElegidoId] = useState<string | null>(null);
  const [moviendoVano, setMoviendoVano] = useState(false);
  const [elementoAVer, setElementoAVer] = useState<string | null>(null);
  /** «Colocar este elemento» (D-604): lo que se trace nace marcado como este elemento, sin pedir concepto. */
  // El elemento de la biblioteca que se ve en el área de trabajo de la pestaña Elementos.
  const [elementoDeBiblioteca, setElementoDeBiblioteca] = useState<string | null>('MCT-01010');
  // La plantilla de muro que se edita en la pestaña Artefacto (o «nueva»).
  const [plantillaDeMuro, setPlantillaDeMuro] = useState<string | null>(null);
  const [caraMarcada, setCaraMarcada] = useState<{ readonly trazoId: string; readonly lado: 'a' | 'b' } | null>(null);
  const fijarLosa = useFijarLosaApiV1TrazosTrazoIdLosaPut<ErrorApi>();
  const fijarNivelExterior = useFijarNivelExteriorApiV1TrazosTrazoIdNivelExteriorPut<ErrorApi>();
  const zonasDelPlano = useZonasDelPlanoApiV1PlanosPlanoIdZonasDeLosaGet(planoElegido, { query: { enabled: planoElegido !== '' } });
  // Relleno dinámico de azotea (0147): una bajada es un punto del plano y la línea de pendiente, una línea; las guías (líneas de pendiente e hilos de nivel
  // punteados) las genera el servidor y el visor las muestra.
  const agregarBajada = useAgregarBajadaApiV1RellenosDeZonaRellenoIdBajadasPost<ErrorApi>();
  const cambiarBajada = useCambiarBajadaApiV1BajadasDeRellenoBajadaIdPut<ErrorApi>();
  const guiasDeRelleno = useGuiasDeRellenoDelPlanoApiV1PlanosPlanoIdGuiasDeRellenoGet(planoElegido, { query: { enabled: planoElegido !== '' } });
  const guiasVisibles = useMemo(
    () =>
      (guiasDeRelleno.data?.guias ?? []).map((g, i) => ({
        id: `${g.relleno_id}-${i}`, tipo: g.tipo, origen: g.origen, puntos: g.puntos as unknown as Punto[], espesorM: g.espesor_m ?? null,
      })),
    [guiasDeRelleno.data],
  );
  const bajadasVisibles = useMemo(
    () => (guiasDeRelleno.data?.bajadas ?? []).map((b) => ({ id: b.id, punto: [b.x, b.y] as unknown as Punto, rotulo: b.rotulo ?? null })),
    [guiasDeRelleno.data],
  );
  // Elementos, Artefacto y Paramétrico reemplazan el área de trabajo (la derecha) por su pantalla.
  // Mientras se coloca un elemento (D-604) se ve el plano: Esc termina y vuelve la pantalla.
  const pantallaPropia =
    (pestana === 'elementos' || pestana === 'artefacto' || pestana === 'parametrico') && elementoPorColocar === null;
  const agregarLineaConstruida = useAgregarLineaConstruida();
  const ponerElemento = usePonerElementoEnTrazoApiV1TrazosTrazoIdElementoParametricoPut<ErrorApi>();
  const [menuDelVano, setMenuDelVano] = useState<{ id: string; x: number; y: number } | null>(null);
  /** Por línea: el primer clic (sobre qué trazo y a qué distancia de su inicio, en unidades de plano). */
  const [vanoIni, setVanoIni] = useState<{ trazoId: string; distancia: number } | null>(null);
  const versionesDeVano = useListarVersionesApiV1VanosVersionGet(undefined, { query: { enabled: herramienta === 'vano' } });
  const vanosConsulta = useVanosDelPlanoApiV1PlanosPlanoIdVanosGet(planoElegido, {
    query: { enabled: planoElegido !== '', retry: false },
  });
  /** Los vanos del plano ya listos para dibujar: el ancho viene en unidades de plano. */
  const vanosVisibles = useMemo(
    () =>
      (vanosConsulta.data ?? []).map((v) => ({
        id: v.id,
        trazoId: v.trazo_id,
        x: v.x,
        y: v.y,
        angulo: v.angulo,
        anchoPlano: v.ancho_plano,
        clave: v.clave,
        tipo: v.tipo,
        piezas: v.piezas,
        bisagra: v.bisagra,
        ladoHoja: v.lado_hoja,
        aperturaGrados: v.apertura_grados,
        ladoMuro: v.lado_muro,
        grosorPlano: v.grosor_plano,
        anchoM: Number(v.ancho_m),
        altoM: Number(v.alto_m),
        comoAbre: v.como_abre,
      })),
    [vanosConsulta.data],
  );
  const [anguloLibre, setAnguloLibre] = useState('15');

  const refrescarHistorial = () => setVersionHistorial((v) => v + 1);
  /** El id con el que existe hoy un trazo, si se recreó una o varias veces al deshacer y rehacer. */
  const vigente = (id: string): string => {
    let actual = id;
    while (alias.current.has(actual)) actual = alias.current.get(actual) as string;
    return actual;
  };
  function invalidarTrazos() {
    // Lo que miden las mediciones (y cuántos trazos llevan) cambia con cada trazo.
    void queryClient.invalidateQueries({
      queryKey: getListarMedicionesApiV1PlanosPlanoIdMedicionesGetQueryKey(planoElegido),
    });
    void queryClient.invalidateQueries({
      queryKey: getTrazosDePlanoApiV1PlanosPlanoIdTrazosGetQueryKey(planoElegido),
    });
    void queryClient.invalidateQueries({
      queryKey: getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey(obraId),
    });
    // Borrar, mover o deshacer una salida rearma los circuitos de la hoja.
    void queryClient.invalidateQueries({ queryKey: getCuadroDeCircuitosApiV1PlanosPlanoIdCircuitosGetQueryKey(planoElegido) });
    // «Partes: N suben» compara lo medido contra la base.
    void queryClient.invalidateQueries({ queryKey: getDiferenciasDePartesApiV1ObrasObraIdPartesDiferenciasGetQueryKey(obraId) });
    void queryClient.invalidateQueries({
      queryKey: getListarPlanosApiV1ObrasObraIdPlanosGetQueryKey(obraId),
    });
    // La fachada por bandas sigue a los muros reales: cualquier trazo, vano o zona la recalcula.
    void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('fachada-por-bandas') });
    // Los acabados de los muros siguen a la geometría (a qué da cada cara y cuánto mide): vale para este muro y sus vecinos.
    void queryClient.invalidateQueries({ predicate: (q) => /muro\/capas|\/actualizar/.test(JSON.stringify(q.queryKey)) });
  }
  /** Vuelve a registrar un trazo con el mismo cuerpo; el viejo `id` pasa a apuntar al nuevo. */
  async function recrear(original: string, crear: () => Promise<string>) {
    const nuevo = await crear();
    alias.current.set(vigente(original), nuevo);
  }

  /**
   * Cómo volver a crear un trazo que se va a borrar. Uno de artefacto se vuelve a **colocar** (un trazo desnudo ya no contaría nada); los demás se
   * registran con lo que tenían.
   */
  function comoRecrear(feature: (typeof features)[number], wkt: string, planoId: string): () => Promise<string> {
    const puesto = colocacion.colocados.find((c) => c.trazo_id === feature.id);
    const p = feature.properties;
    if (puesto) return colocacion.recolocar(planoId, puesto, wkt, p.version_plano, p.fuente as FuenteTrazo);
    const data = datosParaRecrear(feature, wkt);
    return async () => (await registrarTrazo.mutateAsync({ planoId, data })).trazo_id;
  }
  async function deshacerUltimo() {
    if (trabajandoHistorial) return;
    setTrabajandoHistorial(true);
    try {
      // Lo que aún se está guardando entra antes al historial: Ctrl+Z quita el último clic.
      await colocacion.esperar();
      const a = await historial.deshacer();
      if (a) {
        setSeleccion(null);
        setAviso(`Deshecho: ${a.etiqueta}.`);
        invalidarTrazos();
        colocacion.refrescar();
      }
    } catch (err) {
      setAviso(`No se pudo deshacer: ${err instanceof Error ? err.message : 'error'}`);
    } finally {
      setTrabajandoHistorial(false);
      refrescarHistorial();
    }
  }
  async function rehacerUltimo() {
    if (trabajandoHistorial) return;
    setTrabajandoHistorial(true);
    try {
      const a = await historial.rehacer();
      if (a) {
        setSeleccion(null);
        setAviso(`Rehecho: ${a.etiqueta}.`);
        invalidarTrazos();
        colocacion.refrescar();
      }
    } catch (err) {
      setAviso(`No se pudo rehacer: ${err instanceof Error ? err.message : 'error'}`);
    } finally {
      setTrabajandoHistorial(false);
      refrescarHistorial();
    }
  }

  /** Con la herramienta Borrar, un clic sobre un trazo pide confirmar su borrado; sobre nada, no hace nada. */
  function alElegirEnElPlano(elegido: Seleccion | null, agregar = false) {
    if (agregar && herramienta === 'seleccionar' && elegido?.tipo === 'trazo') {
      const nuevos = alternarEnSeleccion(seleccion?.tipo === 'trazo' ? seleccion.id : null, extras, elegido.id);
      setSeleccion(nuevos.principal === null ? null : { tipo: 'trazo', id: nuevos.principal });
      setExtras(nuevos.extras);
      return;
    }
    if (agregar && elegido === null) return; // Mayús + clic en vacío no suelta lo elegido
    setExtras(new Set());
    if (herramienta === 'borrar') {
      if (elegido?.tipo === 'trazo') {
        setSeleccion(elegido);
        setPorBorrar(elegido.id);
      }
      return;
    }
    setSeleccion(elegido);
  }

  /** Lo que hace falta para volver a crear un trazo igual (deshacer un borrado, copiar una pieza): enlaces vigentes, grosor, pendiente y forma. */
  function datosParaRecrear(feature: (typeof features)[number], wkt: string): TrazoPeticion {
    const p = feature.properties;
    return {
      version_plano: p.version_plano,
      fuente: p.fuente,
      capa: p.capa ?? null,
      geometria_wkt: wkt,
      enlaces: p.enlaces
        .filter((e) => e.vigente)
        .map((e) => ({
          medida: e.medida,
          factor: e.factor,
          ...(e.tipo_nodo === 'actividad'
            ? { actividad_id: e.nodo_id, ...(e.matriz_concepto_id ? { matriz_concepto_id: e.matriz_concepto_id } : {}) }
            : { prototipo_nodo_id: e.nodo_id }),
        })),
      ...(p.grosor_m != null && p.alineacion ? { grosor_m: String(p.grosor_m), alineacion: p.alineacion } : {}),
      ...(p.forma ? { forma: p.forma } : {}),
      ...(p.pendiente_pct != null ? { pendiente_pct: String(p.pendiente_pct) } : {}),
      ...(p.medicion_id ? { medicion_id: p.medicion_id } : {}),
    } as TrazoPeticion;
  }

  async function confirmarBorrado() {
    if (porBorrar === null) return;
    const id = porBorrar;
    setPorBorrar(null);
    const feature = features.find((f) => f.id === id);
    const planoDelTrazo = planoElegido;
    try {
      const r = await eliminar.mutateAsync({ trazoId: id });
      // Con lo que tenía el trazo se puede volver a crear (deshacer); recupera su geometría, sus
      // enlaces vigentes, su grosor y su forma. La aprobación no vuelve: el trazo recreado es nuevo.
      const wkt = feature ? geojsonAWkt(feature.geometry) : null;
      if (feature && wkt) {
        const crear = comoRecrear(feature, wkt, planoDelTrazo);
        historial.registrar({
          etiqueta: 'trazo borrado',
          deshacer: () => recrear(id, crear),
          rehacer: async () => {
            await eliminar.mutateAsync({ trazoId: vigente(id) });
          },
        });
        refrescarHistorial();
      }
      setSeleccion(null);
      colocacion.refrescar();
      const total = r.recalculos[0]?.cantidad_total;
      setAviso(
        total === undefined
          ? 'Trazo borrado.'
          : `Trazo borrado. Cantidad medida del nodo: ${fmtNum(total)}.`,
      );
      void queryClient.invalidateQueries({
        queryKey: getTrazosDePlanoApiV1PlanosPlanoIdTrazosGetQueryKey(planoElegido),
      });
      void queryClient.invalidateQueries({
        queryKey: getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey(obraId),
      });
      void queryClient.invalidateQueries({
        queryKey: getListarPlanosApiV1ObrasObraIdPlanosGetQueryKey(obraId),
      });
    } catch (err) {
      setAviso(err instanceof Error ? err.message : 'No se pudo borrar el trazo.');
    }
  }

  /** Mueve el trazo elegido `dx`, `dy` (unidades del plano); se deshace con el desplazamiento opuesto. */
  async function moverTrazos(ids: readonly string[], dx: number, dy: number) {
    if ((dx === 0 && dy === 0) || ids.length === 0) return;
    try {
      const r = await transformar.mutateAsync({ data: { trazo_ids: [...ids], dx, dy } });
      const vigentes = paraDeshacer(ids, r.trazos);
      historial.registrar({
        etiqueta: ids.length === 1 ? 'trazo movido' : `${ids.length} trazos movidos`,
        deshacer: async () => {
          await transformar.mutateAsync({ data: { trazo_ids: vigentes(), dx: -dx, dy: -dy } });
        },
        rehacer: async () => {
          await transformar.mutateAsync({ data: { trazo_ids: vigentes(), dx, dy } });
        },
      });
      refrescarHistorial();
      setAviso(ids.length === 1 ? 'Trazo movido. Sus medidas no cambian.' : `${ids.length} trazos movidos juntos. Sus medidas no cambian.`);
      invalidarTrazos();
    } catch (err) {
      setAviso(`No se pudo mover el trazo: ${err instanceof Error ? err.message : 'error'}`);
    }
  }

  /** Lo que de verdad se movió: deshacer y rehacer no nombran las líneas que se rehacen solas, que pueden haber cambiado o dejado de existir. */
  function paraDeshacer(ids: readonly string[], respuesta: readonly { trazo_id: string; rehecho?: boolean }[]): () => string[] {
    const rehechos = new Set(respuesta.filter((t) => t.rehecho).map((t) => t.trazo_id));
    const movidos = ids.filter((id) => !rehechos.has(id));
    return () => movidos.map(vigente);
  }

  /** Gira el trazo elegido `grados` (los del servidor) sobre su centro; el pivote devuelto permite deshacerlo exacto. */
  async function girarTrazo(ids: readonly string[], grados: number) {
    if (grados === 0 || ids.length === 0) return;
    // Varios trazos giran **juntos**, sobre el centro del conjunto; uno solo, sobre su propio centro.
    const juntos = ids.length > 1 ? centroDeLosTrazos(ids) : null;
    try {
      const r = await transformar.mutateAsync({
        data: { trazo_ids: [...ids], grados, ...(juntos ? { pivote: juntos } : {}) },
      });
      const vigentes = paraDeshacer(ids, r.trazos);
      const pivote = juntos ?? r.trazos[0]?.pivote ?? null;
      historial.registrar({
        etiqueta: ids.length === 1 ? 'trazo girado' : `${ids.length} trazos girados`,
        deshacer: async () => {
          await transformar.mutateAsync({
            data: { trazo_ids: vigentes(), grados: -grados, ...(pivote ? { pivote } : {}) },
          });
        },
        rehacer: async () => {
          await transformar.mutateAsync({
            data: { trazo_ids: vigentes(), grados, ...(pivote ? { pivote } : {}) },
          });
        },
      });
      refrescarHistorial();
      setAviso(ids.length === 1 ? 'Trazo girado. Sus medidas no cambian.' : `${ids.length} trazos girados juntos. Sus medidas no cambian.`);
      invalidarTrazos();
    } catch (err) {
      setAviso(`No se pudo girar el trazo: ${err instanceof Error ? err.message : 'error'}`);
    }
  }

  /** Una copia de la pieza elegida centrada en `p`: mismos enlaces, misma forma, sin abrir el cajón. */
  async function copiarPieza(p: Punto) {
    if (piezaElegida === null) return;
    const centro = centroDeLaPieza(piezaElegida.geometry);
    if (centro === null) return;
    const dx = p[0] - centro[0];
    const dy = p[1] - centro[1];
    const partes = partesDe(piezaElegida.geometry);
    const exterior = partes.find((x) => x.tipo === 'anillo' && !x.hueco);
    const wkt =
      piezaElegida.geometry.type === 'Point'
        ? aWkt('punto', [p])
        : exterior
          ? aWkt(
              'poligono',
              sinCierre(exterior.puntos).map((v) => [v[0] + dx, v[1] + dy] as Punto),
            )
          : null;
    if (wkt === null) return;
    const planoId = planoElegido;
    const puesto = colocacion.colocados.find((c) => c.trazo_id === piezaElegida.id);
    try {
      let crear: () => Promise<string>;
      if (puesto) crear = await colocacion.copiaDe(planoId, puesto, wkt, piezaElegida.properties.version_plano);
      else {
        const data = datosParaRecrear(piezaElegida, wkt);
        crear = async () => (await registrarTrazo.mutateAsync({ planoId, data })).trazo_id;
      }
      let nuevoId = await crear();
      copias.current += 1;
      historial.registrar({
        etiqueta: 'copia de la pieza',
        deshacer: async () => {
          await eliminar.mutateAsync({ trazoId: vigente(nuevoId) });
        },
        rehacer: async () => {
          const otra = await crear();
          alias.current.set(vigente(nuevoId), otra);
          nuevoId = otra;
        },
      });
      refrescarHistorial();
      setAviso(`Copia ${copias.current} hecha. Sigue dando clic para repetirla; Esc termina.`);
      invalidarTrazos();
    } catch (err) {
      setAviso(`No se pudo copiar la pieza: ${err instanceof Error ? err.message : 'error'}`);
    }
  }

  /** Tras fijar la escala: se avisa, se vuelven a leer los trazos y las cantidades y se rehacen las tomas de los elementos (el sincronizador de tomas), que dependen de ella. */
  function trasCalibrar(r: EscalaRespuesta, verbo: 'calibrada' | 'aplicada') {
    const nodos = r.recalculos.length === 0 ? 'Todavía no hay trazos enlazados que recalcular.' : `Se recalcularon ${r.recalculos.length} ${r.recalculos.length === 1 ? 'nodo' : 'nodos'}.`;
    const base = `Escala ${verbo}: 1 unidad de plano = ${Number(r.escala_m_por_unidad).toPrecision(4)} m. ${nodos}`;
    setAviso(base);
    void queryClient.invalidateQueries({ queryKey: getListarPlanosApiV1ObrasObraIdPlanosGetQueryKey(obraId) });
    void queryClient.invalidateQueries({ queryKey: getTrazosDePlanoApiV1PlanosPlanoIdTrazosGetQueryKey(planoElegido) });
    void queryClient.invalidateQueries({ queryKey: getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey(obraId) });
    sincronizarTomas.mutateAsync({ obraId }).then(
      () => {
        setAviso(`${base} Las tomas de los elementos también se recalcularon.`);
        void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/cuantificacion') });
        void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/matriz') });
      },
      () => undefined,
    );
  }

  // Otra herramienta u otra hoja terminan la cadena, lleguen por donde lleguen; lo ya clicado se sigue guardando.
  useEffect(() => () => colaDeMuros.cortar(), [colaDeMuros, herramienta, planoElegido]);

  function limpiarDibujo() {
    colaDeMuros.cortar();
    setNodoPorMover(null);
    setDivisoriaDesde(null);
    setBorrador([]);
    setTramosContorno([]);
    setHuecoEnCurso([]);
    setFormaEstampada(null);
    setAGuardar(null);
  }

  /** El nodo de la red de muros más cercano a `p` dentro de `tolerancia` (unidades de plano), o `null`. */
  function nodoDeRedCerca(p: Punto, tolerancia: number) {
    let mejor: (typeof nodosDeLaRed)[number] | null = null;
    let distancia = Math.max(tolerancia, 0);
    for (const n of nodosDeLaRed) {
      const d = Math.hypot(n.x - p[0], n.y - p[1]);
      if (d <= distancia) {
        mejor = n;
        distancia = d;
      }
    }
    return mejor;
  }

  /** Un clic sobre un castillo de la planta lo elige y elige también su muro: el panel del muro dice sus castillos. */
  function elegirCastilloEnLaPlanta(id: string) {
    setCastilloElegido(id);
    const c = (castillosDeLaRed.data?.castillos ?? []).find((x) => x.id === id);
    const muro = c?.cargo_tramo_id ?? c?.tramo_id ?? null;
    if (muro) {
      setSeleccion({ tipo: 'trazo', id: muro });
      setExtras(new Set());
    }
  }

  /** Arrastrar un castillo por su muro: se manda al soltar, en metros desde el inicio del muro. */
  async function moverCastilloEnLaPlanta(id: string, donde: { readonly trazoId: string; readonly distanciaPlano: number }) {
    const t = tramosDeLaRed.find((x) => x.trazo_id === donde.trazoId);
    const c = castillosEnLaPlanta.find((x) => x.id === id);
    if (!t || !c) return;
    try {
      await moverCastillo.mutateAsync({ castilloId: id, data: { tramo_id: donde.trazoId, distancia_m: (donde.distanciaPlano * c.metrosPorUnidad).toFixed(3) } });
      setAviso('Castillo movido.');
      refrescarLaRed();
    } catch (err) {
      setAviso(err instanceof Error ? err.message : 'No se pudo mover el castillo.');
    }
  }

  function refrescarLaRed() {
    if (!plano) return;
    invalidarTrazos();
    void queryClient.invalidateQueries({ queryKey: getVerRedApiV1PlanosPlanoIdRedDeMurosGetQueryKey(plano.id) });
    void queryClient.invalidateQueries({ queryKey: getVerCastillosApiV1PlanosPlanoIdCastillosGetQueryKey(plano.id) });
    void queryClient.invalidateQueries({ queryKey: getVerCimentacionApiV1PlanosPlanoIdCimentacionGetQueryKey(plano.id) });
  }

  /**
   * «Trazar muro» (2.1): cada clic agrega un nodo y un tramo que nace con el MURO ACTIVO (el grosor, la alineación, el tipo y el artefacto del panel; el
   * concepto en foco enlaza su medida). Un clic cerca de un nodo existente se engancha a él: ahí se forma la esquina, la T o el cruce. Esc termina.
   */
  async function trazarTramoEn(p: Punto, tolerancia: number) {
    if (!plano) return;
    if (sinEscala) {
      setAviso(AVISO_SIN_ESCALA);
      return;
    }
    const cerca = nodoDeRedCerca(p, tolerancia);
    if (modoDeMuro === 'divisoria') {
      // Línea divisoria (2.4): dos clics. Cierra o parte un recinto sin ser un muro: no genera trazo ni cantidad.
      const punto: Punto = cerca ? [cerca.x, cerca.y] : p;
      if (divisoriaDesde === null) {
        setDivisoriaDesde(cerca ? { nodo_id: cerca.id } : { x: p[0], y: p[1] });
        setBorrador([punto]);
        return;
      }
      const desde = divisoriaDesde;
      setDivisoriaDesde(null);
      setBorrador([]);
      try {
        await trazarDivisoria.mutateAsync({
          planoId: plano.id,
          data: { version_plano: plano.version, desde, hasta: cerca ? { nodo_id: cerca.id } : { x: p[0], y: p[1] } },
        });
        void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/recintos') });
        void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/lineas-divisorias') });
        invalidarTrazos();
        setAviso('Línea divisoria trazada: cierra recintos, no genera muro ni cantidad.');
      } catch (err) {
        setAviso(`No se pudo trazar la línea divisoria: ${err instanceof Error ? err.message : 'error'}`);
      }
      return;
    }
    if (modoDeMuro === 'mover') {
      if (nodoPorMover === null) {
        if (cerca === null) {
          setAviso('Mover nodo: haz clic sobre un nodo del muro (los puntos).');
          return;
        }
        setNodoPorMover(cerca.id);
        setBorrador([[cerca.x, cerca.y]]);
        return;
      }
      const nodoId = nodoPorMover;
      setNodoPorMover(null);
      setBorrador([]);
      try {
        const r = await moverNodoDeRed.mutateAsync({ nodoId, data: { x: p[0], y: p[1] } });
        setAviso(`Nodo movido: se ajustaron ${r.tramos.length} tramo${r.tramos.length === 1 ? '' : 's'}.`);
        refrescarLaRed();
      } catch (err) {
        setAviso(`No se pudo mover el nodo: ${err instanceof Error ? err.message : 'error'}`);
      }
      return;
    }
    if (modoDeMuro === 'partir') {
      const t = tramoBajoElClic(nodosDeLaRed, tramosDeLaRed, p, tolerancia);
      if (t === null) {
        setAviso('Partir tramo: haz clic sobre un tramo del muro, donde quieres el nodo.');
        return;
      }
      try {
        const r = await partirTramoDeRed.mutateAsync({ trazoId: t.trazoId, data: { distancia_m: String(t.distanciaM) } });
        setAviso(`Tramo partido a ${fmtNum(t.distanciaM)} m: nació un nodo (parte una T desde él con «Trazar»).`);
        void r;
        refrescarLaRed();
      } catch (err) {
        setAviso(`No se pudo partir el tramo: ${err instanceof Error ? err.message : 'error'}`);
      }
      return;
    }
    if (modoDeMuro === 'castillo') {
      // Un clic sobre un castillo ya colocado lo elige (no pone otro encima); sus acciones salen en el panel.
      const bajoElClic = castilloBajoElClic(castillosDeLaRed.data?.castillos ?? [], p, tolerancia);
      if (bajoElClic !== null) {
        elegirCastilloEnLaPlanta(bajoElClic.id);
        setAviso(`Castillo ${bajoElClic.elemento_ref} elegido: cambia su tipo, muévelo o quítalo en el panel.`);
        return;
      }
      const sobreTramo = cerca === null ? tramoBajoElClic(nodosDeLaRed, tramosDeLaRed, p, tolerancia) : null;
      if (cerca === null && sobreTramo === null) {
        setAviso('Castillo: haz clic en un nodo o sobre un tramo.');
        return;
      }
      try {
        const r = await colocarCastillo.mutateAsync({
          planoId: plano.id,
          data: cerca
            ? { version_plano: plano.version, nodo_id: cerca.id }
            : { version_plano: plano.version, tramo_id: sobreTramo!.trazoId, distancia_m: String(sobreTramo!.distanciaM), partir: partirAlColocar },
        });
        setAviso(`Castillo colocado${partirAlColocar && !cerca ? ' y tramo partido' : ''}: ${r.tramos.length} tramo${r.tramos.length === 1 ? '' : 's'} cambiaron de largo medido.`);
        refrescarLaRed();
      } catch (err) {
        setAviso(`No se pudo colocar el castillo: ${err instanceof Error ? err.message : 'error'}`);
      }
      return;
    }
    if (grosorUsado === null) {
      setAviso('Trazar muro: elige el grosor del muro activo en el panel de opciones. Esc termina.');
      return;
    }
    // Lo que sigue se toma ahora, con el clic: el tramo puede mandarse después, cuando ya se haya elegido otra cosa.
    const hoja = plano;
    const medida = tipoDelConcepto === 'area' || tipoDelConcepto === 'lineal' ? ('longitud' as const) : null;
    const enlaces =
      conceptoEnFoco && medida && !medicionActiva
        ? [
            {
              actividad_id: conceptoEnFoco,
              ...(matrizActiva ? { matriz_concepto_id: matrizActiva.id } : {}),
              medida,
              factor: '1',
              ...(tipoDelConcepto === 'area' ? { conversion: conversionDeMuro(opcionesMuro, alturaBase, cambiosDeMuro.alt !== undefined) } : {}),
            },
          ]
        : [];
    const datos = {
      version_plano: hoja.version,
      grosor_m: String(grosorUsado),
      alineacion,
      enlaces,
      ...(muroNuevo.plantillaId ? { muro_plantilla_id: muroNuevo.plantillaId } : {}),
      ...(muroNuevo.plantillaId && muroNuevo.nivelId ? { muro_nivel_id: muroNuevo.nivelId } : {}),
      ...(muroNuevo.plantillaId && muroNuevo.etapaId ? { muro_etapa_id: muroNuevo.etapaId } : {}),
      ...(nivelDeTrazo?.id ? { nivel_piso_techo_id: nivelDeTrazo.id } : {}),
    };
    const tipoDeMuro = muroNuevo.tipo;
    colaDeMuros.clic({
      hoja: hoja.id,
      punto: p,
      tolerancia,
      nodo: cerca ? { id: cerca.id, punto: [cerca.x, cerca.y] } : null,
      guardar: async (desde, hasta, sigueEnLaCadena) => {
        const r = await trazarTramo.mutateAsync({ planoId: hoja.id, data: { ...datos, desde, hasta } });
        let sinTipo = '';
        if (tipoDeMuro) {
          // El tramo ya está guardado: si no se le pone el tipo, se dice y la fila sigue.
          await clasificarMuro.mutateAsync({ trazoId: r.trazo_id, data: { tipo: tipoDeMuro } }).catch((err: unknown) => {
            sinTipo = ` No se le puso el tipo de muro: ${err instanceof Error ? err.message : 'error'}`;
          });
        }
        refrescarLaRed();
        const sigue = sigueEnLaCadena() ? ' Sigue con el siguiente nodo; Esc termina.' : '';
        setAviso(`Tramo trazado (${fmtNum(r.recalculos[0]?.cantidad_total)} medidos).${sigue}${sinTipo}`);
        return { nodoIniId: r.nodo_ini_id, nodoFinId: r.nodo_fin_id };
      },
      alFallar: ({ causa, sinGuardar }) => {
        const cuantos = sinGuardar === 1 ? 'No se guardó 1 tramo.' : `No se guardaron ${sinGuardar} tramos.`;
        setAviso(`No se pudo trazar el tramo: ${causa instanceof Error ? causa.message : 'error'} ${cuantos}`);
        refrescarLaRed();
      },
    });
  }

  function cambiarHerramienta(nueva: Herramienta) {
    if (sinEscala && HERRAMIENTAS_QUE_MIDEN.includes(nueva)) {
      setAviso(AVISO_SIN_ESCALA);
      return;
    }
    const esDeTrazo = !['seleccionar', 'mano', 'zoom', 'muro', 'copiar', 'mover', 'vano', 'cancel_bano', 'domo', 'hueco', 'borrar', 'nota', 'escala', 'enlace', 'conteo_auto'].includes(nueva);
    if (esDeTrazo && matrizQueCuenta !== null && !sustitucionConfirmada.current) {
      setPidiendoSustituir(nueva);
      return;
    }
    if (nueva === 'hueco' && areaElegida === null) {
      setAviso('Para abrir un hueco, primero elige el área con la herramienta Seleccionar.');
      return;
    }
    if (nueva === 'copiar' && piezaElegida === null) {
      setAviso('Para copiar en lote, primero elige con Seleccionar el punto o la pieza que quieres repetir.');
      return;
    }
    if (nueva === 'mover' && seleccionado === null) {
      setAviso('Para mover, primero elige el trazo con Seleccionar.');
      return;
    }
    copias.current = 0;
    setHerramienta(nueva);
    limpiarDibujo();
    setCursor(null);
    setAviso(null);
    // Moverse, acercar y abrir un hueco no sueltan lo elegido: el hueco se abre sobre ello.
    if (nueva !== 'seleccionar' && nueva !== 'mano' && nueva !== 'zoom' && nueva !== 'hueco' && nueva !== 'copiar' && nueva !== 'mover' && nueva !== 'vano' && nueva !== 'cancel_bano' && nueva !== 'domo' && nueva !== 'borrar') {
      setSeleccion(null);
    }
  }

  /**
   * Manera 4 «por artefacto» (Presupuesto como catálogo guía, P3): elegir el artefacto en el catálogo lo deja listo para trazar en el plano. El artefacto
   * trae su tipo de muro; el nivel lo identifica la hoja (se suelta cualquier nivel puesto a mano para que el muro nazca en el de la hoja, también al
   * cambiar de hoja); los conceptos que cuantifica se ven en el catálogo. La cantidad la escribe el trazo por los aportes del dominio, no este paso.
   */
  function elegirArtefacto(p: PlantillaDeMuro) {
    const hojaConNivel = nivelDeLaHoja !== null;
    colocacion.elegir(null);
    setMuroNuevo({ ...muroNuevo, plantillaId: p.id, tipo: p.tipo, nivelId: hojaConNivel ? null : muroNuevo.nivelId });
    if (grosorM === null) setGrosorM(GROSOR_DE_MURO_POR_DEFECTO_M);
    if (herramienta !== 'linea' && herramienta !== 'muro') cambiarHerramienta('linea');
    setAviso(
      `Trazando con el artefacto ${p.clave ? `${p.clave} · ` : ''}${p.nombre}${hojaConNivel ? ` en ${nivelDeLaHoja}` : ''}: traza en el plano.`,
    );
  }

  /** Elegir un artefacto general (A2) deja lista la herramienta de su forma: cada trazo lo pone, sin ventana. */
  function elegirGeneral(a: Artefacto) {
    // Una línea principal se traza siguiendo el recorrido: varios clics, y doble clic o Enter la termina.
    cambiarHerramienta(esPorLargo(a) ? 'polilinea' : HERRAMIENTA_DE_LA_FORMA[a.forma]);
    setMuroNuevo({ ...muroNuevo, plantillaId: null });
    setGrosorM(null);
    colocacion.elegir(a);
    setAviso(a.forma === 'vano' ? 'Haz clic en una puerta o ventana ya puesta.' : 'Traza en el plano.');
  }

  /** Un juego deja lista la herramienta Punto: un clic dentro del cuarto lo pone entero. */
  function elegirJuego(j: Juego) {
    cambiarHerramienta('punto');
    setMuroNuevo({ ...muroNuevo, plantillaId: null });
    setGrosorM(null);
    colocacion.elegirJuego(j);
    setAviso('Haz clic dentro del cuarto.');
  }

  /** Borra varios trazos de 200 en 200, cada parte en una transacción y con un solo recálculo. */
  async function borrarJuntos(ids: readonly string[]) {
    const primero = new Set(colocacion.colocados.flatMap((c) => (c.trazo_id ? [c.trazo_id] : [])));
    // Solo importa el orden si no caben en una llamada.
    if (ids.length > POR_LLAMADA) for (const id of await puntosDeSalida(planoElegido)) primero.add(id);
    const hecho = await borrarPorPartes(ids, primero, (parte) => eliminarVarios.mutateAsync({ data: { trazo_ids: parte } }));
    colocacion.refrescar();
    return hecho;
  }

  /** Borra juntos los trazos de lo que se puso de una vez. */
  async function borrarPuestos(ids: readonly string[]) {
    const { error } = await borrarJuntos(ids.map(vigente));
    if (error) throw error;
  }

  function ponerJuego(punto: Punto, version: number) {
    const juego = colocacion.juego;
    if (!juego) return;
    const planoDelJuego = planoElegido;
    const wkt = aWkt('punto', [punto]);
    colocacion.encolar(punto, null, async () => {
      const hecho = await colocacion.colocarJuego(planoDelJuego, juego, wkt, version);
      const ids = hecho.colocados.flatMap((c) => (c.trazo_id ? [c.trazo_id] : []));
      historial.registrar({
        etiqueta: `juego ${juego.nombre} puesto`,
        deshacer: () => borrarPuestos(ids),
        rehacer: async () => {
          const otra = await colocacion.colocarJuego(planoDelJuego, juego, wkt, version);
          otra.colocados.forEach((c, i) => {
            if (c.trazo_id && ids[i]) alias.current.set(vigente(ids[i]!), c.trazo_id);
          });
        },
      });
      refrescarHistorial();
      invalidarTrazos();
      const recorridos = resumirAvisos(hecho.colocados.flatMap((c) => (c.aviso_de_recorrido ? [c.aviso_de_recorrido] : [])));
      setAviso([`${juego.nombre} puesto: ${ids.length} muebles.`, hecho.aviso, ...recorridos].filter(Boolean).join(' '));
    });
  }

  function proponerMuebles(mueble: Artefacto, tipo: string, centros: readonly Punto[], radio: number) {
    const puestos = colocacion.colocados.flatMap((c) =>
      marcasDeArtefactos([c], features).map((m) => ({ punto: m.punto, nombre: c.nombre, esElMismo: c.raiz_id === mueble.raiz_id })),
    );
    const { libres, aviso } = sinLoPuesto(centros, puestos, radio);
    setPropuestos({ mueble, tipo, puntos: libres });
    setAviso(aviso);
  }

  async function aceptarPropuestos() {
    if (!propuestos || !plano) return;
    const { mueble, tipo, puntos } = propuestos;
    const [planoDestino, version] = [planoElegido, plano.version];
    const poner = (cuales: readonly Punto[]) =>
      guardarPorPartes(cuales, (parte) => colocacion.colocarVarios(planoDestino, mueble, parte.map((p) => aWkt('punto', [p])), version, tipo));
    setAceptando(true);
    try {
      const { ids, avisos, guardadas, error } = await poner(puntos);
      const guardados = puntos.slice(0, guardadas);
      if (ids.length > 0) {
        historial.registrar({
          etiqueta: `${ids.length} de ${mueble.nombre} puestos`,
          deshacer: () => borrarPuestos(ids),
          rehacer: async () => {
            const otra = await poner(guardados);
            otra.ids.forEach((nuevo, i) => alias.current.set(vigente(ids[i]!), nuevo));
            if (otra.error) throw otra.error;
          },
        });
        refrescarHistorial();
        invalidarTrazos();
      }
      // Lo que se guardó sale de los propuestos, aunque lo demás falle: aceptar otra vez no lo duplica.
      setPropuestos(guardadas < puntos.length ? { mueble, tipo, puntos: puntos.slice(guardadas) } : null);
      const hecho = `${ids.length} de «${mueble.nombre}» puestos.`;
      const fallo = error ? `Faltan ${puntos.length - guardadas}: ${error instanceof Error ? error.message : 'no se pudieron poner.'}` : null;
      setAviso([hecho, fallo, ...resumirAvisos(avisos)].filter(Boolean).join(' '));
    } finally {
      setAceptando(false);
    }
  }

  /** Un trazo con su artefacto: se guarda de una vez y entra al historial para deshacerlo. */
  function colocarArtefacto(wkt: string, version: number, punto: Punto) {
    const activo = colocacion.activo;
    if (!activo) return;
    const [tipo, planoDelTrazo] = [colocacion.tipo, planoElegido];
    // Los clics rápidos no se pierden: cada uno se dibuja al momento y se guarda en su orden.
    colocacion.encolar(punto, activo, async () => {
      const hecho = await colocacion.colocar(wkt, version, activo, tipo);
      if (!hecho?.trazo_id) return;
      const original = hecho.trazo_id;
      historial.registrar({
        etiqueta: `${activo.nombre} puesto`,
        deshacer: async () => {
          await eliminar.mutateAsync({ trazoId: vigente(original) });
          colocacion.descontar();
        },
        rehacer: () => recrear(original, colocacion.recolocar(planoDelTrazo, hecho, wkt, version, 'pdf')),
      });
      refrescarHistorial();
      invalidarTrazos();
      setAviso([`${activo.nombre} colocado.${avisoDelCircuito(hecho.circuito)}`, ...resumirAvisos(hecho.aviso_de_recorrido ? [hecho.aviso_de_recorrido] : [])].join(' '));
    });
  }

  /** El cancel de baño (fase 2.6): dos clics, los extremos de la línea; el ancho es su largo por la escala y el alto el del tipo (o el propio). Solo dentro de un baño. */
  async function colocarCancelDeBanoEn(p: Punto) {
    if (plano === undefined) return;
    if (opcionesCarpinteria.espacioId === '') {
      setAviso('Elige el baño donde va el cancel (panel de opciones).');
      return;
    }
    if (borrador.length === 0) {
      setBorrador([p]);
      setAviso('Cancel de baño: clic 2 de 2 en el otro extremo.');
      return;
    }
    const desde = borrador[0] as Punto;
    setBorrador([]);
    const version = versionDeLaPieza(versionesDeCarpinteria.data ?? [], 'cancel_bano', opcionesCarpinteria);
    try {
      const r = await colocarCancelDeBano.mutateAsync({
        planoId: planoElegido,
        data: {
          version_plano: plano.version,
          espacio_id: opcionesCarpinteria.espacioId,
          desde: { x: desde[0], y: desde[1] },
          hasta: { x: p[0], y: p[1] },
          version_id: version?.id ?? null,
          alto_m: opcionesCarpinteria.altoM > 0 ? opcionesCarpinteria.altoM : null,
        },
      });
      void queryClient.invalidateQueries({ predicate: (q) => /cuantificacion|canceles-de-bano|vanos-version|espacios/.test(JSON.stringify(q.queryKey)) });
      setAviso(
        `Cancel de baño ${r.clave}: ${Number(r.ancho_m ?? 0)} × ${Number(r.alto_m)} m (${Number(r.area_m2 ?? 0)} m² de subcontrato). ${
          r.concepto ? '' : 'Su tipo aún no tiene concepto por pieza autorizado: no suma piezas. '
        }Sigue dando clic para otro; Esc termina.`,
      );
    } catch (err) {
      setAviso(`No se pudo colocar el cancel de baño: ${err instanceof Error ? err.message : 'error'}`);
    }
  }

  /** El domo (fase 2.6): un clic en su centro; deja su hueco en la losa de la azotea o del entrepiso. */
  async function colocarDomoEn(p: Punto) {
    if (plano === undefined) return;
    const version = versionDeLaPieza(versionesDeCarpinteria.data ?? [], 'domo', opcionesCarpinteria);
    try {
      const r = await colocarDomo.mutateAsync({
        planoId: planoElegido,
        data: { version_plano: plano.version, x: p[0], y: p[1], version_id: version?.id ?? null, angulo_grados: opcionesCarpinteria.anguloGrados },
      });
      void queryClient.invalidateQueries({ predicate: (q) => /cuantificacion|domos|zonas-de-losa|trazos|vanos-version/.test(JSON.stringify(q.queryKey)) });
      setAviso(
        `Domo ${r.clave}: ${Number(r.ancho_m)} × ${Number(r.largo_m)} m, deja ${Number(r.area_m2)} m² de hueco en la losa. ${
          r.concepto ? '' : 'Su tipo aún no tiene concepto por pieza autorizado: no suma piezas. '
        }Sigue dando clic para otro; Esc termina.`,
      );
    } catch (err) {
      setAviso(`No se pudo colocar el domo: ${err instanceof Error ? err.message : 'error'}`);
    }
  }

  /** El vano que se va a colocar con la herramienta Vano (lo que se escribió en el bloque del muro): llena el panel de opciones. */
  function prepararVano(datos: DatosDeVano) {
    setOpcionesVano((o) => ({ ...o, modo: 'punto', tipo: datos.tipo, versionId: null, piezas: datos.piezas }));
    cambiarHerramienta('vano');
  }

  /** Sobre qué muro, línea o área se hizo clic (no depende de lo elegido); `null` si el clic no cae en ninguno. */
  function objetivoDeVano(p: Punto, tolerancia: number) {
    let mejor: { trazoId: string; esArea: boolean; anillo: Punto[]; sobre: NonNullable<ReturnType<typeof proyectarEnPolilinea>>; separacion: number } | null = null;
    for (const f of features) {
      const tipo = String(f.geometry.type);
      if (tipo !== 'LineString' && tipo !== 'Polygon') continue;
      const coords = (f.geometry as { coordinates?: unknown }).coordinates;
      if (!Array.isArray(coords)) continue;
      const anillo = (tipo === 'Polygon' ? (coords[0] as number[][]) : (coords as number[][])).map((c) => [c[0], c[1]] as Punto);
      const sobre = proyectarEnPolilinea(p, anillo);
      if (sobre === null) continue;
      const k = escalaDelPlano !== null && escalaDelPlano > 0 ? escalaDelPlano : 1;
      const mitadGrosor = f.properties.grosor_m != null ? Number(f.properties.grosor_m) / k / 2 : 0;
      let separacion = Math.max(0, sobre.separacion - mitadGrosor);
      if (tipo === 'Polygon' && puntoDentro(p, anillo)) separacion = Math.min(separacion, tolerancia * 0.9);
      if (separacion <= tolerancia && (mejor === null || separacion < mejor.separacion - 1e-9)) {
        mejor = { trazoId: f.id as string, esArea: tipo === 'Polygon', anillo, sobre, separacion };
      }
    }
    return mejor;
  }

  /** Un clic con la herramienta Vano: lo pone en el muro, línea o área bajo el clic, con el ancla y la versión elegidas. */
  async function colocarVanoEn(p: Punto, tolerancia: number) {
    const objetivo = objetivoDeVano(p, tolerancia);
    const o0 = opcionesVano;
    if (objetivo === null) {
      setAviso('Haz clic sobre un tramo de muro: ahí se coloca el vano.');
      return;
    }
    // Fase 2.3: un vano solo se coloca sobre un tramo de la red de muros (el castillo sembrado a mano sigue siendo del muro suelto).
    if (o0.tipo !== 'castillo' && (objetivo.esArea || !tramosDeLaRed.some((t) => t.trazo_id === objetivo.trazoId))) {
      setAviso('Un vano solo se coloca sobre un tramo de muro de la red: traza el muro con «Trazar muro» (o adóptalo a la red) y ponle el vano.');
      return;
    }
    const k = escalaDelPlano !== null && escalaDelPlano > 0 ? escalaDelPlano : 1;
    const trazoId = objetivo.trazoId;
    const existentes = vanosVisibles.filter((v) => v.trazoId === trazoId).map((v) => v.clave);
    const o = opcionesVano;
    const total = (vanoPorLinea: number, nuevo: number) =>
      (vanosConsulta.data ?? []).filter((v) => v.trazo_id === trazoId).reduce((t, v) => t + Number(v.ancho_m) * Number(v.alto_m) * v.piezas, 0) + nuevo + vanoPorLinea;
    let datos: { clave: string; ancho: number; alto: number; antepecho: number; piezas: number; centro: number; lado: number; versionId: string | null };
    if (o.modo === 'punto') {
      const version = versionDelVano(versionesDeVano.data ?? [], o);
      if (!version) {
        setAviso('Aún no cargan las versiones de vano; espera un momento.');
        return;
      }
      const ancho = Number(version.ancho_m);
      const alto = Number(version.alto_m);
      if (!(ancho > 0) || !(alto > 0)) {
        setAviso('El ancho y el alto del vano deben ser mayores que cero.');
        return;
      }
      // «Punto que cae en tu clic»: a lo largo, la izquierda/centro/derecha de lo que se ve en pantalla (hacia la derecha o hacia abajo).
      const dir = direccionDeLaLinea(objetivo.anillo, objetivo.sobre.distancia);
      const haciaDerecha = dir[0] > 1e-9 || (Math.abs(dir[0]) <= 1e-9 && dir[1] > 0) ? 1 : -1;
      const medio = ancho / k / 2;
      const corrimiento = { i: 1, c: 0, d: -1 }[o.ancla.h] * medio * haciaDerecha;
      const largo = largoDe(objetivo.anillo);
      const centro = Math.min(largo, Math.max(0, objetivo.sobre.distancia + corrimiento));
      datos = {
        clave: claveSiguiente(o.tipo, existentes),
        ancho,
        alto,
        antepecho: llevaAntepecho(o.tipo) ? Number(version.antepecho_m) : 0,
        piezas: o.piezas,
        centro,
        lado: { i: 1, c: 0, d: -1 }[o.ancla.v],
        versionId: version.id,
      };
    } else {
      if (!(o.alturaLinea > 0)) {
        setAviso('La altura debe ser mayor que cero.');
        return;
      }
      if (vanoIni === null || vanoIni.trazoId !== trazoId) {
        setVanoIni({ trazoId, distancia: objetivo.sobre.distancia });
        setAviso(`${TIPOS_DE_VANO[o.tipo].nombre} por línea: clic 2 de 2 en el final (altura ${o.alturaLinea} m).`);
        return;
      }
      const ancho = Math.abs(objetivo.sobre.distancia - vanoIni.distancia) * k;
      const centro = (objetivo.sobre.distancia + vanoIni.distancia) / 2;
      setVanoIni(null);
      if (!(ancho > 0)) return;
      datos = {
        clave: claveSiguiente(o.tipo, existentes),
        ancho: Number(ancho.toFixed(3)),
        alto: o.alturaLinea,
        antepecho: llevaAntepecho(o.tipo) ? o.antepechoLinea : 0,
        piezas: 1,
        centro,
        lado: 0,
        versionId: null,
      };
    }
    // El artefacto que lleva: el de su tipo, con o sin marco como se eligió. Por línea no viaja el tipo de vano, así que se dice cuál.
    const delTipo = versionDelVano(versionesDeVano.data ?? [], o)?.artefacto;
    const conMarco = delTipo?.tipos.some((t) => t.clave === o.tipoDeArtefacto) ? o.tipoDeArtefacto : null;
    const artefacto: Pick<VanoPeticion, 'artefacto' | 'sin_artefacto'> =
      o.tipo === 'castillo'
        ? {}
        : o.modo === 'linea'
          ? delTipo?.se_traza_con_id
            ? { artefacto: { artefacto_id: delTipo.se_traza_con_id, tipo: conMarco } }
            : { sin_artefacto: true }
          : conMarco
            ? { artefacto: { tipo: conMarco } }
            : {};
    try {
      const peticion: VanoPeticion = {
        clave: datos.clave,
        tipo: o.tipo,
        ancho_m: datos.ancho,
        alto_m: datos.alto,
        antepecho_m: datos.antepecho,
        piezas: datos.piezas,
        posicion_m: datos.centro * k,
        lado_muro: datos.lado as -1 | 0 | 1,
        // De su tipo salen el concepto por pieza y las jambas (fase 2.3).
        version_id: datos.versionId,
        // Un castillo a mano elige su K del catálogo (cada uno de su tipo); sin elegir, el de la plantilla del muro.
        elemento_ref: o.tipo === 'castillo' && o.elementoRef ? o.elementoRef : null,
        ...artefacto,
      };
      const hecho = await colocarVano.mutateAsync({ trazoId, data: peticion });
      accionesDeVano.colocado(trazoId, peticion, hecho.vano_id);
      void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/vanos') });
      colocacion.refrescar();
      invalidarTrazos();
      const descuento = datos.ancho * datos.alto * datos.piezas;
      setAviso(
        `${datos.clave} ${datos.ancho} × ${datos.alto} m${datos.piezas > 1 ? ` × ${datos.piezas}` : ''} descontado de ${objetivo.esArea ? 'el área' : 'el muro'}: −${descuento.toFixed(2)} m². Total de vanos: −${total(0, descuento).toFixed(2)} m². Sigue dando clic para otro; Esc termina.${hecho.aviso_de_artefacto ? ` ${hecho.aviso_de_artefacto}` : ''}`,
      );
    } catch (err) {
      setAviso(`No se pudo colocar el vano: ${err instanceof Error ? err.message : 'error'}`);
    }
  }

  const accionesDeVano = useAccionesDeVano({
    historial,
    alCambiarHistorial: refrescarHistorial,
    avisar: setAviso,
    alCambiarMedidas: invalidarTrazos,
    vanos: vanosConsulta.data ?? [],
    colocados: colocacion.colocados,
  });
  const vanoElegido = (vanosConsulta.data ?? []).find((v) => v.id === vanoElegidoId) ?? null;
  const artefactosParaBuscar = useListarArtefactosApiV1ArtefactosGet({ query: { enabled: zonaDePlantilla !== null } });
  const colocadoDelTrazo = colocacion.colocados.find((c) => c.trazo_id !== null && c.trazo_id === seleccionado?.id) ?? null;
  const colocadoDelVano = colocacion.colocados.find((c) => c.vano_id !== null && c.vano_id === vanoElegidoId) ?? null;
  const puedeGuardarJuegos = sesion?.rol === 'control_obra' || sesion?.rol === 'costos';
  const puedeTrazarArtefactos = ['residente', 'supervisor', 'control_obra', 'super_intendente', 'costos'].includes(sesion?.rol ?? '');
  const conceptosDeCatalogo = useListarConceptosApiV1ConceptosGet(undefined, { query: { enabled: vanoElegido !== null, staleTime: 60_000 } });
  const murosDelVano = useVerMuroApiV1TrazosTrazoIdMuroGet(vanoElegido?.trazo_id ?? '', {
    query: { enabled: vanoElegido !== null, retry: false },
  });

  /** Se soltó un asa del vano elegido: pegarlo a otro punto del muro, o cambiarle el ancho con el extremo contrario fijo. */
  function ajustarVano(id: string, cambio: { distanciaPlano?: number; anchoPlano?: number; corrimientoPlano?: number }) {
    const v = (vanosConsulta.data ?? []).find((x) => x.id === id);
    if (!v || !(v.ancho_plano > 0)) return;
    const metrosPorUnidad = Number(v.ancho_m) / v.ancho_plano;
    if (cambio.distanciaPlano !== undefined) void accionesDeVano.moverA(v, cambio.distanciaPlano * metrosPorUnidad);
    if (cambio.anchoPlano !== undefined) {
      void accionesDeVano.cambiarAncho(v, cambio.anchoPlano * metrosPorUnidad, (cambio.corrimientoPlano ?? 0) * metrosPorUnidad);
    }
  }

  /** Cómo se llama el muro, la línea o el área: su concepto si lo tiene, si no su capa. */
  function nombreDeTrazoPorId(id: string): string {
    const f = features.find((x) => x.id === id);
    if (!f) return 'el muro';
    const enlace = f.properties.enlaces.find((e) => e.vigente);
    return enlace ? nombreDeNodo(enlace.tipo_nodo, enlace.nodo_id) : (f.properties.capa ?? 'Trazo sin enlace');
  }

  function irAlTrazoDelVano(trazoId: string) {
    setVanoElegidoId(null);
    setSeleccion({ tipo: 'trazo', id: trazoId });
    setExtras(new Set());
  }

  /** Desde «En la obra» o «Sin sumar»: elige el trazo en el plano, en su hoja. */
  function ubicarTrazo(planoId: string, trazoId: string) {
    if (planoId !== planoElegido) {
      setPlanoElegido(planoId);
      setBorrador([]);
    }
    cambiarHerramienta('seleccionar');
    setVanoElegidoId(null);
    setSeleccion({ tipo: 'trazo', id: trazoId });
    setExtras(new Set());
  }

  /** «Trazar» una escalera, un cimiento, una zapata corrida o un muro de concreto: la herramienta Línea, y lo que se trace nace como ese elemento. */
  function construirLinea(c: LineaPorConstruir | null) {
    if (c === null) {
      setZonaPorColocar(null);
      setAviso('Terminó de trazar.');
      return;
    }
    setElementoPorColocar(null);
    setZonaPorColocar(c);
    cambiarHerramienta('linea');
    setAviso(indicacionDeLinea(c));
  }

  /** «Colocar»: elige la herramienta que corresponde al elemento y deja lo que se trace marcado como él. */
  function colocarElemento(e: { id: string; clave: string; tipo: string }) {
    if (elementoPorColocar?.id === e.id) {
      setElementoPorColocar(null);
      setAviso(`Terminó de colocar ${e.clave}.`);
      return;
    }
    const herramientaDelElemento = ({ castillo: 'punto', zapata: 'punto', lineal: 'linea', losa: 'rectangulo' } as const)[e.tipo as 'castillo'];
    if (esLineaPorConstruir(zonaPorColocar)) setZonaPorColocar(null);
    setElementoPorColocar(e);
    cambiarHerramienta(herramientaDelElemento);
    setAviso(
      herramientaDelElemento === 'punto'
        ? `Colocar ${e.clave}: un clic en el plano por cada pieza. Esc termina.`
        : herramientaDelElemento === 'linea'
          ? `Colocar ${e.clave}: traza su eje con Línea; cada trazo suma sus metros. Esc termina.`
          : `Colocar ${e.clave}: traza el área (Rectángulo o Polígono); cada trazo suma sus m². Esc termina.`,
    );
  }

  /**
   * Manera 3 «por elemento» (Presupuesto como catálogo guía, P2): se elige el elemento en la pestaña Elementos, se pasa a Presupuesto y se elige el concepto (o, con
   * doble clic, la matriz a medir); lo que se trace queda ligado al elemento, a la partida y al concepto. Esc (o «Soltar» en el rótulo) termina.
   */
  function trazarPorElemento(e: { id: string; clave: string; nombre: string; tipo: string }) {
    if (elementoPorColocar?.porElemento && elementoPorColocar.id === e.id) {
      setElementoPorColocar(null);
      setAviso(`Dejó de trazar con ${e.clave}.`);
      return;
    }
    const herramientaDelElemento = ({ castillo: 'punto', zapata: 'punto', lineal: 'linea', losa: 'rectangulo' } as const)[e.tipo as 'castillo'];
    if (esLineaPorConstruir(zonaPorColocar)) setZonaPorColocar(null);
    setElementoPorColocar({ id: e.id, clave: e.clave, nombre: e.nombre, tipo: e.tipo, porElemento: true });
    // Hay que elegir el concepto de nuevo: el de un elemento anterior casi nunca sirve para este.
    setConceptoActivo(null);
    setMatrizActiva(null);
    cambiarHerramienta(herramientaDelElemento);
    setPestana('presupuesto');
    setAviso(`Trazar ${e.clave}: elige en Presupuesto el concepto que mide (los de la raya verde son los suyos) y traza en el plano. Esc termina.`);
  }

  /** El clic que sigue a «Mover…»: el vano elegido se pega al punto más cercano de su muro. */
  function soltarVanoEn(p: Punto) {
    setMoviendoVano(false);
    const v = vanoElegido;
    if (!v || !(v.ancho_plano > 0)) return;
    const f = features.find((x) => x.id === v.trazo_id);
    const coords = (f?.geometry as { coordinates?: unknown } | undefined)?.coordinates;
    if (!f || !Array.isArray(coords)) return;
    const anillo = (String(f.geometry.type) === 'Polygon' ? (coords[0] as number[][]) : (coords as number[][])).map((c) => [c[0], c[1]] as Punto);
    const sobre = proyectarEnPolilinea(p, anillo);
    if (sobre) void accionesDeVano.moverA(v, sobre.distancia * (Number(v.ancho_m) / v.ancho_plano));
  }

  /** Elegir un vano (clic con Seleccionar o desde su menú): su detalle reemplaza al del trazo. */
  function elegirVano(id: string | null) {
    if (id !== null && colocacion.activo?.forma === 'vano') {
      const nombre = colocacion.activo.nombre;
      void colocacion.ponerEnVano(id).then((hecho) => {
        if (!hecho) return;
        historial.registrar({ etiqueta: `${nombre} puesto en la puerta o ventana`, ...hecho });
        refrescarHistorial();
        setAviso('Artefacto puesto en la puerta o ventana.');
      });
      return;
    }
    setVanoElegidoId(id);
    if (id !== null) {
      setSeleccion(null);
      setExtras(new Set());
    }
  }

  /** El centro de la caja que contiene a los trazos dados: el pivote común al girarlos juntos. */
  function centroDeLosTrazos(ids: readonly string[]): [number, number] | null {
    const puntos = features
      .filter((f) => ids.includes(String(f.id)))
      .flatMap((f) => partesDe(f.geometry).flatMap((parte) => parte.puntos));
    const caja = cajaDePuntos(puntos);
    return caja ? [(caja.minX + caja.maxX) / 2, (caja.minY + caja.maxY) / 2] : null;
  }

  /** Borrar lo elegido: un trazo pide confirmación en su ventana; varios, juntos y con un solo deshacer. */
  function pedirBorrado() {
    // Un vano elegido se quita sin pedir confirmación: se deshace con Ctrl+Z.
    if (vanoElegido) {
      setVanoElegidoId(null);
      void accionesDeVano.quitar(vanoElegido);
      return;
    }
    if (idsElegidos.length > 1) void borrarVarios(idsElegidos);
    else if (seleccionado) setPorBorrar(seleccionado.id as string);
  }

  async function borrarVarios(ids: readonly string[]) {
    if (!window.confirm(`¿Borrar ${ids.length} trazos con sus enlaces y huecos? Las cantidades se recalculan; se puede deshacer.`)) return;
    const planoDelTrazo = planoElegido;
    // Con lo que tenía cada uno se puede volver a crear; se arma antes de borrar.
    const porRecrear = ids.flatMap((id) => {
      const feature = features.find((f) => f.id === id);
      const wkt = feature ? geojsonAWkt(feature.geometry) : null;
      return feature && wkt ? [{ id, crear: comoRecrear(feature, wkt, planoDelTrazo) }] : [];
    });
    const { borrados, conSuMueble, faltan, error } = await borrarJuntos(ids);
    // Lo que sí se borró se puede deshacer, aunque lo demás falle. Las líneas que se van con su mueble o su salida no se recrean aparte.
    const recrearlos = new Set(borrados.filter((id) => !conSuMueble.includes(id)));
    const hechos = porRecrear.filter((h) => recrearlos.has(h.id));
    const fallo = error ? (error instanceof Error ? error.message : 'error') : null;
    if (hechos.length > 0) {
      historial.registrar({
        etiqueta: `${hechos.length} trazos borrados`,
        deshacer: async () => {
          for (const h of hechos) await recrear(h.id, h.crear);
        },
        rehacer: () => borrarPuestos(hechos.map((h) => h.id)),
      });
      refrescarHistorial();
    }
    setSeleccion(null);
    colocacion.refrescar();
    const parcial = `Se borraron ${borrados.length} trazos y no se borraron ${faltan.length}: ${fallo}`;
    setAviso(!fallo ? `${borrados.length} trazos borrados.` : borrados.length === 0 ? `No se borró ninguno: ${fallo}` : parcial);
    invalidarTrazos();
  }

  function ponerCoordenadas(p: Punto | null) {
    const el = coordenadasRef.current;
    if (!el) return;
    if (p === null) {
      el.textContent = '';
      return;
    }
    // Con el plano calibrado, metros; sin calibrar, unidades de plano. El eje y crece hacia abajo, como el plano.
    const k = escalaDelPlano !== null && escalaDelPlano > 0 ? escalaDelPlano : 1;
    const u = escalaDelPlano !== null && escalaDelPlano > 0 ? 'm' : 'u';
    el.textContent = `x ${(p[0] * k).toFixed(2)} · y ${(p[1] * k).toFixed(2)} ${u}`;
  }

  /**
   * El clic derecho (sin arrastre) con una herramienta de dibujo: termina la figura abierta (polilínea, polígono, contorno,
   * hueco) como Intro, o cancela la que está a medias como Esc. Sin nada en curso no hace nada.
   */
  function clicDerechoDeDibujo() {
    if (herramienta === 'hueco') {
      if (huecoEnCurso.length >= PUNTOS_MINIMOS_DE_HUECO) void cerrarHueco();
      else setHuecoEnCurso([]);
      return;
    }
    if (borrador.length === 0) return;
    const abierta = forma !== null && forma !== 'punto' && clicsDeLaForma === undefined;
    const alcanza =
      forma === 'contorno' ? borrador.length >= 3 : forma !== null && forma !== 'punto' && trazoCompleto(GEOMETRIA_DE[forma as HerramientaDeDibujo], borrador);
    if (abierta && alcanza) {
      terminar();
      return;
    }
    limpiarDibujo();
  }

  function abrirMenuDelTrazo(id: string | null, x: number, y: number) {
    if (!['seleccionar', 'mover'].includes(herramienta)) {
      clicDerechoDeDibujo();
      setMenuDelTrazo(null);
      return;
    }
    if (id === null) {
      setMenuDelTrazo(null);
      return;
    }
    // Un clic derecho sobre un trazo que ya es parte de la multiselección la conserva; sobre otro, la reemplaza.
    if (!idsElegidos.includes(id)) {
      setSeleccion({ tipo: 'trazo', id });
      setExtras(new Set());
    }
    setMenuDelTrazo({ id, x, y });
  }

  function alPunto(p: Punto, tolerancia = 0) {
    setAviso(null);
    if (herramienta === 'nota') {
      if (claseDeNota === 'nota' || claseDeNota === 'texto') {
        setNotaPunto(p);
      } else if (borrador.length === 0) {
        setBorrador([p]); // el primer clic: el inicio de la flecha, o lo que señala la llamada
      } else if (claseDeNota === 'flecha') {
        setNotaPunto(borrador[0] as Punto);
        setNotaDestino(p);
      } else {
        setNotaPunto(p);
        setNotaDestino(borrador[0] as Punto);
      }
      return;
    }
    if (herramienta === 'copiar') {
      void copiarPieza(p);
      return;
    }
    if (herramienta === 'vano') {
      void colocarVanoEn(p, tolerancia);
      return;
    }
    if (herramienta === 'cancel_bano') {
      void colocarCancelDeBanoEn(p);
      return;
    }
    if (herramienta === 'domo') {
      void colocarDomoEn(p);
      return;
    }
    if (herramienta === 'muro') {
      void trazarTramoEn(p, tolerancia);
      return;
    }
    if (herramienta === 'mover') {
      // Dos clics: el punto base y el destino. Al segundo se mueve y se vuelve a Seleccionar.
      const base = borrador[0];
      if (base === undefined) {
        setBorrador([p]);
      } else if (seleccionado !== null) {
        const ids = idsElegidos;
        cambiarHerramienta('seleccionar');
        void moverTrazos(ids, p[0] - base[0], p[1] - base[1]);
      }
      return;
    }
    if (herramienta === 'escala') {
      // Dos puntos de referencia: al segundo se pide la distancia real. Un
      // tercer clic empieza de nuevo.
      const siguiente = borrador.length >= 2 ? [p] : [...borrador, p];
      setBorrador(siguiente);
      if (siguiente.length === 2) setCalibrando(true);
      return;
    }
    if (herramienta === 'conteo_auto') {
      // Dos esquinas del símbolo que se busca; al segundo clic se hace la búsqueda.
      const siguiente = borrador.length >= 2 ? [p] : [...borrador, p];
      setBorrador(siguiente);
      if (siguiente.length === 2) setZonaDePlantilla([siguiente[0] as Punto, siguiente[1] as Punto]);
      return;
    }
    if (herramienta === 'enlace') {
      // Dos esquinas de la zona; al segundo clic se pide a dónde lleva.
      const siguiente = borrador.length >= 2 ? [p] : [...borrador, p];
      setBorrador(siguiente);
      if (siguiente.length === 2) setZonaDeEnlace([siguiente[0] as Punto, siguiente[1] as Punto]);
      return;
    }
    if (herramienta === 'hueco') {
      setHuecoEnCurso((actual) => [...actual, p]);
      return;
    }
    if (!forma) return;
    if (forma === 'punto') {
      if (formaPunto !== null && colocacion.activo === null && colocacion.juego === null) {
        // Un punto con forma: el polígono de la forma, centrado donde se hizo clic.
        cerrarTrazo('poligono', poligonoDeForma(p, formaPunto, unidadesPorMetro), formaPunto);
      } else {
        cerrarTrazo('punto', [p], null);
      }
      return;
    }
    if (forma === 'contorno') {
      // Un clic sobre el primer vértice (la referencia a objetos lo pega exacto) cierra el contorno.
      const primero = borrador[0];
      if (
        primero &&
        borrador.length >= 3 &&
        tramosContorno[tramosContorno.length - 1] !== 'am' &&
        Math.hypot(p[0] - primero[0], p[1] - primero[1]) < 1e-9
      ) {
        cerrarContorno();
        return;
      }
      if (borrador.length > 0) setTramosContorno([...tramosContorno, siguienteTramo(tramosContorno, modoContorno)]);
      setBorrador([...borrador, p]);
      return;
    }
    const ultimo = borrador[borrador.length - 1];
    if (ultimo && colocacion.activo && esPorLargo(colocacion.activo) && Math.hypot(p[0] - ultimo[0], p[1] - ultimo[1]) <= tolerancia / 2) {
      terminar(); // El segundo clic de un doble clic.
      return;
    }
    const clics = [...borrador, p];
    if (clicsDeLaForma !== undefined && clics.length >= clicsDeLaForma) {
      // Rectángulo, círculo, elipse, arco y línea terminan con su último clic.
      const hecha = formaDe(forma as HerramientaDeDibujo, clics, null, baseGrados);
      if (hecha) {
        setBorrador(clics);
        cerrarTrazo(hecha.tipo, hecha.puntos, null);
      }
      return;
    }
    setBorrador(clics);
  }

  /** Cierra el contorno: el último vértice se une al primero y lo dibujado es un área. */
  function cerrarContorno() {
    const anillo = contornoCerrado(borrador, tramosContorno);
    if (anillo) {
      cerrarTrazo('poligono', anillo, null);
    }
  }

  /**
   * Modo Solicitud: la figura cerrada es una MARCA de la solicitud (no un trazo): se mide con la misma regla que un enlace y cae en el borrador.
   * No toca trazos, enlaces, aportes ni cantidades del proyecto.
   */
  function marcarParaSolicitud(tipo: GeometriaBase, puntos: readonly Punto[]) {
    limpiarDibujo();
    if (!plano) return;
    const falta = faltaParaMarcar(objetivoSolicitud);
    if (falta) {
      setAviso(falta);
      return;
    }
    const unidad =
      objetivoSolicitud.tipo === 'extra_catalogo'
        ? actividades.find((a) => a.id === objetivoSolicitud.actividadId)?.unidad
        : null;
    const tipoPedido = tipoDeLoPedido(unidad);
    const medida = medidaDeLaMarca(tipoPedido, tipo);
    if (medida === null) {
      setAviso(motivoDeLaFigura(tipoPedido, tipo) ?? 'Esa figura no mide lo que pides.');
      return;
    }
    if (sinEscala && medida !== 'conteo') {
      setAviso(AVISO_SIN_ESCALA);
      return;
    }
    const altura = alturaTecleada(alturaSolicitud);
    if (altura === null) {
      setAviso('La altura del muro debe ser un número mayor que cero.');
      return;
    }
    const factor = factorDeLaMarca(tipoPedido, tipo, medida, altura);
    marcarEnSolicitud.mutate(
      { planoId: plano.id, data: peticionDeMarca({ objetivo: objetivoSolicitud, herramienta: tipo, puntos, medida, factor }) },
      {
        onSuccess: (r) => {
          invalidarSolicitud();
          setAviso(`Marca guardada en la solicitud (+${fmtNum(r.cantidad_de_la_marca)}). El proyecto no cambió.`);
        },
        onError: (err) => setAviso(`No se pudo marcar: ${err.message}`),
      },
    );
  }

  /**
   * Cierra una figura. Con un destino claro (concepto, matriz o medición activos) el trazo se guarda solo,
   * sin botón (D-588): la cantidad cambia al cerrar. Si falta destino o hay que elegir la medida, abre el cajón.
   */
  function cerrarTrazo(tipo: GeometriaBase, puntos: readonly Punto[], conForma: Forma | null) {
    if (modoSolicitud) {
      marcarParaSolicitud(tipo, puntos);
      return;
    }
    // Un punto sin forma es conteo y no depende de la escala; cualquier otro trazo mide.
    if (sinEscala && (tipo !== 'punto' || conForma !== null)) {
      setAviso(AVISO_SIN_ESCALA);
      limpiarDibujo();
      return;
    }
    if (colocacion.activo && plano && GEOMETRIA_DE_LA_FORMA[colocacion.activo.forma] === tipo && conForma === null) {
      limpiarDibujo();
      colocarArtefacto(aWkt(tipo, puntos), plano.version, puntos[0]!);
      return;
    }
    if (colocacion.juego && plano && tipo === 'punto' && conForma === null) {
      limpiarDibujo();
      ponerJuego(puntos[0]!, plano.version);
      return;
    }
    const abrirCajon = () => {
      setAGuardar({ tipo, puntos });
      if (conForma) setFormaEstampada(conForma);
      setGuardando(true);
    };
    if (!plano) return abrirCajon();
    const conGrosor = tipo === 'linea' && grosorUsado !== null;
    const base = {
      versionPlano: plano.version,
      herramienta: tipo,
      puntos,
      grosorM: tipo === 'linea' ? grosorUsado : null,
      alineacion: conGrosor ? alineacion : null,
      muroPlantillaId: conGrosor ? (muroNuevo.plantillaId ?? null) : null,
      muroNivelId: conGrosor && muroNuevo.plantillaId ? (muroNuevo.nivelId ?? null) : null,
      muroEtapaId: conGrosor && muroNuevo.plantillaId ? (muroNuevo.etapaId ?? null) : null,
      nivelPisoTechoId: conGrosor ? (nivelDeTrazo?.id ?? null) : null,
      pendientePct: tipo === 'linea' ? pendientePct : null,
      forma: conForma,
    };
    let data: TrazoPeticion | null = null;
    let factor = '1';
    if (revestimientoPorColocar && tipo === 'linea') {
      // El largo de un revestimiento: una línea que mide largo × altura en m² para su concepto, ligada al muro y a su cara.
      const r = revestimientoPorColocar;
      const planoId = plano.id;
      // Atómico (F1): el revestimiento nace ligado a su muro y a su cara en la MISMA llamada que el trazo y su enlace (antes: POST y luego
      // PUT; si el segundo fallaba quedaba una línea suelta que medía sin pertenecer a ningún muro).
      const cuerpo: TrazoPeticion = {
        ...trazoPeticion({
          ...base,
          grosorM: null,
          alineacion: null,
          enlaces: [
            {
              actividadId: r.actividadId,
              medida: 'longitud',
              factor: '1',
              conversion: conversionDeMuro({ ...opcionesDeMuroIniciales(), mide: 'eje', alt: String(r.alturaM), partes: [] }, ALTURA_DE_HERRAMIENTA_M),
            },
          ],
        }),
        revestimiento_muro_id: r.muroId,
        revestimiento_cara: r.cara,
      };
      registrarTrazo.mutateAsync({ planoId, data: cuerpo }).then(
        (creado) => {
          alGuardar(creado, { planoId, data: cuerpo });
          invalidarTrazos();
          setAviso(`Revestimiento ${r.clave} en el muro (${r.cara}): ${fmtNum(creado.recalculos[0]?.cantidad_total)} m² medidos del concepto.`);
          setRevestimientoPorColocar(null);
        },
        (err: unknown) => setAviso(`No se pudo guardar el revestimiento: ${err instanceof Error ? err.message : 'error'}`),
      );
      return;
    }
    if (zonaPorColocar) {
      const pedida = zonaPorColocar;
      const esLinea = esLineaPorConstruir(pedida);
      const geometriaPedida = pedida.tipo === 'losa' ? 'poligono' : pedida.tipo === 'pendiente' || esLinea ? 'linea' : 'punto';
      if (geometriaPedida !== tipo) {
        setAviso(
          pedida.tipo === 'losa'
            ? `La losa de «${pedida.nombre}» se traza con un área (Rectángulo o Polígono). Esc termina.`
            : esLineaPorConstruir(pedida)
              ? `${LINEAS_DE_CONSTRUIR[pedida.tipo].nombre} se traza con Línea. Esc termina.`
              : pedida.tipo === 'bajada'
              ? 'La bajada pluvial se coloca con Punto. Esc termina.'
              : pedida.tipo === 'pendiente'
                ? 'La línea de pendiente se traza con Línea, hacia la bajada. Esc termina.'
                : 'El punto de nivel exterior se coloca con Punto. Esc termina.',
        );
        limpiarDibujo();
        return;
      }
      const planoId = plano.id;
      // La línea de pendiente es una línea del plano sin grosor (no es un muro) y sin pendiente propia: solo marca la dirección.
      const cuerpo = trazoPeticion({ ...base, ...(pedida.tipo === 'pendiente' || esLineaPorConstruir(pedida) ? { grosorM: null, alineacion: null, muroPlantillaId: null, pendientePct: null } : {}), enlaces: [] });
      registrarTrazo.mutateAsync({ planoId, data: cuerpo }).then(
        async (r) => {
          alGuardar(r, { planoId, data: cuerpo });
          try {
            if (esLineaPorConstruir(pedida)) {
              setAviso(`${await agregarLineaConstruida(pedida, r.trazo_id)} Sigue trazando; Esc termina.`);
            } else if (pedida.tipo === 'losa') {
              await fijarLosa.mutateAsync({ trazoId: r.trazo_id, data: { zona_id: pedida.zonaId, espesor_m: null } });
              setAviso(`Losa de «${pedida.nombre}» dibujada. Sigue trazando; Esc termina.`);
            } else if (pedida.tipo === 'bajada') {
              await agregarBajada.mutateAsync({ rellenoId: pedida.rellenoId, data: { trazo_id: r.trazo_id } });
              setAviso('Bajada pluvial colocada: el relleno calcula la arenilla con ella. Sigue colocando; Esc termina.');
            } else if (pedida.tipo === 'pendiente') {
              await cambiarBajada.mutateAsync({ bajadaId: pedida.bajadaId, data: { linea_trazo_id: r.trazo_id, rotulo: pedida.rotulo } });
              setAviso('Línea de pendiente trazada hacia la bajada.');
              setZonaPorColocar(null);
            } else {
              await fijarNivelExterior.mutateAsync({ trazoId: r.trazo_id, data: { cota_m: pedida.cotaM, rotulo: pedida.rotulo.trim() || null } });
              setAviso('Punto de nivel exterior colocado. Sigue colocando; Esc termina.');
            }
            invalidarTrazos();
            void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('zonas-de-losa') });
            void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('guias-de-relleno') });
          } catch (err) {
            setAviso(`Trazo guardado, pero no se pudo marcar su rol: ${err instanceof Error ? err.message : 'error'}`);
          }
        },
        (err: unknown) => setAviso(`No se pudo guardar el trazo: ${err instanceof Error ? err.message : 'error'}`),
      );
      return;
    }
    if (elementoPorColocar) {
      // Un castillo o una zapata se colocan con Punto, una trabe con Línea, una losa con un Área.
      const geometriaDelElemento = { castillo: 'punto', zapata: 'punto', lineal: 'linea', losa: 'poligono' }[elementoPorColocar.tipo];
      if (geometriaDelElemento !== tipo) {
        setAviso(`${elementoPorColocar.clave} se coloca con ${geometriaDelElemento === 'punto' ? 'Punto' : geometriaDelElemento === 'linea' ? 'Línea' : 'un área'}. Esc termina.`);
        limpiarDibujo();
        return;
      }
      // Manera 3: sin un concepto del elemento elegido en Presupuesto no se traza (y no se guarda un trazo suelto).
      const guiaPorElemento = elementoPorColocar.porElemento ? (estadoPorElemento ?? { tipo: 'sin_concepto' as const }) : null;
      const avisoPorElemento = guiaPorElemento ? avisoDeTrazoPorElemento(elementoPorColocar, guiaPorElemento) : null;
      if (avisoPorElemento) {
        setAviso(avisoPorElemento);
        limpiarDibujo();
        return;
      }
      const planoId = plano.id;
      const cuerpo = trazoPeticion({ ...base, enlaces: [] });
      const elemento = elementoPorColocar;
      const guia = guiaPorElemento?.tipo === 'listo' ? { concepto_id: guiaPorElemento.conceptoId, actividad_id: guiaPorElemento.actividadId } : {};
      registrarTrazo.mutateAsync({ planoId, data: cuerpo }).then(
        async (r) => {
          alGuardar(r, { planoId, data: cuerpo });
          try {
            await ponerElemento.mutateAsync({ trazoId: r.trazo_id, data: { elemento_id: elemento.id, lados_cimbra: null, ...guia } });
            void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('elementos-parametricos') });
            invalidarTrazos();
            setAviso(
              guiaPorElemento?.tipo === 'listo'
                ? `${elemento.clave} colocado para el concepto ${guiaPorElemento.clave}: el plano suma su receta. Sigue trazando; Esc termina.`
                : `${elemento.clave} colocado: el plano suma su receta. Sigue trazando; Esc termina.`,
            );
          } catch (err) {
            setAviso(`Trazo guardado, pero no se pudo marcar como ${elemento.clave}: ${err instanceof Error ? err.message : 'error'}`);
          }
        },
        (err: unknown) => setAviso(`No se pudo guardar el trazo: ${err instanceof Error ? err.message : 'error'}`),
      );
      return;
    }
    let conversionDeLaLinea: ReturnType<typeof conversionDeMuro> | null = null;
    if (medicionActiva) {
      if (motivoDeIncompatibilidad(medicionActiva.tipo, tipo, conForma !== null) === null) {
        data = trazoPeticion({ ...base, medicionId: medicionActiva.id, enlaces: [] });
      }
    } else if (conceptoEnFoco) {
      const medida = medidaDirecta(tipoDelConcepto, tipo, conGrosor, conForma !== null);
      if (medida) {
        factor = factorDeLaMedida(tipoDelConcepto, tipo, conGrosor, medida, alturaBase);
        // Una línea sobre un concepto en m² nace con la conversión elegida en el panel (Eje / 1 cara / 2 caras × altura).
        if (tipoDelConcepto === 'area' && tipo === 'linea' && medida === 'longitud') {
          conversionDeLaLinea = conversionDeMuro(opcionesMuro, alturaBase, cambiosDeMuro.alt !== undefined);
          factor = '1';
        }
        data = trazoPeticion({
          ...base,
          enlaces: [
            {
              actividadId: conceptoEnFoco,
              ...(matrizActiva ? { matrizId: matrizActiva.id } : {}),
              medida,
              factor,
              ...(conversionDeLaLinea ? { conversion: conversionDeLaLinea } : {}),
            },
          ],
        });
      }
    }
    // Un muro con plantilla y sin concepto en foco: el artefacto enlaza su mampostería (por material y nivel, por el eje); no hace falta elegir la actividad.
    if (!data && conGrosor && muroNuevo.plantillaId && !medicionActiva && !conceptoEnFoco) {
      data = trazoPeticion({ ...base, enlaces: [] });
    }
    if (!data) return abrirCajon();
    const planoId = plano.id;
    const cuerpo = data;
    registrarTrazo.mutateAsync({ planoId, data: cuerpo }).then(
      (r) => {
        alGuardar(r, { planoId, data: cuerpo });
        if (conversionDeLaLinea) {
          // Una línea sobre un concepto en m²: se dice cómo se convirtió el largo en área, y que se puede cambiar.
          setAviso(
            `Línea medida como área: ${textoDeMuro(opcionesMuro, alturaBase, cambiosDeMuro.alt !== undefined)}. ` +
              `Cantidad medida del nodo: ${fmtNum(r.recalculos[0]?.cantidad_total)}. Se cambia en el detalle del trazo.`,
          );
        }
      },
      () => abrirCajon(),
    );
  }

  function quitarUltimoClic() {
    if (trazandoLaRed) {
      colaDeMuros.retroceder();
      return;
    }
    setBorrador((a) => a.slice(0, -1));
    setTramosContorno((t) => t.slice(0, -1));
  }

  function terminar() {
    if (forma === 'contorno') {
      cerrarContorno();
      return;
    }
    if (forma && forma !== 'punto' && trazoCompleto(GEOMETRIA_DE[forma as HerramientaDeDibujo], borrador)) {
      cerrarTrazo(GEOMETRIA_DE[forma as HerramientaDeDibujo], borrador, null);
    }
  }

  /**
   * La ayuda de dibujo: a dónde va de verdad el punto que se apunta. La referencia a objetos manda
   * (cierra exacto contra lo que ya hay); si no hay ninguna cerca, el ortogonal alinea el tramo al
   * ángulo de trabajo. Mayús invierte el ortogonal mientras se mantiene.
   */
  function asistir(bruto: Punto, porPixel: number) {
    const enCurso = herramienta === 'hueco' ? huecoEnCurso : trazandoLaRed ? muros.cadena : borrador;
    const desde = enCurso.length > 0 ? (enCurso[enCurso.length - 1] as Punto) : null;
    const referencia = referenciasOn
      ? buscarReferencia(
          { geometrias: geometriasVisibles, enCurso: enCurso.length > 0 ? [enCurso] : [] },
          bruto,
          10 * porPixel,
          referencias,
          desde,
        )
      : null;
    if (referencia) return { punto: referencia.punto, referencia };
    if (desde && usaOrtogonal && ortogonal !== mayus.current) {
      return { punto: ajustarAngulo(desde, bruto, { pasoGrados, baseGrados }), referencia: null };
    }
    return { punto: bruto, referencia: null };
  }

  /** Cierra el hueco en curso: lo manda al servidor, que lo resta del área y recalcula. */
  async function cerrarHueco() {
    if (!areaElegida || huecoEnCurso.length < PUNTOS_MINIMOS_DE_HUECO) return;
    try {
      const r = await agregarHueco.mutateAsync({
        trazoId: areaElegida.id,
        data: { geometria_wkt: aWkt('poligono', huecoEnCurso) },
      });
      setHuecoEnCurso([]);
      const areaId = areaElegida.id;
      const wkt = aWkt('poligono', huecoEnCurso);
      let huecoId = r.hueco_id;
      historial.registrar({
        etiqueta: 'hueco abierto',
        deshacer: async () => {
          await quitarHueco.mutateAsync({ trazoId: vigente(areaId), huecoId });
        },
        rehacer: async () => {
          const nuevo = await agregarHueco.mutateAsync({ trazoId: vigente(areaId), data: { geometria_wkt: wkt } });
          huecoId = nuevo.hueco_id;
        },
      });
      refrescarHistorial();
      const total = r.recalculos[0]?.cantidad_total;
      setAviso(
        total === undefined
          ? 'Hueco abierto: el área ya lo descuenta.'
          : `Hueco abierto. Cantidad medida del nodo: ${fmtNum(total)}.`,
      );
      void queryClient.invalidateQueries({
        queryKey: getTrazosDePlanoApiV1PlanosPlanoIdTrazosGetQueryKey(planoElegido),
      });
      void queryClient.invalidateQueries({
        queryKey: getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey(obraId),
      });
    } catch (err) {
      setAviso(err instanceof Error ? err.message : 'No se pudo abrir el hueco.');
    }
  }

  function terminarArtefacto() {
    colocacion.elegir(null);
    cambiarHerramienta('seleccionar');
  }
  // Esc termina de trazar con el artefacto (con un trazo a medias, primero lo descarta el atajo de dibujo); otra herramienta también.
  // Se registra una sola vez mientras hay artefacto: si se volviera a registrar en cada render, el atajo de dibujo (que pinta antes) lo quitaría a media tecla.
  const alEsc = useRef(() => {});
  alEsc.current = () => {
    if (borrador.length === 0) terminarArtefacto();
  };
  const trazandoArtefacto = colocacion.activo !== null || colocacion.juego !== null;
  useEffect(() => {
    if (!trazandoArtefacto) return;
    const cerrar = (e: KeyboardEvent) => {
      if (e.key === 'Escape') alEsc.current();
    };
    window.addEventListener('keydown', cerrar);
    return () => window.removeEventListener('keydown', cerrar);
  }, [trazandoArtefacto]);
  useEffect(() => {
    if (colocacion.activo && !herramientaDeArtefacto(colocacion.activo.forma, herramienta)) colocacion.elegir(null);
    if (colocacion.juego && herramienta !== 'punto') colocacion.elegir(null);
    // Solo cuando cambia la herramienta: al elegir el artefacto ya se puso la suya.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [herramienta]);

  // Un vano elegido se suelta con Esc, al cambiar de herramienta (salvo Seleccionar) o de plano.
  useEffect(() => {
    if (vanoElegidoId === null) return;
    const cerrar = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setVanoElegidoId(null);
        setMenuDelVano(null);
        setMoviendoVano(false);
      }
    };
    window.addEventListener('keydown', cerrar);
    return () => window.removeEventListener('keydown', cerrar);
  }, [vanoElegidoId]);
  useEffect(() => {
    if (herramienta !== 'seleccionar') setVanoElegidoId(null);
  }, [herramienta]);
  useEffect(() => {
    setVanoElegidoId(null);
    setMoviendoVano(false);
  }, [planoElegido]);

  useEffect(() => {
    if (menuDelTrazo === null) return;
    const cerrar = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMenuDelTrazo(null);
        setMenuDelVano(null);
        setVanoElegidoId(null);
        setElementoPorColocar(null);
      }
    };
    window.addEventListener('keydown', cerrar);
    return () => window.removeEventListener('keydown', cerrar);
  }, [menuDelTrazo, setElementoPorColocar]);

  // Atajos mientras se dibuja. El efecto se rearma con cada cambio del borrador:
  // los manejadores leen el estado de este render, no uno viejo.
  useEffect(() => {
    const dibujando = forma !== null || herramienta === 'muro' || herramienta === 'hueco' || herramienta === 'copiar' || herramienta === 'mover' || herramienta === 'vano' || herramienta === 'cancel_bano' || herramienta === 'domo' || herramienta === 'nota';
    if (!dibujando || guardando || subiendoPlano || notaPunto !== null || reemplazando !== null) return;
    function alTeclear(e: KeyboardEvent) {
      const destino = e.target as HTMLElement | null;
      if (destino && /^(INPUT|SELECT|TEXTAREA)$/.test(destino.tagName)) return;
      if (e.key === 'Enter') {
        e.preventDefault();
        if (herramienta === 'hueco') void cerrarHueco();
        else terminar();
      } else if (e.key === 'Backspace') {
        e.preventDefault();
        if (herramienta === 'hueco') setHuecoEnCurso((actual) => actual.slice(0, -1));
        else quitarUltimoClic();
      } else if (e.key.toLowerCase() === 't' && herramienta === 'contorno') {
        setModoContorno((m) => (m === 'recto' ? 'arco' : 'recto'));
      } else if (e.key === 'Escape') {
        if (herramienta === 'copiar' || herramienta === 'vano' || herramienta === 'cancel_bano' || herramienta === 'domo' || herramienta === 'muro' || (herramienta === 'mover' && borrador.length === 0)) {
          cambiarHerramienta('seleccionar');
        } else limpiarDibujo();
      }
    }
    window.addEventListener('keydown', alTeclear);
    return () => window.removeEventListener('keydown', alTeclear);
    // `cerrarHueco` y `limpiarDibujo` leen estado del render: se rearma con él.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [forma, herramienta, borrador, huecoEnCurso, guardando, subiendoPlano, notaPunto, reemplazando, areaElegida]);

  function alGuardar(
    resultado: TrazoRespuesta,
    solicitud: { readonly planoId: string; readonly data: TrazoPeticion },
  ) {
    const original = resultado.trazo_id;
    historial.registrar({
      etiqueta: 'trazo guardado',
      deshacer: async () => {
        await eliminar.mutateAsync({ trazoId: vigente(original) });
      },
      rehacer: () => recrear(original, async () => (await registrarTrazo.mutateAsync(solicitud)).trazo_id),
    });
    refrescarHistorial();
    setGuardando(false);
    limpiarDibujo();
    if (muroNuevo.tipo && solicitud.data.grosor_m != null) {
      // Un muro nace ya clasificado con el tipo que se eligió en el panel de la línea.
      const plantillaId = muroNuevo.plantillaId ?? null;
      void clasificarMuro
        .mutateAsync({ trazoId: resultado.trazo_id, data: { tipo: muroNuevo.tipo } })
        .then(async () => {
          if (!plantillaId) return;
          // Un muro que nace con plantilla coloca sus castillos ubicados: toman la altura y el nivel del muro (Ola 4C).
          let avisosDeLaMamposteria: readonly string[] = [];
          try {
            const elegida = await elegirPlantillaDelMuro.mutateAsync({
              trazoId: resultado.trazo_id,
              data: { plantilla_id: plantillaId, nivel_id: muroNuevo.nivelId ?? null, etapa_id: muroNuevo.etapaId ?? null },
            });
            avisosDeLaMamposteria = elegida.mamposteria?.avisos ?? [];
            const puesto = await colocarPlantillaDelMuro.mutateAsync({ trazoId: resultado.trazo_id });
            setAviso(
              [`Muro con plantilla: ${puesto.colocados} castillo${puesto.colocados === 1 ? '' : 's'} colocado${puesto.colocados === 1 ? '' : 's'}.`, ...avisosDeLaMamposteria].join(' '),
            );
          } catch (err) {
            // Una plantilla sin castillos ubicados (un muro confinado) no coloca nada: el muro queda con ella y sus elementos se cuentan.
            setAviso(['Muro con plantilla.', ...avisosDeLaMamposteria, err instanceof Error ? err.message : ''].join(' ').trim());
          } finally {
            void queryClient.invalidateQueries({
              predicate: (q) => /vanos|trazos|cuantificacion|elementos-parametricos|muro/.test(JSON.stringify(q.queryKey)),
            });
          }
        })
        .catch((err: unknown) => setAviso(`Trazo guardado, pero no se pudo clasificar el muro: ${err instanceof Error ? err.message : 'error'}`));
    }
    const total = resultado.recalculos[0]?.cantidad_total;
    setAviso(
      resultado.enlace_ids.length === 0
        ? 'Trazo guardado, todavía sin enlace a ninguna actividad.'
        : `Trazo guardado. Cantidad medida del nodo: ${fmtNum(total)}.`,
    );
    void queryClient.invalidateQueries({
      queryKey: getTrazosDePlanoApiV1PlanosPlanoIdTrazosGetQueryKey(planoElegido),
    });
    void queryClient.invalidateQueries({
      queryKey: getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey(obraId),
    });
    void queryClient.invalidateQueries({
      queryKey: getListarPlanosApiV1ObrasObraIdPlanosGetQueryKey(obraId),
    });
    void queryClient.invalidateQueries({
      queryKey: getListarMedicionesApiV1PlanosPlanoIdMedicionesGetQueryKey(planoElegido),
    });
  }

  const porActividad = useMemo(() => new Map(actividades.map((a) => [a.id, a])), [actividades]);
  const porNodoDePrototipo = useMemo(
    () => new Map(nodosDePrototipo.map((n) => [n.id, n.etiqueta])),
    [nodosDePrototipo],
  );
  /** Nombre legible del nodo de un enlace, sea actividad o nodo de prototipo. */
  const nombreDeNodo = (tipo: string, id: string): string =>
    tipo === 'prototipo_nodo'
      ? (porNodoDePrototipo.get(id) ?? `Nodo de prototipo ${id.slice(0, 8)}`)
      : etiquetaActividad(porActividad.get(id), id);
  /** Lo que la pestaña «Trazos» necesita para nombrar y colorear cada trazo. */
  const opcionesDeLaListaDeTrazos = {
    nombreDeNodo,
    nombreDeMedicion: (id: string) => listaDeMediciones.find((m) => m.id === id)?.nombre,
    nombreDeEspacio: (id: string) => espaciosDeLaObra.find((e) => e.id === id)?.nombre,
    colorDe: (f: (typeof features)[number]) => {
      const deMedicion = f.properties.medicion_id ? coloresDeMedicion.get(f.properties.medicion_id) : undefined;
      const concepto = f.properties.enlaces.find((e) => e.vigente && e.tipo_nodo !== 'prototipo_nodo')?.nodo_id;
      return deMedicion ?? (concepto ? colorDeConcepto(concepto) : undefined);
    },
  };
  const arbol = useMemo(
    () => arbolDeCuantificacion(actividades, estado.data ?? []),
    [actividades, estado.data],
  );

  const conceptoEnFoco = conceptoActivo ?? actividadFocoId;
  const filaDeFoco = conceptoEnFoco
    ? (estado.data ?? []).find((n) => n.nodo_id === conceptoEnFoco)
    : undefined;
  const actividadDeFoco = conceptoEnFoco ? porActividad.get(conceptoEnFoco) : undefined;
  // La matriz que da la cantidad del concepto en foco (D-636): trazar directo sobre él pide confirmar que el trazo la sustituye.
  const matricesDelFoco = useMatricesDeLaActividadApiV1ActividadesActividadIdMatricesGet(conceptoEnFoco ?? '', {
    query: { enabled: !!conceptoEnFoco && matrizActiva === null, retry: false },
  });
  const matrizQueCuenta = matrizActiva === null ? (matricesDelFoco.data?.matriz_cuenta_id ?? null) : null;
  const [pidiendoSustituir, setPidiendoSustituir] = useState<Herramienta | null>(null);
  const sustitucionConfirmada = useRef(false);
  const ponerMatrizQueCuenta = usePonerMatrizQueCuentaApiV1ActividadesActividadIdMatrizQueCuentaPut<ErrorApi>();
  async function sustituirYTrazar() {
    const herramientaPedida = pidiendoSustituir;
    setPidiendoSustituir(null);
    if (herramientaPedida === null || !conceptoEnFoco) return;
    try {
      await ponerMatrizQueCuenta.mutateAsync({ actividadId: conceptoEnFoco, data: { matriz_concepto_id: null } });
      void queryClient.invalidateQueries({
        predicate: (q) => /\/matrices|\/cuantificacion|\/trazos|\/mediciones/.test(JSON.stringify(q.queryKey)),
      });
      sustitucionConfirmada.current = true;
      cambiarHerramienta(herramientaPedida);
      setAviso('El concepto cuenta ahora con su propio trazo; la matriz conserva los suyos.');
    } catch (err) {
      setAviso(`No se pudo sustituir la matriz: ${err instanceof Error ? err.message : 'error'}`);
    } finally {
      sustitucionConfirmada.current = false;
    }
  }
  /** El tipo de medición que pide el concepto en foco (por su unidad) y el bloque de herramientas que le toca. */
  // Manera 3 «por elemento»: los conceptos que toman del elemento elegido, si lo que se eligió en Presupuesto sirve y la versión vigente de ese concepto.
  const porElemento = elementoPorColocar?.porElemento ? elementoPorColocar : null;
  const conceptosDelElementoPorTrazar = useConceptosDelElementoApiV1ElementosParametricosElementoIdConceptosGet(porElemento?.id ?? '', {
    query: { enabled: porElemento !== null },
  });
  const conceptosDelElemento = useMemo(() => conceptosDelElementoPorTrazar.data ?? [], [conceptosDelElementoPorTrazar.data]);
  const delElemento = useMemo(() => (porElemento ? idsDeConceptosDelElemento(conceptosDelElemento) : undefined), [porElemento, conceptosDelElemento]);
  const estadoPorElemento = porElemento
    ? estadoDelTrazoPorElemento(
        conceptosDelElemento,
        conceptoEnFoco && actividadDeFoco
          ? { actividadId: conceptoEnFoco, conceptoId: actividadDeFoco.concepto_id ?? null, matrizId: matrizActiva?.id ?? null }
          : null,
        matrizActiva?.clave ?? actividadDeFoco?.concepto_clave ?? null,
      )
    : null;
  const versionesDelConceptoPorTrazar = useVersionesDelConceptoApiV1ConceptosConceptoIdVersionesPorParametroGet(
    estadoPorElemento?.tipo === 'listo' ? estadoPorElemento.conceptoId : '',
    { query: { enabled: estadoPorElemento?.tipo === 'listo' } },
  );
  const tipoDelConcepto = tipoDeMedicion(matrizActiva ? matrizActiva.unidad : actividadDeFoco?.unidad);
  const unidadEnFoco = matrizActiva ? matrizActiva.unidad : actividadDeFoco?.unidad;
  // Con una medición activa manda su tipo; si no, el del concepto que se mide.
  const bloqueActivo = medicionActiva ? medicionActiva.tipo : bloqueDeTipo(tipoDelConcepto);
  // Un concepto lineal (ml: bastones, trabes) mide el largo de la línea: el grosor que haya quedado en las opciones
  // solo vale para un muro (m²) y no debe volver «muro» lo que se traza para medir largo.
  const grosorUsado = (medicionActiva ? medicionActiva.tipo : tipoDelConcepto) === 'lineal' ? null : grosorM;

  // El nivel de la hoja (fase 3.1): la paleta Construir se filtra por él. Una hoja sin nivel no filtra nada.
  const nivelesDeLaObra = useNivelesDeLaObraApiV1ObrasObraIdNivelesGet(obraId, { query: { enabled: obraId !== '' } });
  // Las cotas del nivel (fase 3.2): el engrane de la barra de niveles y el de la pestaña Planos abren el mismo editor.
  const nivelesDelCatalogo = useListarNivelesApiV1NivelesGet({ query: { enabled: obraId !== '' } });
  const filasDeLosNiveles = useMemo(
    () => filasDeNiveles(nivelesDelCatalogo.data ?? [], nivelesDeLaObra.data?.niveles ?? []),
    [nivelesDelCatalogo.data, nivelesDeLaObra.data],
  );
  const [nivelEnEdicionId, setNivelEnEdicion] = useState<string | null>(null);
  // Los niveles por altura de piso a techo (D-662): el que se eligió para trazar se conserva al cambiar de hoja de la misma planta y lo llevan los muros nuevos.
  const nivelesDePisoATecho = useNivelesDeLaObra(obraId);
  const [nivelElegidoId, setNivelElegidoId] = useState<string | null>(null);
  const [altaDeNivelAbierta, setAltaDeNivelAbierta] = useState(false);
  const nivelDeTrazo = nivelActivo(nivelesDePisoATecho.data?.niveles ?? [], plano?.nivel_de_obra_id ?? null, nivelElegidoId);
  // La fila viva, no una copia del clic: al guardar, el editor que se abra enseguida no debe mostrar las cotas de antes de que llegue la lectura nueva.
  const nivelEnEdicion = filasDeLosNiveles.find((f) => f.nivelId === nivelEnEdicionId) ?? null;
  const asignarNivelAlPlano = useAsignarNivelAlPlanoApiV1PlanosPlanoIdNivelPut<ErrorApi>();
  /** El nivel de la hoja de plano (su descripción), o `null` si la hoja no tiene nivel: es el que identifica el artefacto al trazar. */
  const nivelDeLaHoja: string | null = nivelesDeLaObra.data?.niveles.find((n) => n.id === plano?.nivel_de_obra_id)?.descripcion ?? null;
  const tipoDeNivelDeLaHoja: TipoDeNivel | null =
    enCimentacion
      ? 'cimentacion'
      : (nivelesDeLaObra.data?.niveles.find((n) => n.id === plano?.nivel_de_obra_id)?.tipo ?? null);
  // Con su propia clave: si compartiera la de la pestaña (que se monta después), esa pestaña vería datos «frescos» de la paleta y no
  // pediría la lista al abrirse, y un elemento creado desde otra sesión no aparecería. Las invalidaciones por texto la alcanzan igual.
  const elementosColocables = useListarElementosParametricosApiV1ElementosParametricosGet({
    query: { queryKey: [...getListarElementosParametricosApiV1ElementosParametricosGetQueryKey(), 'paleta'] },
  });
  const herramientasDeLaHoja = herramientasDelNivel(puedeAnotar ? [...HERRAMIENTAS, HERRAMIENTA_NOTA] : HERRAMIENTAS, tipoDeNivelDeLaHoja);
  const herramientasDisponibles: readonly Herramienta[] = modoSolicitud ? herramientasEnSolicitud(herramientasDeLaHoja) : herramientasDeLaHoja;

  // Al cambiar de hoja a otro nivel, una herramienta que ya no se ofrece (el vano en la cimentación) se suelta.
  useEffect(() => {
    if (!herramientasDisponibles.includes(herramienta)) setHerramienta('seleccionar');
  }, [herramientasDisponibles, herramienta, setHerramienta]);

  function alternar(clave: ClaveDeInterruptor) {
    if (clave === 'medidas') setMostrarMedidas(!mostrarMedidas);
    else if (clave === 'cotas') setMostrarCotas(!mostrarCotas);
    else if (clave === 'datos') setDatosAbiertos(!datosAbiertos);
    else if (clave === 'volumen') abrirVolumen();
    else if (clave === 'takeoff') setTakeoffAbierto(fondoUrl !== null && !sinEscala && !takeoffAbierto);
    else if (clave === 'escalaAuto') setProponiendoEscala(esPdf && archivo.data?.url !== undefined);
    else if (clave === 'empalme') {
      if (versionesPrevias.length > 0 || empalmeAbierto) setEmpalmeAbierto(!empalmeAbierto);
    }
    else if (elegidos.size > 0 || soloElegidos) setSoloElegidos(!soloElegidos);
  }

  const interruptores: readonly Interruptor[] = [
    { clave: 'medidas', activo: mostrarMedidas, atajo: 'M', descripcion: 'Mostrar medidas: puntos numerados, áreas y huecos (M)' },
    { clave: 'cotas', activo: mostrarCotas, atajo: 'C', descripcion: 'Cota: la longitud de cada tramo (C)' },
    {
      clave: 'soloElegidos',
      activo: soloElegidos,
      deshabilitado: elegidos.size === 0 && !soloElegidos,
      descripcion:
        elegidos.size > 0 || soloElegidos
          ? 'Ver solo los trazos de los conceptos elegidos en el árbol'
          : 'Elige conceptos en el árbol para ver solo sus trazos',
    },
    { clave: 'volumen', activo: volumenAbierto, descripcion: 'Calcular volumen del trazo elegido' },
    { clave: 'datos', activo: datosAbiertos, atajo: 'D', descripcion: 'Cuadro de datos: resumen de las medidas en pantalla (D)' },
    {
      clave: 'takeoff',
      activo: takeoffAbierto,
      deshabilitado: fondoUrl === null || sinEscala,
      descripcion:
        sinEscala
          ? 'El takeoff automático propone áreas y muros: calibra la escala del plano primero'
          : fondoUrl !== null
          ? 'Takeoff automático: propone áreas y muros que encuentra en la imagen (por revisar)'
          : 'El takeoff automático busca en la imagen del plano: este plano no tiene una (imagen o PDF)',
    },
    {
      clave: 'escalaAuto',
      activo: proponiendoEscala,
      deshabilitado: !esPdf || archivo.data?.url === undefined,
      descripcion: esPdf
        ? 'Proponer la escala que dice la hoja (la confirmas tú)'
        : 'La escala automática lee el texto de un plano en PDF',
    },
    {
      clave: 'empalme',
      activo: empalmeAbierto,
      deshabilitado: versionesPrevias.length === 0 && !empalmeAbierto,
      descripcion:
        versionesPrevias.length > 0 || empalmeAbierto
          ? 'Empalmar la versión anterior del plano: verla de fantasma, alinearla y traer sus trazos'
          : 'Este plano no tiene una versión anterior que empalmar',
    },
  ];

  // Para escribir «clave y concepto · matriz · medición» sobre cada medida se necesitan los nombres de las matrices
  // de los conceptos que aparecen en los trazos; solo se piden con «Mostrar medidas» encendido.
  const actividadesConMatriz = useMemo(
    () =>
      mostrarMedidas
        ? [...new Set(featuresVisibles.flatMap((f) => f.properties.enlaces.filter((e) => e.matriz_concepto_id).map((e) => e.nodo_id)))]
        : [],
    [mostrarMedidas, featuresVisibles],
  );
  const datosDeMatriz = useQueries({
    queries: actividadesConMatriz.map((id) =>
      getMatricesDeLaActividadApiV1ActividadesActividadIdMatricesGetQueryOptions(id),
    ),
    combine: (resultados) => {
      const nombres = new Map<string, { nombre: string; unidad: string | null }>();
      for (const r of resultados) {
        const datos = r.data as unknown as
          | { matrices?: readonly { concepto_id: string; clave: string; descripcion: string; unidad?: string | null }[] }
          | undefined;
        for (const m of datos?.matrices ?? []) {
          nombres.set(m.concepto_id, { nombre: `${m.clave} ${m.descripcion}`.trim(), unidad: m.unidad ?? null });
        }
      }
      return nombres;
    },
  });
  /** «EST-10101 LOSA ENTREPISO 3.00 · MOE-10001 MO LOSA MACIZA · RECAMARA 1»: a qué concepto, matriz y medición pertenece el trazo. */
  const tituloDelTrazo = (f: (typeof features)[number]): string | undefined => {
    const enlace = f.properties.enlaces.find((e) => e.vigente && e.tipo_nodo !== 'prototipo_nodo');
    const medicion = f.properties.medicion_id ? listaDeMediciones.find((m) => m.id === f.properties.medicion_id) : undefined;
    const asignada = medicion?.asignaciones[0];
    const actividad = enlace ? porActividad.get(enlace.nodo_id) : undefined;
    const concepto = actividad
      ? `${actividad.concepto_clave ?? ''} ${actividad.descripcion ?? ''}`.trim()
      : asignada
        ? `${asignada.concepto_clave} ${asignada.descripcion}`.trim()
        : '';
    const matriz = enlace?.matriz_concepto_id
      ? (datosDeMatriz.get(enlace.matriz_concepto_id)?.nombre ?? '')
      : (asignada?.matriz_clave ?? '');
    const partes = [concepto, matriz, medicion?.nombre ?? ''].filter((x) => x !== '');
    return partes.length > 0 ? partes.join(' · ') : undefined;
  };
  /** Lo que el trazo cuenta para su concepto o matriz, con la unidad de ese concepto: «2.40 m3», no la medida geométrica. */
  const valorDelTrazo = (f: (typeof features)[number]): string | undefined => {
    // Sin calibrar la cantidad está en unidades de plano: ponerle la unidad del concepto (m2) sería mentir; se queda en u².
    if (escalaDelPlano === null) return undefined;
    const enlace = f.properties.enlaces.find((e) => e.vigente && e.tipo_nodo !== 'prototipo_nodo');
    if (!enlace) return undefined;
    const unidad = enlace.matriz_concepto_id
      ? datosDeMatriz.get(enlace.matriz_concepto_id)?.unidad
      : porActividad.get(enlace.nodo_id)?.unidad;
    return unidad ? `${fmtMedida(Number(enlace.cantidad))} ${unidad}` : undefined;
  };
  const etiquetas = useMemo(
    () =>
      mostrarMedidas
        ? (() => {
            // Se numeran las piezas contadas con la herramienta Punto (un punto o una forma
            // estampada), en el orden en que se hicieron; los vértices de un trazo no cuentan.
            let siguiente = 0;
            return featuresEnPantalla.flatMap((f) => {
              const esPunto = f.geometry.type === 'Point' || f.properties.forma != null;
              return etiquetasDeMedidas(
                f.geometry,
                escalaDelPlano,
                f.properties.grosor_m != null ? Number(f.properties.grosor_m) : null,
                esPunto ? (siguiente += 1) : null,
                f.properties.pendiente_pct,
                {
                  ...(tituloDelTrazo(f) ? { titulo: tituloDelTrazo(f) as string } : {}),
                  ...(valorDelTrazo(f) ? { valor: valorDelTrazo(f) as string } : {}),
                  ...(f.properties.medicion_id && coloresDeMedicion.has(f.properties.medicion_id)
                    ? { color: coloresDeMedicion.get(f.properties.medicion_id) as string }
                    : {}),
                },
              );
            });
          })()
        : [],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [mostrarMedidas, featuresEnPantalla, escalaDelPlano, datosDeMatriz, listaDeMediciones, coloresDeMedicion, porActividad],
  );
  const etiquetasConZonas = useMemo(
    () => [
      ...etiquetas,
      // Con el plano dibujado, el nombre de la losa va en una esquina y deja ver lo que hay adentro.
      ...(ocultas.has('rotulos') ? [] : etiquetasDeZonas(featuresEnPantalla, zonasDelPlano.data?.zonas ?? [], dibujo !== null)),
    ],
    [etiquetas, featuresEnPantalla, zonasDelPlano.data, dibujo, ocultas],
  );
  const cotas = useMemo(
    () => (mostrarCotas ? featuresEnPantalla.flatMap((f) => cotasDe(f.geometry, escalaDelPlano, f.properties.pendiente_pct)) : []),
    [mostrarCotas, featuresEnPantalla, escalaDelPlano],
  );
  const resumen = useMemo(
    () => resumenDePantalla(featuresVisibles as unknown as readonly TrazoParaResumen[], escalaDelPlano),
    [featuresVisibles, escalaDelPlano],
  );
  /** Estas herramientas se ven como la línea que une sus clics; las demás, como la forma que resultaría. */
  const polilineaEnCurso = forma === 'poligono' || forma === 'polilinea' || forma === 'linea' || herramienta === 'muro';
  const previa =
    forma && forma !== 'punto' && borrador.length > 0
      ? formaDe(forma as HerramientaDeDibujo, borrador, cursor, baseGrados, tramosContorno)
      : null;
  const bandaEnCurso =
    (forma === 'linea' || forma === 'polilinea') && grosorUsado !== null && previa && previa.puntos.length >= 2
      ? bandaDeLinea(previa.puntos, grosorUsado * unidadesPorMetro, alineacion)
      : [];
  const fantasma = (() => {
    if (forma === 'punto' && formaPunto !== null && cursor !== null && colocacion.activo === null) {
      return poligonoDeForma(cursor, formaPunto, unidadesPorMetro);
    }
    // Copiar en lote: el contorno de la pieza elegida, siguiendo al cursor.
    if (herramienta === 'copiar' && piezaElegida !== null && cursor !== null) {
      const centro = centroDeLaPieza(piezaElegida.geometry);
      const anillo = partesDe(piezaElegida.geometry).find((x) => x.tipo === 'anillo' && !x.hueco);
      if (centro && anillo) {
        return sinCierre(anillo.puntos).map((v) => [v[0] + cursor[0] - centro[0], v[1] + cursor[1] - centro[1]] as Punto);
      }
    }
    // Mover: el contorno del trazo elegido, desplazado lo que va del punto base al cursor.
    if (herramienta === 'mover' && seleccionado !== null && borrador[0] !== undefined && cursor !== null) {
      const anillo = partesDe(seleccionado.geometry).find((x) => x.tipo === 'anillo' && !x.hueco);
      if (anillo) {
        const dx = cursor[0] - borrador[0][0];
        const dy = cursor[1] - borrador[0][1];
        return sinCierre(anillo.puntos).map((v) => trasladar(v, dx, dy));
      }
    }
    return [];
  })();
  // El contorno del área elegida, para estampar su forma en otro lugar.
  const contornoElegido = (() => {
    if (!areaElegida) return null;
    const exterior = partesDe(areaElegida.geometry).find((p) => p.tipo === 'anillo' && !p.hueco);
    return exterior ? normalizarContorno(sinCierre(exterior.puntos)) : null;
  })();

  function elegirConceptos(ids: readonly string[], marcar: boolean) {
    const siguiente = new Set(elegidos);
    for (const id of ids) {
      if (marcar) siguiente.add(id);
      else siguiente.delete(id);
    }
    setElegidos(siguiente);
    // Sin conceptos elegidos el filtro no tiene nada que mostrar: se apaga solo.
    if (siguiente.size === 0) setSoloElegidos(false);
  }

  function abrirVolumen() {
    // Calcular un volumen es mirar un trazo, no dibujar: se vuelve a Seleccionar.
    if (!volumenAbierto) cambiarHerramienta('seleccionar');
    setVolumenAbierto(!volumenAbierto);
  }

  // Atajos de herramienta (V, P, L, O, E, N). Se ignoran con un campo enfocado o un
  // cajón abierto, igual que los del dibujo: escribir «0.5» no debe cambiar de herramienta.
  const hayCajon =
    guardando || subiendoPlano || notaPunto !== null || reemplazando !== null || calibrando || porBorrar !== null;
  useAtajosDeHerramienta(
    {
      hayCajon,
      hayAlgoElegido: Boolean(seleccionado || vanoElegido),
      herramienta,
      herramientasDisponibles,
      cambiarHerramienta,
      pedirBorrado,
      alternarMedidas: () => setMostrarMedidas((v) => !v),
      alternarCotas: () => setMostrarCotas((v) => !v),
      alternarDatos: () => setDatosAbiertos((v) => !v),
    },
    // `cambiarHerramienta` lee estado del render: se rearma con él.
    [puedeAnotar, borrador, areaElegida, seleccionado, vanoElegido, herramienta, mostrarMedidas, mostrarCotas, datosAbiertos, sinEscala],
  );

  // Al cambiar de plano se olvida lo que se podía deshacer y la medición activa: ya no es lo que se está viendo.
  useEffect(() => {
    setMedicionActivaId(null);
    historial.limpiar();
    alias.current.clear();
    refrescarHistorial();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [planoElegido]);

  // Ctrl+Z deshace (con un trazo a medias, quita su último vértice); Ctrl+Y o Ctrl+Mayús+Z rehace.
  useEffect(() => {
    function alTeclear(e: KeyboardEvent) {
      if (!(e.ctrlKey || e.metaKey)) return;
      const destino = e.target as HTMLElement | null;
      if (destino && /^(INPUT|SELECT|TEXTAREA)$/.test(destino.tagName)) return;
      if (hayCajon) return;
      const tecla = e.key.toLowerCase();
      if (tecla === 'z' && !e.shiftKey) {
        e.preventDefault();
        if (herramienta === 'hueco' && huecoEnCurso.length > 0) setHuecoEnCurso((a) => a.slice(0, -1));
        else if (forma && borrador.length > 0) quitarUltimoClic();
        else void deshacerUltimo();
      } else if (tecla === 'y' || (tecla === 'z' && e.shiftKey)) {
        e.preventDefault();
        void rehacerUltimo();
      }
    }
    window.addEventListener('keydown', alTeclear);
    return () => window.removeEventListener('keydown', alTeclear);
    // Los manejadores leen el estado de este render: se rearma con él.
     
  });

  // Mayús invierte el ortogonal mientras se mantiene; F8 y F3 encienden y apagan ortogonal y referencia.
  useTeclasDeAyudas(mayus, setOrtogonal, setReferenciasOn);

  const nombreDelTrazo = seleccionado
    ? (seleccionado.properties.enlaces.find((e) => e.vigente)
        ? nombreDeNodo(
            seleccionado.properties.enlaces.find((e) => e.vigente)!.tipo_nodo,
            seleccionado.properties.enlaces.find((e) => e.vigente)!.nodo_id,
          )
        : (seleccionado.properties.capa ?? 'Trazo sin enlace'))
    : '';

  // El renglón del concepto que se mide: en Presupuesto va arriba del panel derecho, para que elegir un concepto no mueva la tabla (el segundo clic
  // de un doble clic cae donde cayó el primero); en las demás pestañas, bajo la cabecera.
  const renglonEnDetalle = pestana === 'presupuesto' && detalleAbierto && !pantallaPropia && !modoSolicitud;
  const renglonDeFoco = conceptoEnFoco ? (
    <div className="cuant__renglon" data-testid="renglon-foco">
              <div>
                <div className="text-xs text-mute">Actividad</div>
                <div className="text-sm">
                  <strong>{etiquetaActividad(actividadDeFoco, conceptoEnFoco)}</strong>
                  {actividadDeFoco?.descripcion ? ` · ${actividadDeFoco.descripcion}` : ''}
                </div>
              </div>
              <dl className="cuant__cifras">
                <div>
                  <dt>Base</dt>
                  <dd>{fmtNum(filaDeFoco?.cant_base ?? actividadDeFoco?.cant_base)}</dd>
                </div>
                <div>
                  <dt>Medido</dt>
                  <dd data-testid="medido-foco">{filaDeFoco ? fmtNum(filaDeFoco.cantidad_medida) : '—'}</dd>
                </div>
                <div>
                  <dt>Dif.</dt>
                  <dd>{filaDeFoco ? fmtNum(filaDeFoco.diferencia) : '—'}</dd>
                </div>
              </dl>
            </div>
  ) : null;

  // La cara del muro elegido cuyos acabados se están mirando (A1e): solo mientras ese muro siga elegido.
  const trazoDeLaCaraMarcada = useMemo(() => {
    if (!caraMarcada || caraMarcada.trazoId !== seleccionado?.id || seleccionado.geometry.type !== 'LineString') return null;
    const grosor = Number(seleccionado.properties.grosor_m ?? 0) * unidadesPorMetro;
    const conexiones = seleccionado.properties.conexiones ?? [];
    const eje = alargarExtremos(
      puntosDe(seleccionado.geometry),
      grosor / 2,
      conexiones.some((c) => c.extremo === 'ini'),
      conexiones.some((c) => c.extremo === 'fin'),
    );
    return caraDelMuro(eje, grosor, seleccionado.properties.alineacion ?? 'centro', caraMarcada.lado);
  }, [caraMarcada, seleccionado, unidadesPorMetro]);

  const detalle = (
    <aside className="estacion__detalle" aria-label="Detalle">
      {renglonEnDetalle && renglonDeFoco}
      <div className="estacion__titulo">
        {herramienta === 'muro' && plano
          ? enCimentacion
            ? 'Cimentación y castillos de la red'
            : 'Castillos de la red'
          : vanoElegido
          ? 'Elemento colocado'
          : pestana === 'trabajos' && trabajoElegido && puedeVerTrabajos
          ? trabajoElegido.tipo === 'cuadrilla'
            ? 'Trabajo · cuadrilla'
            : 'Trabajo · destajo'
          : seleccionado
          ? 'Objeto elegido'
          : notaElegida
            ? `${NOMBRE_DE_ANOTACION[notaElegida.tipo ?? 'nota']} elegida`
            : pestana === 'presupuesto'
              ? 'Artefactos'
              : 'Trazos del plano'}
      </div>
      <div className="estacion__detalle-cuerpo col">
        {herramienta === 'muro' && plano ? (
          <>
          {enCimentacion && cimentacionDeRed.data && (
            <CimentacionDeRed
              obraId={obraId}
              planoId={plano.id}
              version={plano.version}
              datos={cimentacionDeRed.data}
              otrasHojas={listaDePlanos.filter((p) => p.id !== plano.id).map((p) => ({ id: p.id, nombre: p.nombre }))}
              onCambio={(mensaje) => {
                setAviso(mensaje);
                refrescarLaRed();
              }}
              onError={(mensaje) => setAviso(mensaje)}
            />
          )}
          <CastillosDeLaRed
            planoId={plano.id}
            version={plano.version}
            datos={castillosDeLaRed.data}
            partirAlColocar={partirAlColocar}
            onPartirAlColocar={setPartirAlColocar}
            onCambio={(mensaje) => {
              setAviso(mensaje);
              refrescarLaRed();
            }}
            onError={(mensaje) => setAviso(mensaje)}
          />
          {tramoElegidoDeLaRed && (
            <CastillosDelMuro
              planoId={plano.id}
              version={plano.version}
              trazoId={tramoElegidoDeLaRed.trazo_id}
              largoM={Number(tramoElegidoDeLaRed.largo_m)}
              pedido={pedidoDelMuroElegido}
              eje={ejeDelMuroElegido}
              datos={castillosDeLaRed.data}
              castilloElegido={castilloElegido}
              onElegir={setCastilloElegido}
              onCambio={(mensaje) => {
                setAviso(mensaje);
                refrescarLaRed();
              }}
              onError={(mensaje) => setAviso(mensaje)}
            />
          )}
          </>
        ) : vanoElegido ? (
          <>
          <VanoElegido
            obraId={obraId}
            artefacto={
              colocadoDelVano && (
                <ColocadoElegido
                  obraId={obraId}
                  colocado={colocadoDelVano}
                  puedeEditar={puedeTrazarArtefactos}
                  onAviso={setAviso}
                  onCambioDelVano={(antes, despues) => accionesDeVano.artefactoCambiado(vanoElegido.id, antes, despues)}
                  onIrAlMuro={() => irAlTrazoDelVano(vanoElegido.trazo_id)}
                />
              )
            }
            lamina={
              // Mientras llega lo que lleva, no se dice «No lleva».
              !colocacion.cargando && <LaminaDelVano vano={vanoElegido} colocado={colocadoDelVano} muro={dibujo?.muros.find((m) => m.id === vanoElegido.trazo_id) ?? null} espejo={vistaDelPlano.volteoH !== vistaDelPlano.volteoV} />
            }
            vano={vanoElegido}
            colocadoEn={nombreDeTrazoPorId(vanoElegido.trazo_id)}
            caras={murosDelVano.data?.caras ?? CARAS_POR_DEFECTO}
            puedeEditar
            onPiezas={(n) => void accionesDeVano.cambiarPiezas(vanoElegido, n)}
            onHoja={(cambio) => void accionesDeVano.cambiarHoja(vanoElegido, cambio)}
            conceptos={(conceptosDeCatalogo.data ?? []).map((c) => ({ id: c.id, clave: c.clave, descripcion: c.descripcion }))}
            onConcepto={(c) => void accionesDeVano.cambiarConcepto(vanoElegido, c)}
            onJambas={(j) => void accionesDeVano.cambiarJambas(vanoElegido, j)}
            onDistanciaAlNodo={(d, desde) => void accionesDeVano.moverAlNodo(vanoElegido, d, desde)}
            onIrAlTrazo={() => irAlTrazoDelVano(vanoElegido.trazo_id)}
            onQuitar={() => {
              setVanoElegidoId(null);
              void accionesDeVano.quitar(vanoElegido);
            }}
          />
          </>
        ) : pestana === 'trabajos' && trabajoElegido && puedeVerTrabajos ? (
          <EditorDeTrabajo
            elegido={trabajoElegido}
            trabajos={listaDeTrabajos}
            cuadrillasDeLaObra={cuadrillasDeLaObra}
            cuadrillasDelCatalogo={cuadrillasDelCatalogo}
            medidaPorActividad={medidaPorActividad}
            puedeEditar={puedeEditarTrabajos}
            onCambio={(mensaje) => {
              void trabajosConsulta.refetch();
              void cuadrillasConsulta.refetch();
              setAviso(mensaje);
            }}
            onError={(m) => setAviso(m)}
            onVerConcepto={(actividadId) => {
              setPestana('presupuesto');
              setConceptoActivo(actividadId);
            }}
          />
        ) : notaElegida ? (
          <>
            <div className="text-sm" style={{ whiteSpace: 'pre-wrap' }}>
              {notaElegida.texto}
            </div>
            <div className="text-mute text-xs">
              {fmtFecha(notaElegida.created_at)}
              {notaElegida.actividad_id &&
                ` · ${etiquetaActividad(porActividad.get(notaElegida.actividad_id), notaElegida.actividad_id)}`}
            </div>
            {notaElegida.por_revisar && (
              <span className="badge badge--warn">
                Hecha sobre una versión anterior: el lugar pudo moverse
              </span>
            )}
            <div className="text-mute text-xs">Una nota no suma cantidad.</div>
          </>
        ) : colocadoDelTrazo && idsElegidos.length <= 1 ? (
          // Un trazo de artefacto solo dice del artefacto: no admite elemento, medición ni enlaces (A2).
          <>
            <ColocadoElegido obraId={obraId} colocado={colocadoDelTrazo} puedeEditar={puedeTrazarArtefactos} onAviso={setAviso} />
            <CircuitoDeLaSalida planoId={planoElegido} salidaId={colocadoDelTrazo.id} puedeEditar={sesion?.rol === 'control_obra'} onCambio={setAviso} onError={setAviso} />
          </>
        ) : seleccionado ? (
          <>
            {idsElegidos.length > 1 && (
              <div className="badge badge--outline instalaciones__barra" data-testid="trazos-elegidos">
                {idsElegidos.length} trazos elegidos · Mover, Girar y Borrar actúan sobre todos
              </div>
            )}
            {idsElegidos.length > 1 && puedeGuardarJuegos && idsElegidos.every((id) => colocacion.colocados.some((c) => c.trazo_id === id)) && (
              <GuardarComoJuego
                colocadoIds={idsElegidos.flatMap((id) => colocacion.colocados.filter((c) => c.trazo_id === id).map((c) => c.id))}
                onAviso={setAviso}
              />
            )}
            <ResumenDelObjeto
              tipo={nombreDelObjeto(String(seleccionado.geometry.type), seleccionado.properties.grosor_m != null)}
              conceptos={seleccionado.properties.enlaces
                .filter((e) => e.vigente)
                .map((e) => ({ nombre: nombreDeNodo(e.tipo_nodo, e.nodo_id), cantidad: fmtNum(e.cantidad) }))}
            />
            <div className="text-sm">
              {seleccionado.properties.capa ?? 'Sin capa'} ·{' '}
              <span className="mono">{seleccionado.properties.fuente.toUpperCase()}</span>
            </div>
            {(() => {
              // Un círculo dice su radio y su diámetro (D-633): se miden en metros con la escala del plano.
              const c = medidasDeCirculo(seleccionado.geometry);
              if (!c) return null;
              const k = escalaDelPlano !== null && escalaDelPlano > 0 ? escalaDelPlano : 1;
              return (
                <div className="text-xs mono" data-testid="medidas-de-circulo">
                  Círculo · radio {(c.radio * k).toFixed(2)} m · diámetro {(c.diametro * k).toFixed(2)} m
                </div>
              );
            })()}
            <SelectorDeMedicion
              trazo={seleccionado}
              mediciones={listaDeMediciones}
              ocupado={meterEnMedicion.isPending}
              onCambiar={async (medicionId) => {
                // Entrar a una medición que alimenta conceptos es enlazarlo: si ya es salida, se pregunta antes.
                if (
                  medicionId &&
                  asignacionesEfectivas(listaDeMediciones, medicionId) > 0 &&
                  !(await confirmarSiYaEsSalida(planoElegido, (s) => s.trazo_id === seleccionado.id))
                )
                  return;
                meterEnMedicion.mutate(
                  { trazoId: seleccionado.id as string, data: { medicion_id: medicionId } },
                  {
                    onSuccess: () => {
                      setAviso(medicionId ? 'Trazo metido en la medición.' : 'Trazo fuera de su medición: ya no suma por ella.');
                      invalidarTrazos();
                    },
                    onError: (err) => setAviso(err.message),
                  },
                );
              }}
            />
            <MarcasDeUnidadDelTrazo trazoId={seleccionado.id as string} />
            <ElementoDelTrazo
              obraId={obraId}
              planoId={planoElegido}
              trazoId={seleccionado.id as string}
              geometria={String(seleccionado.geometry.type)}
              onCambio={(aviso) => setAviso(aviso)}
              onError={(m) => setAviso(m)}
              onVerElemento={(id) => {
                setElementoAVer(id);
                setPestana('elementos');
              }}
            />
            {['LineString', 'Polygon', 'Point'].includes(String(seleccionado.geometry.type)) &&
              seleccionado.properties.enlaces
                .filter((e) => e.vigente && e.tipo_nodo !== 'prototipo_nodo' && !e.matriz_concepto_id)
                .map((e) => (
                  <ConversionDelEnlace
                    key={e.enlace_id}
                    enlaceId={e.enlace_id}
                    nombreDelConcepto={nombreDeNodo(e.tipo_nodo, e.nodo_id)}
                    grosorM={seleccionado.properties.grosor_m != null ? Number(seleccionado.properties.grosor_m) : null}
                    alineacion={seleccionado.properties.alineacion ?? null}
                    hermanos={
                      features.filter(
                        (f) =>
                          f.id !== seleccionado.id &&
                          f.geometry.type === seleccionado.geometry.type &&
                          (f.properties.grosor_m == null) === (seleccionado.properties.grosor_m == null) &&
                          f.properties.enlaces.some((x) => x.vigente && x.nodo_id === e.nodo_id),
                      ).length
                    }
                    onCambio={(aviso) => {
                      setAviso(aviso);
                      invalidarTrazos();
                    }}
                    onError={(m) => setAviso(m)}
                  />
                ))}
            <ZonaDeLosaDelTrazo
              trazoId={seleccionado.id as string}
              planoId={planoElegido}
              obraId={obraId}
              conGrosor={seleccionado.properties.grosor_m != null}
              tipoDeGeometria={String(seleccionado.geometry.type)}
              esMuro={seleccionado.geometry.type === 'LineString'}
              losaZonaId={seleccionado.properties.losa_zona_id ?? null}
              losaEspesorM={seleccionado.properties.losa_espesor_m ?? null}
              nivelExteriorM={seleccionado.properties.nivel_exterior_m ?? null}
              rotulo={seleccionado.properties.rotulo ?? null}
              puedeEditar={sesion?.rol === 'control_obra'}
              onCambio={(a) => {
                setAviso(a);
                invalidarTrazos();
              }}
              onError={(m) => setAviso(m)}
              {...(puedeTrazarArtefactos && !colocacion.colocados.some((c) => c.trazo_id === seleccionado.id)
                ? {
                    ponerMueble: (sinMuebles: ReactNode) => (
                      <PonerMueble
                        trazoId={seleccionado.id as string}
                        sinMuebles={sinMuebles}
                        onCambio={(a) => {
                          setAviso(a);
                          invalidarTrazos();
                        }}
                        onError={(m) => setAviso(m)}
                      />
                    ),
                  }
                : {})}
            />
            {seleccionado.geometry.type === 'LineString' && seleccionado.properties.grosor_m != null && (
              <ClasificacionDelMuro
                trazoId={seleccionado.id as string}
                onCambio={(aviso) => {
                  setAviso(aviso);
                  invalidarTrazos();
                }}
                onError={(m) => setAviso(m)}
                onEliminarTrazo={() => setPorBorrar(seleccionado.id as string)}
                obraId={obraId}
                castillos={castillosDeLaRed.data?.castillos}
                onAbrirArtefacto={(id) => {
                  setPlantillaDeMuro(id);
                  setPestana('artefacto');
                }}
                planoId={plano?.id}
                onMarcarCara={(lado) => setCaraMarcada(lado ? { trazoId: seleccionado.id as string, lado } : null)}
                onElegirPartida={() => {
                  setSeleccion(null);
                  setPanelDeArtefactos((e) => ({ ...e, vista: 'sin_sumar' }));
                  setPestana('presupuesto');
                }}
              />
            )}
            {tramoElegidoDeLaRed && plano && (
              <CastillosDelMuro
                planoId={plano.id}
                version={plano.version}
                trazoId={tramoElegidoDeLaRed.trazo_id}
                largoM={Number(tramoElegidoDeLaRed.largo_m)}
                pedido={pedidoDelMuroElegido}
                eje={ejeDelMuroElegido}
                datos={castillosDeLaRed.data}
                castilloElegido={castilloElegido}
                onElegir={setCastilloElegido}
                onCambio={(mensaje) => {
                  setAviso(mensaje);
                  refrescarLaRed();
                }}
                onError={(mensaje) => setAviso(mensaje)}
              />
            )}
            {seleccionado.geometry.type === 'LineString' && seleccionado.properties.grosor_m != null && (
              <RevestimientosDelMuro
                muroId={seleccionado.id as string}
                trazos={features}
                actividades={actividades}
                colocando={revestimientoPorColocar}
                alturaPorDefectoM={ALTURA_DE_HERRAMIENTA_M}
                onColocar={(r) => {
                  setRevestimientoPorColocar(r);
                  if (r && sinEscala) {
                    setRevestimientoPorColocar(null);
                    setAviso(AVISO_SIN_ESCALA);
                  } else if (r) {
                    setHerramienta('linea');
                    setAviso(`Dibuja el largo de ${r.clave} sobre el muro (dos clics). Esc cancela.`);
                  }
                }}
                onQuitar={(trazoId) =>
                  void eliminar.mutateAsync({ trazoId }).then(
                    () => {
                      invalidarTrazos();
                      setAviso('Revestimiento quitado.');
                    },
                    (err: unknown) => setAviso(err instanceof Error ? err.message : 'No se pudo quitar el revestimiento.'),
                  )
                }
              />
            )}
            {seleccionado.geometry.type === 'LineString' && (
              <UnionesDelMuro
                trazoId={seleccionado.id as string}
                puedeEditar
                onCambio={(aviso) => {
                  setAviso(aviso);
                  invalidarTrazos();
                }}
                onError={(m) => setAviso(m)}
              />
            )}
            {seleccionado.geometry.type === 'LineString' && (
              <VanosDelTrazo
                trazoId={seleccionado.id as string}
                puedeEditar
                onColocarEnPlano={prepararVano}
                onCambio={(aviso) => {
                  setAviso(aviso);
                  invalidarTrazos();
                }}
                onError={(m) => setAviso(m)}
              />
            )}
            <div className="row">
              {seleccionado.properties.aprobado_en ? (
                <span className="badge badge--ok">
                  Aprobado · {fmtFecha(seleccionado.properties.aprobado_en)}
                </span>
              ) : (
                <span className="badge badge--outline">Sin aprobar</span>
              )}
              {puedeAprobar && !seleccionado.properties.aprobado_en && (
                <button
                  type="button"
                  className="btn btn--sm"
                  disabled={aprobar.isPending}
                  onClick={() => aprobar.mutate({ trazoId: seleccionado.id })}
                >
                  Aprobar trazo
                </button>
              )}
            </div>
            {puedeAprobar && !seleccionado.properties.aprobado_en && (
              <div className="text-mute text-xs">
                Aprobar deja constancia de la revisión; no cambia la cantidad: el trazo
                cuenta desde que se guarda.
              </div>
            )}
            {seleccionado.properties.por_revisar && (
              <span className="badge badge--warn">
                Hecho sobre una versión anterior: revísalo
              </span>
            )}
            {seleccionado.properties.enlaces.length === 0 ? (
              <div className="text-mute text-sm">Sin enlaces: no alimenta ninguna cantidad.</div>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Actividad</th>
                    <th>Medida</th>
                    <th className="is-num">Cantidad</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {seleccionado.properties.enlaces.map((e) => (
                    <tr key={e.enlace_id} style={e.vigente ? undefined : { opacity: 0.5 }}>
                      <td>
                        {nombreDeNodo(e.tipo_nodo, e.nodo_id)}
                        {!e.vigente && <span className="text-mute"> · reemplazado</span>}
                      </td>
                      <td>
                        {etiquetaMedida(e.medida)} × {fmtNum(e.factor)}
                      </td>
                      <td className="is-num">{fmtNum(e.cantidad)}</td>
                      <td>
                        {e.vigente && (
                          <button
                            type="button"
                            className="btn btn--ghost btn--sm"
                            onClick={() => setReemplazando(e.enlace_id)}
                          >
                            Reemplazar
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </>
        ) : pestana === 'presupuesto' ? (
          <PanelDeArtefactos
            obraId={obraId}
            estado={panelDeArtefactos}
            onEstado={setPanelDeArtefactos}
            onUbicar={ubicarTrazo}
            onSinSumar={setFilasSinSumar}
            catalogo={
              <ArtefactosDelPresupuesto
                obraId={obraId}
                elegida={muroNuevo.plantillaId ?? null}
                planoId={planoElegido}
                onElegir={elegirArtefacto}
                generalElegido={colocacion.activo?.id ?? null}
                onElegirGeneral={elegirGeneral}
                onAbrir={(id) => {
                  setPlantillaDeMuro(id);
                  setPestana('artefacto');
                }}
              />
            }
            instalaciones={
              <PaletaDeInstalaciones
                elegido={colocacion.activo?.id ?? null}
                juegoElegido={colocacion.juego?.id ?? null}
                onElegir={elegirGeneral}
                onElegirJuego={elegirJuego}
              />
            }
          />
        ) : (
          <div className="text-mute text-sm">
            {features.length === 0 && listaDeNotas.length === 0
              ? 'Este plano aún no tiene trazos ni notas.'
              : `${features.length} ${features.length === 1 ? 'trazo' : 'trazos'} y ${listaDeNotas.length} ${listaDeNotas.length === 1 ? 'nota' : 'notas'}. Elige uno con la herramienta Seleccionar.`}
          </div>
        )}
      </div>
    </aside>
  );

  const permisosDePestanas = { puedeVerTrabajos, puedePonerPeso, puedeSolicitar };
  const panelDelArbol = (
    <PanelLateral
      pestana={pestana}
      onPestana={setPestana}
      permisos={permisosDePestanas}
      contadores={{
        planos: listaDePlanos.length,
        mediciones: listaDeMediciones.length,
        trazos: features.length,
        trabajos: listaDeTrabajos.length,
      }}
      cuerpo={(mostrada) => {
        switch (mostrada) {
          case 'arbol':
            return (
              <PestanaArbol
                obraId={obraId}
                actividades={actividades}
                medidaPorActividad={medidaPorActividad}
                setAviso={setAviso}
              />
            );
          case 'solicitud':
            return (
              <PestanaSolicitud
                actividades={actividades}
                objetivo={objetivoSolicitud}
                onObjetivo={setObjetivoSolicitud}
                alturaTexto={alturaSolicitud}
                onAltura={setAlturaSolicitud}
                borrador={borradorSolicitud.data ?? null}
                cargando={borradorSolicitud.isLoading}
                marcasDelPlano={marcasDelPlanoSolicitud}
                setAviso={setAviso}
                alCambiar={invalidarSolicitud}
              />
            );
          case 'trazos':
            return (
              <PestanaTrazos
                trazos={features}
                trazoElegidoId={seleccion?.tipo === 'trazo' ? seleccion.id : null}
                opcionesDeLaLista={opcionesDeLaListaDeTrazos}
                onElegirTrazo={(trazoId) => setSeleccion({ tipo: 'trazo', id: trazoId })}
                cambiarHerramienta={cambiarHerramienta}
                vanos={vanosConsulta.data ?? []}
                vanoElegidoId={vanoElegidoId}
                nombreDeTrazoPorId={nombreDeTrazoPorId}
                elegirVano={elegirVano}
              />
            );
          case 'trabajos':
            return (
              <PestanaTrabajos
                trabajos={listaDeTrabajos}
                medidaPorActividad={medidaPorActividad}
                elegido={trabajoElegido}
                cargando={trabajosConsulta.isLoading}
                onElegir={setTrabajoElegido}
                cuadrillasDelCatalogo={cuadrillasDelCatalogo}
                actividades={actividades}
                alta={
                  puedeEditarTrabajos ? (
                    <AltaDeTrabajo
                      conceptos={actividades.flatMap((a) =>
                        a.concepto_id
                          ? [{ conceptoId: a.concepto_id, actividadId: a.id, clave: a.concepto_clave ?? '', descripcion: a.descripcion ?? a.concepto_clave ?? '' }]
                          : [],
                      )}
                      onCambio={(aviso) => setAviso(aviso)}
                      onError={(m) => setAviso(m)}
                      onRecargar={() => void trabajosConsulta.refetch()}
                      onDestajo={(actividadId, insumoId) => setTrabajoElegido({ tipo: 'destajo', actividadId, insumoId })}
                      onCuadrilla={(id) => {
                        void cuadrillasConsulta.refetch();
                        setTrabajoElegido({ tipo: 'cuadrilla', id });
                      }}
                    />
                  ) : undefined
                }
              />
            );
          case 'artefacto':
          case 'parametrico':
            return (
              <PestanaArtefacto
                pestana={mostrada}
                plantillaElegida={plantillaDeMuro}
                onElegirPlantilla={setPlantillaDeMuro}
                puedeCrearPlantillas={sesion?.rol === 'control_obra' || sesion?.rol === 'costos'}
                obraId={obraId}
              />
            );
          case 'elementos':
            return (
              <PestanaElementos
                elegido={elementoDeBiblioteca}
                onElegir={setElementoDeBiblioteca}
                rol={sesion?.rol ?? null}
                planoElegido={planoElegido}
                puedePonerPeso={puedePonerPeso}
                elementos={listaDeElementos}
                onRecargarElementos={() => void elementosConsulta.refetch()}
                elementoPorColocarId={elementoPorColocar && !elementoPorColocar.porElemento ? elementoPorColocar.id : null}
                elementoAVer={elementoAVer}
                onColocarElemento={colocarElemento}
                onTrazarPorElemento={trazarPorElemento}
                porElementoId={porElemento?.id ?? null}
                setAviso={setAviso}
              />
            );
          case 'mediciones':
            return (
              <PestanaMediciones
                planoElegido={planoElegido}
                mediciones={listaDeMediciones}
                cargando={medicionesConsulta.isLoading}
                actividades={actividades}
                elementos={listaDeElementos}
                conceptoEnFoco={conceptoEnFoco}
                matrizActiva={matrizActiva}
                actividadDeFoco={actividadDeFoco}
                unidadEnFoco={unidadEnFoco}
                actividadesCargando={actividadesConsulta.isFetching}
                medicionActivaId={medicionActivaId}
                onActivarMedicion={(m) => {
                  setMedicionActivaId(m ? m.id : null);
                  // Dibujar en una medición pide su tipo: se suelta lo que se estaba trazando.
                  limpiarDibujo();
                }}
                onPedirDestino={() => setPestana('presupuesto')}
                setAviso={setAviso}
                invalidarTrazos={invalidarTrazos}
              />
            );
          case 'espacios':
            return (
              <PestanaEspacios
                obraId={obraId}
                planoElegido={planoElegido}
                puedeEditar={sesion?.rol === 'control_obra'}
                setAviso={setAviso}
                invalidarTrazos={invalidarTrazos}
                rol={sesion?.rol ?? null}
                zonaPorColocar={zonaPorColocar}
                setZonaPorColocar={setZonaPorColocar}
                setElementoPorColocar={setElementoPorColocar}
                cambiarHerramienta={cambiarHerramienta}
                huellaDeLaFachada={`${trazosConsulta.dataUpdatedAt}:${vanosConsulta.dataUpdatedAt}`}
              />
            );
          case 'planos':
            return (
              <PestanaPlanos
                planos={listaDePlanos}
                cargando={planos.isLoading}
                planoElegido={planoElegido}
                onElegirPlano={(id) => {
                  setPlanoElegido(id);
                  setBorrador([]);
                  setSeleccion(null);
                }}
                onSubir={() => setSubiendoPlano(true)}
                niveles={filasDeLosNiveles}
                puedeAsignarNivel={puedeAprobar}
                onAsignarNivel={(planoId, nivelId) =>
                  void asignarNivelAlPlano
                    .mutateAsync({ planoId, data: { nivel_de_obra_id: nivelId } })
                    .then((r) => {
                      refrescarNiveles();
                      refrescarNivelesDePisoATecho();
                      invalidarTrazos();
                      const sueltan = r.muros_sin_nivel ?? 0;
                      const base = nivelId === null ? 'La hoja quedó sin planta.' : 'La hoja quedó asignada a la planta.';
                      setAviso(
                        sueltan > 0
                          ? `${base} ${sueltan === 1 ? '1 muro soltó' : `${sueltan} muros soltaron`} el nivel que tenía: se mide con su losa dibujada o con las cotas de la planta.`
                          : base,
                      );
                    })
                    .catch((err: unknown) => setAviso(err instanceof Error ? err.message : 'No se pudo asignar la hoja a la planta.'))
                }
                onCotas={(f) => setNivelEnEdicion(f.nivelId)}
                obraId={obraId}
                onCotasDeLaPlanta={(plantaId) => {
                  const f = filasDeLosNiveles.find((x) => x.deObra?.id === plantaId);
                  if (f) setNivelEnEdicion(f.nivelId);
                }}
                onAgregarNivel={() => setAltaDeNivelAbierta(true)}
                onAviso={setAviso}
              />
            );
          default:
            return (
              <PestanaPresupuesto
                obraId={obraId}
                arbol={arbol}
                errorDelEstado={estado.error}
                elegidos={elegidos}
                onLimpiarElegidos={() => {
                  setElegidos(new Set());
                  setSoloElegidos(false);
                }}
                onElegirConceptos={elegirConceptos}
                conceptoEnFoco={conceptoEnFoco}
                conceptoActivo={conceptoActivo}
                matrizActiva={matrizActiva}
                setConceptoActivo={setConceptoActivo}
                setMatrizActiva={setMatrizActiva}
                puedeSolicitarConcepto={puedeSolicitarConcepto}
                onElegirConcepto={setElegirConcepto}
                onReasignar={setReasignando}
                elementoATrazar={porElemento}
                delElemento={delElemento}
                estadoPorElemento={estadoPorElemento}
                onSoltarElemento={() => {
                  setElementoPorColocar(null);
                  setAviso(`Dejó de trazar por elemento.`);
                }}
              />
            );
        }
      }}
    />
  );

  const claseEspacio = [
    'estacion',
    compacto && 'estacion--compacta',
    arbolAbierto && 'tiene-arbol',
    detalleAbierto && 'tiene-detalle',
  ]
    .filter(Boolean)
    .join(' ');

  /**
   * La barra se divide en tres: las paletas MEDIR y CONSTRUIR (flotantes, sobre el plano, lo que se dibuja) y FUNCIONES
   * (en la cabecera, lo demás).
   */
  // El tipo activo de la herramienta de Construir elegida: el elemento que se coloca, el tipo de muro o el de vano.
  const plantillaDelTrazo = muroNuevo.plantillaId ? (plantillasDeMuro.data?.find((p) => p.id === muroNuevo.plantillaId) ?? null) : null;
  const capasDelMuro = useCapasDelArbolApiV1ObrasObraIdCapasDelArbolGet(obraId, { query: { enabled: Boolean(obraId) && muroNuevo.plantillaId != null } });
  const tipoActivoDeLaHerramienta: string | null =
    elementoPorColocar !== null
      ? elementoPorColocar.clave
      : esLineaPorConstruir(zonaPorColocar)
        ? LINEAS_DE_CONSTRUIR[zonaPorColocar.tipo].nombre
        : herramienta === 'muro'
        ? (TIPOS_DE_MURO.find((t) => t.clave === muroNuevo.tipo)?.nombre ?? 'Sin tipo')
        : herramienta === 'vano'
          ? opcionesVano.tipo
          : null;
  const pieDeConstruir = (
    <PieDeConstruir
      elementos={elementosColocables.data ?? []}
      nivel={tipoDeNivelDeLaHoja}
      tipoActivo={bloqueActivo}
      colocandoId={elementoPorColocar?.id ?? null}
      onColocar={colocarElemento}
      tipoDeLaHerramienta={tipoActivoDeLaHerramienta}
      zonas={zonasDelPlano.data?.zonas ?? []}
      puntosDeNivel={zonasDelPlano.data?.puntos_de_nivel ?? []}
      lineaPorConstruir={esLineaPorConstruir(zonaPorColocar) ? zonaPorColocar : null}
      onConstruirLinea={construirLinea}
      onError={setAviso}
      elementoDeTrazo={
        porElemento && estadoPorElemento
          ? {
              elemento: porElemento,
              estado: estadoPorElemento,
              version: versionVigente(versionesDelConceptoPorTrazar.data ?? []),
              onAbrir: () => setPestana('presupuesto'),
              onSoltar: () => {
                setElementoPorColocar(null);
                setAviso(`Dejó de trazar con ${porElemento.clave}.`);
              },
            }
          : undefined
      }
      artefactoDeTrazo={
        herramienta === 'muro' || (herramienta === 'linea' && grosorM !== null)
          ? {
              artefacto: plantillaDelTrazo
                ? { clave: plantillaDelTrazo.clave, nombre: plantillaDelTrazo.nombre, version: plantillaDelTrazo.version, validacion: plantillaDelTrazo.validacion, tipo: plantillaDelTrazo.tipo, material: plantillaDelTrazo.material }
                : null,
              nivel: nivelDeTrazo
                ? `Nivel ${nivelDeTrazo.numero} · ${metrosDelNivel(nivelDeTrazo.altura_m)}`
                : (capasDelMuro.data?.niveles.find((n) => n.id === muroNuevo.nivelId)?.descripcion ?? (muroNuevo.nivelId ? null : nivelDeLaHoja)),
              etapa: capasDelMuro.data?.etapas.find((n) => n.id === muroNuevo.etapaId)?.descripcion ?? null,
              onAbrir: () => {
                if (muroNuevo.plantillaId) setPlantillaDeMuro(muroNuevo.plantillaId);
                setPestana('artefacto');
              },
            }
          : undefined
      }
    />
  );

  const barra = (cual: 'medir' | 'construir' | 'funciones') => {
    const Barra = cual === 'funciones' ? BarraDeFunciones : BarraDeTrazo;
    return (
      <Barra
            paleta={cual === 'construir' ? 'construir' : 'medir'}
            pie={cual === 'construir' ? pieDeConstruir : null}
            herramientas={herramientasDisponibles}
            activa={herramienta}
            onElegir={cambiarHerramienta}
            deshabilitadas={{
              ...(sinEscala
                ? Object.fromEntries(HERRAMIENTAS_QUE_MIDEN.map((h) => [h, 'Sin escala calibrada: calibra la escala del plano para trazar (tecla E)']))
                : {}),
              ...(areaElegida === null
                ? { hueco: 'Para abrir un hueco, primero elige el área con Seleccionar' }
                : {}),
              ...(fondoUrl === null
                ? { conteo_auto: 'El conteo automático busca en la imagen del plano: este plano no tiene una (imagen o PDF)' }
                : {}),
              ...(seleccionado?.geometry.type !== 'LineString' ? { vano: 'Para colocar un vano, primero elige el muro (una línea) con Seleccionar' } : {}),
              ...(seleccionado === null ? { mover: 'Para mover, primero elige el trazo con Seleccionar' } : {}),
              ...(piezaElegida === null
                ? { copiar: 'Para copiar en lote, primero elige con Seleccionar el punto o la pieza que quieres repetir' }
                : {}),
            }}
            interruptores={interruptores}
            bloqueActivo={bloqueActivo}
            etiquetas={enCimentacion ? { muro: 'Trazar cimentación' } : {}}
            historial={[
              {
                clave: 'deshacer',
                etiqueta: 'Deshacer',
                deshabilitado: historial.siguienteAdeshacer() === null || trabajandoHistorial,
                descripcion: historial.siguienteAdeshacer()
                  ? `Deshacer: ${historial.siguienteAdeshacer()?.etiqueta} (Ctrl+Z)`
                  : 'Nada que deshacer',
                onClick: () => void deshacerUltimo(),
              },
              {
                clave: 'rehacer',
                etiqueta: 'Rehacer',
                deshabilitado: historial.siguienteArehacer() === null || trabajandoHistorial,
                descripcion: historial.siguienteArehacer()
                  ? `Rehacer: ${historial.siguienteArehacer()?.etiqueta} (Ctrl+Y)`
                  : 'Nada que rehacer',
                onClick: () => void rehacerUltimo(),
              },
            ]}
            acciones={[
              {
                clave: 'eliminar',
                etiqueta: 'Eliminar selección',
                deshabilitado: seleccionado === null && vanoElegido === null,
                descripcion:
                  seleccionado === null && vanoElegido === null
                    ? 'Elige un trazo o un vano con Seleccionar para poder eliminarlo'
                    : 'Eliminar el trazo elegido (Supr)',
                onClick: () => pedirBorrado(),
              },
            ]}
            vista={[
              {
                clave: 'girarIzquierda',
                etiqueta: 'Girar el plano a la izquierda',
                descripcion: 'Girar el plano 90° a la izquierda (solo la vista)',
                onClick: () => cambiarVista(girar(vistaDelPlano, false)),
              },
              {
                clave: 'girarDerecha',
                etiqueta: 'Girar el plano a la derecha',
                descripcion: 'Girar el plano 90° a la derecha (solo la vista)',
                onClick: () => cambiarVista(girar(vistaDelPlano, true)),
              },
              {
                clave: 'voltearH',
                etiqueta: 'Voltear el plano de izquierda a derecha',
                activo: vistaDelPlano.volteoH,
                descripcion: 'Voltear el plano en espejo, de izquierda a derecha (solo la vista)',
                onClick: () => cambiarVista({ ...vistaDelPlano, volteoH: !vistaDelPlano.volteoH }),
              },
              {
                clave: 'voltearV',
                etiqueta: 'Voltear el plano de arriba abajo',
                activo: vistaDelPlano.volteoV,
                descripcion: 'Voltear el plano en espejo, de arriba abajo (solo la vista)',
                onClick: () => cambiarVista({ ...vistaDelPlano, volteoV: !vistaDelPlano.volteoV }),
              },
            ]}
            onLaminas={() => setLaminasDe(planoElegido)}
            onAlternar={alternar}
            orientacion={compacto ? 'horizontal' : 'vertical'}
      />
    );
  };

  return (
    <div className={claseEspacio}>
      <div className="estacion__cabecera">
        {cabecera}
        <div className="estacion__plano">
          <label className="sr-only" htmlFor="cuant-plano">
            Plano
          </label>
          <select
            id="cuant-plano"
            className="select"
            value={planoElegido}
            onChange={(e) => {
              setPlanoElegido(e.target.value);
              setBorrador([]);
              setSeleccion(null);
            }}
          >
            <option value="">Sin planos</option>
            {listaDePlanos.map((p) => (
              <option key={p.id} value={p.id}>
                {p.nombre} · v{p.version}
                {p.n_trazos_por_revisar > 0 ? ` · ${p.n_trazos_por_revisar} por revisar` : ''}
              </option>
            ))}
          </select>
        </div>
        <button
          type="button"
          className="btn-icono"
          aria-label="Subir plano"
          title="Subir plano"
          onClick={() => setSubiendoPlano(true)}
        >
          <Upload size={16} aria-hidden />
        </button>
        {plano !== undefined && barra('funciones')}
        {plano !== undefined && (
          <MostrarDelPlano
            presentes={dibujo ? categoriasPresentes(dibujo.categorias.values(), vanosVisibles.length > 0) : []}
            ocultas={ocultas}
            onAlternar={alternarCategoria}
          />
        )}
        <BarraDeNivelesDePisoATecho
          niveles={nivelesDePisoATecho.data}
          plantaId={plano?.nivel_de_obra_id ?? null}
          activoId={nivelDeTrazo?.id ?? null}
          puedeEditar={puedeAprobar}
          onAgregar={() => setAltaDeNivelAbierta(true)}
          onElegir={(n) => {
            const hoja = n.plano_id ?? listaDePlanos.find((p) => p.nivel_de_obra_id === n.planta_id)?.id ?? null;
            if (hoja === null) {
              setAviso(`Ninguna hoja está asignada a la planta ${n.planta_clave}: asígnala en la pestaña Planos.`);
              return;
            }
            setNivelElegidoId(n.id);
            if (hoja !== planoElegido) {
              setPlanoElegido(hoja);
              setBorrador([]);
              setSeleccion(null);
            }
          }}
        />
        <span className="estacion__relleno" />
        <button
          type="button"
          className={arbolAbierto ? 'btn-icono is-activo' : 'btn-icono'}
          aria-label="Mostrar u ocultar el árbol del presupuesto"
          aria-pressed={arbolAbierto}
          title="Árbol del presupuesto"
          onClick={() => setArbolAbierto(!arbolAbierto)}
        >
          <PanelLeft size={16} aria-hidden />
        </button>
        <button
          type="button"
          className={detalleAbierto ? 'btn-icono is-activo' : 'btn-icono'}
          aria-label="Mostrar u ocultar el detalle del trazo"
          aria-pressed={detalleAbierto}
          title="Detalle del trazo"
          onClick={() => setDetalleAbierto(!detalleAbierto)}
        >
          <PanelRight size={16} aria-hidden />
        </button>
      </div>

      {nivelesDePisoATecho.data &&
        (() => {
          const delaPlanta = nivelesDePisoATecho.data.niveles.filter((n) => n.planta_id === (plano?.nivel_de_obra_id ?? null));
          const mostrado = nivelDeTrazo ?? delaPlanta.find((n) => n.id === null) ?? null;
          return mostrado ? (
            <DatosDelNivel
              nivel={mostrado}
              niveles={nivelesDePisoATecho.data}
              puedeEditar={puedeAprobar}
              onPlanta={(plantaId) => {
                const f = filasDeLosNiveles.find((x) => x.deObra?.id === plantaId);
                if (f) setNivelEnEdicion(f.nivelId);
              }}
              onDibujarLosa={(n) => {
                if (n.id === null) return;
                if (n.plano_id && n.plano_id !== planoElegido) setPlanoElegido(n.plano_id);
                setElementoPorColocar(null);
                setZonaPorColocar({ tipo: 'losa', zonaId: n.id, nombre: n.nombre });
                cambiarHerramienta('rectangulo');
                setAviso(`Traza el área de la losa del nivel ${n.numero}. Esc termina.`);
              }}
              onAviso={setAviso}
            />
          ) : null;
        })()}

      {!renglonEnDetalle && renglonDeFoco}

      <div
        className="estacion__cuerpo"
        style={
          {
            '--ancho-arbol': `${anchoArbol.ancho}px`,
            '--ancho-detalle': `${anchoDetalle.ancho}px`,
          } as React.CSSProperties
        }
      >
        {arbolAbierto && panelDelArbol}
        {arbolAbierto && !compacto && (
          <SeparadorDeAncho
            etiqueta="Ancho del árbol del presupuesto"
            lado="izquierda"
            ancho={anchoArbol.ancho}
            minimo={200}
            maximo={560}
            onCambio={anchoArbol.fijar}
            onSoltar={anchoArbol.recordar}
            onRestablecer={anchoArbol.restablecer}
          />
        )}

        {pantallaPropia && (
          <div className="estacion__pantalla">
            {aviso && (
              <div className="text-sm estacion__pantalla-aviso" role="status">
                {aviso}
              </div>
            )}
            {pestana === 'elementos' && <PantallaDeElementos clave={elementoDeBiblioteca} rol={sesion?.rol} obraId={obraId} />}
            {pestana === 'artefacto' &&
              (esGeneral(plantillaDeMuro) ? (
                <EditorDeArtefacto seleccion={plantillaDeMuro as string} obraId={obraId} onElegir={setPlantillaDeMuro} />
              ) : (
                <PantallaDeArtefacto plantillaId={plantillaDeMuro} onElegir={setPlantillaDeMuro} obraId={obraId} />
              ))}
            {pestana === 'parametrico' && (
              <PantallaParametrica
                obraId={obraId}
                obraClave={obras.data?.find((o) => o.id === obraId)?.clave ?? null}
                rol={sesion?.rol}
              />
            )}
          </div>
        )}
        <div className="estacion__lienzo" style={pantallaPropia ? { display: 'none' } : undefined}>
          {plano === undefined ? (
            <div className="empty">
              <div className="empty-title">
                {planos.isLoading ? 'Cargando planos…' : 'Esta obra no tiene planos'}
              </div>
              {!planos.isLoading && (
                <div className="empty-sub">Sube una imagen del plano para empezar a trazar.</div>
              )}
            </div>
          ) : (
            <>
              <div role="region" aria-label="Paletas de herramientas" className="paletas">
                <PaletaFlotante id="medir" titulo="Medir" lado="izquierda">
                  {barra('medir')}
                </PaletaFlotante>
                {!modoSolicitud && (
                  <PaletaFlotante id="construir" titulo="Construir" lado="derecha">
                    {barra('construir')}
                  </PaletaFlotante>
                )}
              </div>


              <div className="estacion__paneles">
                {!modoSolicitud &&
                  colocacion.activo === null &&
                  colocacion.juego === null &&
                  (herramienta === 'linea' ||
                  herramienta === 'muro' ||
                  herramienta === 'polilinea' ||
                  herramienta === 'arco' ||
                  herramienta === 'rectangulo_l' ||
                  herramienta === 'circulo_l' ||
                  herramienta === 'elipse_l' ||
                  herramienta === 'punto') && (
                  <OpcionesDeHerramienta
                    herramienta={herramienta === 'punto' ? 'punto' : 'linea'}
                    grosorM={grosorM}
                    onGrosor={setGrosorM}
                    pendientePct={pendientePct}
                    onPendiente={setPendientePct}
                    alineacion={alineacion}
                    onAlineacion={setAlineacion}
                    forma={formaPunto}
                    onForma={setFormaPunto}
                    contornoElegido={contornoElegido}
                    clasificacion={muroNuevo}
                    obraId={obraId}
                    onClasificacion={setMuroNuevo}
                    onAbrirArtefacto={(id) => {
                      setPlantillaDeMuro(id);
                      setPestana('artefacto');
                    }}
                    muro={herramienta === 'punto' || tipoDelConcepto !== 'area' || medicionActiva ? null : opcionesMuro}
                    onMuro={(cambio) => setCambiosDeMuro((o) => ({ ...o, ...cambio }))}
                  />
                )}
                {herramienta === 'contorno' && <OpcionesDeContorno modo={modoContorno} onModo={setModoContorno} />}
                {(herramienta === 'cancel_bano' || herramienta === 'domo') && (
                  <OpcionesDeCarpinteria
                    pieza={herramienta}
                    obraId={obraId}
                    opciones={opcionesCarpinteria}
                    onCambiar={(cambio) => setOpcionesCarpinteria((o) => ({ ...o, ...cambio }))}
                    puedeDefinir={sesion?.rol === 'control_obra' || sesion?.rol === 'costos'}
                    onAviso={setAviso}
                    onError={setAviso}
                  />
                )}
                {herramienta === 'vano' && (
                  <OpcionesDeVano
                    opciones={opcionesVano}
                    onCambiar={(cambio) => {
                      setOpcionesVano((o) => ({ ...o, ...cambio }));
                      if (cambio.modo) setVanoIni(null);
                    }}
                    puedeDefinir={sesion?.rol === 'control_obra' || sesion?.rol === 'costos'}
                    hayObjetivo={features.some((f) => ['LineString', 'Polygon'].includes(String(f.geometry.type)))}
                    onAviso={setAviso}
                    onError={setAviso}
                    obraId={obraId}
                    onPonerEnLosQueEstan={(tipo) => void accionesDeVano.ponerEnLosQueEstan(obraId, tipo)}
                  />
                )}
                {propuestasDelPlano.length > 0 && (
                  <PanelDePropuestas
                    total={propuestasDelPlano.length}
                    elegidas={propuestasElegidas.length}
                    resumen={resumenDePropuestas}
                    trabajando={aceptarPropuestas.isPending || rechazarPropuestas.isPending}
                    onAceptar={() => void resolverPropuestas('aceptar')}
                    onRechazar={() => void resolverPropuestas('rechazar')}
                    onElegirTodas={() => setPropuestasDescartadas(new Set())}
                  />
                )}
                {empalmeAbierto && empalmeVersion && (
                  <OpcionesDeEmpalme
                    versiones={versionesPrevias}
                    versionId={empalmeVersion.id}
                    onVersion={(id) => {
                      setEmpalmeVersionId(id);
                      setFantasmaElegido(null);
                    }}
                    dx={empalmeDx}
                    dy={empalmeDy}
                    onDesfase={(x, y) => {
                      setEmpalmeDx(x);
                      setEmpalmeDy(y);
                    }}
                    porTraer={fantasmasPorTraer.length}
                    elegido={fantasmaElegido !== null}
                    trabajando={trayendo}
                    onTraerElegido={() => fantasmaElegido && void traerFantasmas([fantasmaElegido])}
                    onTraerTodos={() => void traerFantasmas(fantasmasPorTraer.map((f) => f.id))}
                    onCerrar={() => setEmpalmeAbierto(false)}
                    opacidad={empalmeOpacidad}
                    onOpacidad={setEmpalmeOpacidad}
                  />
                )}
                {herramienta === 'nota' && (
                  <OpcionesDeNota
                    clase={claseDeNota}
                    onClase={(c) => {
                      setClaseDeNota(c);
                      setBorrador([]);
                    }}
                  />
                )}
                {volumenAbierto && (
                  <PanelVolumen
                    key={seleccionado?.id ?? 'sin-trazo'}
                    trazo={
                      seleccionado
                        ? { id: seleccionado.id, geometry: seleccionado.geometry, nombre: nombreDelTrazo }
                        : null
                    }
                    escalaMPorUnidad={escalaDelPlano}
                    onCerrar={() => setVolumenAbierto(false)}
                  />
                )}
              </div>

              {datosAbiertos && (
                <CuadroDeDatos
                  resumen={resumen}
                  nombreDeNodo={nombreDeNodo}
                  calibrada={escalaDelPlano !== null}
                  mediciones={listaDeMediciones}
                  onCerrar={() => setDatosAbiertos(false)}
                />
              )}

              <div className="estacion__hud">
                <span
                  className={`badge badge--${escalaDelPlano === null ? 'warn' : 'ok'}`}
                  title={
                    escalaDelPlano === null
                      ? 'Sin calibrar: se asume 1 unidad de plano = 1 m y las cantidades están en unidades de plano.'
                      : `1 unidad de plano = ${escalaDelPlano} m`
                  }
                >
                  {escalaDelPlano === null
                    ? 'Sin calibrar: cantidades en unidades de plano'
                    : `Escala 1 u = ${escalaDelPlano.toPrecision(4)} m`}
                </span>
                {filtrando && (
                  <span className="badge badge--info" role="status">
                    Solo {elegidos.size} {elegidos.size === 1 ? 'concepto' : 'conceptos'}
                  </span>
                )}
                {solicitudEnVista && (
                  <span className="badge badge--info" data-testid="banner-marcas-de-solicitud">
                    Marcas de la solicitud de cambio (solo lectura): {marcasDelPlanoSolicitud.length} en este plano.{' '}
                    <Link to="/solicitudes-cambio">Volver a la solicitud</Link>
                  </span>
                )}
              </div>

              <Visor
                claveDePlano={planoElegido}
                vistaDelPlano={vistaDelPlano}
                fondoUrl={fondoUrl}
                hojaPdf={pdf.hoja}
                // Al abrir se arma una sola vez, con todo ya en la mano, y no una por cada respuesta que llega.
                ocultas={ocultas}
                noSuman={noSuman}
                onNoSuma={setAviso}
                dibujo={colocacion.esperando || esperaLaPrimera(vanosConsulta) || esperaLaPrimera(castillosDeLaRed) || esperaLaPrimera(origenesDeLaHoja) ? null : dibujo}
                trazos={trazosALaVista}
                caraMarcada={trazoDeLaCaraMarcada}
                empalme={empalmeAbierto ? fantasmasPorTraer.map((f) => ({ id: f.id, geometry: f.geometry })) : undefined}
                empalmeDesfase={[desfaseDeTexto(empalmeDx), desfaseDeTexto(empalmeDy)]}
                empalmeElegidoId={fantasmaElegido}
                empalmeOpacidad={empalmeOpacidad / 100}
                onElegirFantasma={setFantasmaElegido}
                enlaces={enlacesVisibles}
                propuestas={[
                  ...propuestasDelPlano.map((f) => ({ id: f.id, geometry: f.geometry, elegida: !propuestasDescartadas.has(f.id) })),
                  ...previasAuto.map((g, i) => ({ id: `previa-${i}`, geometry: g, elegida: true })),
                ]}
                onAlternarPropuesta={(id) =>
                  !id.startsWith('previa-') &&
                  setPropuestasDescartadas((d) => {
                    const n = new Set(d);
                    if (n.has(id)) n.delete(id);
                    else n.add(id);
                    return n;
                  })
                }
                onUsarEnlace={usarEnlace}
                notas={notasVisibles}
                seleccion={seleccion}
                seleccionados={extras}
                onSeleccionarVarios={(ids, agregar) => {
                  const nuevos = agregar ? [...idsElegidos, ...ids.filter((id) => !idsElegidos.includes(id))] : [...ids];
                  setSeleccion(nuevos[0] === undefined ? null : { tipo: 'trazo', id: nuevos[0] });
                  setExtras(new Set(nuevos.slice(1)));
                  if (nuevos.length > 1) setAviso(`${nuevos.length} trazos elegidos con la ventana.`);
                }}
                herramienta={herramienta}
                borrador={trazandoLaRed ? muros.sinGuardar : polilineaEnCurso ? borrador : []}
                marcas={
                  herramienta === 'muro'
                    ? nodosDeLaRed.map((n): Punto => [n.x, n.y])
                    : polilineaEnCurso
                      ? []
                      : borrador
                }
                previa={previa}
                asistir={asistida ? asistir : undefined}
                huecoEnCurso={huecoEnCurso}
                bandaEnCurso={bandaEnCurso}
                fantasma={fantasma}
                etiquetas={[
                  ...etiquetasConZonas,
                  ...marcasDeArtefactos(colocacion.colocados.filter((c) => !trazosApagados.has(String(c.en_trazo))), features),
                  ...colocacion.pendientes.map((x) => ({
                    tipo: 'artefacto' as const, punto: x.punto, texto: x.de ? rotuloEnElPlano(x.de.nombre, x.de.simbolo) : '…', estado: 'guardando' as const,
                  })),
                  ...(propuestos?.puntos ?? []).map((punto, i) => ({
                    tipo: 'artefacto' as const, punto, texto: rotuloEnElPlano(propuestos!.mueble.nombre, propuestos!.mueble.simbolo),
                    estado: 'propuesta' as const, trazoId: String(i),
                  })),
                ]}
                // Arrastrar la marca de uno de los elegidos los mueve todos juntos (encerrar el baño y arrastrarlo).
                onMoverMarca={(trazoId, dx, dy) => void moverTrazos(idsElegidos.includes(trazoId) ? idsElegidos : [trazoId], dx, dy)}
                onQuitarPropuesta={(clave) => setPropuestos((p) => (p ? { ...p, puntos: p.puntos.filter((_, i) => String(i) !== clave) } : p))}
                cotas={cotas}
                guiasDeRelleno={guiasVisibles}
                bajadasDeRelleno={bajadasVisibles}
                onMover={asistida ? setCursor : undefined}
                onCoordenadas={ponerCoordenadas}
                onMenu={abrirMenuDelTrazo}
                castillos={castillosEnLaPlanta}
                castillosDibujados={castillosDelDibujo}
                castilloElegidoId={castilloElegido}
                muroDeCastillosId={seleccion?.tipo === 'trazo' ? seleccion.id : null}
                castillosInteractivos={herramienta === 'seleccionar' || (herramienta === 'muro' && muros.cadena.length === 0)}
                onElegirCastillo={elegirCastilloEnLaPlanta}
                onMoverCastillo={moverCastilloEnLaPlanta}
                vanos={vanosVisibles}
                vanoElegidoId={vanoElegidoId}
                onElegirVano={elegirVano}
                onAjustarVano={ajustarVano}
                onSoltarVano={moviendoVano ? soltarVanoEn : null}
                onBorrarVano={(id) => {
                  const v = (vanosConsulta.data ?? []).find((x) => x.id === id);
                  if (v) void accionesDeVano.quitar(v);
                }}
                onMenuVano={(id, x, y) => {
                  elegirVano(id);
                  setMenuDelVano({ id, x, y });
                }}
                onPunto={alPunto}
                onSeleccionar={alElegirEnElPlano}
              />

              <div className="estacion__mensajes">
                {sinEscala && (
                  <div className="badge badge--warn row" role="alert" data-testid="aviso-sin-escala" style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                    <span>
                      {features.some((f) => f.geometry.type !== 'Point')
                        ? 'Este plano ya tiene trazos pero no tiene escala: sus medidas están en unidades de plano, no en metros. Calibra la escala para corregirlas y para poder trazar más.'
                        : 'Este plano no tiene escala: calibra la escala antes de trazar (el conteo de piezas sí se puede marcar sin ella).'}
                    </span>
                    <button type="button" className="btn btn--sm" data-testid="calibrar-escala-aviso" onClick={() => cambiarHerramienta('escala')}>
                      Calibrar escala (E)
                    </button>
                  </div>
                )}
                {sinEscala && esPdf && plano && archivo.data?.url && (
                  <PropuestaAutomaticaDeEscala
                    planoId={plano.id}
                    urlDelPdf={archivo.data.url}
                    onAplicada={(r: EscalaRespuesta) => trasCalibrar(r, 'aplicada')}
                  />
                )}
                {(colocacion.activo || colocacion.juego) && (
                  <div className="badge badge--info row" data-testid="trazando-con" style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap', whiteSpace: 'normal', height: 'auto', maxWidth: '100%' }}>
                    <span>
                      Trazando con «{colocacion.activo?.nombre ?? colocacion.juego?.nombre}» ·{' '}
                      {colocacion.activo && esPorLargo(colocacion.activo)
                        ? `${colocacion.puestos === 1 ? '1 tramo' : `${colocacion.puestos} tramos`} · doble clic o Enter termina el tramo`
                        : colocacion.puestos === 1 ? '1 puesto' : `${colocacion.puestos} puestos`}{' '}
                      · Esc para terminar
                    </span>
                    {colocacion.activo && esPorLargo(colocacion.activo) && plano && (
                      <LargoDeLaLinea
                        artefactoId={colocacion.activo.autorizacion.se_traza_con_id ?? colocacion.activo.id}
                        planoId={plano.id}
                        tipo={colocacion.tipo}
                        enCursoM={largoDe(borrador.length > 0 && cursor ? [...borrador, cursor] : borrador) / unidadesPorMetro}
                      />
                    )}
                    {colocacion.activo && colocacion.activo.tipos.length > 0 && (
                      <select
                        className="select"
                        aria-label="Tipo que se está poniendo"
                        style={{ width: 'auto', maxWidth: '100%' }}
                        value={colocacion.tipo || colocacion.activo.tipos[0]!.clave}
                        onChange={(e) => colocacion.setTipo(e.target.value)}
                      >
                        {colocacion.activo.tipos.map((t) => (
                          <option key={t.clave} value={t.clave}>
                            {t.nombre}
                          </option>
                        ))}
                      </select>
                    )}
                    <button type="button" className="btn btn--sm" style={{ minHeight: 44 }} onClick={() => terminarArtefacto()}>
                      Terminar
                    </button>
                  </div>
                )}
                {propuestos && (
                  <PropuestosDeMueble
                    nombre={propuestos.mueble.nombre}
                    cuantos={propuestos.puntos.length}
                    ocupado={aceptando}
                    onAceptar={() => void aceptarPropuestos()}
                    onDescartar={() => setPropuestos(null)}
                  />
                )}
                {aviso && (
                  <div className="text-sm" role="status">
                    {aviso}
                  </div>
                )}
                {trazosConsulta.error && <ErrorBanner mensaje={trazosConsulta.error.message} />}
                {plano !== undefined && !esImagen && !esPdf && (
                  <div className="text-mute text-xs">
                    Este plano no es una imagen (PNG, JPG o WebP) ni un PDF: se traza sobre una
                    rejilla en blanco.
                  </div>
                )}
                {(esImagen || esPdf) && archivo.error && (
                  <div className="text-mute text-xs">
                    No se pudo cargar el archivo del plano ({archivo.error.message}). Los trazos se
                    muestran sobre una rejilla en blanco.
                  </div>
                )}
                {esPdf && pdf.cargando && (
                  <div className="text-mute text-xs" role="status">
                    Preparando la hoja del PDF…
                  </div>
                )}
                {esPdf && pdf.error && (
                  <div className="text-mute text-xs">
                    No se pudo dibujar el PDF ({pdf.error}). Los trazos se muestran sobre una
                    rejilla en blanco.
                  </div>
                )}
              </div>
            </>
          )}
        </div>

        {detalleAbierto && !compacto && !pantallaPropia && !modoSolicitud && (
          <SeparadorDeAncho
            etiqueta="Ancho del detalle del trazo"
            lado="derecha"
            ancho={anchoDetalle.ancho}
            minimo={240}
            maximo={640}
            onCambio={anchoDetalle.fijar}
            onSoltar={anchoDetalle.recordar}
            onRestablecer={anchoDetalle.restablecer}
          />
        )}
        {detalleAbierto && !pantallaPropia && !modoSolicitud && detalle}
      </div>

      {plano !== undefined && (
        <div className="estacion__estado" aria-label="Estado del plano">
          <span ref={coordenadasRef} className="text-mute text-xs mono" data-testid="coordenadas-del-cursor" title="Coordenadas del cursor" />
          {seleccionado !== null && (herramienta === 'seleccionar' || herramienta === 'mover') && (
            <div className="estacion__dibujo row" role="group" aria-label="Mover y girar el trazo">
              {idsElegidos.length > 1 && <span className="text-xs">{idsElegidos.length} trazos</span>}
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => cambiarHerramienta('mover')}>
                Mover
              </button>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                aria-label="Girar 90° a la izquierda"
                onClick={() => void girarTrazo(idsElegidos, gradosDeGiro('izquierda', 90, vistaDelPlano))}
              >
                ↺ 90°
              </button>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                aria-label="Girar 90° a la derecha"
                onClick={() => void girarTrazo(idsElegidos, gradosDeGiro('derecha', 90, vistaDelPlano))}
              >
                ↻ 90°
              </button>
              <input
                className="input"
                aria-label="Ángulo de giro (grados)"
                inputMode="decimal"
                style={{ width: 52 }}
                value={anguloLibre}
                onChange={(e) => setAnguloLibre(e.target.value)}
              />
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                aria-label="Girar el ángulo escrito a la derecha"
                disabled={!Number.isFinite(Number(anguloLibre)) || Number(anguloLibre) === 0 || Math.abs(Number(anguloLibre)) > 360}
                onClick={() => void girarTrazo(idsElegidos, gradosDeGiro('derecha', Number(anguloLibre), vistaDelPlano))}
              >
                Girar ↻
              </button>
            </div>
          )}
          {(forma || herramienta === 'muro' || herramienta === 'hueco' || herramienta === 'escala' || herramienta === 'copiar' || herramienta === 'mover' || herramienta === 'vano' || herramienta === 'cancel_bano' || herramienta === 'domo' || herramienta === 'enlace' || herramienta === 'conteo_auto') && (
            <div className="estacion__dibujo row" role="group" aria-label="Trazo en curso">
              {herramienta === 'muro' && (
                <>
                  <span className="text-mute text-xs" data-testid="trazar-muro-ayuda">
                    {modoDeMuro === 'partir'
                      ? 'Partir tramo: clic sobre un tramo, donde nace el nodo'
                      : modoDeMuro === 'castillo'
                        ? 'Castillo: clic en un nodo o sobre un tramo'
                        : modoDeMuro === 'divisoria'
                          ? divisoriaDesde === null
                            ? 'Línea divisoria: clic en el primer punto (cierra un recinto sin ser muro)'
                            : 'Clic en el segundo punto · Esc cancela'
                          : modoDeMuro === 'mover'
                      ? nodoPorMover === null
                        ? 'Mover nodo: clic en un nodo'
                        : 'Clic en el destino del nodo · Esc cancela'
                      : muros.cadena.length === 0
                        ? 'Trazar muro: clic en el primer nodo (se engancha a los que ya hay)'
                        : 'Clic en el siguiente nodo · Esc termina'}
                  </span>
                  <button
                    type="button"
                    className="btn btn--sm"
                    data-testid="trazar-muro-modo"
                    onClick={() => {
                      limpiarDibujo();
                      setModoDeMuro((m) => (m === 'mover' ? 'trazar' : 'mover'));
                    }}
                  >
                    {modoDeMuro === 'mover' ? 'Volver a trazar' : 'Mover un nodo'}
                  </button>
                  <button
                    type="button"
                    className="btn btn--sm"
                    data-testid="trazar-muro-divisoria"
                    aria-pressed={modoDeMuro === 'divisoria'}
                    onClick={() => {
                      limpiarDibujo();
                      setDivisoriaDesde(null);
                      setModoDeMuro((m) => (m === 'divisoria' ? 'trazar' : 'divisoria'));
                    }}
                  >
                    {modoDeMuro === 'divisoria' ? 'Volver a trazar' : 'Línea divisoria'}
                  </button>
                  <button
                    type="button"
                    className="btn btn--sm"
                    data-testid="trazar-muro-partir"
                    aria-pressed={modoDeMuro === 'partir'}
                    onClick={() => {
                      limpiarDibujo();
                      setModoDeMuro((m) => (m === 'partir' ? 'trazar' : 'partir'));
                    }}
                  >
                    Partir tramo
                  </button>
                  <button
                    type="button"
                    className="btn btn--sm"
                    data-testid="trazar-muro-castillo"
                    aria-pressed={modoDeMuro === 'castillo'}
                    onClick={() => {
                      limpiarDibujo();
                      setModoDeMuro((m) => (m === 'castillo' ? 'trazar' : 'castillo'));
                    }}
                  >
                    Castillo
                  </button>
                </>
              )}
              {herramienta === 'vano' && (
                <span className="text-mute text-xs">
                  Vano ({opcionesVano.tipo}, {opcionesVano.modo === 'punto' ? 'por punto' : 'por línea'}): clic sobre un muro, línea o área · Esc termina
                </span>
              )}
              {herramienta === 'cancel_bano' && (
                <span className="text-mute text-xs" data-testid="cancel-bano-ayuda">
                  {borrador.length === 0 ? 'Cancel de baño: clic en un extremo, dentro del baño' : 'Clic en el otro extremo · Esc cancela'}
                </span>
              )}
              {herramienta === 'domo' && (
                <span className="text-mute text-xs" data-testid="domo-ayuda">
                  Domo: clic en su centro, sobre la losa de la azotea o del entrepiso · Esc termina
                </span>
              )}
              {herramienta === 'mover' && (
                <span className="text-mute text-xs">
                  {borrador.length === 0
                    ? 'Mover: clic en el punto base'
                    : 'Clic en el destino · Esc cancela'}
                </span>
              )}
              {herramienta === 'copiar' && (
                <span className="text-mute text-xs">
                  Copiar en lote: clic donde va cada copia · {copias.current}{' '}
                  {copias.current === 1 ? 'copia' : 'copias'} · Esc termina
                </span>
              )}
              {herramienta === 'conteo_auto' && (
                <span className="text-mute text-xs">
                  {borrador.length === 0
                    ? 'Conteo automático: clic en una esquina del símbolo que quieres contar'
                    : 'Clic en la esquina opuesta del símbolo'}
                </span>
              )}
              {herramienta === 'enlace' && (
                <span className="text-mute text-xs">
                  {borrador.length === 0
                    ? 'Enlace a otra hoja: clic en una esquina de la zona (un detalle, un corte)'
                    : 'Clic en la esquina opuesta'}
                </span>
              )}
              {herramienta === 'escala' && (
                <span className="text-mute text-xs">
                  {borrador.length === 0
                    ? 'Marca el primer punto de una distancia conocida (una cota, un eje)'
                    : 'Marca el segundo punto'}
                </span>
              )}
              {herramienta === 'hueco' && (
                <>
                  <span className="text-mute text-xs">
                    Hueco: {huecoEnCurso.length} vértices · Enter lo cierra · Retroceso quita · Esc lo descarta
                  </span>
                  <button
                    type="button"
                    className="btn btn--accent btn--sm"
                    disabled={huecoEnCurso.length < PUNTOS_MINIMOS_DE_HUECO || agregarHueco.isPending}
                    onClick={() => void cerrarHueco()}
                  >
                    Cerrar hueco
                  </button>
                </>
              )}
              {forma && forma !== 'punto' && clicsDeLaForma === undefined && (
                <>
                  <span className="text-mute text-xs">
                    {forma === 'contorno'
                      ? `${borrador.length} clics · modo ${modoContorno === 'arco' ? 'arco' : 'recto'} (T) · Enter cierra el contorno · Retroceso quita · Esc descarta`
                      : `${borrador.length} vértices · Enter cierra · Retroceso quita · Esc descarta`}
                  </span>
                  <button
                    type="button"
                    className="btn btn--accent btn--sm"
                    disabled={
                      forma === 'contorno'
                        ? contornoCerrado(borrador, tramosContorno) === null
                        : !trazoCompleto(GEOMETRIA_DE[forma as HerramientaDeDibujo], borrador)
                    }
                    onClick={terminar}
                  >
                    {forma === 'contorno' ? 'Cerrar contorno' : 'Terminar trazo'}
                  </button>
                </>
              )}
              {forma && forma !== 'punto' && clicsDeLaForma !== undefined && (
                <span className="text-mute text-xs">
                  {PASOS_DE_LA_FORMA[forma as HerramientaDeDibujo]} · clic {borrador.length + 1} de {clicsDeLaForma} · Esc descarta
                </span>
              )}
              {forma === 'punto' && formaPunto !== null && colocacion.activo === null && colocacion.juego === null && (
                <span className="text-mute text-xs">
                  Clic para estampar: {formaPunto.nombre ?? NOMBRE_DE_FORMA[formaPunto.tipo]} {formaPunto.anchoM} ×{' '}
                  {formaPunto.altoM} m
                </span>
              )}
            </div>
          )}
          {asistida && herramienta !== 'escala' && (
            <BotonDeAyudas
              abiertas={ayudasAbiertas}
              onAbiertas={setAyudasAbiertas}
              ortogonal={ortogonal}
              onOrtogonal={setOrtogonal}
              pasoGrados={pasoGrados}
              onPaso={setPasoGrados}
              baseGrados={baseGrados}
              onBase={setBaseGrados}
              referenciasOn={referenciasOn}
              onReferenciasOn={setReferenciasOn}
              referencias={referencias}
              onReferencia={(tipo, on) => setReferencias((r) => ({ ...r, [tipo]: on }))}
            />
          )}
          <button
            type="button"
            className={ortogonal ? 'estado-pastilla is-activa' : 'estado-pastilla'}
            aria-pressed={ortogonal}
            title="Ortogonal (F8). Mantén Mayús para invertirlo un momento."
            onClick={() => setOrtogonal(!ortogonal)}
          >
            ORTO {pasoGrados}°
          </button>
          <button
            type="button"
            className={referenciasOn ? 'estado-pastilla is-activa' : 'estado-pastilla'}
            aria-pressed={referenciasOn}
            title="Referencia a objetos (F3)"
            onClick={() => setReferenciasOn(!referenciasOn)}
          >
            REF
          </button>
          <span>
            {medicionActiva ? (
              <span data-testid="tipo-del-concepto" title="La medición activa: lo que dibujes entra a ella">
                Medición «{medicionActiva.nombre}» · {NOMBRE_DE_TIPO[medicionActiva.tipo]} ({medicionActiva.unidad}) ·{' '}
              </span>
            ) : (
              tipoDelConcepto !== null && (
                <span data-testid="tipo-del-concepto" title="El tipo de medición sale de la unidad del concepto elegido">
                  {matrizActiva ? `${matrizActiva.clave} · ` : ''}
                  {NOMBRE_DE_TIPO[tipoDelConcepto]} ({unidadEnFoco}) ·{' '}
                </span>
              )
            )}
            {featuresVisibles.length} de {features.length} {features.length === 1 ? 'trazo' : 'trazos'}
            {filtrando ? ' (filtrados)' : ''}
          </span>
          <span>
            {listaDeNotas.length} {listaDeNotas.length === 1 ? 'nota' : 'notas'}
          </span>
          <span data-testid="autoguardado" aria-live="polite" title="Cada cambio llega a la API al momento">
            {/* La fila de muros tiene huecos entre un envío y el siguiente: cuenta mientras quede algo. */}
            {guardandoAhora || muros.pendientes > 0 ? 'Guardando…' : 'Todo guardado'}
          </span>
          <span className="text-mute" style={{ marginLeft: 'auto' }} title="Atajos de teclado de las herramientas; en pantalla táctil, dos dedos acercan">
            Atajos: {Object.keys(ATAJOS).map((k) => k.toUpperCase()).join(' ')} · táctil: 2 dedos zoom
          </span>
        </div>
      )}

      {menuDelTrazo !== null && seleccionado !== null && seleccionado.id === menuDelTrazo.id && (
        <div
          style={{ position: 'fixed', inset: 0, zIndex: 40 }}
          onPointerDown={() => setMenuDelTrazo(null)}
          onContextMenu={(e) => {
            e.preventDefault();
            setMenuDelTrazo(null);
          }}
        >
          <div
            role="menu"
            aria-label="Opciones del trazo"
            onPointerDown={(e) => e.stopPropagation()}
            style={{
              position: 'fixed',
              left: Math.min(menuDelTrazo.x, window.innerWidth - 200),
              top: Math.min(menuDelTrazo.y, window.innerHeight - 170),
              width: 190,
              display: 'grid',
              gap: 2,
              padding: 6,
              border: '1px solid var(--c-line-strong)',
              borderRadius: 10,
              background: 'var(--c-surface)',
              boxShadow: '0 6px 24px rgb(0 0 0 / .18)',
            }}
          >
            <button type="button" role="menuitem" className="btn btn--ghost btn--sm" onClick={() => { setMenuDelTrazo(null); cambiarHerramienta('mover'); }}>
              Mover
            </button>
            <button
              type="button"
              role="menuitem"
              className="btn btn--ghost btn--sm"
              onClick={() => {
                setMenuDelTrazo(null);
                void girarTrazo(idsElegidos, gradosDeGiro('izquierda', 90, vistaDelPlano));
              }}
            >
              Girar 90° a la izquierda
            </button>
            <button
              type="button"
              role="menuitem"
              className="btn btn--ghost btn--sm"
              onClick={() => {
                setMenuDelTrazo(null);
                void girarTrazo(idsElegidos, gradosDeGiro('derecha', 90, vistaDelPlano));
              }}
            >
              Girar 90° a la derecha
            </button>
            <button type="button" role="menuitem" className="btn btn--ghost btn--sm" onClick={() => { setMenuDelTrazo(null); pedirBorrado(); }}>
              Borrar el trazo
            </button>
          </div>
        </div>
      )}
      {menuDelVano !== null && vanoElegido !== null && vanoElegido.id === menuDelVano.id && (
        <div
          style={{ position: 'fixed', inset: 0, zIndex: 40 }}
          onPointerDown={() => setMenuDelVano(null)}
          onContextMenu={(e) => {
            e.preventDefault();
            setMenuDelVano(null);
          }}
        >
          <div
            role="menu"
            aria-label="Opciones del vano"
            onPointerDown={(e) => e.stopPropagation()}
            style={{
              position: 'fixed',
              left: Math.min(menuDelVano.x, window.innerWidth - 230),
              top: Math.min(menuDelVano.y, window.innerHeight - 280),
              width: 220,
              display: 'grid',
              gap: 2,
              padding: 6,
              border: '1px solid var(--c-line-strong)',
              borderRadius: 10,
              background: 'var(--c-surface)',
              boxShadow: '0 6px 24px rgb(0 0 0 / .18)',
            }}
          >
            <div className="text-xs text-mute" style={{ padding: '2px 6px' }}>
              {vanoElegido.clave} · {Number(vanoElegido.ancho_m)} × {Number(vanoElegido.alto_m)} m
            </div>
            {vanoElegido.tipo === 'puerta' && (
              <>
                <button type="button" role="menuitem" className="btn btn--ghost btn--sm" onClick={() => { setMenuDelVano(null); void accionesDeVano.cambiarHoja(vanoElegido, { lado_hoja: -(vanoElegido.lado_hoja ?? 1) }, 'hoja al otro lado'); }}>
                  Hoja al otro lado
                </button>
                <button type="button" role="menuitem" className="btn btn--ghost btn--sm" onClick={() => { setMenuDelVano(null); void accionesDeVano.cambiarHoja(vanoElegido, { bisagra: -(vanoElegido.bisagra ?? 1) }, 'bisagra'); }}>
                  Bisagra al otro extremo
                </button>
                {[0, 45, 90, 135].map((g) => (
                  <button key={g} type="button" role="menuitem" className="btn btn--ghost btn--sm" onClick={() => { setMenuDelVano(null); void accionesDeVano.cambiarHoja(vanoElegido, { apertura_grados: g }, 'apertura'); }}>
                    Hoja abierta {g}°
                  </button>
                ))}
              </>
            )}
            <button type="button" role="menuitem" className="btn btn--ghost btn--sm" onClick={() => { setMenuDelVano(null); cambiarHerramienta('seleccionar'); setMoviendoVano(true); setAviso('Mover el vano: clic en el nuevo lugar sobre su muro. Esc cancela.'); }}>
              Mover…
            </button>
            <button type="button" role="menuitem" className="btn btn--ghost btn--sm" onClick={() => { setMenuDelVano(null); setVanoElegidoId(null); void accionesDeVano.quitar(vanoElegido); }}>
              Quitar el vano
            </button>
          </div>
        </div>
      )}
      {pidiendoSustituir !== null && (
        <Modal titulo="Ya hay una matriz que cuenta" onCerrar={() => setPidiendoSustituir(null)}>
          <div className="sheet__body col gap-12" role="alertdialog" aria-label="Sustituir la matriz que cuenta para el concepto">
            <p className="text-sm">
              Este concepto ya cuenta con la cantidad de una de sus matrices. Si trazas directo sobre el concepto,{' '}
              <strong>el trazo nuevo sustituye</strong> a lo de la matriz para su cantidad (la matriz conserva sus trazos). ¿Sustituir y trazar?
            </p>
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button type="button" className="btn" onClick={() => setPidiendoSustituir(null)}>
                No, cancelar
              </button>
              <button type="button" className="btn btn--primary" onClick={() => void sustituirYTrazar()}>
                Sí, sustituir y trazar
              </button>
            </div>
          </div>
        </Modal>
      )}
      {porBorrar !== null && (
        <Modal titulo="Borrar trazo" onCerrar={() => setPorBorrar(null)}>
          <div className="sheet__body col gap-12">
            <p className="text-sm">
              Vas a borrar <strong>{nombreDelTrazo || 'el trazo elegido'}</strong>
              {seleccionado && seleccionado.properties.enlaces.length > 0
                ? ` y sus ${seleccionado.properties.enlaces.length} ${seleccionado.properties.enlaces.length === 1 ? 'enlace' : 'enlaces'}`
                : ''}
              {seleccionado && seleccionado.properties.n_huecos ? ` y sus ${seleccionado.properties.n_huecos} huecos` : ''}.
              La cantidad de cada concepto que alimentaba se recalcula. No se puede deshacer.
            </p>
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button type="button" className="btn" onClick={() => setPorBorrar(null)}>
                Cancelar
              </button>
              <button type="button" className="btn btn--danger" onClick={() => void confirmarBorrado()}>
                Borrar trazo
              </button>
            </div>
          </div>
        </Modal>
      )}

      {guardando && plano && aGuardar && (
        <AltaTrazo
          planoId={plano.id}
          versionPlano={plano.version}
          herramienta={aGuardar.tipo}
          puntos={aGuardar.puntos}
          grosorM={aGuardar.tipo === 'linea' ? grosorUsado : null}
          alineacion={aGuardar.tipo === 'linea' && grosorUsado !== null ? alineacion : null}
          grosorU={grosorUsado !== null ? grosorUsado * unidadesPorMetro : null}
          pendientePct={aGuardar.tipo === 'linea' ? pendientePct : null}
          forma={formaEstampada}
          actividades={actividades}
          actividadInicial={conceptoEnFoco}
          onElegirConcepto={setElegirConcepto}
          puedeSolicitarConcepto={puedeSolicitarConcepto}
          matrizInicial={matrizActiva?.id}
          medicion={
            medicionActiva
              ? {
                  id: medicionActiva.id,
                  nombre: medicionActiva.nombre,
                  tipo: medicionActiva.tipo,
                  nAsignaciones: asignacionesEfectivas(listaDeMediciones, medicionActiva.id),
                }
              : null
          }
          nodosDePrototipo={puedeEnlazarPrototipo ? nodosDePrototipo : null}
          onCerrar={() => {
            setGuardando(false);
            // Un punto o una forma de pocos clics se captura de una vez: si se cancela el cajón no
            // hay nada que seguir editando, se descarta. Un polígono o una polilínea se pueden seguir.
            if (forma === 'punto' || clicsDeLaForma !== undefined) limpiarDibujo();
            setFormaEstampada(null);
            setAGuardar(null);
          }}
          onGuardado={alGuardar}
        />
      )}

      {elegirConcepto && (
        <ElegirConcepto
          obraId={obraId}
          modoInicial={elegirConcepto}
          puedeSolicitar={puedeSolicitarConcepto}
          puedePonerEnLaObra={puedePonerConcepto}
          onCerrar={() => setElegirConcepto(null)}
          onElegido={(actividadId, avisoNuevo) => {
            setMatrizActiva(null);
            setConceptoActivo(actividadId);
            setElegirConcepto(null);
            setAviso(avisoNuevo);
          }}
        />
      )}

      {reasignando && (
        <ReasignarConcepto
          obraId={obraId}
          partida={reasignando}
          onCerrar={() => setReasignando(null)}
          onReasignada={(avisoNuevo) => {
            setReasignando(null);
            setAviso(avisoNuevo);
          }}
        />
      )}

      {calibrando && plano && borrador.length === 2 && (
        <CalibrarEscala
          planoId={plano.id}
          puntoA={borrador[0] as Punto}
          puntoB={borrador[1] as Punto}
          escalaActual={escalaDelPlano}
          onCerrar={() => {
            setCalibrando(false);
            setBorrador([]);
          }}
          onCalibrada={(r: EscalaRespuesta) => {
            setCalibrando(false);
            setBorrador([]);
            setHerramienta('seleccionar');
            trasCalibrar(r, 'calibrada');
          }}
        />
      )}

      {takeoffAbierto && plano && fondoUrl !== null && (
        <TakeoffAutomatico
          planoId={plano.id}
          fondoUrl={fondoUrl}
          tamanoDelFondo={pdf.hoja}
          actividades={actividades.map((a) => ({ id: a.id, etiqueta: etiquetaActividad(a, a.id), tipo: tipoDeMedicion(a.unidad) }))}
          escalaMPorUnidad={escalaDelPlano}
          onVistaPrevia={setPreviasAuto}
          onCerrar={() => setTakeoffAbierto(false)}
          onPropuestas={(cuantas, descartadas) => {
            setTakeoffAbierto(false);
            setAviso(
              `${cuantas} ${cuantas === 1 ? 'propuesta' : 'propuestas'} del takeoff: revísalas, no suman hasta aceptarlas.` +
                (descartadas > 0 ? ` ${descartadas} no se pudieron medir y se omitieron.` : ''),
            );
            invalidarTrazos();
          }}
        />
      )}

      {zonaDePlantilla !== null && plano && fondoUrl !== null && (
        <ConteoAutomatico
          planoId={plano.id}
          fondoUrl={fondoUrl}
          tamanoDelFondo={pdf.hoja}
          puntoA={zonaDePlantilla[0]}
          puntoB={zonaDePlantilla[1]}
          muebles={(artefactosParaBuscar.data ?? []).filter((a) => esDeInstalacion(a) && sePuedePoner(a))}
          onMueble={(mueble, tipo, centros, radio) => {
            setZonaDePlantilla(null);
            setBorrador([]);
            setHerramienta('seleccionar');
            proponerMuebles(mueble, tipo, centros, radio);
          }}
          actividades={actividades
            .filter((a) => tipoDeMedicion(a.unidad) === 'conteo')
            .map((a) => ({ id: a.id, etiqueta: etiquetaActividad(a, a.id) }))}
          actividadInicialId={conceptoActivo ?? undefined}
          onVistaPrevia={verCoincidencias}
          onCerrar={() => {
            setZonaDePlantilla(null);
            setBorrador([]);
          }}
          onPropuestas={(cuantas) => {
            setZonaDePlantilla(null);
            setBorrador([]);
            setHerramienta('seleccionar');
            setAviso(`${cuantas} ${cuantas === 1 ? 'coincidencia propuesta' : 'coincidencias propuestas'}: revísalas, no suman hasta aceptarlas.`);
            invalidarTrazos();
          }}
        />
      )}

      {zonaDeEnlace !== null && plano && (
        <AltaEnlaceDeHoja
          planoId={plano.id}
          puntoA={zonaDeEnlace[0]}
          puntoB={zonaDeEnlace[1]}
          destinos={hojasDeDestino}
          onCerrar={() => {
            setZonaDeEnlace(null);
            setBorrador([]);
          }}
          onCreado={(etiqueta) => {
            setZonaDeEnlace(null);
            setBorrador([]);
            setHerramienta('seleccionar');
            setAviso(`Enlace «${etiqueta}» creado: un clic en la zona lleva a esa hoja.`);
            void queryClient.invalidateQueries({
              queryKey: getListarEnlacesDeHojaApiV1PlanosPlanoIdEnlacesGetQueryKey(planoElegido),
            });
          }}
        />
      )}

      {proponiendoEscala && plano && archivo.data?.url && (
        <ProponerEscala
          planoId={plano.id}
          urlDelPdf={archivo.data.url}
          escalaActual={escalaDelPlano}
          onCerrar={() => setProponiendoEscala(false)}
          onAplicada={(r: EscalaRespuesta) => {
            setProponiendoEscala(false);
            trasCalibrar(r, 'aplicada');
          }}
        />
      )}

      {notaPunto !== null && plano && (
        <AltaNota
          planoId={plano.id}
          versionPlano={plano.version}
          punto={notaPunto}
          tipo={claseDeNota}
          destino={notaDestino}
          actividades={actividades}
          onCerrar={() => {
            setNotaPunto(null);
            setNotaDestino(null);
            setBorrador([]);
          }}
          onGuardada={() => {
            setNotaPunto(null);
            setNotaDestino(null);
            setBorrador([]);
            setAviso(`${NOMBRE_DE_ANOTACION[claseDeNota]} guardada.`);
            void queryClient.invalidateQueries({
              queryKey: getNotasDePlanoApiV1PlanosPlanoIdNotasGetQueryKey(planoElegido),
            });
          }}
        />
      )}

      {enlaceAReemplazar && seleccionado && (
        <ReemplazarEnlace
          planoId={planoElegido}
          enlace={enlaceAReemplazar}
          candidatos={features.filter((f) => f.id !== seleccionado.id)}
          nombreDelNodo={nombreDeNodo(enlaceAReemplazar.tipo_nodo, enlaceAReemplazar.nodo_id)}
          onCerrar={() => setReemplazando(null)}
          onReemplazado={() => {
            setReemplazando(null);
            setAviso('Enlace reemplazado: el anterior queda como evidencia y ya no suma.');
            void queryClient.invalidateQueries({
              queryKey: getTrazosDePlanoApiV1PlanosPlanoIdTrazosGetQueryKey(planoElegido),
            });
            void queryClient.invalidateQueries({
              queryKey: getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey(obraId),
            });
          }}
        />
      )}

      {altaDeNivelAbierta && nivelesDePisoATecho.data && (
        <AltaDeNivel
          obraId={obraId}
          niveles={nivelesDePisoATecho.data}
          plantaId={plano?.nivel_de_obra_id ?? null}
          planoId={planoElegido}
          onCerrar={() => setAltaDeNivelAbierta(false)}
          onCreado={(n) => setNivelElegidoId(n.id)}
          onAviso={setAviso}
        />
      )}
      {nivelEnEdicion && (
        <CotasDelNivel
          key={`${nivelEnEdicion.nivelId}-${nivelEnEdicion.deObra?.updated_at ?? 'sin-alta'}`}
          obraId={obraId}
          fila={nivelEnEdicion}
          puedeEditar={puedeAprobar}
          onCerrar={() => setNivelEnEdicion(null)}
          onGuardado={setAviso}
        />
      )}

      {subiendoPlano && (
        <AltaPlano
          obraId={obraId}
          onCerrar={() => setSubiendoPlano(false)}
          onRegistrado={(id) => {
            setSubiendoPlano(false);
            setPlanoElegido(id);
            void queryClient.invalidateQueries({
              queryKey: getListarPlanosApiV1ObrasObraIdPlanosGetQueryKey(obraId),
            });
          }}
        />
      )}
      {laminasDe !== null && laminasDe === planoElegido && (
        <Suspense fallback={null}>
          <VentanaDeLaminas planoId={laminasDe} vista={vistaDelPlano} puedeEditar={puedeTrazarArtefactos} onCerrar={() => setLaminasDe(null)} />
        </Suspense>
      )}
    </div>
  );
}

/**
 * El módulo (espacio de trabajo, D-532): una entrada propia del menú, con la
 * obra elegida a la vista. Acepta `?obra=&plano=&actividad=` para que
 * «Abrir en el módulo», desde la ventana flotante, llegue al mismo plano y a la
 * misma actividad sin que se pierda lo trazado.
 */
export default function Cuantificador() {
  const [busqueda, setBusqueda] = useSearchParams();
  const obraDeLaDireccion = busqueda.get('obra') ?? '';
  // Al volver al módulo sin obra en la dirección, vuelve a la última que se tenía a la vista.
  const obraId = obraDeLaDireccion || useMemoriaDelCuantificador.getState().ultimaObra;
  useEffect(() => {
    if (obraDeLaDireccion) useMemoriaDelCuantificador.getState().recordarObra(obraDeLaDireccion);
  }, [obraDeLaDireccion]);
  const { sesion } = useSesion();
  const [cambiandoPrototipo, setCambiandoPrototipo] = useState(false);
  const [avisoPrototipo, setAvisoPrototipo] = useState<string | null>(null);
  // La obra se nombra como en el mockup: «CLAVE · Proyecto · Cluster», para no confundir obras de distintos proyectos.
  const clustersDeLasObras = useListarClustersApiV1ClustersGet();
  const proyectosDeLasObras = useListarProyectosApiV1ProyectosGet();
  const textoDeLaObra = (obra: ObraRespuesta) => {
    const cluster = (clustersDeLasObras.data ?? []).find((c) => c.id === obra.cluster_id);
    const proyecto = (proyectosDeLasObras.data ?? []).find((p) => p.id === cluster?.proyecto_id);
    return [obra.clave, proyecto?.nombre, cluster?.nombre].filter(Boolean).join(' · ');
  };
  const selectorDeObra = (
    <div className="estacion__obra">
      <SelectorObra
        id="cuant-obra"
        etiqueta="Obra"
        textoDe={textoDeLaObra}
        valor={obraId}
        onCambio={(id) => {
          useMemoriaDelCuantificador.getState().recordarObra(id);
          setBusqueda(id === '' ? {} : { obra: id });
        }}
      />
    </div>
  );
  // El prototipo se cambia aquí mientras la obra sigue en diseño; lo que se modifique alimenta el presupuesto.
  const cambiarPrototipo =
    sesion?.rol === 'control_obra' && obraId !== '' ? (
      <button type="button" className="btn btn--sm" onClick={() => setCambiandoPrototipo(true)}>
        Cambiar prototipo
      </button>
    ) : null;

  return (
    <div className="page page--estacion">
      {obraId === '' ? (
        <>
          <div className="estacion__cabecera">
            {selectorDeObra}
          </div>
          <div className="empty">
            <div className="empty-title">Elige una obra</div>
            <div className="empty-sub">Los planos y sus trazos son de una obra.</div>
          </div>
        </>
      ) : (
        <EspacioDeTrazo
          key={obraId}
          obraId={obraId}
          cabecera={
            <>
              {selectorDeObra}
              {cambiarPrototipo}
            </>
          }
          planoInicial={busqueda.get('plano') ?? undefined}
          actividadFocoId={busqueda.get('actividad') ?? undefined}
          solicitudEnVista={
            busqueda.get('solicitud')
              ? { solicitudId: busqueda.get('solicitud')!, lineaId: busqueda.get('linea') ?? undefined }
              : undefined
          }
        />
      )}
      {avisoPrototipo && <div className="text-sm">{avisoPrototipo}</div>}
      {cambiandoPrototipo && (
        <CambiarPrototipo
          obraId={obraId}
          onCerrar={() => setCambiandoPrototipo(false)}
          onCambiado={(texto) => {
            setCambiandoPrototipo(false);
            setAvisoPrototipo(texto);
            void queryClient.invalidateQueries();
          }}
        />
      )}
    </div>
  );
}
