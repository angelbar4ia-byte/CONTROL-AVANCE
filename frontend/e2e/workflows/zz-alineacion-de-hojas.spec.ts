import { entrarComo, expect, llamarApi, solicitarApi, test, darNivelAlPlano } from '../infraestructura';
import type { Locator, Page } from '@playwright/test';

/**
 * Alineación declarada de dos hojas del mismo nivel (migración 0197): el recorrido de una instalación trazado en la hoja de instalaciones sigue los muros de la hoja de arquitectura.
 *
 *  1. Sin alineación la hoja no tiene muros: el recorrido sale con un codo y el aviso lo dice (y dice que no hay alineación).
 *  2. Control de obra abre «Alinear con otra hoja», la hoja base sugerida es la de arquitectura, marca DOS puntos en cada hoja (los de la hoja base con clic sobre la esquina; los de la
 *     hoja de instalaciones tecleados) y ve el error de ajuste; un punto mal marcado NO deja confirmar.
 *  3. Con los puntos buenos confirma: el recorrido automático se rehace por los muros de la hoja base (longitud de la ruta por muros, no la del codo).
 *  4. Costos lee el estado sin botones; recalibrar la escala de la hoja base invalida la alineación (se ve «invalidada» y por qué; la versión se invalida igual, ver las pruebas del backend); quitarla la deja como antes.
 *
 * Las hojas son de otro tamaño de unidad y están giradas 90° una respecto a la otra: no comparten origen. No crea castillos: no usa rangos de `altoPropio`.
 */

// La hoja base está en centímetros y la de instalaciones en metros; la base está girada 90° y desplazada (30, -5): A = (30 - 0.01·y, -5 + 0.01·x).
const aLaHoja = (x: number, y: number): [number, number] => [30 - 0.01 * y, -5 + 0.01 * x];
const CUARTO_CM: [[number, number], [number, number]][] = [
  [[0, 0], [400, 0]],
  [[400, 0], [1000, 0]],
  [[1000, 0], [1000, 600]],
  [[1000, 600], [0, 600]],
  [[0, 600], [0, 0]],
  [[400, 0], [400, 400]],
];

