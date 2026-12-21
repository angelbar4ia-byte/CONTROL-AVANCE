import { entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * Solicitud de cambio · ampliación de construcción (S5, D-660).
 *
 *  1. El **residente** pide en la solicitud una línea «Ampliación»: un nivel nuevo de la misma
 *     obra, con su nombre, sus m² estimados y la causa «petición nueva del cliente».
 *  2. Pedir no cambia la obra. Control de obra la ve con la **cotización de referencia** al precio
 *     por m² pactado de la obra (solo referencia, no se cobra).
 *  3. Al **autorizar** se crea el nivel en el árbol de la obra, sin tocar `cant_base`, y aparece
 *     «Ir a cuantificar» que abre el Cuantificador de la obra con el nivel nuevo como pestaña.
 *  4. Una etapa nueva se pide por API sobre un nivel; **rechazarla no crea nada**; autorizar dos
 *     veces no duplica.
 *
 * Es una obra nueva por corrida.
 */

test.describe('Solicitud de cambio · ampliación de construcción', () => {
  test.setTimeout(150_000);

  test('autorizar crea el nivel nuevo y lleva a cuantificar; rechazar no crea nada', async ({ browser, request }) => {
    const clave = `AMP-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
      clave,
    });
    type Actividad = { id: string; cant_base: string };
    const actividades = () => llamarApi<Actividad[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const bases = (await actividades()).map((a) => `${a.id}:${a.cant_base}`).sort();
    const niveles = () =>
      llamarApi<{ niveles: { id: string }[] }>(request, 'control', 'GET', `/obras/${obra.id}/niveles`).then((r) => r.niveles);
    const antes = (await niveles()).length;

    // Control de obra pacta el precio por m² de esta obra (la referencia de la cotización).
    await llamarApi(request, 'control', 'PUT', `/obras/${obra.id}/precio-m2`, {
      precio_m2: '15000',
      nota: 'Pactado con el cliente',
    });

    // --- 1. El residente pide el nivel nuevo desde la pantalla ------------------------
    const residente = await (await browser.newContext()).newPage();
    await entrarComo(residente, 'residente');
    await residente.goto('/solicitudes-cambio');
    await residente.getByRole('button', { name: 'Nueva solicitud' }).click();
    const captura = residente.getByRole('dialog', { name: 'Nueva solicitud de cambio' });
    await captura.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
    await captura.getByLabel('Por qué hace falta').fill('El cliente quiere ampliar la casa');
    await captura.getByLabel('Causa (opcional)').selectOption('peticion_nueva_del_cliente');
    const linea1 = captura.getByRole('group', { name: 'Línea 1' });
    await linea1.getByLabel(/Línea 1: qué se pide/).selectOption('ampliacion');
    const enviar = captura.getByRole('button', { name: 'Enviar a Control de obra' });
    await expect(enviar).toBeDisabled();
    await linea1.getByLabel('Nombre del nivel nuevo').fill('Planta alta de la ampliación');
    await linea1.getByLabel('m² estimados').fill('40');
    await linea1.getByLabel('Por qué esta línea').fill('Petición del cliente');
    await expect(enviar).toBeEnabled();
    await enviar.click();
    await expect(residente.getByRole('status').first()).toContainText('Solicitud enviada');

    // --- 2. Pedir no cambia la obra; Control ve la cotización de referencia -------------
    expect((await niveles()).length).toBe(antes);
    const control = await (await browser.newContext()).newPage();
    await entrarComo(control, 'control');
    await control.goto('/solicitudes-cambio');
    const fila = control.getByRole('row', { name: new RegExp(`${clave}.*El cliente quiere ampliar`) });
    await fila.getByRole('button', { name: /^Líneas de/ }).click();
    const detalle = control.getByTestId('linea-de-solicitud');
    await expect(detalle).toHaveCount(1);
    await expect(detalle.getByTestId('cotizacion-de-referencia')).toContainText('600,000');
    await expect(detalle.getByTestId('cotizacion-de-referencia')).toContainText('no se cobra');

    // --- 3. Autoriza: se crea el nivel y aparece «Ir a cuantificar» ---------------------
    await fila.getByRole('button', { name: 'Autorizar' }).click();
    const dialogo = control.getByRole('dialog', { name: 'Autorizar solicitud de cambio' });
    await dialogo.getByLabel('Impacto').fill('Obra adicional pagada por el cliente');
    await dialogo.getByLabel('Orden de cambio').fill('OC-E2E-AMP-1');
    await dialogo.getByRole('button', { name: /^Autorizar/ }).click();
    await expect(control.getByRole('status').first()).toContainText('autorizada');

    const despues = await niveles();
    expect(despues.length).toBe(antes + 1);
    expect((await actividades()).map((a) => `${a.id}:${a.cant_base}`).sort()).toEqual(bases); // cant_base intacta

    await control.getByRole('tab', { name: 'Autorizadas' }).click();
    const autorizada = control.getByRole('row', { name: new RegExp(`${clave}.*El cliente quiere ampliar`) });
    const creada = control.getByTestId('linea-de-solicitud');
    await expect(autorizada).toBeVisible();
    // La fila que Control abrió antes sigue abierta al cambiar de pestaña: solo se abre si no lo está.
    if ((await creada.count()) === 0) await autorizada.getByRole('button', { name: /^Líneas de/ }).click();
    await expect(creada.getByTestId('ampliacion-creada')).toContainText('Nivel creado');
    await creada.getByTestId('ir-a-cuantificar').click();
    await expect(control).toHaveURL(new RegExp(`/cuantificador\\?obra=${obra.id}`));

    // --- 4. Etapa: rechazar no crea nada; autorizar dos veces no duplica -----------------
    const catalogo = await llamarApi<{ niveles: { id: string }[] }>(
      request, 'control', 'GET', '/solicitudes-cambio/catalogo',
    );
    const nivelCatalogo = catalogo.niveles[0]!.id;
    const pedir = async (nombre: string) => {
      const r = await solicitarApi(request, 'residente', 'POST', `/obras/${obra.id}/solicitudes-cambio`, {
        motivo: `Etapa ${nombre}`,
        causa_propuesta: 'mejora_de_proyecto',
        lineas: [
          {
            tipo: 'ampliacion',
            ampliacion_tipo: 'etapa',
            ampliacion_nivel_id: nivelCatalogo,
            descripcion: nombre,
            cantidad: '12',
            justificacion: 'Cochera',
          },
        ],
      });
      expect(r.status()).toBe(201);
      return (await r.json()).id as string;
    };
    const etapas = async () =>
      (await llamarApi<{ etapa_creada_id: string | null }[]>(
        request, 'control', 'GET', `/solicitudes-cambio/${solicitudRechazada}/lineas`,
      ));
    const solicitudRechazada = await pedir('Cochera rechazada');
    const rechazo = await solicitarApi(request, 'control', 'POST', `/solicitudes-cambio/${solicitudRechazada}/resolver`, {
      autorizada: false,
      nota: 'No procede',
    });
    expect(rechazo.ok()).toBe(true);
    expect((await etapas()).every((l) => l.etapa_creada_id === null)).toBe(true);

    const solicitudBuena = await pedir('Cochera aprobada');
    const cuerpo = {
      autorizada: true,
      causa: 'mejora_de_proyecto',
      impacto: 'Etapa nueva',
      orden_cambio: 'OC-E2E-AMP-2',
    };
    const primera = await solicitarApi(request, 'control', 'POST', `/solicitudes-cambio/${solicitudBuena}/resolver`, cuerpo);
    expect(primera.ok()).toBe(true);
    expect((await primera.json()).etapas_creadas).toBe(1);
    const segunda = await solicitarApi(request, 'control', 'POST', `/solicitudes-cambio/${solicitudBuena}/resolver`, cuerpo);
    expect(segunda.status()).toBe(404);
    const lineas = await llamarApi<{ etapa_creada_id: string | null }[]>(
      request, 'control', 'GET', `/solicitudes-cambio/${solicitudBuena}/lineas`,
    );
    expect(lineas.filter((l) => l.etapa_creada_id !== null)).toHaveLength(1);
    expect((await niveles()).length).toBe(antes + 1); // la etapa no agrega niveles
  });
});
