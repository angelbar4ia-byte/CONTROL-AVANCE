import { entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * Precio por m² de la obra (S5, D-535): la pantalla donde Control de obra y Costos lo ven y lo cambian.
 *
 *  1. Una obra sin precio pactado cotiza con el de la organización o el de lista, y la pantalla lo dice.
 *  2. Control de obra lo **fija** (no acepta cero ni texto), ve de dónde sale, quién lo fijó y la
 *     cotización de ejemplo para N m²; lo **cambia**; Costos lo **quita** y la obra vuelve al de la organización.
 *  3. Desde la solicitud de ampliación de una obra sin precio pactado hay un enlace a la pantalla.
 *  4. El residente no tiene la pantalla en su menú y el servidor le niega fijarlo (lo lee, no lo cambia).
 *
 * Es una obra nueva por corrida: no comparte precio con ninguna otra.
 */

test.describe('Precio por m² de la obra', () => {
  test.setTimeout(150_000);

  test('Control lo fija y lo cambia, Costos lo quita, y la solicitud de ampliación enlaza a la pantalla', async ({ browser, request }) => {
    const clave = `PM2-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
      clave,
    });

    // --- 1. Sin pactado: la pantalla dice de dónde sale el precio ------------------------
    const control = await (await browser.newContext()).newPage();
    await entrarComo(control, 'control');
    await control.goto('/solicitudes-cambio');
    await control.getByRole('link', { name: 'Precio por m²' }).click();
    await expect(control).toHaveURL(/\/precio-m2/);
    await control.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
    const origen = control.getByTestId('origen-precio-m2');
    await expect(origen).toBeVisible();
    await expect(origen).not.toHaveText('Pactado de la obra');
    await expect(control.getByRole('button', { name: 'Quitar el pactado' })).toHaveCount(0);

    // --- 2. Fijar: valida, guarda y muestra quién y el efecto -----------------------------
    const campo = control.getByLabel('Precio por m² con IVA (MXN)');
    const fijar = control.getByRole('button', { name: 'Fijar precio' });
    await expect(fijar).toBeDisabled();
    await campo.fill('0');
    await expect(control.getByRole('alert')).toContainText('mayor que cero');
    await expect(fijar).toBeDisabled();
    await campo.fill('abc');
    await expect(fijar).toBeDisabled();
    await campo.fill('$15,000');
    await expect(control.getByTestId('vista-del-cambio')).toContainText('$15,000.00');
    await control.getByLabel(/^Nota \(opcional\)/).fill('Pactado con el cliente en la firma');
    await fijar.click();
    await expect(control.getByTestId('aviso-precio-m2')).toContainText('guardado');
    await expect(control.getByTestId('precio-m2-vigente')).toContainText('15,000.00');
    await expect(origen).toHaveText('Pactado de la obra');
    await expect(control.getByTestId('quien-y-cuando')).toContainText('Lo fijaste tú');
    await expect(control.getByTestId('quien-y-cuando')).toContainText('Pactado con el cliente en la firma');
    await expect(control.getByTestId('cotizacion-de-ejemplo')).toContainText('600,000.00'); // 40 m² por omisión
    await control.getByLabel('m² de ejemplo').fill('12.5');
    await expect(control.getByTestId('cotizacion-de-ejemplo')).toContainText('187,500.00');
    const guardado = await llamarApi<{ precio_m2: string; origen: string }>(request, 'control', 'GET', `/obras/${obra.id}/precio-m2`);
    expect(Number(guardado.precio_m2)).toBe(15000);
    expect(guardado.origen).toBe('pactado');

    // Cambiarlo
    await control.getByLabel('Precio por m² con IVA (MXN)').fill('16500.50');
    await control.getByRole('button', { name: 'Cambiar precio' }).click();
    await expect(control.getByTestId('precio-m2-vigente')).toContainText('16,500.50');

    // --- Costos también lo ve y lo quita: la obra vuelve al de la organización ------------
    const costos = await (await browser.newContext()).newPage();
    await entrarComo(costos, 'costos');
    await costos.goto(`/precio-m2?obra=${obra.id}`);
    await expect(costos.getByTestId('precio-m2-vigente')).toContainText('16,500.50');
    await expect(costos.getByTestId('quien-y-cuando')).toContainText('Lo fijó otra persona de Control o Costos');
    await costos.getByRole('button', { name: 'Quitar el pactado' }).click();
    await expect(costos.getByTestId('aviso-precio-m2')).toContainText('Se quitó');
    await expect(costos.getByTestId('origen-precio-m2')).not.toHaveText('Pactado de la obra');
    const quitado = await llamarApi<{ origen: string }>(request, 'control', 'GET', `/obras/${obra.id}/precio-m2`);
    expect(quitado.origen).not.toBe('pactado');

    // --- 3. La solicitud de ampliación enlaza a la pantalla cuando no hay pactado -----------
    const pedida = await solicitarApi(request, 'residente', 'POST', `/obras/${obra.id}/solicitudes-cambio`, {
      motivo: `Ampliar ${clave}`,
      causa_propuesta: 'peticion_nueva_del_cliente',
      lineas: [
        { tipo: 'ampliacion', ampliacion_tipo: 'nivel', descripcion: 'Planta alta', cantidad: '30', justificacion: 'Petición del cliente' },
      ],
    });
    expect(pedida.status()).toBe(201);
    await control.goto('/solicitudes-cambio');
    const fila = control.getByRole('row', { name: new RegExp(`${clave}.*Ampliar`) });
    await fila.getByRole('button', { name: /^Líneas de/ }).click();
    await expect(control.getByTestId('sin-precio-pactado')).toContainText('no tiene precio por m² pactado');
    await control.getByTestId('ir-al-precio-m2').click();
    await expect(control).toHaveURL(new RegExp(`/precio-m2\\?obra=${obra.id}`));
    await expect(control.getByTestId('precio-m2-vigente')).toBeVisible();

    // Con precio pactado el enlace desaparece
    await llamarApi(request, 'control', 'PUT', `/obras/${obra.id}/precio-m2`, { precio_m2: '15000' });
    await control.goto('/solicitudes-cambio');
    await control.getByRole('row', { name: new RegExp(`${clave}.*Ampliar`) }).getByRole('button', { name: /^Líneas de/ }).click();
    await expect(control.getByTestId('detalle-de-ampliacion')).toBeVisible();
    await expect(control.getByTestId('sin-precio-pactado')).toHaveCount(0);

    // --- 4. El residente no la tiene en el menú y el servidor no le deja fijarlo ------------
    const residente = await (await browser.newContext()).newPage();
    await entrarComo(residente, 'residente');
    await residente.goto('/solicitudes-cambio');
    await expect(residente.getByRole('link', { name: 'Precio por m²' })).toHaveCount(0);
    expect((await solicitarApi(request, 'residente', 'GET', `/obras/${obra.id}/precio-m2`)).status()).toBe(200);
    expect(
      (await solicitarApi(request, 'residente', 'PUT', `/obras/${obra.id}/precio-m2`, { precio_m2: '1' })).status(),
    ).toBe(403);
  });
});
