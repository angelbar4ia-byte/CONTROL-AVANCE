/**
 * El plano entero como figuras y rótulos. Todo se arma en píxeles de pantalla (coordenadas de plano entre lo que mide un píxel), así que mover la vista
 * no rehace nada: solo acercar, cambiar los datos o elegir. Los rótulos se acomodan como se ven (con el plano girado o en espejo).
 */

import type { CastilloEnPlanta } from '../castillosDeLaRed';
import type { Transformacion } from '../vista';
import { esquinaLibre, LUGAR_DE_SIEMPRE, pildoraEnEsquina, type LugarDePildora } from './esquinas';
import { formatoDeMetros } from './formato';
import { categoriaDeServicio, type Categoria } from './mostrar';
import type { DatosDelDibujo, PiezaADibujar } from './datos';
import { MUEBLES } from './muebles';
import { camino, circulo, g, lapiz, n, rect, texto, trazo, type Nodo, type Punto } from './nodo';
import { recargar, type Muro, type Recargado } from './recargar';
import { colocarRotulos, PRIORIDAD, type Caja, type Lugar, type Ocupado, type Peticion, type Rotulo } from './rotulos';
import { SALIDAS } from './salidas';
import { unir } from './unir';
import { dibujaCastillo, dibujaVano, type ComoAbre } from './vanos';

export interface VanoDeEscena {
  readonly id: string;
  readonly trazoId?: string;
  readonly x: number;
  readonly y: number;
  readonly angulo: number;
  readonly anchoPlano: number;
  readonly grosorPlano?: number;
  readonly tipo: string;
  readonly clave: string;
  readonly piezas: number;
  readonly anchoM?: number;
  readonly altoM?: number;
  readonly bisagra?: number;
  readonly ladoHoja?: number;
  readonly aperturaGrados?: number;
  readonly comoAbre?: ComoAbre | null;
}

export interface EstadoDeTrazo {
  readonly porRevisar: boolean;
  readonly aprobado: boolean;
  /** El color de su concepto o medición: solo se ve en un muro cuando se está eligiendo ese concepto o esa medición. */
  readonly color?: string;
}

export interface OpcionesDeEscena {
  readonly porPixel: number;
  readonly vista: Transformacion;
  /** Para que las tramas de dos visores no se confundan. */
  readonly idDeTramas: string;
  readonly trazos: ReadonlyMap<string, EstadoDeTrazo>;
  readonly elegidos: ReadonlySet<string>;
  readonly vanos: readonly VanoDeEscena[];
  readonly vanoElegidoId: string | null;
  readonly castillos: readonly CastilloEnPlanta[];
  readonly castilloElegidoId: string | null;
  /** Las píldoras de las losas (su contorno en el plano y su tamaño en píxeles): la escena les busca esquina y ningún otro rótulo cae encima. */
  readonly pildoras?: readonly { readonly anillo: readonly Punto[]; readonly ancho: number; readonly alto: number; readonly trazoId?: string }[];
  /** Lo apagado en «Mostrar»: muros y vanos se atenúan; lo demás no se dibuja. */
  readonly ocultas?: ReadonlySet<Categoria>;
  /** El circuito abierto en el panel: sus salidas y sus recorridos se resaltan. */
  readonly circuitoAbierto?: number | null;
}

/** Una pieza con el id de lo que dibuja, para moverla mientras se arrastra sin rehacer las demás. */
export interface Pieza {
  readonly clave: string;
  readonly id: string;
  readonly nodo: Nodo;
  readonly tenue?: boolean;
}

export interface Escena {
  /** Píxeles por metro. */
  readonly ppm: number;
  readonly lejos: boolean;
  readonly piezas: readonly Pieza[];
  readonly rotulos: readonly (Rotulo & { readonly x: number; readonly y: number })[];
  /** Los vanos que la capa dibuja: su figura de siempre se queda (para tocarla) pero no se ve. */
  readonly vanosDibujados: ReadonlySet<string>;
  /** Lo que ocupa cada mueble dibujado, en unidades del plano y de 12 px por lado como mínimo: ahí se toca. */
  readonly huellas: ReadonlyMap<string, readonly Punto[]>;
  /** La esquina de cada píldora de losa, en el orden en que se pidieron. */
  readonly esquinasDeLosa: readonly (LugarDePildora | null)[];
}

