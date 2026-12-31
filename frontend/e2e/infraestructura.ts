import { randomUUID } from 'node:crypto';

import { test as base, expect, type APIRequestContext, type Locator, type Page } from '@playwright/test';

/**
 * Arnés de los E2E que sí necesitan backend (§11.3).
 *
 * Las pruebas nunca se saltan: si falta la infraestructura o una cuenta por
 * rol, importar este módulo lanza un error que lista las variables que faltan
 * (ver `variablesFaltantes`). Un verde que no probó nada es peor que un rojo.
 *
 * Hace falta:
 *
 *   E2E_API_URL    la API corriendo, con Postgres migrado y sembrado
 *                  (`database/scripts/migrar.sh` y `seeds/`).
 *   E2E_USUARIO    correo de un usuario real del proveedor de auth, con su
 *   E2E_PASSWORD   contraseña, y una fila en `usuario` con org y rol (§12.4:
 *                  el JWT trae `org_id` y `rol`; sin la fila no hay contexto).
 *
 * Los workflows que cruzan roles (§11.3 C: residente → supervisor → control)
 * necesitan además un usuario por rol, todos con la misma `E2E_PASSWORD`:
 *
 *   E2E_USUARIO_RESIDENTE · E2E_USUARIO_SUPERVISOR · E2E_USUARIO_CONTROL ·
 *   E2E_USUARIO_SUPER_INTENDENTE
 *
 * Con la semilla de `e2e/soporte/semilla.sql` y la auth falsa de
 * `e2e/soporte/auth-falsa.mjs` (ver `e2e/soporte/README.md`) salen de una sola
 * corrida, sin un proyecto de Supabase.
 *
 * Las credenciales **no se versionan** ni traen default, ni siquiera de
 * prueba: aquí aplica lo mismo que en `backend/.env.example`.
 */

export const API_URL = process.env.E2E_API_URL ?? '';
export const USUARIO = process.env.E2E_USUARIO ?? '';
export const PASSWORD = process.env.E2E_PASSWORD ?? '';

/**
 * `E2E_AUTH_FALSA=1`: el proveedor de auth es `e2e/soporte/auth-falsa.mjs`, no un
 * Supabase real. La auth falsa inicia sesión, pero **no crea cuentas**: lo que
 * necesita la llave de servicio (dar de alta un usuario) no se puede probar así.
 */
export const AUTH_FALSA = process.env.E2E_AUTH_FALSA === '1';

/** Un usuario por rol, para los workflows que cambian de actor entre pasos. */
export const ROLES = {
  residente: process.env.E2E_USUARIO_RESIDENTE ?? '',
  supervisor: process.env.E2E_USUARIO_SUPERVISOR ?? '',
  control: process.env.E2E_USUARIO_CONTROL ?? '',
  superIntendente: process.env.E2E_USUARIO_SUPER_INTENDENTE ?? '',
  costos: process.env.E2E_USUARIO_COSTOS ?? '',
  proyectos: process.env.E2E_USUARIO_PROYECTOS ?? '',
} as const;

export type Rol = keyof typeof ROLES;

/**
 * Comprobación única, al importar el arnés: si falta algo, TODO spec de
 * `e2e/workflows/` falla con el listado de variables. Nunca se salta: una corrida
 * local o una CI mal configurada no puede salir en verde sin probar nada.
 */
const variablesFaltantes = [
  ['E2E_API_URL', API_URL],
  ['E2E_USUARIO', USUARIO],
  ['E2E_PASSWORD', PASSWORD],
  ['E2E_USUARIO_RESIDENTE', ROLES.residente],
  ['E2E_USUARIO_SUPERVISOR', ROLES.supervisor],
  ['E2E_USUARIO_CONTROL', ROLES.control],
  ['E2E_USUARIO_SUPER_INTENDENTE', ROLES.superIntendente],
  ['E2E_USUARIO_COSTOS', ROLES.costos],
  ['E2E_USUARIO_PROYECTOS', ROLES.proyectos],
]
  .filter(([, valor]) => !valor)
  .map(([nombre]) => nombre);

if (variablesFaltantes.length > 0) {
  throw new Error(
    `Los E2E de workflows no pueden correr: faltan variables de entorno: ${variablesFaltantes.join(', ')}. ` +
      'Necesitan la API con Postgres migrado y sembrado y una cuenta por rol ' +
      '(ver frontend/e2e/soporte/README.md y el job e2e-workflows de .github/workflows/ci.yml). ' +
      'Para correr solo el humo: npm run e2e.',
  );
}

/**
 * Entra por la pantalla real de login, no inyectando un token.
 *
 * Inyectar la sesión sería más rápido y más frágil: acoplaría la prueba a cómo
 * guarda supabase-js su sesión hoy. Pasar por el formulario ejercita el camino
 * que usa la persona y sobrevive a un cambio de almacenamiento.
 */
