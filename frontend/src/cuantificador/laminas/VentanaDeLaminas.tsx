/**
 * La ventana «Láminas»: qué láminas, en qué papel y a qué escala, con o sin cantidades; la vista previa (el mismo dibujo que va al PDF) y la
 * descarga. No suma ni mide: las tablas llegan hechas del servidor.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';

import { useListarPlantillasApiV1MuroPlantillasGet } from '@/api/generado/artefacto-de-muros/artefacto-de-muros';
import { useArtefactosDelPlanoApiV1PlanosPlanoIdArtefactosGet } from '@/api/generado/artefactos/artefactos';
import { useTrazosDePlanoApiV1PlanosPlanoIdTrazosGet, useVanosDelPlanoApiV1PlanosPlanoIdVanosGet } from '@/api/generado/cuantificacion/cuantificacion';
import {
  getVerLaminasApiV1PlanosPlanoIdLaminasGetQueryKey,
  useFijarNorteApiV1PlanosPlanoIdNortePut,
  useGuardarEjesApiV1PlanosPlanoIdEjesPut,
  useVerLaminasApiV1PlanosPlanoIdLaminasGet,
} from '@/api/generado/láminas-constructivas/láminas-constructivas';
import { ErrorApi } from '@/api/cliente';
import { ErrorBanner } from '@/lib/ErrorBanner';

import { datosDelDibujo, type TrazoDeDatos } from '../dibujo/datos';
import type { VanoDeEscena } from '../dibujo/escena';
import { transformacionDeVista, type VistaDelPlano } from '../vista';

import { laminaDeAcabados } from './aca';
import { laminaDeAlbanileria, type EntradaDeLamina, type ResultadoDeLamina } from './alb';
import { EjesYNorte } from './EjesYNorte';
import { laminaDeAgua, laminaDeDrenaje } from './instalaciones';
import { armarJuego, norteComoSeVe, type LaminaArmada, type TipoDeLamina } from './lamina';
import { ESCALAS, PAPELES, type Papel } from './papel';
import { documentoSvg } from './svg';
import { laminaDeVanos } from './van';
import { fuentesDeLaVista, generarPdf } from './motor';

interface Props {
  readonly planoId: string;
  readonly vista: VistaDelPlano;
  readonly puedeEditar: boolean;
  readonly onCerrar: () => void;
}

/** En el orden del juego. La eléctrica todavía no sale: se ve apagada, con su porqué. */
const TIPOS: readonly { tipo: TipoDeLamina; nombre: string; arma: ((e: EntradaDeLamina) => ResultadoDeLamina) | null }[] = [
  { tipo: 'ALB', nombre: 'Albañilería (ALB)', arma: laminaDeAlbanileria },
  { tipo: 'VAN', nombre: 'Puertas, ventanas y canceles (VAN)', arma: laminaDeVanos },
  { tipo: 'ACA', nombre: 'Acabados (ACA)', arma: laminaDeAcabados },
  { tipo: 'ELE', nombre: 'Eléctrica (ELE)', arma: null },
  { tipo: 'HID', nombre: 'Hidráulica (HID)', arma: laminaDeAgua },
  { tipo: 'SAN', nombre: 'Sanitaria (SAN)', arma: laminaDeDrenaje },
];

const SIN_ELECTRICA = 'La eléctrica llega con los circuitos.';

const SIN_SERVICIO = 'Las láminas todavía no están disponibles: falta actualizar el servidor.';

const hoy = (): string => new Date().toLocaleDateString('es-MX', { day: '2-digit', month: '2-digit', year: 'numeric' });

