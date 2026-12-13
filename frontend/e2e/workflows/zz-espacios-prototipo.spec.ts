import { entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * Espacios por prototipo (0149) con versiones de prototipo (0185, fase 4.2): un espacio dibujado en el prototipo (la casa tipo) es un borrador; llega a las casas con la VERSIÓN
 * que publica Control de obra y solo cuando cada casa se actualiza a mano. Cada casa decide si lo hereda, lo desvincula (copia propia), vuelve a heredar o no lo hereda.
 *
 *  1. Control de obra dibuja el espacio base: las casas NO lo reciben. Publica la versión y actualiza la casa A a mano: lo hereda (y avisa); los avisos se marcan como leídos.
 *  2. La casa A lo desvincula; el prototipo cambia (m²) y se publica: la casa B, que hereda, se actualiza a mano y avisa; la A queda atrasada «el prototipo cambió».
 *  3. La casa A vuelve a heredar: la pantalla dice qué se pierde, no corre hasta confirmar y, al confirmar, la copia vuelve a lo de SU versión (el muro asignado se conserva).
 *  4. La casa A NO hereda y crea uno nuevo: lo asignado queda sin espacio (se avisa antes), el prototipo no se lo vuelve a crear al actualizarse.
 *  5. Costos lee sin poder cambiar nada, ni publicar ni actualizar.
 *
 * Usa su propio prototipo (CAS-ESP-E2E, de la semilla): las versiones y espacios base son del prototipo y no pueden tocar a los demás specs. Las plantillas
 * llevan un nombre único y el spec las borra al terminar. El spec no crea castillos: el rango 19.0 de `altoPropio` queda reservado para él por si lo hiciera (infraestructura.ts).
 */

type Llamada = Parameters<typeof llamarApi>[0];
type Espacio = { id: string; nombre: string; herencia: string; area_m2: string | null; desfasado: boolean; muros: number };
type Aviso = { tipo: string; mensaje: string; leido: boolean };

async function prepararObra(request: Llamada, prefijo: string, sufijo: string) {
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const prototipo = prototipos.find((p) => p.clave === 'CAS-ESP-E2E')!;
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipo.id,
    clave: `${prefijo}-${sufijo}`,
  });
  const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'PB', archivo_url: 'planos/espacios-prototipo.dwg' });
  return { obra, actividad: actividad!, plano, prototipoId: prototipo.id };
}

// Se miran solo los espacios de ESTA corrida (su nombre lleva el sufijo): el prototipo es compartido por las corridas repetidas y por el segundo test.
const publicar = (request: Llamada, prototipoId: string, nota: string) =>
  llamarApi<{ etiqueta: string }>(request, 'control', 'POST', `/prototipos/${prototipoId}/versiones`, { nota });
const actualizar = (request: Llamada, obraId: string) =>
  llamarApi<{ efecto: { creados: number; actualizados: number; omitidos: number } }>(request, 'control', 'POST', `/obras/${obraId}/version-de-prototipo/actualizar`, { numero: null });
const espaciosDe = async (request: Llamada, obraId: string, sufijo: string) =>
  (await llamarApi<Espacio[]>(request, 'control', 'GET', `/obras/${obraId}/espacios`)).filter((e) => e.nombre.includes(sufijo));
const avisosDe = async (request: Llamada, obraId: string, sufijo: string) =>
  (await llamarApi<Aviso[]>(request, 'control', 'GET', `/obras/${obraId}/espacios/avisos`)).filter((a) => a.mensaje.includes(sufijo));