export async function entrar(page: Page, correo: string = USUARIO): Promise<void> {
  rastrear(page, correo.split('@')[0] ?? correo);
  await page.goto('/');
  await page.getByLabel('Correo').fill(correo);
  await page.getByLabel('Contraseña').fill(PASSWORD);
  await page.getByRole('button', { name: 'Entrar' }).click();

  // El shell aparece cuando la sesión quedó vinculada a una fila de `usuario`
  // (§12.4). Si el JWT no trae `org_id`/`rol`, la app muestra el aviso de
  // sesión sin vincular y esto falla con un mensaje que lo dice.
  await expect(
    page.getByRole('navigation').or(page.getByText(/sesión no está vinculada/i)),
  ).toBeVisible({ timeout: 15_000 });
}

/**
 * Rastro de lo que pasó en el navegador, para los fallos.
 *
 * El reporte de GitHub solo muestra el **mensaje** del error, y un «Test
 * timeout» dice que algo no apareció, no por qué. Aquí se anota, por sesión, lo
 * que explica una pantalla que no llega: errores de consola, respuestas ≥ 400,
 * peticiones caídas y cada navegación (una recarga inesperada se ve como dos
 * navegaciones seguidas a la misma ruta). Solo se adjunta cuando la prueba falla.
 */
const rastroDeLaPrueba: string[] = [];

function anotar(linea: string): void {
  const marca = new Date().toISOString().slice(11, 23);
  rastroDeLaPrueba.push(`${marca} ${linea}`);
}

export function rastrear(page: Page, sesion: string): void {
  page.on('console', (m) => {
    if (m.type() === 'error') anotar(`[${sesion}] console.error: ${m.text().slice(0, 240)}`);
  });
  page.on('pageerror', (e) => anotar(`[${sesion}] pageerror: ${e.message.slice(0, 240)}`));
  page.on('requestfailed', (r) =>
    anotar(`[${sesion}] petición caída: ${r.method()} ${r.url().slice(0, 110)} ${r.failure()?.errorText ?? ''}`),
  );
  page.on('response', (r) => {
    if (r.status() >= 400) {
      anotar(`[${sesion}] HTTP ${r.status()} ${r.request().method()} ${r.url().slice(0, 110)}`);
    }
  });
  page.on('framenavigated', (f) => {
    if (f === page.mainFrame()) anotar(`[${sesion}] navega a ${f.url().slice(0, 110)}`);
  });
}

/** Entra con el usuario de un rol (§11.3: cada paso lo hace un actor distinto). */
export async function entrarComo(page: Page, rol: Rol): Promise<void> {
  await entrar(page, ROLES[rol]);
}

/**
 * Para los pasos que la web no ofrece (p. ej. el residente solicita un cierre:
 * eso es de la app móvil, §5.2) se llama a la API con el token **real** del
 * rol, que es exactamente la llamada que haría el teléfono.
 *
 * El token sale del endpoint de contraseña de GoTrue —el mismo del login—, sin
 * leer el almacenamiento de supabase-js: así sobrevive a un cambio de dónde
 * guarda su sesión, que es el mismo motivo por el que `entrar()` pasa por el
 * formulario.
 */
const SUPABASE_URL = process.env.E2E_SUPABASE_URL ?? process.env.VITE_SUPABASE_URL ?? '';
const SUPABASE_ANON_KEY =
  process.env.E2E_SUPABASE_ANON_KEY ?? process.env.VITE_SUPABASE_ANON_KEY ?? '';

// Un login por llamada saturaba el GoTrue de pruebas bajo carga (ECONNRESET
// intermitente en CI). Se reutiliza el token de cada rol mientras vive y, si el
// login falla por conexión, se reintenta con espera corta.
const TOKENS = new Map<string, { token: string; vence: number }>();
const VIDA_DEL_TOKEN_MS = 20 * 60 * 1000;

export async function tokenDe(request: APIRequestContext, rol: Rol): Promise<string> {
  const guardado = TOKENS.get(rol);
  if (guardado && guardado.vence > Date.now()) return guardado.token;
  let ultimoError: unknown;
  for (let intento = 0; intento < 4; intento += 1) {
    try {
      const respuesta = await request.post(`${SUPABASE_URL}/auth/v1/token?grant_type=password`, {
        headers: { apikey: SUPABASE_ANON_KEY },
        data: { email: ROLES[rol], password: PASSWORD },
      });
      expect(respuesta.ok(), `login de ${rol} en el proveedor de auth`).toBeTruthy();
      const token = (await respuesta.json()).access_token as string;
      TOKENS.set(rol, { token, vence: Date.now() + VIDA_DEL_TOKEN_MS });
      return token;
    } catch (error) {
      ultimoError = error;
      const texto = String(error);
      // Solo se reintenta un corte de conexión; un login rechazado falla de inmediato.
      if (!/ECONNRESET|ECONNREFUSED|socket hang up|ETIMEDOUT/.test(texto)) throw error;
      await new Promise((r) => setTimeout(r, 300 * (intento + 1)));
    }
  }
  throw ultimoError;
}