export default function VentanaDeLaminas({ planoId, vista, puedeEditar, onCerrar }: Props) {
  const qc = useQueryClient();
  const siempre = { query: { refetchOnMount: 'always' as const } };
  const laminas = useVerLaminasApiV1PlanosPlanoIdLaminasGet(planoId, siempre);
  const trazos = useTrazosDePlanoApiV1PlanosPlanoIdTrazosGet(planoId);
  const vanos = useVanosDelPlanoApiV1PlanosPlanoIdVanosGet(planoId);
  const colocados = useArtefactosDelPlanoApiV1PlanosPlanoIdArtefactosGet(planoId);
  const features = trazos.data?.features;
  const plantillas = useListarPlantillasApiV1MuroPlantillasGet({
    query: { enabled: (features ?? []).some((f) => f.properties.muro_plantilla_id != null && !f.properties.muro_material) },
  });
  const [tipos, setTipos] = useState<ReadonlySet<TipoDeLamina>>(() => new Set(TIPOS.filter((t) => t.arma).map((t) => t.tipo)));
  const [papel, setPapel] = useState<Papel>('doble_carta');
  const [escala, setEscala] = useState<number | 'auto'>('auto');
  const [cantidades, setCantidades] = useState(false);
  const [fuentes, setFuentes] = useState<string | null>(null);
  const [acercada, setAcercada] = useState(false);
  const [avance, setAvance] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fuentesDeLaVista().then(setFuentes, (e: unknown) => setError((e as Error).message));
  }, []);
  useEffect(() => {
    const alTeclear = (e: KeyboardEvent) => e.key === 'Escape' && onCerrar();
    window.addEventListener('keydown', alTeclear);
    return () => window.removeEventListener('keydown', alTeclear);
  }, [onCerrar]);

  const refrescar = () => qc.invalidateQueries({ queryKey: getVerLaminasApiV1PlanosPlanoIdLaminasGetQueryKey(planoId) });
  const alFallar = { onError: (e: unknown) => setError((e as Error).message), onSuccess: () => { setError(null); void refrescar(); } };
  const guardarEjes = useGuardarEjesApiV1PlanosPlanoIdEjesPut({ mutation: alFallar });
  const fijarNorte = useFijarNorteApiV1PlanosPlanoIdNortePut({ mutation: alFallar });

  const datos = laminas.data;
  const norte = useMemo(
    () => (datos?.norte_grados == null ? null : norteComoSeVe(Number(datos.norte_grados), transformacionDeVista(vista).aplicar)),
    [datos, vista],
  );
  const listo = datos && features && vanos.data && colocados.data && !plantillas.isLoading;
  const armado = useMemo(() => {
    if (!listo) return null;
    const mpu = datos.m_por_unidad ?? 0;
    const dibujo = datosDelDibujo(features as unknown as readonly TrazoDeDatos[], colocados.data, {
      unidadesPorMetro: mpu > 0 ? 1 / mpu : 1,
      materialDePlantilla: new Map((plantillas.data ?? []).map((p) => [p.id, p.material])),
    });
    const deEscena: VanoDeEscena[] = vanos.data.map((v) => ({
      id: v.id, trazoId: v.trazo_id, x: v.x, y: v.y, angulo: v.angulo, anchoPlano: v.ancho_plano, grosorPlano: v.grosor_plano ?? undefined, tipo: v.tipo,
      clave: v.clave, piezas: v.piezas, bisagra: v.bisagra, ladoHoja: v.lado_hoja, aperturaGrados: v.apertura_grados, comoAbre: v.como_abre,
    }));
    const entrada = { datos, dibujo, vanos: deEscena, vista, papel, escala, cantidades, colocados: colocados.data };
    // Se arman todas, marcadas o no: así la que no tiene nada en esta hoja sale apagada y dice por qué.
    const todas = new Map(TIPOS.flatMap((t) => (t.arma ? [[t.tipo, t.arma(entrada)] as const] : [])));
    const hechas = [...todas].filter(([tipo]) => tipos.has(tipo)).map(([, h]) => h);
    const vacias = new Map([...todas].flatMap(([tipo, h]) => (h.laminas.length === 0 && h.motivo ? [[tipo, h.motivo] as const] : [])));
    const juego = armarJuego(hechas.flatMap((h) => h.laminas), { datos, papel, fecha: hoy(), norte });
    return {
      juego, vacias, escala: hechas.find((h) => h.escala !== null)?.escala ?? null,
      motivos: [...new Set(hechas.flatMap((h) => (h.motivo ? [h.motivo] : [])))],
    };
  }, [listo, datos, features, vanos.data, colocados.data, plantillas.data, tipos, papel, escala, cantidades, vista, norte]);

  const descargar = async (juego: readonly LaminaArmada[]) => {
    setError(null);
    setAvance(`Armando lámina 1 de ${juego.length}…`);
    try {
      const pdf = await generarPdf(juego, papel, (hechas) => hechas < juego.length && setAvance(`Armando lámina ${hechas + 1} de ${juego.length}…`));
      const url = URL.createObjectURL(new Blob([pdf], { type: 'application/pdf' }));
      const enlace = document.createElement('a');
      enlace.href = url;
      enlace.download = `laminas-${[...new Set(juego.map((l) => l.clave))].join('-')}.pdf`;
      enlace.click();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch (e) {
      setError(`No se pudo armar el PDF: ${(e as Error).message}`);
    } finally {
      setAvance(null);
    }
  };

  // La web se publica antes que el servidor: mientras no tenga la ruta, contesta el 404 de ruta que no existe.
  const sinServicio = laminas.error instanceof ErrorApi && laminas.error.status === 404 && laminas.error.message === 'Not Found';
  const fallo = sinServicio ? null : (laminas.error ?? trazos.error ?? vanos.error ?? colocados.error);
  // Sin ninguna lámina que enseñar, el porqué ocupa la vista previa; con alguna, lo que no salió se dice arriba de ella.
  const motivo = sinServicio ? SIN_SERVICIO : datos?.motivo_sin_laminas ?? (armado && armado.juego.length === 0 && armado.motivos.length ? armado.motivos.join('. ') : null);
  /** Por qué no se puede marcar una lámina; `null`: sí se puede. Con la hoja entera sin láminas, el porqué ya está en la vista previa. */
  const apagada = (tipo: TipoDeLamina) => (tipo === 'ELE' ? SIN_ELECTRICA : datos?.motivo_sin_laminas ? null : (armado?.vacias.get(tipo) ?? null));

  return (
    <div className="scrim">
      <div className="modal laminas" role="dialog" aria-modal="true" aria-label="Láminas">
        <div className="sheet__header">
          <h2 className="sheet__title">Láminas</h2>
          <button type="button" className="btn btn--ghost btn--icon" onClick={onCerrar} aria-label="Cerrar">
            ✕
          </button>
        </div>
        <div className="sheet__body laminas__cuerpo">
          <div className="laminas__opciones">
            <fieldset className="laminas__grupo">
              <legend>Qué láminas</legend>
              {TIPOS.map((t) => {
                const porQue = apagada(t.tipo);
                return (
                  <div key={t.tipo}>
                    <label className="laminas__casilla">
                      <input
                        type="checkbox"
                        checked={tipos.has(t.tipo) && porQue === null}
                        disabled={porQue !== null}
                        aria-describedby={porQue ? `lamina-${t.tipo}` : undefined}
                        onChange={(e) => setTipos((s) => new Set(e.target.checked ? [...s, t.tipo] : [...s].filter((x) => x !== t.tipo)))}
                      />
                      {t.nombre}
                    </label>
                    {porQue && <p id={`lamina-${t.tipo}`} className="laminas__nota laminas__porque">{porQue}</p>}
                  </div>
                );
              })}
              {datos?.instalaciones?.hay_gas && <p className="laminas__nota">El gas todavía no tiene lámina.</p>}
            </fieldset>
            <label className="field">
              <span className="field__label">Papel</span>
              <select className="input" value={papel} onChange={(e) => setPapel(e.target.value as Papel)}>
                {(Object.keys(PAPELES) as Papel[]).map((p) => (
                  <option key={p} value={p}>{PAPELES[p].nombre}</option>
                ))}
              </select>
            </label>
            <label className="field">
              <span className="field__label">Escala</span>
              <select className="input" value={String(escala)} onChange={(e) => setEscala(e.target.value === 'auto' ? 'auto' : Number(e.target.value))}>
                <option value="auto">{escala === 'auto' && armado?.escala ? `Automática (1:${armado.escala})` : 'Automática'}</option>
                {ESCALAS.map((e) => (
                  <option key={e} value={e}>1:{e}</option>
                ))}
              </select>
            </label>
            <label className="laminas__casilla">
              <input type="checkbox" checked={cantidades} onChange={(e) => setCantidades(e.target.checked)} />
              Con cantidades
            </label>
            <button
              type="button"
              className="btn btn--primary"
              disabled={sinServicio || !armado?.juego.length || avance !== null}
              onClick={() => armado && void descargar(armado.juego)}
            >
              Descargar PDF
            </button>
            {avance && <p role="status" className="laminas__nota">{avance}</p>}
            {Boolean(error || fallo) && <ErrorBanner mensaje={error ?? (fallo as unknown as Error).message} />}
            {datos && !datos.motivo_sin_laminas && ((datos.avisos?.length ?? 0) > 0 || (datos.sin_capturar?.length ?? 0) > 0) && (
              <ul className="laminas__avisos" aria-label="Pendientes de la hoja">
                {datos.avisos?.map((a) => <li key={a}>{a}</li>)}
                {(datos.sin_capturar?.length ?? 0) > 0 && <li>Sin capturar: {datos.sin_capturar!.join(', ')}.</li>}
              </ul>
            )}
            {datos && !datos.motivo_sin_laminas && (
              <EjesYNorte
                datos={datos}
                vista={vista}
                norte={norte}
                puedeEditar={puedeEditar}
                guardando={guardarEjes.isPending || fijarNorte.isPending}
                onGuardarEjes={(ejes) => guardarEjes.mutate({ planoId, data: { ejes } })}
                onGuardarNorte={(grados) => fijarNorte.mutate({ planoId, data: { norte_grados: grados } })}
              />
            )}
          </div>
          <div className="laminas__vista">
            {motivo ? (
              <p className="laminas__motivo">{motivo}</p>
            ) : !armado || fuentes === null ? (
              <p className="laminas__nota">{fallo ? '' : 'Armando la vista previa…'}</p>
            ) : armado.juego.length === 0 ? (
              <p className="laminas__nota">Elige al menos una lámina.</p>
            ) : (
              <>
                <button type="button" className="btn btn--sm" aria-pressed={acercada} onClick={() => setAcercada((a) => !a)}>
                  {acercada ? 'Ver completa' : 'Ver de cerca'}
                </button>
                {armado.juego.map((l) => (
                  <Previa key={`${l.clave}-${l.numero}`} lamina={l} papel={papel} fuentes={fuentes} acercada={acercada} />
                ))}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function Previa({ lamina, papel, fuentes, acercada }: { lamina: LaminaArmada; papel: Papel; fuentes: string; acercada: boolean }) {
  // Todo el texto del SVG sale escapado de `documentoSvg`.
  const svg = useMemo(() => documentoSvg(lamina.nodos, papel, fuentes), [lamina, papel, fuentes]);
  return (
    <figure className="laminas__previa">
      <figcaption>
        {lamina.clave} · {lamina.titulo} · {lamina.numero} de {lamina.total} · {lamina.escala}
      </figcaption>
      <div className="laminas__marco" tabIndex={0} aria-label={`Vista previa de ${lamina.clave}, ${lamina.numero} de ${lamina.total}`}>
        <div className={acercada ? 'laminas__hoja is-acercada' : 'laminas__hoja'} dangerouslySetInnerHTML={{ __html: svg }} />
      </div>
    </figure>
  );
}
