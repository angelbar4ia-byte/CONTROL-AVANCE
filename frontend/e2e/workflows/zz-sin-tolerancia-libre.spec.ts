import { entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * Sin tolerancia libre (fase S3, D-660): toda diferencia con el proyecto pasa por
 * una solicitud de cambio.
 *
 *  1. Antes el residente podía programar hasta 120 % de la base sin pedir nada.
 *     Ahora **programar por encima del proyecto falla**, y el mensaje —en la
 *     pantalla y en la API— lo manda a «Solicitud de cambio».
 *  2. Pide la cantidad con una solicitud; **Control la autoriza** (sube
 *     `cant_autorizada`, `cant_base` no se toca).
 *  3. Con la solicitud autorizada, **sí** puede programar hasta lo autorizado, y no
 *     un punto más.
 *
 * Es una obra nueva por corrida: no consume obras de la semilla.
 */

test.describe('Sin tolerancia libre · programar sobre el proyecto exige solicitud', () => {
  test.setTimeout(120_000);

  test('sobre el techo falla y remite a la solicitud; con solicitud autorizada sí', async ({ browser, request }) => {
    const clave = `TOL-${Date.now().toString(36).toUpperCase()}`;

    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
      clave,
    });
    type Actividad = {
      id: string;
      concepto_clave: string | null;
      cant_base: string;
      cant_programada: string;
      cant_autorizada: string | null;
      tolerancia_pct: string;
    };
    const actividades = () => llamarApi<Actividad[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const excavacion = (await actividades()).find((a) => a.concepto_clave === 'E2E-EXC')!;
    expect(Number(excavacion.cant_base)).toBe(100);
    expect(Number(excavacion.cant_programada)).toBe(100);
    // La tolerancia libre está retirada: la obra nace sin margen.
    expect(Number(excavacion.tolerancia_pct)).toBe(0);

    // --- 1. Programar por encima del proyecto falla y remite a la solicitud ----
    const intento = await solicitarApi(request, 'residente', 'PATCH', `/actividades/${excavacion.id}/avance`, {
      cant_ejecutada: '0',
      cant_programada: '101',
    });
    expect(intento.status()).toBe(422);
    expect(await intento.text()).toContain('Solicitud de cambio');
    // Ni siquiera el 20 % de antes cabe.
    const veinte = await solicitarApi(request, 'residente', 'PATCH', `/actividades/${excavacion.id}/avance`, {
      cant_ejecutada: '0',
      cant_programada: '120',
    });
    expect(veinte.status()).toBe(422);

    // En la pantalla: el aviso lleva a «Solicitud de cambio» y no deja guardar.
    const residente = await (await browser.newContext()).newPage();
    await entrarComo(residente, 'residente');
    await residente.goto('/avances');
    await residente.getByLabel('Obra').selectOption({ label: clave });
    await residente.getByRole('tab', { name: /^Todas/ }).click();
    const fila = residente.getByRole('row', { name: /^E2E-EXC Excavación de cepas/ });
    await fila.getByRole('button', { name: 'Capturar' }).click();
    const captura = residente.getByRole('dialog');
    await captura.getByRole('spinbutton', { name: 'Programada' }).fill('101');
    await expect(captura.getByRole('status').first()).toContainText('pasa de lo autorizado');
    await expect(captura.getByRole('link', { name: 'Solicitud de cambio' })).toBeVisible();
    await expect(captura.getByRole('button', { name: 'Guardar avance' })).toBeDisabled();
    // Dentro del proyecto sí se puede.
    await captura.getByRole('spinbutton', { name: 'Programada' }).fill('100');
    await expect(captura.getByRole('button', { name: 'Guardar avance' })).toBeEnabled();
    await captura.getByRole('button', { name: 'Cancelar' }).click();

    // --- 2. Pide la cantidad con una solicitud y Control la autoriza ----------
    const pedida = await solicitarApi(request, 'residente', 'POST', `/obras/${obra.id}/solicitudes-cambio`, {
      motivo: 'Falta el eje 3',
      causa_propuesta: 'omision_de_proyecto',
      lineas: [{ tipo: 'extra_catalogo', actividad_id: excavacion.id, cantidad: '130', justificacion: 'Falta el eje 3' }],
    });
    expect(pedida.status()).toBe(201);
    const solicitudId = (await pedida.json()).id as string;
    // Pedirla no cambia nada: sigue sin poder programar de más.
    expect(
      (
        await solicitarApi(request, 'residente', 'PATCH', `/actividades/${excavacion.id}/avance`, {
          cant_ejecutada: '0',
          cant_programada: '120',
        })
      ).status(),
    ).toBe(422);

    const resuelta = await solicitarApi(request, 'control', 'POST', `/solicitudes-cambio/${solicitudId}/resolver`, {
      autorizada: true,
      causa: 'omision_de_proyecto',
      impacto: 'Sube el costo final; lo paga la empresa',
      orden_cambio: 'OC-E2E-TOL-1',
    });
    expect(resuelta.ok(), await resuelta.text()).toBeTruthy();
    const autorizada = (await actividades()).find((a) => a.id === excavacion.id)!;
    expect(Number(autorizada.cant_base)).toBe(100); // la base nunca se toca
    expect(Number(autorizada.cant_autorizada)).toBe(130);

    // --- 3. Con la solicitud autorizada sí; hasta lo autorizado y no más -------
    await residente.reload();
    await residente.getByLabel('Obra').selectOption({ label: clave });
    await residente.getByRole('tab', { name: /^Todas/ }).click();
    await residente.getByRole('row', { name: /^E2E-EXC Excavación de cepas/ }).getByRole('button', { name: 'Capturar' }).click();
    const captura2 = residente.getByRole('dialog');
    await captura2.getByRole('spinbutton', { name: 'Programada' }).fill('131');
    await expect(captura2.getByRole('button', { name: 'Guardar avance' })).toBeDisabled();
    await captura2.getByRole('spinbutton', { name: 'Programada' }).fill('125');
    await expect(captura2.getByRole('button', { name: 'Guardar avance' })).toBeEnabled();
    await captura2.getByRole('button', { name: 'Guardar avance' }).click();
    await expect(captura2).toBeHidden();

    const final = (await actividades()).find((a) => a.id === excavacion.id)!;
    expect(Number(final.cant_programada)).toBe(125);
    expect(Number(final.cant_base)).toBe(100);
    const sobreElTecho = await solicitarApi(request, 'residente', 'PATCH', `/actividades/${excavacion.id}/avance`, {
      cant_ejecutada: '0',
      cant_programada: '131',
    });
    expect(sobreElTecho.status()).toBe(422);
  });
});