/** Llama a la API como un rol y devuelve la respuesta cruda, sea cual sea su estatus. */
export async function solicitarApi(
  request: APIRequestContext,
  rol: Rol,
  metodo: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE',
  ruta: string,
  cuerpo?: unknown,
) {
  const token = await tokenDe(request, rol);
  return request.fetch(`${API_URL}/api/v1${ruta}`, {
    method: metodo,
    headers: { Authorization: `Bearer ${token}`, 'Idempotency-Key': randomUUID() },
    data: cuerpo,
  });
}

/** Llama a la API como un rol y devuelve el JSON. Falla con el cuerpo si no es 2xx. */
export async function llamarApi<T = unknown>(
  request: APIRequestContext,
  rol: Rol,
  metodo: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE',
  ruta: string,
  cuerpo?: unknown,
): Promise<T> {
  const zonaDe = /^\/planos\/([^/]+)\/zonas-de-losa$/.exec(ruta);
  if (metodo === 'POST' && zonaDe) await darNivelAlPlano(request, zonaDe[1]!);
  const respuesta = await solicitarApi(request, rol, metodo, ruta, cuerpo);
  expect(
    respuesta.ok(),
    `${metodo} ${ruta} como ${rol}: ${respuesta.status()} ${await respuesta.text()}`,
  ).toBeTruthy();
  // Un 204 no trae cuerpo.
  const texto = await respuesta.text();
  const resultado = (texto ? JSON.parse(texto) : undefined) as T;
  // Un plano nace sin escala y NO se puede trazar sin escalar primero (gate de escala): los planos que arman los specs nacen calibrados 1:1
  // (1 unidad de plano = 1 m), así sus cantidades siguen siendo las de siempre. Para probar el gate, `crearPlanoSinEscala`.
  if (metodo === 'POST' && /^\/obras\/[^/]+\/planos$/.test(ruta) && (resultado as { id?: string } | undefined)?.id) {
    await calibrarUnoAUno(request, (resultado as { id: string }).id);
    obraDelPlano.set((resultado as { id: string }).id, ruta.split('/')[2]!);
  }
  return resultado;
}

/**
 * D-661: solo se traza con un artefacto AUTORIZADO (validado por Control de obra y con clave definitiva). Los specs que trazan con un artefacto lo crean con esto: Control de obra
 * lo crea con su clave y lo valida (la regla no se relaja; el spec hace lo que haría Control de obra). Los specs que prueban la validación misma crean el suyo con `llamarApi`.
 */
export async function crearArtefactoAutorizado<T = { id: string }>(request: APIRequestContext, cuerpo: Record<string, unknown>): Promise<T> {
  const clave = typeof cuerpo.clave === 'string' && cuerpo.clave !== '' ? cuerpo.clave : `E2E-${Date.now().toString(36)}${Math.floor(Math.random() * 1e6).toString(36)}`.toUpperCase().slice(0, 40);
  const creada = await llamarApi<T & { id: string }>(request, 'control', 'POST', '/muro-plantillas', { ...cuerpo, clave });
  await autorizarArtefacto(request, creada.id);
  return creada;
}

/** Control de obra valida un artefacto que ya tiene su clave (para los specs que lo arman o lo editan antes de trazar con él). */
export async function autorizarArtefacto(request: APIRequestContext, plantillaId: string): Promise<void> {
  // Los elementos de la semilla (K-1, K-2…) ya traen sus conceptos de ahí: se siembran primero (es idempotente) para no repartirlos de otra manera.
  await llamarApi(request, 'control', 'POST', '/semilla-de-confinado');
  // Una parte sin concepto del catálogo BLOQUEA la validación: a cada elemento que aún no tiene concepto se le propone uno (sin precio: no cuenta en las cantidades).
  const revision = await llamarApi<{ alertas: { codigo: string; ref: string }[] }>(request, 'control', 'GET', `/muro-plantillas/${plantillaId}/revision`);
  const sinConcepto = [...new Set(revision.alertas.filter((a) => a.codigo === 'sin_concepto').map((a) => a.ref))];
  if (sinConcepto.length > 0) {
    const elementos = await llamarApi<{ id: string; clave: string; tipo: string }[]>(request, 'control', 'GET', '/elementos-parametricos');
    for (const ref of sinConcepto) {
      const e = elementos.find((x) => x.clave === ref);
      if (!e) continue;
      const propuesto = `EJ${Math.floor(Math.random() * 1e9).toString(36)}${Date.now().toString(36)}`.toUpperCase().slice(0, 20);
      await llamarApi(request, 'control', 'POST', `/elementos-parametricos/${e.id}/conceptos-por-contexto`, {
        clave_propuesta: propuesto, descripcion: `Concepto de ${ref}`, unidad: e.tipo === 'castillo' ? 'pza' : 'ml', toma: { concreto: true, acero: true, cimbra: true },
      });
    }
  }
  await llamarApi(request, 'control', 'POST', `/muro-plantillas/${plantillaId}/validar`, { aceptar_alertas: true });
}

