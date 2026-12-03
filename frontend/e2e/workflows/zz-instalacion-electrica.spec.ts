import type { Locator } from '@playwright/test';

import { entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, solicitarApi, test } from '../infraestructura';

/**
 * La instalación eléctrica (SAL-ELE, REC-DUC, REC-CAB): la salida (un punto del plano: contacto, apagador, luminaria…) toma del catálogo vigente su salida con ducto, su ranura en muro,
 * su cableado y su placa o luminaria; el recorrido de ducto (una línea con tipo y diámetro) y el de cableado (una línea con calibre) solo cuentan el exceso sobre lo que ya trae cada
 * salida conectada.
 *
 *  1. La biblioteca trae Instalación eléctrica; la tarjeta de la salida calcula con sus cuatro partes; la del recorrido muestra la resta y el exceso del cuarto tipo (apagador + 2
 *     contactos + 1 spot: 15 m de ducto y 30 m de cable cal. 14 ya incluidos; con 12 m medidos de poliducto conectado al apagador y a un contacto: 12 − 8 = 4 ml; cableado de 15 m × 2
 *     conductores − 16 m = 14 ml). Costos propone los conceptos nuevos (EJ-890…898) y no puede autorizarlos.
 *  2. En la zona: el recorrido de 12 m conectado al apagador y a un contacto da 4 ml; se cambia el tipo de ducto, el diámetro y la subida, se desconecta una salida (su ducto vuelve al
 *     exceso), el cableado se conecta a las mismas salidas, un trazo no mide dos instalaciones y una salida no alimenta dos recorridos de la misma familia; se asigna a un espacio (el concepto
 *     propuesto no cuenta en ninguna partida) y se quita.
 *  3. Costos lee la instalación sin poder editarla.
 *
 * Las instalaciones se crean por la API (el punto y la línea del plano se eligen en el visor, que otros specs ya cubren); el spec no crea castillos: el rango 27.0 de `altoPropio` queda
 * reservado para él por si lo hiciera (infraestructura.ts).
 */

/** Abre el panel de la zona; si la zona se vuelve a pintar justo después del clic (carga alta) y lo cierra, lo vuelve a abrir. */
async function abrirPanel(zonaEl: Locator, nombre: string) {
  const boton = zonaEl.getByRole('button', { name: `Instalación eléctrica de ${nombre}` });
  const cuerpo = zonaEl.getByTestId('cuerpo-de-las-instalaciones-electricas');
  await expect(async () => {
    if ((await boton.getAttribute('aria-expanded')) !== 'true') await boton.click();
    await expect(cuerpo).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 30_000 });
}

const ROLES_E = ['control', 'costos'] as const;

async function prepararInstalacion(request: Parameters<typeof llamarApi>[0], prefijo: string) {
  const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase(); // único aun con varias repeticiones en el mismo milisegundo
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `${prefijo}-${sufijo}`,
  });
  const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Instalación eléctrica', archivo_url: 'planos/electrica.dwg' });
  const nombre = `Cuarto ${sufijo}`;
  const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre, altura_libre_m: '0.50', espesor_m: '0.14' });
  const trazo = async (wkt: string) =>
    (await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] })).trazo_id;
  const apagador = await trazo('POINT(1 1)');
  const contacto1 = await trazo('POINT(2 1)');
  const contacto2 = await trazo('POINT(3 1)');
  const spot = await trazo('POINT(4 1)');
  const linea = await trazo('LINESTRING(0 2, 12 2)'); // 12 unidades de plano = 12 m con la escala sin calibrar
  const otra = await trazo('LINESTRING(0 5, 6 5)');
  const lineaCable = await trazo('LINESTRING(0 7, 15 7)'); // 15 m
  const url = `/zonas-de-losa/${zona.id}/instalaciones-electricas`;
  const salida = (trazo_id: string, aparato: string) => llamarApi<{ id: string }>(request, 'control', 'POST', url, { elemento_clave: 'SAL-ELE', trazo_id, aparato });
  const s1 = await salida(apagador, 'apagador');
  const s2 = await salida(contacto1, 'contacto');
  const s3 = await salida(contacto2, 'contacto');
  const s4 = await salida(spot, 'spot_plafon');
  return { obra, actividad: actividad!, plano, zona, nombre, linea, otra, lineaCable, url, salidas: [s1.id, s2.id, s3.id, s4.id] };
}

