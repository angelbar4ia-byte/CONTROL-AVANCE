/**
 * El pedazo nítido de la hoja de un PDF, encima de la imagen base y debajo de todo lo demás.
 *
 * Cuando la vista se queda quieta, pide a la hoja que dibuje lo que se ve. Mientras no llega el nuevo,
 * el anterior se queda donde está (sus coordenadas son del plano). Si algo falla, queda la base.
 */

import { useEffect, useRef, useState, type RefObject } from 'react';

import { ESPERA_DEL_DETALLE_MS, pedazoDeDetalle, topeDelDetalle, type Pedazo, type Tamano } from './detalle';
import type { Vista } from './geometria';
import type { DibujoDePedazo, HojaPdf } from './pdf';
import type { Transformacion } from './vista';

interface Capa {
  readonly url: string;
  readonly pedazo: Pedazo;
}

interface Props {
  readonly hoja: HojaPdf;
  readonly vista: Vista;
  readonly T: Transformacion;
  readonly lienzo: RefObject<SVGSVGElement | null>;
  /** Si hay un arrastre o un pellizco a medias: entonces se sigue esperando. */
  readonly ocupado: () => boolean;
}

export function DetalleNitido({ hoja, vista, T, lienzo, ocupado }: Props) {
  // La que se ve y, mientras la nueva no está pintada, la anterior debajo.
  const [capas, setCapas] = useState<readonly Capa[]>([]);
  const [pantalla, setPantalla] = useState<Tamano>({ ancho: 0, alto: 0 });
  const vivas = useRef(new Set<string>());
  const estaOcupado = useRef(ocupado);
  estaOcupado.current = ocupado;

  useEffect(() => {
    const el = lienzo.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const obs = new ResizeObserver(() => setPantalla({ ancho: el.clientWidth, alto: el.clientHeight }));
    obs.observe(el);
    return () => obs.disconnect();
  }, [lienzo]);

  useEffect(() => {
    let vigente = true;
    let dibujo: DibujoDePedazo | null = null;
    let reloj = 0;
    const soltar = () => setCapas((c) => (c.length === 0 ? c : []));

    async function dibujar(pedazo: Pedazo) {
      dibujo = hoja.dibujar(pedazo);
      const url = await dibujo.imagen;
      const imagen = new Image();
      imagen.src = url;
      try {
        await imagen.decode();
      } catch (err) {
        URL.revokeObjectURL(url);
        throw err;
      }
      if (!vigente) {
        URL.revokeObjectURL(url);
        return;
      }
      vivas.current.add(url);
      setCapas((c) => [...c.slice(-1), { url, pedazo }]);
    }

    function intentar() {
      if (estaOcupado.current()) {
        reloj = window.setTimeout(intentar, ESPERA_DEL_DETALLE_MS);
        return;
      }
      const dpr = window.devicePixelRatio || 1;
      // Dónde cae el (0, 0) del plano: el giro y el espejo son alrededor de él, así que es el origen de la vista.
      const matriz = lienzo.current?.getScreenCTM?.();
      const origen: [number, number] = matriz ? [matriz.e * dpr, matriz.f * dpr] : [0, 0];
      const tope = topeDelDetalle(window.matchMedia?.('(pointer: coarse)').matches === true);
      const pedazo = pedazoDeDetalle({ vista, pantalla, T, hoja, escalaBase: hoja.escalaBase, dpr, tope, origen });
      if (!pedazo) {
        soltar();
        return;
      }
      // Sin aviso: con un fallo (o una cancelación) queda la imagen base.
      dibujar(pedazo).catch(() => {
        if (vigente) soltar();
      });
    }

    reloj = window.setTimeout(intentar, ESPERA_DEL_DETALLE_MS);
    return () => {
      vigente = false;
      window.clearTimeout(reloj);
      dibujo?.cancelar();
    };
  }, [hoja, vista, T, pantalla, lienzo]);

  // Las imágenes que dejaron de pintarse se liberan; al salir, todas.
  useEffect(() => {
    const enUso = new Set(capas.map((c) => c.url));
    for (const url of vivas.current) {
      if (enUso.has(url)) continue;
      URL.revokeObjectURL(url);
      vivas.current.delete(url);
    }
  }, [capas]);
  useEffect(() => {
    const todas = vivas.current;
    return () => {
      todas.forEach((url) => URL.revokeObjectURL(url));
      todas.clear();
    };
  }, []);

  return (
    <>
      {capas.map(({ url, pedazo }) => (
        <image
          key={url}
          data-testid="detalle-de-la-hoja"
          data-escala={pedazo.escala}
          href={url}
          x={pedazo.x}
          y={pedazo.y}
          width={pedazo.ancho}
          height={pedazo.alto}
          preserveAspectRatio="none"
          pointerEvents="none"
          onLoad={() => setCapas((c) => (c.length > 1 && c[c.length - 1]!.url === url ? c.slice(-1) : c))}
          onError={() => setCapas((c) => c.filter((x) => x.url !== url))}
        />
      ))}
    </>
  );
}