/** Control de obra le pone su clave definitiva a un artefacto ya creado (cambiar solo la clave no crea versión ni quita la validación). */
export async function ponerClaveAlArtefacto(request: APIRequestContext, plantillaId: string, clave: string): Promise<void> {
  const actual = await llamarApi<Record<string, unknown>>(request, 'control', 'GET', `/muro-plantillas/${plantillaId}`);
  await llamarApi(request, 'control', 'PUT', `/muro-plantillas/${plantillaId}`, { ...actual, clave });
}

/** Control de obra valida la versión vigente de un artefacto (la que nace al editar uno ya validado): hasta entonces se sigue trazando con la anterior. */
export async function validarLaVersionVigente(request: APIRequestContext, nombre: string, version: number): Promise<void> {
  type Fila = { id: string; nombre: string; vigente: boolean; version: number; validacion: string };
  // La versión nueva puede tardar un momento en nacer (la guarda la pantalla).
  await expect.poll(async () => (await llamarApi<Fila[]>(request, 'control', 'GET', '/muro-plantillas')).some((p) => p.nombre === nombre && p.vigente && p.version === version)).toBe(true);
  const lista = await llamarApi<Fila[]>(request, 'control', 'GET', '/muro-plantillas');
  const v = lista.find((p) => p.nombre === nombre && p.vigente && p.version === version)!;
  if (v.validacion !== 'validada') await llamarApi(request, 'control', 'POST', `/muro-plantillas/${v.id}/validar`, { aceptar_alertas: true });
}

/** La obra de cada plano que armó este proceso: la hoja se entera de su nivel al crear su primera zona. */
const obraDelPlano = new Map<string, string>();

/**
 * Fase 1.2: la losa es una subdivisión del nivel y no se crea en una hoja sin nivel. Los planos que arman los specs nacen en la planta baja de su obra
 * (cota 0, sin entrepiso ni espesor: el nivel no aporta altura y cada zona trae la suya), así sus cantidades siguen siendo las de siempre. Si la obra ya tiene
 * su planta baja no se toca. Para probar «hoja sin nivel», `crearPlanoSinEscala` o quitar el nivel de la hoja.
 */
export async function darNivelAlPlano(request: APIRequestContext, planoId: string): Promise<void> {
  const obraId = obraDelPlano.get(planoId);
  if (!obraId) return; // un plano que no armó este proceso (p. ej. por la interfaz) ya trae su nivel o el spec lo asigna
  const ya = await llamarApi<{ nivel_de_obra_id: string | null }>(request, 'control', 'GET', `/planos/${planoId}/zonas-de-losa`);
  if (ya.nivel_de_obra_id) return;
  const catalogo = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/niveles');
  const pb = catalogo.find((n) => n.clave === 'PB');
  if (!pb) return;
  const de_la_obra = await llamarApi<{ niveles: { nivel_id: string; id: string }[] }>(request, 'control', 'GET', `/obras/${obraId}/niveles`);
  let nivel = de_la_obra.niveles.find((n) => n.nivel_id === pb.id);
  if (!nivel) {
    nivel = await llamarApi<{ nivel_id: string; id: string }>(request, 'control', 'PUT', `/obras/${obraId}/niveles/${pb.id}`, { tipo: 'planta', cota_piso_m: '0' });
  }
  await llamarApi(request, 'control', 'PUT', `/planos/${planoId}/nivel`, { nivel_de_obra_id: nivel.id });
}

/**
 * Fase 2.3: un vano solo se coloca sobre un tramo de la red de muros. Los muros de dos vértices con grosor que un spec traza sueltos pasan a la red con el mismo trazo
 * (el mismo id) antes de ponerles vanos. Los de más de dos vértices o con castillos sembrados a mano se quedan como muro suelto.
 */