type Instalacion = {
  id: string; elemento_clave: string; tipo_de_ducto: string | null; diametro: string | null; calibre: string | null; subida_m: number; espacio_id: string | null; salidas_conectadas: string[];
};

test.describe('Cuantificador · instalación eléctrica', () => {
  test.skip(!hayRoles(...ROLES_E), motivoSinRoles(...ROLES_E));
  test.setTimeout(240_000);

  test('la biblioteca trae la salida y los recorridos; el recorrido resta lo que traen las salidas y Costos propone los conceptos', async ({ page, request }) => {
    const { obra, plano } = await prepararInstalacion(request, 'EB');
    await page.setViewportSize({ width: 1400, height: 1100 });
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca.getByRole('button', { name: 'Expandir todo' }).click();
    await expect(biblioteca.getByRole('button', { name: /Instalación eléctrica/ })).toBeVisible();

    // La salida: los cuatro conceptos del catálogo vigente del contacto, cada uno en su etapa; la lista de anomalías del catálogo es visible.
    await biblioteca.getByRole('button', { name: /^SAL-ELE\b/ }).click();
    const area = page.getByRole('region', { name: 'Elementos', exact: true });
    const salida = area.getByRole('article', { name: /SAL-ELE/ });
    await expect(salida.getByTestId('salida-ducto')).toContainText('Ya incluye 4.00 m de ducto y 21.00 m de conductor');
    await expect(salida.locator('[data-conceptos-de-la-instalacion] [data-concepto]')).toHaveCount(4);
    await expect(salida.locator('[data-concepto="IEC-01011"]')).toContainText('Salida con ducto (losa)');
    await expect(salida.locator('[data-concepto="IEC-02010"]')).toContainText('Ranura y conexión en muro');
    await expect(salida.locator('[data-concepto="IEC-10040"]')).toContainText('Cableado');
    await expect(salida.locator('[data-concepto="IEC-11040"]')).toContainText('Placa, tapa o luminaria');
    await salida.getByLabel('Cableado', { exact: true }).uncheck();
    await expect(salida.locator('[data-concepto="IEC-10040"]')).toHaveCount(0);
    await salida.getByLabel('Aparato de la salida eléctrica').selectOption('spot_plafon');
    await expect(salida.locator('[data-concepto="IEC-01260"]')).toBeVisible();
    await expect(salida.locator('[data-concepto="IEC-20040"]')).toBeVisible();
    await expect(salida.locator('[data-concepto="IEC-02010"]')).toHaveCount(0);
    await expect(salida.getByLabel('Ranura y conexión en muro')).toBeDisabled();
    await expect(salida.getByLabel('Anomalías del catálogo')).toContainText('IEC-02020');

    // El recorrido de ducto del cuarto tipo: 12 m medidos − (4 + 4) m del apagador y un contacto = 4 ml de poliducto 1/2 (EJ-890).
    await biblioteca.getByRole('button', { name: /^REC-DUC\b/ }).click();
    const ducto = area.getByRole('article', { name: /REC-DUC/ });
    await ducto.getByLabel('Largo del recorrido en metros').fill('12');
    for (const aparato of ['apagador', 'contacto']) {
      await ducto.getByLabel('Aparato de la salida que alimenta').selectOption(aparato);
      await ducto.getByRole('button', { name: 'Agregar una salida que alimenta' }).click();
    }
    await expect(ducto.getByTestId('recorrido-resta')).toContainText('8.00 m (apagador 4.00 m + contacto 4.00 m)');
    await expect(ducto.getByTestId('recorrido-exceso')).toContainText('exceso 4.00 ml');
    await expect(ducto.locator('[data-concepto="EJ-890"]')).toContainText('4.00 ml');
    // Con las cuatro salidas ya trae 15 m: el recorrido de 12 m no suma.
    for (const aparato of ['contacto', 'spot_plafon']) {
      await ducto.getByLabel('Aparato de la salida que alimenta').selectOption(aparato);
      await ducto.getByRole('button', { name: 'Agregar una salida que alimenta' }).click();
    }
    await expect(ducto.getByTestId('recorrido-exceso')).toContainText('exceso 0.00 ml');
    await expect(ducto.getByTestId('recorrido-exceso')).toContainText('no suma');
    await ducto.getByLabel('Tipo de ducto del recorrido').selectOption('poliflex');
    await ducto.getByLabel('Diámetro del recorrido').selectOption('1');
    await expect(ducto.locator('[data-concepto="EJ-894"]')).toBeVisible();
    await expect(ducto.getByTestId('instalacion-mano-de-obra')).toContainText('no calcula mano de obra');

    // El cableado: 15 m × 2 conductores = 30 m cal. 14; el apagador (12) y el spot (4) ya traen 16 → 14 ml (EJ-895).
    await biblioteca.getByRole('button', { name: /^REC-CAB\b/ }).click();
    const cable = area.getByRole('article', { name: /REC-CAB/ });
    await cable.getByLabel('Largo del recorrido en metros').fill('15');
    for (const aparato of ['apagador', 'spot_plafon']) {
      await cable.getByLabel('Aparato de la salida que alimenta').selectOption(aparato);
      await cable.getByRole('button', { name: 'Agregar una salida que alimenta' }).click();
    }
    await expect(cable.getByTestId('recorrido-medido')).toContainText('Medido 30.00 m de conductor');
    await expect(cable.getByTestId('recorrido-resta')).toContainText('16.00 m (apagador 12.00 m + spot_plafon 4.00 m)');
    await expect(cable.getByTestId('recorrido-exceso')).toContainText('exceso 14.00 ml');
    await expect(cable.locator('[data-concepto="EJ-895"]')).toContainText('14.00 ml');

    // Costos propone los conceptos (claves provisionales, sin precio) y no puede autorizarlos. El ciclo es idempotente: solo se pulsa el botón si falta.
    const vigentes = async () =>
      (await llamarApi<{ concepto_clave: string; estado: string }[]>(request, 'control', 'GET', '/biblioteca-de-elementos/instalacion-electrica/REC-DUC/propuestas')).filter(
        (x) => x.estado !== 'rechazada',
      );
    const boton = ducto.getByRole('button', { name: 'Proponer los conceptos de ducto y cableado' });
    if ((await boton.count()) > 0) await boton.click();
    // Las propuestas son de toda la organización y otros specs corren a la vez: lo que falte se propone por la API (idempotente).
    await llamarApi(request, 'costos', 'POST', '/biblioteca-de-elementos/instalacion-electrica/REC-DUC/propuestas/concepto');
    await expect.poll(async () => (await vigentes()).length).toBe(5);
    await page.reload();
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca2 = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca2.getByRole('button', { name: 'Expandir todo' }).click();
    await biblioteca2.getByRole('button', { name: /^REC-DUC\b/ }).click();
    const ducto2 = page.getByRole('region', { name: 'Elementos', exact: true }).getByRole('article', { name: /REC-DUC/ });
    await expect(ducto2.locator('[data-concepto-propuesto="EJ-890"]')).toHaveAttribute('data-estado-propuesta', /^(pendiente|autorizada)$/);
    await expect(ducto2.getByRole('button', { name: 'Autorizar' })).toHaveCount(0); // Costos no autoriza
    await expect(ducto2.getByText('E1', { exact: true })).toBeVisible();
  });

  test('Control de obra: la zona suma el exceso, cambia tipo, diámetro y subida, desconecta una salida, no repite trazo ni conexión, se asigna a un espacio y se quita', async ({ page, request }) => {
    const { obra, actividad, plano, nombre, linea, otra, lineaCable, url, salidas } = await prepararInstalacion(request, 'ED');
    const ducto = await llamarApi<{ id: string }>(request, 'control', 'POST', url, { elemento_clave: 'REC-DUC', trazo_id: linea, salidas_conectadas: [salidas[0], salidas[1]] });
    const lista = async () => llamarApi<Instalacion[]>(request, 'control', 'GET', url);
    const espacio = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/espacios`, { nombre: 'Sala', tipo: 'otro' });

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await abrirPanel(zonaEl, nombre);
    const panel = zonaEl.getByTestId('instalaciones-electricas-de-la-zona');
    await expect(panel.locator('[data-instalacion-electrica-de-la-zona]')).toHaveCount(5);
    const filaDucto = panel.locator(`[data-instalacion-electrica-de-la-zona="${ducto.id}"]`);
    await expect(filaDucto.getByTestId('recorrido-electrico-resumen')).toContainText('Medido 12.00 m (12.00 de la línea + 0.00 de subida) − ducto de 2 salidas conectadas 8.00 m = exceso 4.00 ml');
    await expect(panel.getByTestId('instalaciones-electricas-resumen')).toContainText('4 salidas · 1 recorridos · ducto: medido 12.00 m − lo que traen las salidas 8.00 m = exceso 4.00 m');
    await expect(panel.getByTestId('instalaciones-electricas-resumen')).toContainText('IEC-01011 2.00 sal');
    await expect(panel.getByTestId('instalaciones-electricas-resumen')).toContainText('EJ-890 4.00 ml');
    await expect(panel.getByTestId('precedencias-de-muro')).toHaveCount(0); // sin cadena de cerramiento antes de la ranura no hay aviso de D-387/D-388

    // Poliflex de 1" y 2.8 m de subida: 14.8 m medidos − 8 = 6.8 ml con el concepto de poliflex 1" (EJ-894).
    await filaDucto.getByLabel('Tipo de ducto de Recorrido de ducto 5').selectOption('poliflex');
    await filaDucto.getByLabel('Diámetro de Recorrido de ducto 5').selectOption('1');
    await filaDucto.getByLabel('Subida de Recorrido de ducto 5').fill('2.8');
    await filaDucto.getByRole('button', { name: 'Guardar Recorrido de ducto 5' }).click();
    await expect(filaDucto.getByTestId('recorrido-electrico-resumen')).toContainText('Medido 14.80 m (12.00 de la línea + 2.80 de subida)');
    await expect(filaDucto.getByTestId('recorrido-electrico-resumen')).toContainText('exceso 6.80 ml');
    await expect(panel.getByTestId('instalaciones-electricas-resumen')).toContainText('EJ-894 6.80 ml');
    expect((await lista()).find((x) => x.id === ducto.id)).toMatchObject({ tipo_de_ducto: 'poliflex', diametro: '1', subida_m: 2.8 });

    // Desconectar el contacto (4 m): su ducto vuelve al exceso.
    await filaDucto.getByLabel(new RegExp(`Conectar contacto ${salidas[1]!.slice(0, 4)} a Recorrido de ducto 5`)).uncheck();
    await filaDucto.getByRole('button', { name: 'Guardar Recorrido de ducto 5' }).click();
    await expect(filaDucto.getByTestId('recorrido-electrico-resumen')).toContainText('exceso 10.80 ml');
    await expect.poll(async () => (await lista()).find((x) => x.id === ducto.id)?.salidas_conectadas.length).toBe(1);

    // La misma salida también alimenta un recorrido de cableado (otra familia): 15 m × 2 − 12 m del apagador = 18 ml de cable cal. 14.
    const cable = await llamarApi<{ id: string }>(request, 'control', 'POST', url, { elemento_clave: 'REC-CAB', trazo_id: lineaCable, calibre: '14', salidas_conectadas: [salidas[0]] });
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaCable = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await abrirPanel(zonaCable, nombre);
    const panelCable = zonaCable.getByTestId('instalaciones-electricas-de-la-zona');
    const filaCable = panelCable.locator(`[data-instalacion-electrica-de-la-zona="${cable.id}"]`);
    await expect(filaCable.getByTestId('recorrido-electrico-resumen')).toContainText('Medido 30.00 m de conductor (15.00 m × 2) − cable de 1 salidas conectadas 12.00 m = exceso 18.00 ml');
    await expect(panelCable.getByTestId('instalaciones-electricas-resumen')).toContainText('EJ-895 18.00 ml');

    // Un trazo mide una sola instalación; una salida alimenta un recorrido de ducto y uno de cableado, no dos de la misma familia (422).
    const repetido = await solicitarApi(request, 'control', 'POST', url, { elemento_clave: 'SAL-ELE', trazo_id: linea, aparato: 'contacto' });
    expect(repetido.status()).toBe(422);
    expect(await repetido.text()).toContain('ya mide otra');
    const dobleDucto = await solicitarApi(request, 'control', 'POST', url, { elemento_clave: 'REC-DUC', trazo_id: otra, salidas_conectadas: [salidas[0]] });
    expect(dobleDucto.status()).toBe(422);
    expect(await dobleDucto.text()).toContain('otro recorrido de ducto');
    expect(await lista()).toHaveLength(6);

    // Asignar el recorrido de ducto a un espacio: su concepto sigue siendo una propuesta y no cuenta en ninguna partida.
    await panelCable.locator(`[data-instalacion-electrica-de-la-zona="${ducto.id}"]`).getByLabel('Espacio de Recorrido de ducto 5').selectOption(espacio.id);
    await expect.poll(async () => (await lista()).find((x) => x.id === ducto.id)?.espacio_id).toBe(espacio.id);
    const filas = panelCable.getByRole('table', { name: 'Lo que paga la instalación eléctrica de cada espacio' }).locator('tr[data-espacio="Sala"][data-concepto="EJ-894"]');
    await expect(filas).toHaveCount(1);
    await expect(filas).toHaveAttribute('data-estado-de-partida', 'propuesto');

    // El concepto propuesto se ve en el recorrido (el ciclo es idempotente: se propone por la API si falta) y se quitan las instalaciones.
    await llamarApi(request, 'control', 'POST', '/biblioteca-de-elementos/instalacion-electrica/REC-DUC/propuestas/concepto');
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaFinal = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await abrirPanel(zonaFinal, nombre);
    const panelFinal = zonaFinal.getByTestId('instalaciones-electricas-de-la-zona');
    await expect(panelFinal.locator(`[data-instalacion-electrica-de-la-zona="${ducto.id}"]`).getByText(/EJ-894 · (autorizado|propuesto, pendiente)/)).toBeVisible();
    await panelFinal.getByRole('button', { name: 'Quitar Recorrido de ducto 5' }).click();
    await expect(panelFinal.locator('[data-instalacion-electrica-de-la-zona]')).toHaveCount(5);
    await expect.poll(async () => (await lista()).length).toBe(5);
    // Quitar una salida la desconecta del cableado y las demás conservan lo suyo.
    await panelFinal.getByRole('button', { name: 'Quitar Salida eléctrica 1' }).click();
    await expect.poll(async () => (await lista()).length).toBe(4);
    expect((await lista()).find((x) => x.id === cable.id)?.salidas_conectadas).toEqual([]);
  });

  test('Costos lee la instalación sin editarla y solo puede proponer los conceptos', async ({ page, request }) => {
    const { obra, actividad, plano, nombre, linea, url, salidas } = await prepararInstalacion(request, 'EE');
    await llamarApi(request, 'control', 'POST', url, { elemento_clave: 'REC-DUC', trazo_id: linea, salidas_conectadas: salidas });
    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await abrirPanel(zonaEl, nombre);
    const panel = zonaEl.getByTestId('instalaciones-electricas-de-la-zona');
    await expect(panel.locator('[data-instalacion-electrica-de-la-zona]')).toHaveCount(5);
    await expect(panel.getByLabel('Aparato de Salida eléctrica 1')).toBeDisabled();
    await expect(panel.getByLabel('Diámetro de Recorrido de ducto 5')).toBeDisabled();
    await expect(panel.getByLabel('Espacio de Salida eléctrica 1')).toBeDisabled();
    await expect(panel.getByRole('button', { name: /^Quitar / })).toHaveCount(0);
    await expect(panel.getByRole('button', { name: /^Guardar / })).toHaveCount(0);
    // Costos puede proponer los conceptos de la zona (el botón sale solo si faltan por proponer), pero no editarla.
    await expect(panel.getByTestId('instalaciones-electricas-resumen')).toBeVisible();
  });
});
