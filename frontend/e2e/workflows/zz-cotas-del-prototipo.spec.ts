import { entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Cotas por nivel del prototipo (0185, fase 4.2; pantalla de los pendientes menores de la Ola 4): Control de obra da de alta las cotas de un nivel dentro del panel de versiones del
 * prototipo, ve que hay cambios sin publicar, publica la versión (las cotas viajan en ella) y actualiza una casa: la casa toma las cotas SOLO si le faltan; otra casa que ya había
 * capturado las suyas las conserva. Quitar las cotas del prototipo no toca las versiones ya publicadas. Costos las lee sin poder cambiarlas.
 *
 * Cada prueba da de alta SU PROPIO prototipo (clave única): publicar una versión y actualizar casas mueve al prototipo entero, así que compartir uno (o repetir el spec en una
 * base ya usada) mezclaría corridas. Sin depender de la base: lo único compartido es el nivel PB del catálogo, que se numera al empezar.
 */

type Cota = { nivel_id: string; clave: string; tipo: string; cota_piso_m: string | null; altura_entrepiso_m: string | null; espesor_losa_m: string | null; altura_libre_m: string | null };
type Nivel = { id: string; clave: string; tipo: string; cota_piso_m: string | null; altura_entrepiso_m: string | null; espesor_losa_m: string | null };
type Llamada = Parameters<typeof llamarApi>[0];

/** Un prototipo nuevo (del mismo proyecto que CAS-E2E) con una clave que solo existe en esta corrida. */
async function prototipoNuevo(request: Llamada, sufijo: string): Promise<string> {
  const prototipos = await llamarApi<{ id: string; clave: string; proyecto_id: string | null }[]>(request, 'control', 'GET', '/prototipos');
  const base = prototipos.find((p) => p.clave === 'CAS-E2E')!;
  const creado = await llamarApi<{ id: string }>(request, 'control', 'POST', '/prototipos', { proyecto_id: base.proyecto_id, clave: `CAS-COT-${sufijo}`, nombre: `Casa de cotas ${sufijo}` });
  return creado.id;
}

async function prepararObra(request: Llamada, prefijo: string, sufijo: string, prototipoId: string) {
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipoId,
    clave: `${prefijo}-${sufijo}`,
  });
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'PB', archivo_url: 'planos/cotas-prototipo.dwg' });
  return { obra, plano };
}