export async function adoptarALaRed(request: APIRequestContext, planoId: string, versionPlano = 1): Promise<void> {
  const r = await solicitarApi(request, 'control', 'POST', `/planos/${planoId}/red-de-muros/adoptar`, { version_plano: versionPlano });
  expect(r.ok(), `adoptar a la red el plano ${planoId}: ${r.status()} ${await r.text()}`).toBeTruthy();
  // Las reglas de castillos de la hoja nacen activas si la organización ya tiene un castillo en su biblioteca (fase 2.2), y sus castillos de extremo restan ancho del largo
  // medido. Estos specs prueban lo que miden los muros y sus vanos, no los castillos: se apagan las reglas de nodo (otros specs crean castillos en la misma organización).
  const elementos = await solicitarApi(request, 'control', 'GET', '/elementos-parametricos');
  const castillo = ((await elementos.json()) as { clave: string; tipo: string }[]).find((e) => e.tipo === 'castillo');
  if (castillo) {
    const reglas = await solicitarApi(request, 'control', 'PUT', `/planos/${planoId}/castillos/reglas?version_plano=${versionPlano}`, {
      extremos: false, esquinas: false, tes: false, cruces: false, jambas: false, elemento_ref: castillo.clave,
    });
    expect(reglas.ok(), `apagar las reglas de castillos del plano ${planoId}: ${reglas.status()} ${await reglas.text()}`).toBeTruthy();
  }
}

/** Calibra un plano 1:1: dos puntos a una unidad de plano de distancia valen un metro. */
export async function calibrarUnoAUno(request: APIRequestContext, planoId: string): Promise<void> {
  const r = await solicitarApi(request, 'control', 'PUT', `/planos/${planoId}/escala`, { punto_a: [0, 0], punto_b: [1, 0], distancia_m: '1' });
  expect(r.ok(), `calibrar el plano ${planoId}: ${r.status()} ${await r.text()}`).toBeTruthy();
}

/** Un plano SIN escala (como nace de verdad): el gate de escala no deja trazar en él hasta calibrarlo. */
export async function crearPlanoSinEscala(request: APIRequestContext, obraId: string, cuerpo: { nombre: string; archivo_url: string; version?: number }): Promise<{ id: string }> {
  const respuesta = await solicitarApi(request, 'control', 'POST', `/obras/${obraId}/planos`, cuerpo);
  expect(respuesta.ok(), `POST plano sin escala: ${respuesta.status()} ${await respuesta.text()}`).toBeTruthy();
  const plano = (await respuesta.json()) as { id: string };
  obraDelPlano.set(plano.id, obraId);
  return plano;
}

/** Id de la actividad de un concepto en una obra, por sus claves (las de la semilla). */
export async function actividadDe(
  request: APIRequestContext,
  rol: Rol,
  claveObra: string,
  claveConcepto: string,
): Promise<string> {
  const obras = await llamarApi<{ id: string; clave: string }[]>(request, rol, 'GET', '/obras');
  const obra = obras.find((o) => o.clave === claveObra);
  expect(obra, `la obra ${claveObra} existe y ${rol} la ve (¿se sembró?)`).toBeDefined();

  const actividades = await llamarApi<{ id: string; concepto_clave: string }[]>(
    request,
    rol,
    'GET',
    `/obras/${obra!.id}/actividades`,
  );
  const actividad = actividades.find((a) => a.concepto_clave === claveConcepto);
  expect(actividad, `${claveObra} tiene una actividad de ${claveConcepto}`).toBeDefined();
  return actividad!.id;
}

/**
 * Lleva una actividad de la semilla por el cierre completo de punta a punta:
 * captura el avance, solicita (residente), autoriza (supervisor) y valida
 * (control). Es el **preparativo** de los workflows que parten de trabajo ya
 * validado —estimación (E), cierre de obra (D)—; el cierre en sí se prueba en
 * `c-cierre-de-actividad.spec.ts`, con la web.
 */
export async function cerrarPorApi(
  request: APIRequestContext,
  claveObra: string,
  claveConcepto: string,
  cantidad: number,
): Promise<string> {
  const actividadId = await actividadDe(request, 'residente', claveObra, claveConcepto);

  await llamarApi(request, 'residente', 'PATCH', `/actividades/${actividadId}/avance`, {
    cant_ejecutada: cantidad,
  });
  const cierre = await llamarApi<{ id: string }>(
    request,
    'residente',
    'POST',
    `/actividades/${actividadId}/cierre`,
    {
      cantidad,
      checklist: [{ item: 'Preparativo del E2E', ok: true }],
      adjuntos: ['r2://evidencias/e2e-preparativo.jpg'],
    },
  );
  await llamarApi(request, 'supervisor', 'POST', `/cierres/${cierre.id}/autorizar`);
  await llamarApi(request, 'control', 'POST', `/cierres/${cierre.id}/validar`, {
    comentario: 'Preparativo del E2E',
  });
  return actividadId;
}

