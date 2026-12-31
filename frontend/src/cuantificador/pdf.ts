/**
 * Un plano en PDF, convertido en imagen para el visor.
 *
 * El visor sabe pintar una imagen de fondo y trabajar en sus píxeles; un PDF se
 * rasteriza una vez (página 1) y de ahí en adelante es una imagen más. El documento
 * queda abierto mientras la hoja esté puesta: al acercar, se redibuja de él solo lo
 * que se ve (`detalle.ts` decide qué parte y a qué escala).
 *
 * ## La escala es parte del plano
 *
 * Los trazos se guardan en **coordenadas de plano** (SRID 0): las del archivo
 * tal como se pintó. Si cada quien rasterizara a la escala que le acomode —
 * según su pantalla, su zoom o su navegador — el mismo trazo caería en otro
 * lugar para cada usuario. Por eso la escala es una constante, `ESCALA_PDF`, y
 * **cambiarla invalida todos los trazos hechos sobre PDF**. Un punto de PDF
 * (1/72 de pulgada) son `ESCALA_PDF` unidades de plano.
 *
 * Solo la primera página: un plano es una hoja. Un PDF de varias hojas se
 * registraría como varios planos, que es lo que el modelo (`plano`, una fila
 * por archivo) ya supone.
 *
 * `pdfjs-dist` pesa cientos de kB; se carga bajo demanda (§12.9), solo al
 * abrir un plano que es PDF.
 */

import { useEffect, useState } from 'react';

import { tamanoDeLaBase, type Pedazo } from './detalle';

export const ESCALA_PDF = 2;

/** Lado máximo del lienzo. Pasado esto muchos navegadores devuelven un canvas vacío sin avisar. */
const LADO_MAXIMO = 16_000;

/** Un pedazo de la hoja dibujándose: su imagen (una URL de objeto, que libera quien la pida) y cómo cancelarlo. */
export interface DibujoDePedazo {
  readonly imagen: Promise<string>;
  readonly cancelar: () => void;
}

/** La hoja de un PDF puesta en el visor: su tamaño en unidades de plano y cómo redibujar una parte. */
export interface HojaPdf {
  readonly ancho: number;
  readonly alto: number;
  /** Píxeles de la imagen base por unidad de plano: 1, o menos donde el aparato no pinta la hoja entera. */
  readonly escalaBase: number;
  readonly dibujar: (pedazo: Pedazo) => DibujoDePedazo;
}

/** La única forma de abrir un PDF: quien lo abre lo cierra con `destroy()`. */
async function abrirPdf(urlDelPdf: string) {
  const [pdfjs, trabajador] = await Promise.all([
    import('pdfjs-dist'),
    import('pdfjs-dist/build/pdf.worker.min.mjs?url'),
  ]);
  pdfjs.GlobalWorkerOptions.workerSrc = trabajador.default;

  const respuesta = await fetch(urlDelPdf);
  if (!respuesta.ok) {
    throw new Error(`No se pudo descargar el plano (HTTP ${respuesta.status}).`);
  }
  return pdfjs.getDocument({ data: await respuesta.arrayBuffer() }).promise;
}

function aImagen(lienzo: HTMLCanvasElement): Promise<string> {
  return new Promise((ok, falla) => {
    lienzo.toBlob((blob) => {
      // Soltar los píxeles en cuanto ya son imagen: iOS limita la suma de los lienzos vivos.
      lienzo.width = 0;
      lienzo.height = 0;
      if (blob) ok(URL.createObjectURL(blob));
      else falla(new Error('No se pudo convertir la hoja del plano en imagen.'));
    }, 'image/png');
  });
}

/** Un lienzo de ese tamaño que sí pinta: se pone un punto en la última esquina y se lee. */
function lienzoQuePinta(ancho: number, alto: number): { lienzo: HTMLCanvasElement; contexto: CanvasRenderingContext2D } | null {
  const lienzo = document.createElement('canvas');
  lienzo.width = ancho;
  lienzo.height = alto;
  const contexto = lienzo.getContext('2d');
  if (!contexto) return null;
  try {
    contexto.fillRect(ancho - 1, alto - 1, 1, 1);
    if (contexto.getImageData(ancho - 1, alto - 1, 1, 1).data[3] !== 0) return { lienzo, contexto };
  } catch {
    /* un lienzo que el aparato no pudo crear tampoco se deja leer */
  }
  lienzo.width = 0;
  lienzo.height = 0;
  return null;
}

interface HojaAbierta {
  readonly url: string;
  readonly hoja: HojaPdf;
  /** Cierra el documento y libera la imagen base. */
  readonly cerrar: () => void;
}