test.describe('Cuantificador · espacios por prototipo', () => {
  test.describe.configure({ mode: 'serial' }); // las versiones y los espacios base son del prototipo compartido: un test a la vez
  test.setTimeout(240_000);

  test('Control de obra: el espacio del prototipo se hereda, se desvincula, vuelve a heredarse con confirmación y se sustituye por uno nuevo', async ({ page, request }) => {
    const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase();
    const A = await prepararObra(request, 'EPA', sufijo);
    const B = await prepararObra(request, 'EPB', sufijo);
    const nombre = `Recámara ${sufijo}`;
    let plantillaId = '';

    try {
      await page.setViewportSize({ width: 1280, height: 1000 });
      await entrarComo(page, 'control');
      await page.goto(`/cuantificador?obra=${A.obra.id}&plano=${A.plano.id}&actividad=${A.actividad.id}`);
      await page.getByRole('tab', { name: /^Espacios/ }).click();
      const panel = page.getByTestId('herencia-de-espacios');
      await expect(panel).toContainText('Espacios del prototipo CAS-ESP-E2E');

      // 1 · Se dibuja el espacio base: es un borrador, las casas NO lo reciben hasta publicar y actualizar a mano.
      await panel.getByText(/Espacios base del prototipo/).click();
      await panel.getByRole('button', { name: 'Agregar espacio base' }).click();
      await panel.getByLabel('Nombre del espacio base').fill(nombre);
      await panel.getByLabel('Tipo del espacio base').selectOption('recamara');
      await panel.getByLabel('m² del espacio base').fill('12.5');
      await panel.getByRole('button', { name: 'Guardar espacio base' }).click();
      const fila = panel.locator(`[data-testid="espacio-del-prototipo"][data-espacio="${nombre}"]`);
      await expect(panel.getByTestId('espacio-base').filter({ hasText: nombre })).toBeVisible();
      await expect(fila).toHaveCount(0);
      const base = (await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', `/prototipos/${A.prototipoId}/espacios`)).find((b) => b.nombre === nombre)!;
      plantillaId = base.id;
      for (const o of [A, B]) expect(await espaciosDe(request, o.obra.id, sufijo)).toEqual([]); // el borrador no llega solo
      // Control de obra publica la versión desde el panel y actualiza la casa A a mano.
      await panel.getByText(/Versiones del prototipo/).click();
      await panel.getByLabel('Nota de la versión').fill(`Con ${nombre}`);
      await panel.getByRole('button', { name: 'Publicar versión nueva' }).click();
      await expect(panel.getByTestId('version-nueva-disponible')).toBeVisible({ timeout: 15_000 });
      expect(await espaciosDe(request, A.obra.id, sufijo)).toEqual([]); // publicar tampoco mueve a las casas ya asignadas
      await panel.getByRole('button', { name: /^Actualizar a la versión/ }).click();
      await expect(fila).toHaveAttribute('data-estado', 'hereda', { timeout: 15_000 });
      await expect(fila).toContainText('Hereda del prototipo');
      await actualizar(request, B.obra.id);
      for (const o of [A, B]) {
        const e = (await espaciosDe(request, o.obra.id, sufijo)).find((x) => x.nombre === nombre)!;
        expect([e.herencia, e.area_m2]).toEqual(['hereda', '12.50']);
      }
      // El panel de espacios de la obra lo rotula como heredado y no ofrece borrarlo a mano (se usa «No heredar»).
      const panelEspacios = page.getByTestId('espacios-de-la-obra');
      await expect(panelEspacios.locator(`[data-espacio="${nombre}"]`)).toContainText('Hereda del prototipo');
      await expect(panelEspacios.getByRole('button', { name: `Borrar el espacio ${nombre}` })).toHaveCount(0);

      // Los avisos de la herencia se leen y se marcan.
      await expect(panel.getByTestId('avisos-de-herencia')).toContainText(`Hereda el espacio «${nombre}» del prototipo.`);
      await panel.getByRole('button', { name: 'Marcar avisos como leídos' }).click();
      await expect(panel.getByTestId('avisos-de-herencia')).toHaveCount(0);
      expect((await avisosDe(request, A.obra.id, sufijo)).every((a) => a.leido)).toBe(true);

      // 2 · La casa A lo desvincula; el prototipo cambia: B se actualiza y avisa, A no se toca.
      await fila.getByRole('button', { name: `Desvincular ${nombre}` }).click();
      await expect(fila).toHaveAttribute('data-estado', 'desvinculado');
      await expect(fila).toContainText('Propio (desvinculado)');
      const espacioA = (await espaciosDe(request, A.obra.id, sufijo)).find((e) => e.nombre === nombre)!;
      await llamarApi(request, 'control', 'PUT', `/espacios/${espacioA.id}`, { nombre, tipo: 'recamara', area_m2: '20' }); // se ajusta por su cuenta
      await panel.getByRole('button', { name: `Editar el espacio base ${nombre}` }).click();
      await panel.getByLabel('m² del espacio base').fill('14');
      await panel.getByRole('button', { name: 'Guardar espacio base' }).click();
      await expect(panel.getByTestId('espacio-base').filter({ hasText: nombre })).toContainText('v2', { timeout: 15_000 }); // el cambio ya se guardó
      await publicar(request, A.prototipoId, `${nombre} a 14 m²`);
      // Hasta que la actualicen a mano, ni B ni A se enteran.
      expect((await espaciosDe(request, B.obra.id, sufijo)).find((e) => e.nombre === nombre)!.area_m2).toBe('12.50');
      await actualizar(request, B.obra.id);
      await actualizar(request, A.obra.id);
      await page.reload();
      await page.getByRole('tab', { name: /^Espacios/ }).click();
      await expect(fila).toContainText('El prototipo cambió', { timeout: 15_000 });
      const eB = (await espaciosDe(request, B.obra.id, sufijo)).find((e) => e.nombre === nombre)!;
      expect([eB.area_m2, eB.desfasado]).toEqual(['14.00', false]);
      expect((await avisosDe(request, B.obra.id, sufijo)).some((a) => a.tipo === 'actualizado')).toBe(true);
      const eA = (await espaciosDe(request, A.obra.id, sufijo)).find((e) => e.nombre === nombre)!;
      expect([eA.area_m2, eA.desfasado, eA.herencia]).toEqual(['20.00', true, 'desvinculado']);
      expect((await avisosDe(request, A.obra.id, sufijo)).some((a) => a.tipo === 'actualizado')).toBe(false);

      // 3 · Volver a heredar (a lo de SU versión): dice qué se pierde, no corre hasta confirmar y conserva lo asignado.
      const plano = A.plano.id;
      const trazo = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano}/trazos`, {
        version_plano: 1, fuente: 'pdf', geometria_wkt: 'LINESTRING(0 -12, 8 -12)', grosor_m: '0.15', alineacion: 'centro', enlaces: [],
      });
      await llamarApi(request, 'control', 'PUT', `/trazos/${trazo.trazo_id}/espacio`, { espacio_id: espacioA.id });
      await fila.getByRole('button', { name: `Volver a heredar ${nombre}` }).click();
      const dialogo = panel.getByTestId('confirmar-herencia');
      await expect(dialogo.getByTestId('que-se-pierde')).toContainText('los m² vuelven a los del prototipo');
      await expect(dialogo.getByTestId('que-se-pierde')).toContainText('se conservan los 1 muro(s)');
      expect((await espaciosDe(request, A.obra.id, sufijo)).find((e) => e.nombre === nombre)!.herencia).toBe('desvinculado'); // nada corrió aún
      await dialogo.getByRole('button', { name: 'Confirmar: volver a heredar' }).click();
      await expect(fila).toHaveAttribute('data-estado', 'hereda');
      const vuelta = (await espaciosDe(request, A.obra.id, sufijo)).find((e) => e.nombre === nombre)!;
      expect([vuelta.id, vuelta.area_m2, vuelta.muros, vuelta.desfasado]).toEqual([espacioA.id, '14.00', 1, false]);

      // 4 · No heredar y crear uno nuevo: se avisa que el muro queda sin espacio y el prototipo no lo vuelve a crear.
      await fila.getByRole('button', { name: `No heredar ${nombre}` }).click();
      const dialogoNo = panel.getByTestId('confirmar-herencia');
      await expect(dialogoNo.getByTestId('que-se-pierde')).toContainText('quedan sin espacio');
      await dialogoNo.getByLabel('Nombre del espacio nuevo').fill(`Mi cuarto ${sufijo}`);
      await dialogoNo.getByRole('button', { name: 'Confirmar: no heredar' }).click();
      await expect(fila).toHaveAttribute('data-estado', 'omitido');
      const despues = await espaciosDe(request, A.obra.id, sufijo);
      expect(despues.map((e) => [e.nombre, e.herencia])).toEqual([[`Mi cuarto ${sufijo}`, 'propio']]);
      expect((await llamarApi<{ espacio_id: string | null }>(request, 'control', 'GET', `/trazos/${trazo.trazo_id}/espacio`)).espacio_id).toBeNull();
      await llamarApi(request, 'control', 'PUT', `/espacios-base/${plantillaId}`, { nombre, tipo: 'recamara', area_m2: '16' });
      await publicar(request, A.prototipoId, `${nombre} a 16 m²`);
      await actualizar(request, A.obra.id);
      expect((await espaciosDe(request, A.obra.id, sufijo)).map((e) => e.nombre)).toEqual([`Mi cuarto ${sufijo}`]); // al actualizarse no se lo vuelve a crear
      expect((await espaciosDe(request, B.obra.id, sufijo)).find((e) => e.nombre === nombre)!.area_m2).toBe('14.00'); // B sigue en su versión hasta que la actualicen
      await actualizar(request, B.obra.id);
      expect((await espaciosDe(request, B.obra.id, sufijo)).find((e) => e.nombre === nombre)!.area_m2).toBe('16.00');

      // …y puede cambiar de opinión y volver a heredarlo.
      await page.reload();
      await page.getByRole('tab', { name: /^Espacios/ }).click();
      await fila.getByRole('button', { name: `Heredar ${nombre}` }).click();
      await expect(fila).toHaveAttribute('data-estado', 'hereda');
    } finally {
      if (plantillaId) await solicitarApi(request, 'control', 'DELETE', `/espacios-base/${plantillaId}`);
    }
  });

  test('Costos lee la herencia sin poder cambiar nada', async ({ page, request }) => {
    const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase();
    const A = await prepararObra(request, 'EPC', sufijo);
    const nombre = `Baño ${sufijo}`;
    const base = await llamarApi<{ id: string }>(request, 'control', 'POST', `/prototipos/${A.prototipoId}/espacios`, { nombre, tipo: 'bano' });
    await publicar(request, A.prototipoId, `Con ${nombre}`);
    await actualizar(request, A.obra.id);
    try {
      const e = (await espaciosDe(request, A.obra.id, sufijo)).find((x) => x.nombre === nombre)!;
      await page.setViewportSize({ width: 1280, height: 1000 });
      await entrarComo(page, 'costos');
      await page.goto(`/cuantificador?obra=${A.obra.id}&plano=${A.plano.id}&actividad=${A.actividad.id}`);
      await page.getByRole('tab', { name: /^Espacios/ }).click();
      const panel = page.getByTestId('herencia-de-espacios');
      await expect(panel.locator(`[data-espacio="${nombre}"]`)).toContainText('Hereda del prototipo');
      await expect(panel).toContainText('Solo Control de obra lo decide.');
      await expect(panel.getByRole('button', { name: /Desvincular|Volver a heredar|No heredar|Heredar /i })).toHaveCount(0);
      for (const [metodo, ruta, cuerpo] of [
        ['POST', `/espacios/${e.id}/desvincular`, undefined],
        ['POST', `/espacios/${e.id}/volver-a-heredar`, { confirmar: true }],
        ['POST', `/espacios/${e.id}/no-heredar`, { confirmar: true }],
        ['PUT', `/espacios-base/${base.id}`, { nombre: 'X' }],
        ['DELETE', `/espacios-base/${base.id}`, undefined],
        ['POST', `/prototipos/${A.prototipoId}/versiones`, {}],
        ['POST', `/obras/${A.obra.id}/version-de-prototipo/actualizar`, {}],
      ] as const) {
        expect((await solicitarApi(request, 'costos', metodo, ruta, cuerpo)).status(), `${metodo} ${ruta}`).toBe(403);
      }
    } finally {
      await solicitarApi(request, 'control', 'DELETE', `/espacios-base/${base.id}`);
    }
  });
});