/** `test` que se salta solo cuando falta la infraestructura. */
export const test = base.extend<{ rastro: void }>({
  rastro: [
    async ({}, use, testInfo) => {
      rastroDeLaPrueba.length = 0;
      await use();
      if (testInfo.status !== testInfo.expectedStatus && rastroDeLaPrueba.length > 0) {
        // Lanzar aquí suma un error al reporte, y el de GitHub sí lo muestra.
        throw new Error(
          `Rastro del navegador (últimos ${Math.min(rastroDeLaPrueba.length, 60)} de ` +
            `${rastroDeLaPrueba.length} eventos):\n${rastroDeLaPrueba.slice(-60).join('\n')}`,
        );
      }
    },
    { auto: true },
  ],
});

export { expect };

/**
 * Pulsa una marca o zona del plano (un trazo, un vano, una asa) de forma estable.
 *
 * El visor encuadra el plano cuando llegan los trazos, y los vanos o las marcas existen antes: medirlas con `boundingBox()`
 * y pulsar en coordenadas fijas cae en otro lugar si la máquina va cargada (con 0.5 px de ancho y fuera de sitio al principio).
 * Aquí se espera a que el visor diga `data-encuadre="listo"`, a que la marca tenga tamaño y no cambie entre dos lecturas
 * y se pulsa con `locator.click`, que vuelve a medir justo antes de pulsar. `fx` y `fy` (0 a 1) eligen el punto dentro de
 * la marca; sin ellos, el centro. Se pulsa con `force` porque, con una herramienta de dibujo activa, el lienzo recibe el
 * clic y no la marca (la comprobación de «recibe el evento» de Playwright no aplica); la posición sigue siendo la de ahora.
 */
export async function pulsarMarca(
  page: Page,
  marca: Locator,
  { fx = 0.5, fy = 0.5 }: { fx?: number; fy?: number } = {},
): Promise<void> {
  await expect(page.locator('svg.visor[data-encuadre="listo"]')).toBeVisible();
  const leer = async () => {
    const b = await marca.boundingBox();
    return b ? `${b.x.toFixed(1)},${b.y.toFixed(1)},${b.width.toFixed(1)},${b.height.toFixed(1)}` : '';
  };
  let previa = '';
  await expect
    .poll(async () => {
      const actual = await leer();
      const estable = actual !== '' && actual === previa;
      previa = actual;
      return estable;
    }, { intervals: [100] })
    .toBe(true);
  const caja = (await marca.boundingBox())!;
  await marca.click({ force: true, position: { x: caja.width * fx, y: caja.height * fy } });
}

/**
 * La caja del lienzo del plano (o de cualquier locator) una vez que el diseño asentó.
 *
 * Medir `lienzo.boundingBox()` justo después de `goto` y dibujar en esas coordenadas falla cuando los paneles (la franja de la
 * actividad, el árbol, el detalle) todavía están llegando: el lienzo cambia de lugar y el clic cae en otro sitio. Aquí se
 * lee la caja hasta que no cambia en tres lecturas seguidas, separadas 150 ms, y esa es la que se devuelve.
 */
export async function cajaEstable(
  _page: Page,
  lienzo: Locator,
): Promise<{ x: number; y: number; width: number; height: number }> {
  let previa = '';
  let iguales = 0;
  await expect
    .poll(
      async () => {
        const b = await lienzo.boundingBox();
        const actual = b ? `${b.x.toFixed(1)},${b.y.toFixed(1)},${b.width.toFixed(1)},${b.height.toFixed(1)}` : '';
        iguales = actual !== '' && actual === previa ? iguales + 1 : 0;
        previa = actual;
        return iguales >= 2;
      },
      { intervals: [150], timeout: 15_000 },
    )
    .toBe(true);
  return (await lienzo.boundingBox())!;
}

/**
 * Espera a que el plano de una obra con niveles deje de moverse, antes de pulsar en él por coordenadas.
 *
 * La barra de niveles llega después que el plano, pasa a otro renglón y lo baja 39 px. Si llega entre medir el lienzo y pulsar, el clic
 * cae fuera del trazo y la prueba se queda esperando un detalle que no abre. `cajaEstable` sola no lo ve si la barra tarda más.
 * Una hoja sin imagen ni trazos (`vacio`) no se encuadra: sigue «pendiente» hasta que tenga algo.
 */
export async function planoQuieto(page: Page, lienzo: Locator, { vacio = false }: { vacio?: boolean } = {}): Promise<void> {
  await expect(lienzo).toHaveAttribute('data-encuadre', vacio ? 'pendiente' : 'listo');
  await expect(page.getByTestId('barra-de-niveles').locator('button[aria-pressed]').first()).toBeVisible();
  await cajaEstable(page, lienzo);
}