async function preparar(request: Parameters<typeof llamarApi>[0], prefijo: string) {
  const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase();
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `${prefijo}-${sufijo}`,
  });
  const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Instalación eléctrica', archivo_url: 'planos/ele.dwg' });
  const base = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Arquitectura PB', archivo_url: 'planos/arq.dwg' });
  // La base se dibuja en centímetros (1 unidad = 1 cm) y las dos hojas son de la planta baja de la obra.
  await llamarApi(request, 'control', 'PUT', `/planos/${base.id}/escala`, { punto_a: [0, 0], punto_b: [400, 0], distancia_m: '4' });
  await darNivelAlPlano(request, plano.id);
  await darNivelAlPlano(request, base.id);
  const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre: `Sala ${sufijo}`, altura_libre_m: '2.50', espesor_m: '0.12' });
  for (const [desde, hasta] of CUARTO_CM) {
    await llamarApi(request, 'control', 'POST', `/planos/${base.id}/red-de-muros/tramos`, {
      version_plano: 1, desde: { x: desde[0], y: desde[1] }, hasta: { x: hasta[0], y: hasta[1] }, grosor_m: '0.15', enlaces: [],
    });
  }
  const trazo = async (wkt: string) =>
    (await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] })).trazo_id;
  const punto = (p: [number, number]) => `POINT(${p[0]} ${p[1]})`;
  await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/origenes-de-instalacion`, {
    servicio: 'electrica', trazo_id: await trazo(punto(aLaHoja(950, 100))), nombre: 'Centro de carga',
  });
  const salida = await llamarApi<{ id: string; autotrazo: { recorridos: string[]; aviso: string | null; ruteo: string | null } }>(
    request, 'control', 'POST', `/zonas-de-losa/${zona.id}/instalaciones-electricas`,
    { elemento_clave: 'SAL-ELE', trazo_id: await trazo(punto(aLaHoja(100, 50))), aparato: 'contacto' },
  );
  return { obra, actividad: actividad!, plano, base, zona, salida, url: `/zonas-de-losa/${zona.id}/instalaciones-electricas` };
}

type Fila = { id: string; elemento_clave: string; trazado: string; trazo_id: string };

/** Un clic sobre un punto de PLANO del visor (por su matriz de pantalla: no depende del zoom ni del encuadre). */
async function clicEnElPlano(page: Page, visor: Locator, x: number, y: number) {
  await expect(visor).toHaveAttribute('data-encuadre', 'listo');
  const pantalla = await visor.evaluate((el, [px, py]) => {
    const svg = el as unknown as SVGSVGElement;
    const m = svg.getScreenCTM()!;
    const p = svg.createSVGPoint();
    p.x = px as number;
    p.y = py as number;
    const q = p.matrixTransform(m);
    return { x: q.x, y: q.y };
  }, [x, y]);
  await page.mouse.click(pantalla.x, pantalla.y);
}

test.describe('Cuantificador · alineación de dos hojas del mismo nivel', () => {
  test.setTimeout(240_000);

  test('se alinea la hoja de instalaciones con la de arquitectura y el recorrido sigue sus muros; un punto mal marcado no se confirma', async ({ page, request }) => {
    const { obra, actividad, plano, base, url, salida } = await preparar(request, 'AL');
    // Sin alineación, la hoja no tiene muros: codo, y el aviso dice la causa y que no hay alineación.
    expect(salida.autotrazo.ruteo).toBe('codo');
    expect(salida.autotrazo.aviso).toContain('no tiene muros');
    expect(salida.autotrazo.aviso).toContain('No hay alineación');
    const lista = () => llamarApi<Fila[]>(request, 'control', 'GET', url);
    const geometria = async (trazoId: string) => {
      const r = await llamarApi<{ features: { id: string; geometry: { coordinates: number[][] } }[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`);
      return r.features.find((f) => f.id === trazoId)!.geometry.coordinates;
    };
    const recorrido = (await lista()).find((x) => x.elemento_clave === 'REC-DUC')!;
    expect(await geometria(recorrido.trazo_id)).toHaveLength(3); // el codo

    await page.setViewportSize({ width: 1400, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    const seccion = page.getByTestId('alineacion-de-la-hoja');
    await expect(seccion).toHaveAttribute('data-estado', 'sin-alineacion');
    await seccion.getByTestId('alinear-abrir').click();

    const modal = page.getByTestId('alinear-hojas');
    // La hoja base sugerida es la de arquitectura (la otra hoja del nivel).
    await expect(modal.getByTestId('alinear-hoja-base')).toHaveValue(base.id);
    const visorBase = modal.getByTestId('alinear-base').locator('svg.visor');

    // Hoja de instalaciones: los dos puntos tecleados. Hoja base: un punto MAL marcado (a 4 m del otro en vez de 10) con clics sobre las esquinas del cuarto.
    const hoja = modal.getByTestId('alinear-hoja');
    await hoja.getByText('Teclear las coordenadas').click();
    const [a1, a2] = [aLaHoja(0, 0), aLaHoja(1000, 0)];
    await hoja.getByLabel(/^Coordenadas de los dos puntos/).fill(`${a1[0]} ${a1[1]}; ${a2[0]} ${a2[1]}`);
    await hoja.getByRole('button', { name: /^Usar las coordenadas/ }).click();
    await expect(modal.getByTestId('alinear-hoja-puntos')).toContainText('Punto 2');

    await clicEnElPlano(page, visorBase, 0, 0);
    await clicEnElPlano(page, visorBase, 400, 0); // el cruce del muro interior: 4 m, no 10
    await expect(modal.getByTestId('alinear-base-puntos')).toContainText('Punto 2');
    const resultado = modal.getByTestId('alinear-resultado');
    await expect(resultado).toHaveAttribute('data-aceptable', 'false');
    await expect(resultado).toContainText('error de ajuste');
    await expect(resultado.getByRole('alert').first()).toContainText('no es coherente');
    await expect(modal.getByTestId('alinear-confirmar')).toBeDisabled();

    // Se rehacen los puntos de la hoja base con los buenos: la esquina (0,0) y el punto (1000,0), pegados a los vértices de los muros.
    await modal.getByTestId('alinear-base').getByRole('button', { name: 'Quitar los puntos' }).click();
    await clicEnElPlano(page, visorBase, 0, 0);
    await clicEnElPlano(page, visorBase, 1000, 0);
    await expect(modal.getByTestId('alinear-base-puntos')).toContainText('Punto 2');
    await expect(resultado).toHaveAttribute('data-aceptable', 'true');
    await expect(resultado).toContainText('10.00 m en esta hoja y a 10.00 m en la hoja base');
    await expect(modal.getByTestId('alinear-aceptable')).toBeVisible();
    await modal.getByTestId('alinear-confirmar').click();
    await expect(modal).toHaveCount(0);

    // Confirmada: vigente en pantalla y el recorrido rehecho por los muros de la hoja base (sale de la salida, corre por el muro, llega al origen: 11 m, no el codo).
    await expect(seccion).toHaveAttribute('data-estado', 'vigente');
    await expect(seccion.getByTestId('alineacion-hoja-base')).toHaveText('Arquitectura PB');
    await expect.poll(async () => (await geometria(recorrido.trazo_id)).length).toBeGreaterThan(3);
    const ruta = await geometria(recorrido.trazo_id);
    const esperada = [[100, 50], [100, 0], [1000, 0], [1000, 100], [950, 100]].map(([x, y]) => aLaHoja(x!, y!));
    expect(ruta).toHaveLength(esperada.length);
    ruta.forEach((p, i) => {
      expect(p[0]).toBeCloseTo(esperada[i]![0], 6);
      expect(p[1]).toBeCloseTo(esperada[i]![1], 6);
    });
    const estado = await llamarApi<{ alineacion: { vigente: boolean; residuo_m: number } }>(request, 'control', 'GET', `/planos/${plano.id}/alineacion`);
    expect(estado.alineacion.vigente).toBe(true);
    expect(estado.alineacion.residuo_m).toBeLessThan(0.01);
  });

  test('Costos solo lee; recalibrar la escala de la hoja base invalida la alineación (y volver a la anterior la valida) y quitarla devuelve el recorrido a como estaba', async ({ page, request }) => {
    const { obra, actividad, plano, base, url } = await preparar(request, 'AI');
    const a1 = aLaHoja(0, 0);
    const a2 = aLaHoja(1000, 0);
    const confirmada = await llamarApi<{ confirmada: boolean }>(request, 'control', 'POST', `/planos/${plano.id}/alineacion`, {
      plano_base_id: base.id, puntos_hoja: [a1, a2], puntos_base: [[0, 0], [1000, 0]], confirmar: true,
    });
    expect(confirmada.confirmada).toBe(true);
    // Un punto mal marcado se rechaza con 422 y no cambia nada.
    const mal = await solicitarApi(request, 'control', 'POST', `/planos/${plano.id}/alineacion`, {
      plano_base_id: base.id, puntos_hoja: [a1, a2], puntos_base: [[0, 0], [1100, 0]], confirmar: true,
    });
    expect(mal.status()).toBe(422);
    expect((await llamarApi<{ alineacion: { vigente: boolean } }>(request, 'control', 'GET', `/planos/${plano.id}/alineacion`)).alineacion.vigente).toBe(true);

    await page.setViewportSize({ width: 1400, height: 1000 });
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    const seccion = page.getByTestId('alineacion-de-la-hoja');
    await expect(seccion).toHaveAttribute('data-estado', 'vigente');
    await expect(seccion.getByTestId('alinear-abrir')).toHaveCount(0);
    await expect(seccion.getByTestId('alineacion-quitar')).toHaveCount(0);
    expect((await solicitarApi(request, 'costos', 'DELETE', `/planos/${plano.id}/alineacion`)).status()).toBe(403);

    // Se recalibra la hoja base (4.04 m en vez de 4): la alineación se invalida sola, se ve por qué y los recorridos nuevos no la usan.
    await llamarApi(request, 'control', 'PUT', `/planos/${base.id}/escala`, { punto_a: [0, 0], punto_b: [400, 0], distancia_m: '4.04' });
    await page.reload();
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    await expect(seccion).toHaveAttribute('data-estado', 'invalidada');
    await expect(seccion.getByTestId('alineacion-estado')).toContainText('cambió la escala de la hoja base');
    // Con la escala de antes vuelve a ser la misma alineación y se vuelve a ver vigente.
    await llamarApi(request, 'control', 'PUT', `/planos/${base.id}/escala`, { punto_a: [0, 0], punto_b: [400, 0], distancia_m: '4' });
    await page.reload();
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    await expect(seccion).toHaveAttribute('data-estado', 'vigente');

    // Control de obra quita la alineación desde la pantalla: la sección vuelve a «sin alineación» y los recorridos automáticos se rehacen (la hoja no tiene muros: codo).
    await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
    await page.context().clearCookies();
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    await expect(seccion).toHaveAttribute('data-estado', 'vigente');
    await seccion.getByTestId('alineacion-quitar').click();
    await expect(seccion).toHaveAttribute('data-estado', 'sin-alineacion');
    const rec = (await llamarApi<Fila[]>(request, 'control', 'GET', url)).find((x) => x.elemento_clave === 'REC-DUC')!;
    const g = await llamarApi<{ features: { id: string; geometry: { coordinates: number[][] } }[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`);
    expect(g.features.find((f) => f.id === rec.trazo_id)!.geometry.coordinates).toHaveLength(3);
  });

  test('los planos no se mueven mientras el cuadro está abierto: ni al marcar o quitar puntos, ni con el resultado, un rechazo o un error', async ({ page, request }) => {
    const { obra, actividad, plano } = await preparar(request, 'AQ');
    await page.setViewportSize({ width: 1400, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    const modal = page.getByTestId('alinear-hojas');
    const hoja = modal.getByTestId('alinear-hoja');
    const base = modal.getByTestId('alinear-base');
    const visorBase = base.locator('svg.visor');
    const resultado = modal.getByTestId('alinear-resultado');
    const movidos: string[] = [];

    // Con poca altura el cuerpo del cuadro se desplaza; en teléfono, además, las hojas quedan una debajo de la otra.
    for (const [width, height] of [[1400, 1000], [1280, 720], [390, 844]] as const) {
      await page.setViewportSize({ width, height });
      await page.getByTestId('alineacion-de-la-hoja').getByTestId('alinear-abrir').click();
      for (const visor of [hoja.locator('svg.visor'), visorBase]) await expect(visor).toHaveAttribute('data-encuadre', 'listo');
      await expect.poll(() => modal.evaluate((el) => el.getAnimations().length)).toBe(0);

      const cajas = async () => [(await hoja.locator('svg.visor').boundingBox())!, (await visorBase.boundingBox())!];
      /** Hace un paso y compara las cajas de los dos planos justo antes y justo después. */
      const sinMover = async (nombre: string, paso: () => Promise<unknown>) => {
        const antes = await cajas();
        await paso();
        const despues = await cajas();
        despues.forEach((c, i) => {
          const a = antes[i]!;
          const d = [c.x - a.x, c.y - a.y, c.width - a.width, c.height - a.height];
          if (d.some((v) => Math.abs(v) > 0.5)) {
            movidos.push(`${width}×${height} · ${nombre} · ${i === 0 ? 'esta hoja' : 'hoja base'}: x ${d[0]!.toFixed(1)}, y ${d[1]!.toFixed(1)}, ancho ${d[2]!.toFixed(1)}`);
          }
        });
      };
      const quitar = (cual: Locator) => cual.getByRole('button', { name: 'Quitar los puntos' }).dispatchEvent('click');
      const marcarBase = async (etiqueta: string, x2: number, llegada: () => Promise<unknown>) => {
        await visorBase.scrollIntoViewIfNeeded();
        await sinMover(`${etiqueta}: primer punto`, () => clicEnElPlano(page, visorBase, 0, 0));
        await sinMover(`${etiqueta}: segundo punto`, () => clicEnElPlano(page, visorBase, x2, 0));
        await sinMover(`${etiqueta}: llega la respuesta`, llegada);
      };
      /** Quita los puntos de la base con el cuerpo desplazado hasta el final (lo peor: si el contenido se encoge, el navegador recorta el desplazamiento). */
      const quitarAlFinal = async (etiqueta: string) => {
        await modal.locator('.sheet__body').evaluate((el) => { el.scrollTop = el.scrollHeight; });
        await sinMover(`${etiqueta}: quitar los puntos`, () => quitar(base));
        await sinMover(`${etiqueta}: se borra el resultado`, () => expect(resultado).toContainText('Marca dos puntos en cada hoja'));
      };

      await sinMover('abrir «Teclear las coordenadas» de esta hoja', () => hoja.locator('summary').dispatchEvent('click'));
      const [a1, a2] = [aLaHoja(0, 0), aLaHoja(1000, 0)];
      const campo = hoja.getByLabel(/^Coordenadas de los dos puntos/);
      await campo.fill(`${a1[0]} ${a1[1]}; ${a2[0]} ${a2[1]}`);
      await sinMover('usar las coordenadas', () => hoja.getByRole('button', { name: /^Usar las coordenadas/ }).dispatchEvent('click'));
      await sinMover('abrir «Teclear las coordenadas» de la hoja base', () => base.locator('summary').dispatchEvent('click'));

      await marcarBase('rechazo', 400, () => expect(resultado.getByRole('alert').first()).toContainText('no es coherente'));
      await quitarAlFinal('tras el rechazo');
      await marcarBase('resultado bueno', 1000, () => expect(modal.getByTestId('alinear-aceptable')).toBeVisible());
      await quitarAlFinal('tras el resultado bueno');

      const ruta = `**/planos/${plano.id}/alineacion`;
      await page.route(ruta, (r) =>
        r.request().method() === 'POST'
          ? r.fulfill({ status: 500, contentType: 'application/problem+json', headers: { 'access-control-allow-origin': '*' }, body: JSON.stringify({ title: 'Error', status: 500, detail: 'No se pudo calcular la alineación.' }) })
          : r.fallback(),
      );
      await marcarBase('error', 1000, () => expect(modal.getByRole('alert')).toBeVisible());
      await page.unroute(ruta);
      await quitarAlFinal('tras el error');
      await marcarBase('después del error', 1000, () => expect(modal.getByTestId('alinear-aceptable')).toBeVisible());
      await sinMover('quitar los puntos de esta hoja', () => quitar(hoja));
      await sinMover('se borra el resultado', () => expect(resultado).toContainText('Marca dos puntos en cada hoja'));

      await modal.getByRole('button', { name: 'Cerrar' }).click();
      await expect(modal).toHaveCount(0);
    }
    expect(movidos).toEqual([]);
  });
});