/** El lado más chico de la zona que se toca, en píxeles. */
const LADO_MINIMO = 12;

export interface Tramo {
  readonly a: Punto;
  readonly b: Punto;
  readonly e: number;
}

/** ¿El extremo `p` toca el cuerpo de otro tramo? Entonces el cuerpo se alarga medio grosor para cerrar la esquina. */
export function toca(p: Punto, o: Tramo): boolean {
  const dx = o.b[0] - o.a[0];
  const dy = o.b[1] - o.a[1];
  const l2 = dx * dx + dy * dy || 1;
  const t = Math.max(0, Math.min(1, ((p[0] - o.a[0]) * dx + (p[1] - o.a[1]) * dy) / l2));
  return Math.hypot(p[0] - o.a[0] - t * dx, p[1] - o.a[1] - t * dy) <= o.e / 2 + 0.02;
}

function cajaDe(puntos: readonly Punto[]): Caja {
  const xs = puntos.map((p) => p[0]);
  const ys = puntos.map((p) => p[1]);
  return { x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys) };
}

/** El anillo metido `d` hacia adentro, a inglete. */
export function haciaAdentro(anillo: readonly Punto[], d: number): Punto[] {
  const pts = anillo.length > 1 && anillo[0]![0] === anillo.at(-1)![0] && anillo[0]![1] === anillo.at(-1)![1] ? anillo.slice(0, -1) : [...anillo];
  const area = pts.reduce((s, p, i) => s + p[0] * pts[(i + 1) % pts.length]![1] - pts[(i + 1) % pts.length]![0] * p[1], 0);
  const signo = area >= 0 ? 1 : -1;
  const normal = (a: Punto, b: Punto): Punto => {
    const l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    return [(-(b[1] - a[1]) / l) * signo, ((b[0] - a[0]) / l) * signo];
  };
  return pts.map((p, i) => {
    const n1 = normal(pts[(i - 1 + pts.length) % pts.length]!, p);
    const n2 = normal(p, pts[(i + 1) % pts.length]!);
    const sx = n1[0] + n2[0];
    const sy = n1[1] + n2[1];
    const corte = Math.max((sx * sx + sy * sy) / 4, 0.0625);
    return [p[0] + (sx * d) / (2 * corte), p[1] + (sy * d) / (2 * corte)] as Punto;
  });
}

/** Un vano sobre el cuerpo de su muro. `corrimiento`: metros que el cuerpo queda corrido del eje. */
export function figuraDeVano(v: VanoDeEscena, datos: DatosDelDibujo, porPixel: number, corrimiento: number, elegido: boolean): Nodo {
  const ppm = datos.unidadesPorMetro / porPixel;
  const m = datos.marcos.get(v.id);
  const figura = dibujaVano(
    {
      tipo: v.tipo, ancho: v.anchoPlano / datos.unidadesPorMetro, grosor: (v.grosorPlano ?? 0) / datos.unidadesPorMetro, bisagra: v.bisagra ?? 1,
      ladoHoja: v.ladoHoja ?? 1, apertura: v.aperturaGrados ?? 90, comoAbre: v.comoAbre ?? null, fuera: m?.fuera ?? 0, marco: m?.marco ?? [],
    },
    ppm,
  );
  const w = v.anchoPlano / porPixel;
  const e = (v.grosorPlano ?? 0) / porPixel;
  return g({ transform: `translate(${n(v.x / porPixel)} ${n(v.y / porPixel)}) rotate(${n(v.angulo)}) translate(0 ${n(corrimiento * ppm)})` }, [
    ...(elegido ? [rect(-w / 2 - 4, -e / 2 - 4, w + 8, e + 8, 'e-halo', 4)] : []),
    ...figura,
  ]);
}