/**
 * Un alto de castillo propio de cada spec: la firma anti-duplicados (M-29) rechaza un elemento idéntico a otro, y todos los specs comparten la
 * base. Cada spec reserva un rango de 0.1 m que NINGÚN otro usa (la firma redondea a 1e-6):
 *   0.5 zz-elementos-clasificacion · 2.0 zj-colocar-elemento · 2.5 zz-colocar-plantilla · 3.0 zs-toma-de-elementos · 3.1 zz-insumos-del-elemento · 7.0 zz-muro-de-sillar ·
 *   3.2 zz-autorizacion-de-elementos · 3.5 zz-conceptos-por-contexto · 6.0 zz-encuadre-del-visor · 9.0 zz-conceptos-por-contexto (segundo) ·
 *   8.0 zz-flujo-completo (el castillo que propone Costos; el rango 8.1 queda reservado para su siguiente castillo) ·
 *   10.0 zz-matriz-de-losa (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(10.0)`) ·
 *   11.0 zz-espacios (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(11.0)`) ·
 *   12.0 zz-relleno (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(12.0)`) ·
 *   13.0 zz-escalera (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(13.0)`) ·
 *   14.0 zz-cimentacion (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(14.0)`) ·
 *   15.0 zz-relleno-dinamico (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(15.0)`) ·
 *   16.0 zz-escalera-descansos-abanico (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(16.0)`) ·
 *   17.0 zz-gate-escala (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(17.0)`) ·
 *   18.0 zz-cantera-rosa (el castillo de la plantilla de cantera, `altoPropio(18)`) ·
 *   19.0 zz-espacios-prototipo (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(19.0)`) ·
 *   20.0 zz-bastones-traslape (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(20.0)`) ·
 *   21.0 zz-artefacto-sillar (el castillo de la plantilla confinada de cantera, `altoPropio(21)`) ·
 *   23.0 zz-muro-concreto (reservado: ya no siembra su castillo como vano, fase 2.3; si coloca uno lo hace con `altoPropio(23.0)`; 22.0 es de la propuesta automática de escala) ·
 *   23.1 zz-zapata-corrida (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(23.1)`) ·
 *   24.0 zz-hidrosanitaria (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(24.0)`) ·
 *   25.0 zz-muro-confinado (reservado: el spec usa los K-1…K-8 de la semilla del confinado, de alto estándar 3.00 m; si crea castillos propios lo hace con `altoPropio(25.0)`) ·
 *   26.0 zz-instalacion-gas (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(26.0)`) ·
 *   27.0 zz-instalacion-electrica (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(27.0)`) ·
 *   28.0 zz-castillos-de-la-red (el castillo de las reglas de su hoja, `altoPropio(28)`) ·
 *   29.0 zz-vano-sobre-tramo (el castillo de las reglas de su hoja, para las jambas, `altoPropio(29)`) ·
 *   30.0 zz-carpinteria (reservado: el spec no crea castillos hoy; si coloca uno lo hace con `altoPropio(30.0)`) ·
 *   31.0 zz-artefacto-visible (el castillo de la plantilla «Muro confinado tipo …», un alto al azar dentro de 31.0 a 31.09) ·
 *   32.0 zz-presupuesto-por-artefacto (el castillo de la plantilla que se traza desde el catálogo de artefactos, `altoPropio(32)`) ·
 *   33.0 zz-catalogo-decisiones (reservado: el spec no crea castillos; si coloca uno lo hace con `altoPropio(33.0)`) ·
 *   34.0 zz-rastro-por-artefacto (el castillo del artefacto que se rastrea, `altoPropio(34)`) ·
 *   35.0 zz-costo-del-artefacto (el castillo de la plantilla que se cuesta: 35 + la parte variable de `medidasPropias()`) ·
 *   38.0 zz-castillos-del-artefacto (los dos castillos del artefacto cuyos tipos se cambian en la planta, `altoPropio(38)`; 36.0 y 37.0 quedan reservados a otros specs).
 *   36.0 zz-niveles-de-piso-a-techo (reservado: el spec no crea castillos; sus muros van sin plantilla; si coloca uno lo hace con `altoPropio(36)` o con `medidasPropias()`).
 *   39.0 zz-castillos-por-niveles (el castillo del artefacto del muro de 18 m que cruza de un nivel a otro, `altoPropio(39)`).
 *   40.0 zz-acabados-por-capas (reservado: el spec no crea castillos, sus muros son de tabique; si coloca uno lo hace con `altoPropio(40)`).
 *   42.0 zz-artefacto-general (reservado: el spec no crea elementos; si crea un castillo lo hace con `altoPropio(42)`).
 *   41.0 zz-cada-cosa-en-su-partida (reservado: el spec no crea castillos, sus muros son de tabique; si coloca uno lo hace con `altoPropio(41)`).
 *   43.0 zz-salidas-una-sola-vez (reservado: el spec no crea muros ni castillos; si coloca uno lo hace con `altoPropio(43)`).
 *   44.0 zzz-muebles-de-instalacion (reservado: el spec no crea muros ni castillos; si coloca uno lo hace con `altoPropio(44)`).
 *   45.0 recorrido-de-lineas-principales (reservado: no crea muros ni castillos; si coloca uno lo hace con `altoPropio(45)`).
 *   46.0 zz-vano-completo (reservado: el spec no crea castillos; si coloca uno lo hace con `altoPropio(46)`).
 *   47.0 zz-dibujo-del-plano (reservado: el spec no crea castillos; si coloca uno lo hace con `altoPropio(47)`).
 *   48.0 zz-hoja-nitida (reservado: el spec no crea castillos; si coloca uno lo hace con `altoPropio(48)`).
 *   50.0 desague-del-mini-split (reservado: no crea muros ni castillos; si coloca uno lo hace con `altoPropio(50)`).
 *   49.0 zz-laminas-constructivas (el castillo y la cadena de la casa que sale en la lámina de albañilería, `altoPropio(49)`).
 * Un spec nuevo que cree castillos con alto aleatorio toma un rango libre (p. ej. 7.0, 8.0) y lo anota aquí. Los castillos con `largo` propio
 * (0.15 + n/1e4 en zz-artefacto y zz-drivers; 0.40 a 0.41 en los de prototipos) tienen su propio espacio.
 */