test.describe('Cuantificador · cotas por nivel del prototipo', () => {
  test.setTimeout(240_000);

  test('Control de obra captura las cotas en el prototipo, las publica en la versión y la casa las toma solo si le faltan', async ({ page, request }) => {
    const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase();
    const prototipoId = await prototipoNuevo(request, sufijo);
    const cotasDelPrototipo = () => llamarApi<Cota[]>(request, 'control', 'GET', `/prototipos/${prototipoId}/cotas`);

    expect(await cotasDelPrototipo()).toEqual([]);
    const niveles = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/niveles');
    const pb = niveles.find((n) => n.clave === 'PB')!;
    await llamarApi(request, 'control', 'PUT', `/niveles/${pb.id}/numero-de-nivel`, { numero_de_nivel: 1 });
    const entrepiso = 3.2;

    const A = await prepararObra(request, 'COA', sufijo, prototipoId);
    const B = await prepararObra(request, 'COB', sufijo, prototipoId);
    // La casa B ya capturó las cotas de su nivel: la versión del prototipo no se las pisa.
    await llamarApi(request, 'control', 'PUT', `/obras/${B.obra.id}/niveles/${pb.id}`, { tipo: 'planta', cota_piso_m: 0, altura_entrepiso_m: 2.8, espesor_losa_m: 0.1 });

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${A.obra.id}&plano=${A.plano.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    const panel = page.getByTestId('herencia-de-espacios');
    await expect(panel).toContainText(`Espacios del prototipo CAS-COT-${sufijo}`);
    await panel.getByText(/Versiones del prototipo/).click();
    const cotas = panel.getByTestId('cotas-del-prototipo');
    await expect(cotas).toBeVisible();
    await expect(cotas).toContainText('Cotas por nivel (0)');

    // 1 · Se da de alta el nivel PB en el prototipo con sus cotas; la altura libre sale de ellas.
    await cotas.getByLabel('Nivel por agregar a las cotas del prototipo').selectOption({ label: 'PB · Planta baja' });
    await cotas.getByRole('button', { name: 'Agregar nivel' }).click();
    const fila = cotas.locator(`[data-testid="cota-del-prototipo"][data-nivel="PB"]`);
    await expect(fila).toHaveAttribute('data-nivel', 'PB');
    await expect(fila).toContainText('sin cotas');
    await fila.getByLabel('Cota del piso (m) del nivel PB').fill('0');
    await fila.getByLabel('Altura de entrepiso (m) del nivel PB').fill(String(entrepiso));
    await fila.getByLabel('Espesor de la losa (m) del nivel PB').fill('0.12');
    await expect(fila.getByTestId('altura-libre-del-prototipo')).toContainText(`${Math.round((entrepiso - 0.12) * 1000) / 1000} m`);
    await fila.getByRole('button', { name: 'Guardar cotas del nivel PB' }).click();
    await expect(cotas).toContainText('Cotas por nivel (1)', { timeout: 15_000 });
    await expect(cotas.getByTestId('cota-del-prototipo')).toHaveAttribute('data-guardada', 'si');
    const guardadas = await cotasDelPrototipo();
    expect(guardadas).toHaveLength(1);
    expect(guardadas[0]).toMatchObject({ clave: 'PB', tipo: 'planta' });
    expect(Number(guardadas[0]!.altura_entrepiso_m)).toBe(entrepiso);
    expect(Number(guardadas[0]!.altura_libre_m)).toBeCloseTo(entrepiso - 0.12, 3);

    // 2 · Las cotas son un cambio sin publicar y no tocan a las casas.
    await expect(panel.getByTestId('cambios-sin-publicar')).toHaveAttribute('data-hay', 'si');
    await expect(panel.getByTestId('cambios-sin-publicar')).toContainText('nivel con cotas distintas');
    expect((await llamarApi<{ niveles: Nivel[] }>(request, 'control', 'GET', `/obras/${A.obra.id}/niveles`)).niveles).toHaveLength(0);

    // 3 · Se publica la versión: las cotas viajan en ella; la casa A (sin cotas) las toma al actualizar y la B (que ya tenía las suyas) las conserva.
    await panel.getByLabel('Nota de la versión').fill(`Cotas ${sufijo}`);
    await panel.getByRole('button', { name: 'Publicar versión nueva' }).click();
    await expect(panel.getByTestId('version-nueva-disponible')).toBeVisible({ timeout: 15_000 });
    const versiones = await llamarApi<{ versiones: { numero: number; nota: string | null }[] }>(request, 'control', 'GET', `/prototipos/${prototipoId}/versiones`);
    const nueva = versiones.versiones.find((v) => v.nota === `Cotas ${sufijo}`)!;
    const detalle = await llamarApi<{ cotas: Cota[] }>(request, 'control', 'GET', `/prototipos/${prototipoId}/versiones/${nueva.numero}`);
    expect(detalle.cotas.map((c) => [c.clave, Number(c.altura_entrepiso_m)])).toEqual([['PB', entrepiso]]);
    await panel.getByRole('button', { name: /^Actualizar a la versión/ }).click();
    await expect.poll(async () => (await llamarApi<{ niveles: Nivel[] }>(request, 'control', 'GET', `/obras/${A.obra.id}/niveles`)).niveles.length, { timeout: 15_000 }).toBe(1);
    const nivelA = (await llamarApi<{ niveles: Nivel[] }>(request, 'control', 'GET', `/obras/${A.obra.id}/niveles`)).niveles[0]!;
    expect([nivelA.clave, Number(nivelA.altura_entrepiso_m)]).toEqual(['PB', entrepiso]);
    await llamarApi(request, 'control', 'POST', `/obras/${B.obra.id}/version-de-prototipo/actualizar`, { numero: null });
    const nivelB = (await llamarApi<{ niveles: Nivel[] }>(request, 'control', 'GET', `/obras/${B.obra.id}/niveles`)).niveles.find((n) => n.clave === 'PB')!;
    expect(Number(nivelB.altura_entrepiso_m)).toBe(2.8); // la cota que la casa ya capturó no se pisa

    // 4 · Quitar las cotas del prototipo: las versiones ya publicadas las conservan.
    await cotas.getByRole('button', { name: 'Quitar cotas del nivel PB' }).click();
    await expect(cotas).toContainText('Cotas por nivel (0)', { timeout: 15_000 });
    expect(await cotasDelPrototipo()).toEqual([]);
    const conservada = await llamarApi<{ cotas: Cota[] }>(request, 'control', 'GET', `/prototipos/${prototipoId}/versiones/${nueva.numero}`);
    expect(conservada.cotas).toHaveLength(1);
  });

  test('Costos lee las cotas del prototipo sin poder cambiarlas', async ({ page, request }) => {
    const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase();
    const prototipoId = await prototipoNuevo(request, sufijo);
    const niveles = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/niveles');
    const pb = niveles.find((n) => n.clave === 'PB')!;
    await llamarApi(request, 'control', 'PUT', `/niveles/${pb.id}/numero-de-nivel`, { numero_de_nivel: 1 });
    await llamarApi(request, 'control', 'PUT', `/prototipos/${prototipoId}/cotas/${pb.id}`, { tipo: 'planta', cota_piso_m: 0, altura_entrepiso_m: 3.5, espesor_losa_m: 0.15 });
    {
      const A = await prepararObra(request, 'COC', sufijo, prototipoId);
      await page.setViewportSize({ width: 1280, height: 1000 });
      await entrarComo(page, 'costos');
      await page.goto(`/cuantificador?obra=${A.obra.id}&plano=${A.plano.id}`);
      await page.getByRole('tab', { name: /^Espacios/ }).click();
      const panel = page.getByTestId('herencia-de-espacios');
      await panel.getByText(/Versiones del prototipo/).click();
      const cotas = panel.getByTestId('cotas-del-prototipo');
      await expect(cotas).toContainText('Cotas por nivel (1)');
      await expect(cotas).toContainText('Solo Control de obra las cambia');
      await expect(cotas.getByLabel('Altura de entrepiso (m) del nivel PB')).toBeDisabled();
      await expect(cotas.getByRole('button', { name: /Guardar cotas|Quitar cotas/ })).toHaveCount(0);
    }
  });
});