/** Un castillo macizo sobre su muro. */
export function figuraDeCastillo(c: Pick<CastilloEnPlanta, 'angulo' | 'anchoPlano' | 'grosorPlano' | 'x' | 'y'>, porPixel: number): Nodo {
  const ancho = Math.max(c.anchoPlano / porPixel, 3);
  const alto = Math.max(c.grosorPlano / porPixel, 3);
  return g({ transform: `translate(${n(c.x / porPixel)} ${n(c.y / porPixel)}) rotate(${n(c.angulo)})` }, dibujaCastillo(ancho, alto));
}

export function armarEscena(datos: DatosDelDibujo, o: OpcionesDeEscena): Escena {
  const u = datos.unidadesPorMetro;
  const ppm = u / o.porPixel;
  const lejos = ppm < 60;
  const cerca = ppm >= 200;
  const P = (p: Punto): Punto => [p[0] / o.porPixel, p[1] / o.porPixel];
  const ver = o.vista.aplicar;
  const piezas: Pieza[] = [];
  const peticiones: Peticion[] = [];
  const ocupado: Ocupado[] = [];
  const recorridos: [Punto, Punto][] = [];
  const recorrido = (c: readonly Punto[]) => c.slice(1).forEach((q, i) => recorridos.push([ver(c[i]!), ver(q)]));
  const paredes: Caja[] = [];
  const oculta = (c: Categoria | null) => c !== null && (o.ocultas?.has(c) ?? false);
  /** Lo que sigue se ve atenuado: muros o vanos apagados en «Mostrar». */
  let tenue = false;
  // La clave de una pieza depende solo de ella (tipo, id y su número entre las de ambos): meter un halo no vuelve a montar las que siguen.
  const veces = new Map<string, number>();
  const meter = (tipo: string, id: string, nodo: Nodo) => {
    const suya = `${tipo}-${id}`;
    const i = veces.get(suya) ?? 0;
    veces.set(suya, i + 1);
    piezas.push({ clave: `${suya}-${i}`, id, nodo, ...(tenue ? { tenue } : {}) });
  };
  const huellas = new Map<string, readonly Punto[]>();
  const ocupar = (puntos: readonly Punto[], puerta = false) => ocupado.push({ ...cajaDe(puntos.map(ver)), puerta });
  const esquinas = (cx: number, cy: number, w: number, h: number): Punto[] => [[cx - w / 2, cy - h / 2], [cx + w / 2, cy - h / 2], [cx + w / 2, cy + h / 2], [cx - w / 2, cy + h / 2]];
  /** Lugares alrededor de un punto: `d` es hacia dónde se aparta el rótulo, en píxeles de la escena. */
  const lugar = (p: Punto, d: Punto, corre: Punto = [0, 0]): Lugar => {
    const [vx, vy] = ver([p[0] + d[0], p[1] + d[1]]);
    const [dx] = ver(d);
    return { x: vx + corre[0], y: vy + corre[1], lado: Math.abs(dx) < 0.5 ? 0 : dx > 0 ? 1 : -1 };
  };
  const prioridad = (normal: number, elegido: boolean) => (elegido ? PRIORIDAD.elegido : normal);
  const sello = (id: string, donde: Punto) => {
    const estado = o.trazos.get(id);
    if (!estado || lejos || (!estado.porRevisar && !estado.aprobado)) return;
    const [x, y] = [donde[0] + 14, donde[1] - 14];
    meter('sello', id, g({ className: estado.porRevisar ? 'e-sello e-sello--revisa' : 'e-sello e-sello--aprobado', transform: o.vista.contragiro(x, y) ?? '' }, [
      circulo(x, y, 9.5, 'e-sello-fondo'),
      estado.porRevisar ? texto(x, y, '?', { className: 'e-sello-texto' }) : trazo(`M${n(x - 4.5)} ${n(y)}l3 3.2l6 -6.4`, 'e-sello-palomita'),
    ]));
  };
  const resalte = (id: string, d: string) => {
    if (o.elegidos.has(id)) meter('halo', id, trazo(d, 'e-halo'));
    if (o.trazos.get(id)?.porRevisar) meter('revisa', id, trazo(d, 'e-revisa'));
  };

  // Losas: solo el contorno punteado, por dentro.
  for (const l of oculta('losa') ? [] : datos.losas) {
    const d = camino(haciaAdentro(l.anillo.map(P), 0.15 * ppm + 7), true);
    meter('losa', l.id, trazo(d, o.elegidos.has(l.id) ? 'l-losa l-losa--elegida' : 'l-losa'));
    if (o.trazos.get(l.id)?.porRevisar) meter('revisa', l.id, trazo(d, 'e-revisa'));
  }

  // Muros: primero todos los contornos y luego todos los rellenos, para que las esquinas cierren sin rayas adentro.
  const tramos: (Tramo & { id: string; i: number; material: (typeof datos.muros)[number]['material']; unidoA: boolean; unidoB: boolean })[] = [];
  datos.muros.forEach((m) => {
    for (let i = 1; i < m.puntos.length; i += 1) {
      const a = m.puntos[i - 1]!;
      const b = m.puntos[i]!;
      if (Math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-9) continue;
      tramos.push({
        id: m.id, i, material: m.material, e: m.grosor, a: [a[0] / u, a[1] / u], b: [b[0] / u, b[1] / u],
        unidoA: i > 1 || m.unidoIni, unidoB: i < m.puntos.length - 1 || m.unidoFin,
      });
    }
  });
  const cuerpos = [...tramos]
    .sort((a, b) => Number(a.material === 'tabique') - Number(b.material === 'tabique'))
    .map((t) => {
      const l = Math.hypot(t.b[0] - t.a[0], t.b[1] - t.a[1]);
      const d: Punto = [(t.b[0] - t.a[0]) / l, (t.b[1] - t.a[1]) / l];
      const se = (p: Punto, unido: boolean) => unido || tramos.some((x) => x.id !== t.id && toca(p, x));
      const antes = se(t.a, t.unidoA) ? t.e / 2 : 0;
      const despues = se(t.b, t.unidoB) ? t.e / 2 : 0;
      const nx = (-d[1] * t.e) / 2;
      const ny = (d[0] * t.e) / 2;
      const a: Punto = [t.a[0] - d[0] * antes, t.a[1] - d[1] * antes];
      const b: Punto = [t.b[0] + d[0] * despues, t.b[1] + d[1] * despues];
      const puntos = ([[a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny], [b[0] - nx, b[1] - ny], [a[0] - nx, a[1] - ny]] as Punto[]).map((p) => [p[0] * ppm, p[1] * ppm] as Punto);
      paredes.push(cajaDe(puntos.map(ver)));
      return { t, d: camino(puntos, true), medio: [((t.a[0] + t.b[0]) / 2) * ppm, ((t.a[1] + t.b[1]) / 2) * ppm] as Punto };
    });
  tenue = oculta('muros');
  for (const c of cuerpos) if (o.elegidos.has(c.t.id)) meter('halo', c.t.id, trazo(c.d, 'e-halo'));
  for (const c of cuerpos) meter('borde', c.t.id, trazo(c.d, 'm-borde'));
  for (const c of cuerpos) {
    const grueso = c.t.e * ppm >= 8;
    const m = c.t.material;
    meter('cuerpo', c.t.id, m && grueso
      ? { e: 'path', a: { className: `m-trama m-trama--${m}`, d: c.d, fill: `url(#${o.idDeTramas}-${m})` } }
      : trazo(c.d, m ? `t-${m}` : 't-liso'));
    const color = o.trazos.get(c.t.id)?.color;
    if (color) meter('color', c.t.id, { e: 'path', a: { className: 'm-color', d: c.d, fill: color } });
  }
  const conSello = new Set<string>();
  for (const c of cuerpos) {
    if (o.trazos.get(c.t.id)?.porRevisar) meter('revisa', c.t.id, trazo(c.d, 'e-revisa'));
    if (!conSello.has(c.t.id)) sello(c.t.id, c.medio);
    conSello.add(c.t.id);
  }

  // Vanos, sobre el cuerpo de su muro.
  tenue = oculta('vanos');
  const corrimientos = new Map(datos.muros.map((m) => [m.id, m.corrimiento]));
  const vanosDibujados = new Set<string>();
  for (const v of o.vanos) {
    if (v.tipo === 'castillo' || !((v.grosorPlano ?? 0) > 0)) continue;
    vanosDibujados.add(v.id);
    const elegido = o.vanoElegidoId === v.id;
    const corre = v.trazoId ? (corrimientos.get(v.trazoId) ?? 0) : 0;
    meter('vano', v.id, figuraDeVano(v, datos, o.porPixel, corre, elegido));
    const rad = (v.angulo * Math.PI) / 180;
    const nn: Punto = [-Math.sin(rad), Math.cos(rad)];
    const [cx, cy] = P([v.x, v.y]);
    const centro: Punto = [cx + nn[0] * corre * ppm, cy + nn[1] * corre * ppm];
    const w = v.anchoPlano / o.porPixel;
    const marco = datos.marcos.get(v.id);
    const sale = (v.grosorPlano ?? 0) / o.porPixel / 2 + (marco?.marco.length ? 0.05 * ppm : 0) + (v.comoAbre === 'proyeccion' && marco?.fuera ? 0.24 * ppm : 0) + (lejos ? 2 : 5);
    const l = v.tipo === 'puerta' ? (v.ladoHoja === -1 ? -1 : 1) : 0;
    if (l && (v.aperturaGrados ?? 90) > 0) ocupar(esquinas(centro[0] + nn[0] * l * (w / 2 + 6), centro[1] + nn[1] * l * (w / 2 + 6), w, w), true);
    else ocupar(esquinas(centro[0], centro[1], w * Math.abs(Math.cos(rad)) + 4, w * Math.abs(Math.sin(rad)) + 4));
    // La clave va del lado contrario al que abre; sin giro, arriba o a la derecha.
    const [vx, vy] = ver([Math.cos(rad), Math.sin(rad)]);
    const vertical = Math.abs(vy) > Math.abs(vx);
    const libre = l ? -l : ver(nn)[vertical ? 0 : 1] * (vertical ? 1 : -1) >= 0 ? 1 : -1;
    const lugares = [libre, -libre].flatMap((s) => {
      const hacia: Punto = [nn[0] * s * sale, nn[1] * s * sale];
      return vertical
        ? [lugar(centro, hacia), lugar(centro, hacia, [0, -16]), lugar(centro, hacia, [0, 16])]
        : [0, -22, 22].map((x) => lugar(centro, [nn[0] * s * (sale + 8), nn[1] * s * (sale + 8)], [x, 0]));
    });
    const clave = `${v.piezas > 1 ? `${v.piezas}× ` : ''}${v.clave}`;
    if (oculta('vanos')) continue;
    peticiones.push({
      id: v.id, texto: cerca && v.anchoM && v.altoM ? `${clave} · ${v.anchoM.toFixed(2)} × ${v.altoM.toFixed(2)}` : clave, clase: 'r-vano',
      prioridad: prioridad(PRIORIDAD.vano, elegido), letra: lejos ? 9 : 11, caja: true, lugares,
    });
  }

  // Castillos.
  tenue = oculta('muros');
  for (const c of o.castillos) {
    meter('castillo', c.id, figuraDeCastillo(c, o.porPixel));
    const [x, y] = P([c.x, c.y]);
    const lado = Math.max(c.anchoPlano, c.grosorPlano) / o.porPixel / 2;
    ocupar(esquinas(x, y, lado * 2, lado * 2));
    if (cerca && o.castilloElegidoId !== c.id && !oculta('muros')) {
      peticiones.push({
        id: c.id, texto: c.ajuste ? `${c.tipo} · ${c.ajuste}` : c.tipo, clase: 'r-fino', prioridad: PRIORIDAD.castillo, letra: 11,
        lugares: ([[1, -1], [-1, -1], [1, 1], [-1, 1]] as const).map(([a, b]) => lugar([x, y], [a * (lado + 6), b * (lado + 8)])),
      });
    }
  }

  // Tubería hacia cada mueble: los tramos encimados del mismo servicio, una sola línea.
  const enMetros = (p: Punto): Punto => [p[0] / u, p[1] / u];
  const aPantalla = (p: Punto): Punto => [p[0] * ppm, p[1] * ppm];
  tenue = false;
  for (const clase of ['el', 'ga', 'dr', 'ac', 'af'] as const) {
    if (oculta(categoriaDeServicio(clase))) continue;
    const suyos = datos.tubos.filter((t) => t.clase === clase);
    if (suyos.length === 0) continue;
    for (const t of suyos) {
      for (const c of t.caminos) {
        resalte(t.id, camino(c.map(P)));
        if (t.circuito !== undefined && t.circuito === o.circuitoAbierto && !o.elegidos.has(t.id)) meter('halo', t.id, trazo(camino(c.map(P)), 'e-halo'));
        recorrido(c.map(P));
      }
    }
    const sueltos = suyos.filter((t) => t.circuito === undefined);
    if (sueltos.length > 0) {
      const d = unir(sueltos.flatMap((t) => t.caminos.map((c) => c.map(enMetros)))).map((s) => camino(s.map(aPantalla))).join('');
      meter(`tubos-${clase}`, '', g({ className: `tubos s-${clase}` }, [trazo(d, 'tubo')]));
    }
    // Los arcos de un circuito no se unen: el ducto y el cable de una salida son la misma línea y se dibuja una vez.
    const dibujados = new Set<string>();
    for (const vaPor of ['techo', 'piso'] as const) {
      const arcos = suyos.filter((t) => t.circuito !== undefined && t.vaPor === vaPor).flatMap((t) => t.caminos).filter((c) => {
        const llave = c.map((p) => `${n(p[0] / o.porPixel)},${n(p[1] / o.porPixel)}`);
        const ida = llave.join(' ');
        if (dibujados.has(ida)) return false;
        dibujados.add(ida).add([...llave].reverse().join(' '));
        return true;
      });
      if (arcos.length === 0) continue;
      const d = arcos.map((c) => camino(c.map(P))).join('');
      meter(`tubos-${clase}-${vaPor}`, '', g({ className: `tubos s-${clase}${vaPor === 'piso' ? ' tubos--piso' : ''}` }, [trazo(d, 'tubo')]));
    }
  }
  // Líneas principales, con su largo.
  for (const l of datos.lineas) {
    if (oculta(categoriaDeServicio(l.clase))) continue;
    const d = l.caminos.map((c) => camino(c.map(P))).join('');
    for (const c of l.caminos) recorrido(c.map(P));
    resalte(l.id, d);
    meter('linea', l.id, g({ className: `linea s-${l.clase}` }, [trazo(d, 'linea-orla'), trazo(d, 'linea-eje')]));
    const segmentos = l.caminos.flatMap((c) => c.slice(1).map((q, i) => [P(c[i]!), P(q)] as const))
      .sort((a, b) => Math.hypot(b[1][0] - b[0][0], b[1][1] - b[0][1]) - Math.hypot(a[1][0] - a[0][0], a[1][1] - a[0][1]));
    if (segmentos[0]) sello(l.id, [(segmentos[0][0][0] + segmentos[0][1][0]) / 2, (segmentos[0][0][1] + segmentos[0][1][1]) / 2]);
    if (!l.rotulo) continue;
    const simbolo = l.rotulo.simbolo.toUpperCase();
    peticiones.push({
      id: l.id, texto: lejos ? simbolo : `${simbolo} ${formatoDeMetros(l.rotulo.metros)} m`, clase: `r-linea s-${l.clase}`,
      prioridad: prioridad(PRIORIDAD.linea, o.elegidos.has(l.id)), letra: lejos ? 9 : 11, caja: true,
      lugares: segmentos.flatMap(([a, b]) => [0.5, 0.4, 0.62, 0.3, 0.72, 0.2, 0.82].map((q) => lugar([a[0] + (b[0] - a[0]) * q, a[1] + (b[1] - a[1]) * q], [0, 0]))),
    });
  }

  // De dónde parte cada instalación.
  for (const q of datos.origenes) {
    if (oculta(categoriaDeServicio(q.clase))) continue;
    const [x, y] = P(q.punto);
    const r = lejos ? 6 : 9;
    if (o.elegidos.has(q.id)) meter('halo', q.id, circulo(x, y, r + 3, 'e-halo'));
    meter('origen', q.id, g({ className: `origen s-${q.clase}`, transform: o.vista.contragiro(x, y) ?? '' }, [circulo(x, y, r, 'origen-fondo'), texto(x, y, q.letra, { className: 'origen-letra', fontSize: lejos ? 8 : 11 })]));
    ocupar(esquinas(x, y, r * 2, r * 2));
  }

  // Muebles y salidas, recargados en su muro.
  const muros: Muro[] = tramos;
  const radio = lejos ? 2.6 : Math.max(5, Math.min(9.5, 0.028 * ppm + 2.6));
  const colocada = (p: PiezaADibujar, ancho: number, fondo: number, alcance: number | null): { r: Recargado | null; x: number; y: number; giro: number } => {
    const r = alcance === null ? null : recargar(enMetros(p.punto), muros, ancho, fondo, alcance);
    const [x, y] = r ? aPantalla(r.p) : P(p.punto);
    return { r, x, y, giro: (r?.g ?? 0) + p.giro };
  };
  for (const m of oculta('muebles') ? [] : datos.muebles) {
    const mueble = MUEBLES[m.clave]!;
    const { r, x, y, giro } = colocada(m, mueble.ancho, mueble.fondo, 0.6);
    const hondo = mueble.fondo * ppm;
    // La caja de la pieza, ya girada: en el marco del mueble va de la espalda (y = 0) hacia el cuarto.
    const rad = (giro * Math.PI) / 180;
    const arriba = r ? 0 : -hondo / 2;
    const enEscena = (lx: number, ly: number): Punto => [x + lx * Math.cos(rad) - ly * Math.sin(rad), y + lx * Math.sin(rad) + ly * Math.cos(rad)];
    const caben = (ancho: number, fondo: number) => {
      const medio = arriba + hondo / 2;
      return [[-ancho / 2, medio - fondo / 2], [ancho / 2, medio - fondo / 2], [ancho / 2, medio + fondo / 2], [-ancho / 2, medio + fondo / 2]].map(([a, b]) => enEscena(a!, b!));
    };
    const contorno = caben(mueble.ancho * ppm, hondo);
    huellas.set(m.id, caben(Math.max(mueble.ancho * ppm, LADO_MINIMO), Math.max(hondo, LADO_MINIMO)).map((p) => [p[0] * o.porPixel, p[1] * o.porPixel] as Punto));
    if (o.elegidos.has(m.id)) meter('halo', m.id, trazo(camino(contorno, true), 'e-halo'));
    meter('mueble', m.id, g({ className: 'mueble', transform: `translate(${n(x)} ${n(y)}) rotate(${n(giro)}) translate(0 ${n(arriba)})` }, mueble.dibuja(lapiz(ppm))));
    if (o.trazos.get(m.id)?.porRevisar) meter('revisa', m.id, trazo(camino(contorno, true), 'e-revisa'));
    ocupar(contorno, true);
    const caja = cajaDe(contorno);
    sello(m.id, [caja.x2 - 8, caja.y1 + 8]);
    const elegido = o.elegidos.has(m.id);
    if (cerca || elegido) {
      const c: Punto = [(caja.x1 + caja.x2) / 2, (caja.y1 + caja.y2) / 2];
      const mw = (caja.x2 - caja.x1) / 2;
      const mh = (caja.y2 - caja.y1) / 2;
      peticiones.push({
        id: m.id, texto: m.nombre, clase: 'r-mueble', prioridad: prioridad(PRIORIDAD.mueble, elegido), letra: 12,
        lugares: ([[0, mh + 11], [0, -mh - 11], [mw + 6, 0], [-mw - 6, 0], [mw, mh + 11], [-mw, mh + 11], [mw, -mh - 11]] as Punto[]).map((d) => lugar(c, d)),
      });
    }
  }
  for (const s of datos.salidas) {
    const salida = SALIDAS[s.clave]!;
    if (oculta(categoriaDeServicio(salida.servicio))) continue;
    const { r, x, y, giro } = colocada(s, 0.2, 0.15, salida.donde === 'muro' ? 0.45 : null);
    const elegido = o.elegidos.has(s.id);
    const hacia = r ? r.n : ([0, 0] as Punto);
    const c: Punto = [x + hacia[0] * radio * 1.15, y + hacia[1] * radio * 1.15];
    const abierta = s.circuito !== undefined && s.circuito === o.circuitoAbierto;
    if (elegido || abierta) meter('halo', s.id, circulo(c[0], c[1], radio * 2 + 3, 'e-halo'));
    if (lejos) meter('salida', s.id, circulo(x, y, radio, `punto s-${salida.servicio}`));
    else meter('salida', s.id, g({ className: `salida s-${salida.servicio}`, transform: `translate(${n(x)} ${n(y)}) rotate(${n(giro)})` }, salida.dibuja(lapiz(radio))));
    if (o.trazos.get(s.id)?.porRevisar) meter('revisa', s.id, circulo(c[0], c[1], radio * 1.8, 'e-revisa'));
    const l = radio * 1.3;
    ocupar(esquinas(c[0], c[1], l * 2, l * 2));
    sello(s.id, c);
    if (s.circuito !== undefined && !lejos && !cerca && !elegido) {
      peticiones.push({
        id: s.id, texto: `C${s.circuito}`, clase: `r-salida r-circuito s-${salida.servicio}`, prioridad: PRIORIDAD.circuito, letra: 10,
        lugares: ([[l + 3, 0], [-l - 3, 0], [0, l + 7], [0, -l - 7]] as Punto[]).map((d) => lugar(c, d)),
      });
    }
    if (cerca || elegido) {
      peticiones.push({
        id: s.id, texto: s.circuito === undefined ? s.nombre : `${s.nombre} · C${s.circuito}`, clase: `r-salida s-${salida.servicio}`, prioridad: prioridad(PRIORIDAD.salida, elegido), letra: 11,
        lugares: ([[0, -l - 8], [0, l + 9], [l, -l - 8], [-l, -l - 8], [l, l + 9], [-l, l + 9], [l + 5, 0], [-l - 5, 0]] as Punto[]).map((d) => lugar(c, d)),
      });
    }
  }

  // El número de circuito de las salidas que son un punto suelto, con la marca de siempre.
  for (const s of oculta(categoriaDeServicio('el')) || lejos ? [] : datos.numeros) {
    const c = P(s.punto);
    if (s.circuito === o.circuitoAbierto) meter('halo', s.id, circulo(c[0], c[1], radio * 2 + 3, 'e-halo'));
    const l = radio + 7;
    peticiones.push({
      id: s.id, texto: `C${s.circuito}`, clase: 'r-salida r-circuito s-el', prioridad: PRIORIDAD.circuito, letra: 10,
      lugares: ([[l, -l], [-l, -l], [l, l], [-l, l]] as Punto[]).map((d) => lugar(c, d)),
    });
  }

  const esquinasDeLosa = (o.pildoras ?? []).map((p) => {
    const anillo = p.anillo.map((q) => ver(P(q)));
    const libre = esquinaLibre(anillo, p.ancho, p.alto, [...ocupado, ...paredes], recorridos);
    // De lejos la píldora mide lo que la casa: sin esquina libre no se pone, salvo que la losa esté elegida.
    if (!libre && lejos && !(p.trazoId && o.elegidos.has(p.trazoId))) return null;
    const { esquina, margen } = libre ?? LUGAR_DE_SIEMPRE;
    ocupado.push(pildoraEnEsquina(anillo, esquina, p.ancho, p.alto, margen));
    return { esquina, margen };
  });
  const rotulos = colocarRotulos(oculta('rotulos') ? [] : peticiones, ocupado, paredes).map((r) => {
    const [x, y] = o.vista.invertir([(r.caben.x1 + r.caben.x2) / 2, (r.caben.y1 + r.caben.y2) / 2]);
    return { ...r, x, y };
  });
  return { ppm, lejos, piezas, rotulos, vanosDibujados, huellas, esquinasDeLosa };
}
