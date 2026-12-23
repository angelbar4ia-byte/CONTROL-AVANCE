import { altoPropio, cajaEstable, crearArtefactoAutorizado, entrarComo, expect, llamarApi, medidasPropias, test } from '../infraestructura';

/**
 * D-661 · los castillos de la red salen del artefacto del muro, y solo se traza con un artefacto autorizado.
 *
 * Un muro de 9 m trazado en la red con un artefacto que pide un castillo por separación cada 3 m (un tipo ancho, distinto del de las reglas de la hoja) lleva SUS 4
 * castillos: del tipo del artefacto, no los 2 de la hoja. En la planta cada castillo dice su tipo; se elige uno con «Seleccionar», se arrastra (Esc lo suelta), se le cambia el tipo y se quita o se agrega otro (el panel del muro lo cuenta
 * y una recalculada no lo devuelve), y «Volver al artefacto» deja el muro como lo pide su artefacto. Un artefacto que Control de obra aún no valida aparece
 * tenue en el catálogo con lo que le falta y no se traza (la API lo rechaza con el mismo motivo). Se comprueba lo que guarda el servidor y lo que dice la pantalla.
 *
 * Rango de alto de castillo propio: 38.0 (`altoPropio(38)`), anotado en `infraestructura.ts`.
 */

interface Castillos {
  castillos: { id: string; elemento_ref: string; origen: string; suprimido: boolean; movido: boolean; tipo_a_mano: boolean; fuente: string; ancho_m: string; alto_m: string | null; distancia_m: string | null; x: number | null }[];
}