async function abrirHoja(urlDelPdf: string): Promise<HojaAbierta> {
  const documento = await abrirPdf(urlDelPdf);
  try {
    const pagina = await documento.getPage(1);
    const vista = pagina.getViewport({ scale: ESCALA_PDF });
    if (vista.width > LADO_MAXIMO || vista.height > LADO_MAXIMO) {
      throw new Error(
        'La hoja es demasiado grande para dibujarse en pantalla. Súbela como imagen o en una hoja más chica.',
      );
    }

    const tamano = { ancho: Math.ceil(vista.width), alto: Math.ceil(vista.height) };
    let base: ReturnType<typeof lienzoQuePinta> = null;
    const medidas = tamanoDeLaBase(tamano, (ancho, alto) => {
      base = lienzoQuePinta(ancho, alto);
      return base !== null;
    });
    if (!medidas || !base) throw new Error('El navegador no pudo preparar el lienzo del plano.');
    const { lienzo, contexto } = base as NonNullable<ReturnType<typeof lienzoQuePinta>>;
    // La base chica se estira hasta medir lo mismo que la entera: nada de lo trazado cambia de lugar.
    const reduccion = medidas === tamano ? undefined : [medidas.ancho / tamano.ancho, 0, 0, medidas.alto / tamano.alto, 0, 0];
    await pagina.render({ canvasContext: contexto, viewport: vista, transform: reduccion }).promise;
    const url = await aImagen(lienzo);

    const hoja: HojaPdf = {
      ...tamano,
      escalaBase: medidas.ancho / tamano.ancho,
      dibujar(pedazo) {
        let cancelado = false;
        let tarea: { cancel: () => void } | null = null;
        const imagen = (async () => {
          const destino = document.createElement('canvas');
          destino.width = pedazo.pxAncho;
          destino.height = pedazo.pxAlto;
          const contextoDelPedazo = destino.getContext('2d');
          if (!contextoDelPedazo) throw new Error('El navegador no pudo preparar el lienzo del plano.');
          const dibujo = pagina.render({
            canvasContext: contextoDelPedazo,
            viewport: pagina.getViewport({
              scale: ESCALA_PDF * pedazo.escala,
              offsetX: -pedazo.x * pedazo.escala,
              offsetY: -pedazo.y * pedazo.escala,
            }),
            background: '#ffffff',
          });
          tarea = dibujo;
          try {
            await dibujo.promise;
            if (cancelado) throw new Error('cancelado');
            return await aImagen(destino);
          } finally {
            destino.width = 0;
            destino.height = 0;
          }
        })();
        return {
          imagen,
          cancelar: () => {
            cancelado = true;
            tarea?.cancel();
          },
        };
      },
    };
    return {
      url,
      hoja,
      cerrar: () => {
        URL.revokeObjectURL(url);
        void documento.destroy();
      },
    };
  } catch (err) {
    void documento.destroy();
    throw err;
  }
}

/**
 * La imagen de un PDF a partir de su URL firmada, y la hoja abierta para redibujar partes.
 * `urlDelPdf = null` (no es PDF, o aún no hay URL) deja todo en reposo. Cierra y libera al cambiar o
 * desmontar.
 */
export function useImagenDePdf(urlDelPdf: string | null): {
  readonly url: string | null;
  readonly hoja: HojaPdf | null;
  readonly cargando: boolean;
  readonly error: string | null;
} {
  const [estado, setEstado] = useState<{
    url: string | null;
    hoja: HojaPdf | null;
    cargando: boolean;
    error: string | null;
  }>({ url: null, hoja: null, cargando: false, error: null });

  useEffect(() => {
    if (urlDelPdf === null) {
      setEstado({ url: null, hoja: null, cargando: false, error: null });
      return;
    }
    let vigente = true;
    let abierta: HojaAbierta | null = null;
    setEstado({ url: null, hoja: null, cargando: true, error: null });
    abrirHoja(urlDelPdf).then(
      (nueva) => {
        if (!vigente) {
          nueva.cerrar();
          return;
        }
        abierta = nueva;
        setEstado({ url: nueva.url, hoja: nueva.hoja, cargando: false, error: null });
      },
      (err: unknown) => {
        if (vigente) {
          setEstado({
            url: null,
            hoja: null,
            cargando: false,
            error: err instanceof Error ? err.message : 'No se pudo abrir el PDF.',
          });
        }
      },
    );
    return () => {
      vigente = false;
      abierta?.cerrar();
    };
  }, [urlDelPdf]);

  // Sin PDF no hay hoja, tampoco en el render previo a que el efecto la suelte.
  return urlDelPdf === null ? EN_REPOSO : estado;
}

const EN_REPOSO = { url: null, hoja: null, cargando: false, error: null };

/** El texto de la primera hoja de un PDF y su tamaño en puntos (1/72 de pulgada): lo que lee la escala automática. */
export function textoDeLaHoja(urlDelPdf: string): Promise<TextoDeLaHoja> {
  // Un solo trabajo por URL: la propuesta automática del aviso y la hoja «Proponer la escala» leen lo mismo.
  let previa = textosPorUrl.get(urlDelPdf);
  if (!previa) {
    previa = leerTextoDeLaHoja(urlDelPdf);
    textosPorUrl.set(urlDelPdf, previa);
    previa.catch(() => textosPorUrl.delete(urlDelPdf));
  }
  return previa;
}

type TextoDeLaHoja = { textos: string[]; anchoPt: number; altoPt: number };
const textosPorUrl = new Map<string, Promise<TextoDeLaHoja>>();

async function leerTextoDeLaHoja(urlDelPdf: string): Promise<TextoDeLaHoja> {
  const documento = await abrirPdf(urlDelPdf);
  try {
    const pagina = await documento.getPage(1);
    const vista = pagina.getViewport({ scale: 1 });
    const contenido = await pagina.getTextContent();
    const textos = contenido.items.flatMap((i) => ('str' in i && i.str.trim() !== '' ? [i.str] : []));
    return { textos, anchoPt: vista.width, altoPt: vista.height };
  } finally {
    void documento.destroy();
  }
}
