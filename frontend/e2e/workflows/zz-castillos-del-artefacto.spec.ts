import { altoPropio, cajaEstable, crearArtefactoAutorizado, entrarComo, expect, llamarApi, medidasPropias, test } from '../infraestructura';

/**
 * D-661 · los castillos de la red salen del artefacto del muro, y solo se traza con un artefacto autorizado.
 *
 * Un muro de 9 m trazado en la red con un artefacto que pide un castillo por separación cada 3 m (un tipo ancho, distinto del de las reglas de la hoja) lleva SUS 4
 * castillos: del tipo del artefacto, no los 2 de la hoja. En la planta cada castillo dice su tipo; se elige uno, se le cambia el tipo a mano (el panel del muro lo cuenta
 * y una recalculada no lo devuelve), y «Restaurar los del artefacto» deja el muro como lo pide su artefacto. Un artefacto que Control de obra aún no valida aparece
 * tenue en el catálogo con lo que le falta y no se traza (la API lo rechaza con el mismo motivo). Se comprueba lo que guarda el servidor y lo que dice la pantalla.
 *
 * Rango de alto de castillo propio: 38.0 (`altoPropio(38)`), anotado en `infraestructura.ts`.
 */

interface Castillos {
  castillos: { id: string; elemento_ref: string; origen: string; suprimido: boolean; movido: boolean; tipo_a_mano: boolean; fuente: string; ancho_m: string }[];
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
    await barra.getByRole('button', { name: 'Trazar muro', exact: true }).click();
    await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));

    // El panel resume el muro y la planta rotula el tipo de cada castillo sin abrir nada.
    const panel = page.getByTestId('castillos-de-la-red');
    await expect(panel.getByTestId('castillos-resumen')).toHaveText('4 castillos: 4 del artefacto');
    await expect(page.getByTestId('etiquetas').getByText(ancho)).toHaveCount(4);
    for (const fila of await panel.getByTestId('castillo-origen').allTextContents()) expect(fila).toBe('Del artefacto');

    // Un clic sobre un castillo en la planta lo elige (modo «Castillo»): sus acciones salen en el panel.
    await page.getByTestId('trazar-muro-castillo').click();
    // Un rótulo que se vea (los de las orillas pueden quedar bajo las paletas flotantes): aquel cuyo centro cae sobre el propio plano.
    const rotulo = await page.getByTestId('etiquetas').locator('text').evaluateAll((ts) => {
      for (const t of ts) {
        const r = t.getBoundingClientRect();
        const arriba = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
        if (arriba !== null && (arriba === t || arriba.closest('svg') === t.closest('svg'))) return { x: r.x, y: r.y, width: r.width, height: r.height };
      }
      return null;
    });
    expect(rotulo).not.toBeNull();
    await page.mouse.click(rotulo!.x + rotulo!.width / 2, rotulo!.y + rotulo!.height / 2);
    await expect(panel.getByTestId('castillo-acciones')).toBeVisible();
    await page.getByTestId('trazar-muro-castillo').click(); // vuelve a «Trazar muro»

    // Se elige un castillo, se le cambia el tipo: queda «Tipo cambiado» y el resumen lo cuenta.
    const primera = panel.getByTestId('castillo-fila').filter({ has: page.getByTestId('castillo-acciones') });
    await primera.getByTestId('castillo-tipo').selectOption(angosto);
    await expect.poll(async () => (await tipos()).join()).toBe([angosto, ancho, ancho, ancho].sort().join());
    await expect(panel.getByTestId('castillos-resumen')).toHaveText('4 castillos: 3 del artefacto, 1 cambiado');
    await expect(panel.getByTestId('castillo-origen').filter({ hasText: 'Tipo cambiado' })).toHaveCount(1);
    const cambiado = (await vivos()).find((c) => c.tipo_a_mano)!;
    expect(cambiado.elemento_ref).toBe(angosto);

    // Rehacer la red (otro tramo en la hoja) no devuelve el tipo cambiado a mano.
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, { version_plano: 1, desde: { x: 0, y: 8 }, hasta: { x: 2, y: 8 }, grosor_m: '0.15', enlaces: [] });
    expect((await vivos()).find((c) => c.id === cambiado.id)?.elemento_ref).toBe(angosto);

    // «Restaurar los del artefacto» deja el muro como lo pide su artefacto.
    await panel.getByTestId('castillos-restaurar-del-muro').click();
    await expect.poll(async () => (await vivos()).filter((c) => c.origen === 'regla' && c.fuente === 'artefacto').map((c) => c.elemento_ref).join()).toBe([ancho, ancho, ancho, ancho].join());
    expect((await vivos()).some((c) => c.tipo_a_mano)).toBe(false);
    expect(muro.trazo_id).toBeTruthy();

    // El catálogo de artefactos (Presupuesto) atenúa el que falta autorizar, dice por qué y da el acceso para abrirlo.
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Presupuesto/ }).click();
    // Con otra herramienta que no sea «Trazar muro», el panel derecho de Presupuesto es el catálogo de artefactos.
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