test.describe('Cuantificador · castillos del artefacto', () => {
  test.setTimeout(150_000);

  test('el muro lleva los castillos de su artefacto, se les cambia el tipo en la planta y se restauran; lo sin autorizar no se traza', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const { a, b } = medidasPropias();
    const el = (cuerpo: Record<string, unknown>) => llamarApi<{ id: string }>(request, 'control', 'POST', '/elementos-parametricos', cuerpo);
    // Un castillo angosto (el de las reglas de la hoja) y uno ancho (el del artefacto): sus largos y altos son propios de esta corrida (firma anti-duplicados).
    const angosto = `KH${sufijo}`.slice(0, 20);
    const ancho = `KB${sufijo}`.slice(0, 20);
    await el({ clave: angosto, nombre: `Castillo ${angosto}`, tipo: 'castillo', parametros: { largo: a, ancho: 0.15 + b, alto: Number(altoPropio(38).toFixed(6)) } });
    await el({ clave: ancho, nombre: `Castillo ${ancho}`, tipo: 'castillo', parametros: { largo: 0.3 + a / 10, ancho: 0.15 + b, alto: Number(altoPropio(38).toFixed(6)) } });

    const artefacto = await crearArtefactoAutorizado<{ id: string }>(request, {
      nombre: `Confinado ${ancho} cada 3 m`, tipo: 'confinado', material: 'tabique_rojo', ubicacion: 'interior',
      partes: [{ nombre: 'Cuerpo', desde_m: '0', hasta_m: '3', rol: 'cuerpo' }],
      elementos: [{ ref: ancho, regla: 'separacion', sep_m: '3' }],
    });
    const sinAutorizar = await llamarApi<{ id: string }>(request, 'control', 'POST', '/muro-plantillas', {
      nombre: `Sin autorizar ${sufijo}`, tipo: 'tabique', material: 'tabique_rojo', ubicacion: 'interior',
    });

    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `CDA-${sufijo}`.slice(0, 20),
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Castillos del artefacto', archivo_url: 'planos/castillos-del-artefacto.dwg' });
    const castillos = () => llamarApi<Castillos>(request, 'control', 'GET', `/planos/${plano.id}/castillos?version_plano=1`);
    const vivos = async () => (await castillos()).castillos.filter((c) => !c.suprimido);
    const tipos = async () => (await vivos()).map((c) => c.elemento_ref).sort();

    // Un artefacto sin validar ni clave no se traza: la API lo rechaza antes de escribir nada.
    const rechazo = await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, {
      version_plano: 1, desde: { x: 0, y: 5 }, hasta: { x: 4, y: 5 }, grosor_m: '0.15', enlaces: [], muro_plantilla_id: sinAutorizar.id,
    }).then(
      () => 'trazado',
      (err: Error) => err.message,
    );
    expect(rechazo).toContain('422');
    expect(rechazo).toContain('Falta que Control de obra');

    // El muro de 9 m con el artefacto: 4 castillos del tipo del artefacto (no los 2 de la hoja).
    const muro = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, {
      version_plano: 1, desde: { x: 0, y: 0 }, hasta: { x: 9, y: 0 }, grosor_m: '0.15', enlaces: [], muro_plantilla_id: artefacto.id,
    });
    expect(await tipos()).toEqual([ancho, ancho, ancho, ancho]);
    expect((await vivos()).every((c) => c.fuente === 'artefacto')).toBe(true);

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));

    // Con «Seleccionar» los castillos se ven a escala sobre su muro, cada uno con su tipo.
    const dibujados = page.locator('[data-castillo-id]');
    await expect(dibujados).toHaveCount(4);
    await expect(page.getByTestId('castillos-en-planta').getByText(ancho)).toHaveCount(4);
    // El borde de los rótulos del plano nunca es mayor que su letra (el dibujo está en metros: un borde de 3 unidades los tapaba).
    const bordes = await page.locator('[data-testid="castillos-en-planta"] text').evaluateAll((ts) =>
      ts.map((t) => ({ borde: parseFloat(getComputedStyle(t).strokeWidth), letra: parseFloat(getComputedStyle(t).fontSize) })),
    );
    expect(bordes.length).toBeGreaterThan(0);
    for (const b of bordes) expect(b.borde).toBeLessThanOrEqual(b.letra);
    const zona = (id: string) => page.locator(`[data-castillo-id="${id}"] .visor__castillo-zona`);
    const centro = async (id: string) => {
        const r = (await zona(id).boundingBox())!;
        return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
    };
    const enX = async (x: number) => (await vivos()).find((c) => Math.abs(Number((c as unknown as { x: number }).x) - x) < 0.05)!;
    const tercero = await enX(3);

    // Un clic sobre un castillo lo elige y el panel del muro dice sus castillos, una tablita por tipo (lo que sube cada uno) y las acciones.
    const c3 = await centro(tercero.id);
    await page.mouse.click(c3.x, c3.y);
    const panel = page.getByTestId('castillos-del-muro');
    await expect(panel.getByTestId('castillos-del-muro-resumen')).toHaveText('4 castillos: 4 del artefacto');
    const alto = Number((await castillos()).castillos[0]!.alto_m);
    await expect(panel.getByTestId('castillos-tabla').locator(`tr[data-tipo="${ancho}"]`)).toContainText(`4${(4 * alto).toFixed(2)}`);
    await expect(panel.getByTestId('castillo-acciones')).toBeVisible();
    // El título dice lo que pide el artefacto y cada castillo su distancia: los de las puntas «a 0.00 m» y «a 9.00 m».
    await expect(panel.getByTestId('castillos-titulo')).toHaveText('K-2 cada 3.00 m'.replace('K-2', ancho));
    const filas = panel.getByTestId('castillo-fila');
    await expect(filas.first()).toContainText('a 0.00 m');
    await expect(filas.last()).toContainText('a 9.00 m');
    await expect(panel.getByRole('button', { name: 'Agregar castillo' })).toBeVisible();
    await expect(panel.getByRole('button', { name: 'Volver al artefacto' })).toBeVisible();

    // Esc suelta el castillo donde estaba: arrastra un poco, lee las distancias y cancela.
    const c6 = await centro((await enX(6)).id);
    const metro = (c6.x - c3.x) / 3;
    await page.mouse.move(c3.x, c3.y);
    await page.mouse.down();
    await page.mouse.move(c3.x + metro * 0.3, c3.y, { steps: 4 });
    await expect(page.getByTestId('lectura-de-castillo')).toContainText('m al anterior');
    await page.keyboard.press('Escape');
    await page.mouse.up();
    await expect(page.getByTestId('lectura-de-castillo')).toHaveCount(0);
    expect((await vivos()).some((c) => c.movido)).toBe(false);

    // Se arrastra a lo largo del muro: queda «movido» y avisa, sin bloquear, que la separación pasa de la que pide el artefacto.
    await page.mouse.move(c3.x, c3.y);
    await page.mouse.down();
    await page.mouse.move(c3.x + metro * 0.6, c3.y, { steps: 6 });
    await page.mouse.up();
    await expect.poll(async () => (await vivos()).filter((c) => c.movido).length).toBe(1);
    await expect(panel.getByTestId('castillos-aviso-separacion')).toContainText(/Hay \d\.\d\d m entre dos castillos y el artefacto pide 3\.00\./);
    await expect(panel.getByTestId('castillos-del-muro-resumen')).toHaveText('4 castillos: 3 del artefacto, 1 cambiado');
    await expect(page.locator(`[data-castillo-id="${tercero.id}"]`)).toContainText('movido');

    // «Castillo a …» se escribe en el panel y se aplica con Enter.
    await panel.getByTestId('castillo-distancia').fill('3.30');
    await panel.getByTestId('castillo-distancia').press('Enter');
    await expect.poll(async () => Number((await vivos()).find((c) => c.id === tercero.id)?.distancia_m)).toBeCloseTo(3.3, 2);

    // Se le cambia el tipo: queda «Tipo cambiado» junto con «Movido».
    await panel.getByTestId('castillo-tipo').selectOption(angosto);
    await expect.poll(async () => (await tipos()).join()).toBe([angosto, ancho, ancho, ancho].sort().join());
    await expect(panel.getByTestId('castillo-origen').filter({ hasText: 'Movido · Tipo cambiado' })).toHaveCount(1);
    const cambiado = (await vivos()).find((c) => c.tipo_a_mano)!;
    expect(cambiado.elemento_ref).toBe(angosto);

    // Rehacer la red (otro tramo en la hoja) no devuelve el tipo cambiado a mano.
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, { version_plano: 1, desde: { x: 0, y: 8 }, hasta: { x: 2, y: 8 }, grosor_m: '0.15', enlaces: [] });
    expect((await vivos()).find((c) => c.id === cambiado.id)?.elemento_ref).toBe(angosto);

    // Se quita y se agrega otro a mano.
    await panel.getByTestId('castillo-quitar').click();
    await expect.poll(async () => (await vivos()).length).toBe(3 + 2);
    await panel.getByTestId('castillo-agregar').click();
    await expect.poll(async () => (await vivos()).filter((c) => c.origen === 'manual').length).toBe(1);

    // «Volver al artefacto» deja el muro como lo pide su artefacto, conserva el que se puso a mano y lo dice.
    await panel.getByTestId('castillos-volver-al-artefacto').click();
    await expect(panel.getByTestId('castillos-mensaje')).toHaveText('Volvieron los 4 del artefacto. Queda 1 puesto a mano.');
    await expect.poll(async () => (await vivos()).filter((c) => c.origen === 'regla' && c.fuente === 'artefacto').map((c) => c.elemento_ref).join()).toBe([ancho, ancho, ancho, ancho].join());
    expect((await vivos()).some((c) => c.tipo_a_mano || c.movido)).toBe(false);
    expect(muro.trazo_id).toBeTruthy();

    // El catálogo de artefactos (Presupuesto) atenúa el que falta autorizar, dice por qué y da el acceso para abrirlo.
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Presupuesto/ }).click();
    // Sin nada elegido y con otra herramienta que no sea «Trazar muro», el panel derecho de Presupuesto es el catálogo de artefactos.
    const lienzo = await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
    await page.mouse.click(lienzo.x + lienzo.width * 0.55, lienzo.y + lienzo.height * 0.85);
    await expect(page.getByTestId('castillos-del-muro')).toHaveCount(0);
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    const listado = page.getByTestId('listado-de-artefactos');
    const fila = listado.getByRole('row').filter({ hasText: `Sin autorizar ${sufijo}` });
    await expect(fila).toHaveAttribute('data-autorizado', 'false');
    await expect(fila.getByTestId('aviso-de-autorizacion')).toContainText('Falta que Control de obra lo valide y le ponga clave');
    await expect(fila.getByTestId('abrir-artefacto-sin-autorizar')).toBeVisible();
    await expect(fila.getByRole('button', { name: /no se puede trazar todavía/ })).toBeDisabled();
    await expect(listado.getByRole('row').filter({ hasText: `Confinado ${ancho}` })).toHaveAttribute('data-autorizado', 'true');
  });
});