export function altoPropio(base: number): number {
  // La firma anti-duplicados redondea a 1e-6. Con el reloj a secas, dos workers que pedían el alto en los mismos 10 ms recibían el mismo
  // castillo y uno fallaba con 409. Cada worker tiene sus ranuras y dentro del proceso ninguna se repite; el ciclo sigue siendo de 1000 s.
  ultimaDecima = Math.max(Math.floor(Date.now() / 100), ultimaDecima + 1);
  return Number((base + ((ultimaDecima % 10_000) * 10 + workerActual()) / 1e6).toFixed(6));
}

let ultimaDecima = 0;

const workerActual = (): number => Number(process.env.TEST_PARALLEL_INDEX ?? process.env.TEST_WORKER_INDEX ?? 0) % 10;

let ultimaMarca = 0;

/**
 * Un par de medidas (en m) que NO se repite entre corridas ni entre workers, para los elementos paramétricos que un spec crea sin alto propio
 * (la firma anti-duplicados M-29 rechaza con 409 un elemento idéntico y la base acumula los de todas las corridas anteriores). Antes se elegía
 * `n` al azar entre 900 valores: con unas cuantas corridas acumuladas, el choque era cuestión de tiempo.
 *
 * `a` cae en 0.150001 a 0.25 y `b` en 0 a 0.01 (la firma redondea a 1e-6, así que son 1e9 combinaciones). Salen de los milisegundos (un ciclo
 * de más de un día), del worker de Playwright y de un tope que impide repetir la marca dentro del mismo proceso. Un castillo toma
 * `largo = a` y `ancho = 0.15 + b`; una cadena, `ancho = a` y `alto = 0.2 + b`. Ningún otro spec crea castillos con largo ≥ 0.150001 salvo
 * los de esta familia, que usan este mismo generador.
 */
export function medidasPropias(): { a: number; b: number } {
  const ms = Math.max(Date.now(), ultimaMarca + 1);
  ultimaMarca = ms;
  const ranura = (ms % 100_000_000) * 10 + workerActual(); // 0 … 999 999 999
  return {
    a: Number((0.15 + (1 + (ranura % 99_999)) / 1e6).toFixed(6)),
    b: Number((Math.floor(ranura / 99_999) / 1e6).toFixed(6)),
  };
}

/** Pliega la paleta Construir: queda solo su asa y deja libre el borde derecho del plano para los clics. */
export async function plegarPaletaConstruir(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Plegar la paleta Construir' }).click();
}

/**
 * Aparta la paleta Construir del camino de los clics en el plano: la pliega y la baja con el teclado (el asa enfocada y
 * Mayús + flecha abajo). Las paletas flotan sobre el plano; un spec que hace clic cerca de su borde derecho la aparta antes.
 */
export async function apartarPaletaConstruir(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Plegar la paleta Construir' }).click();
  const asa = page.getByRole('group', { name: 'Mover la paleta Construir' });
  await asa.focus();
  for (let i = 0; i < 4; i++) await page.keyboard.press('Shift+ArrowDown');
}
