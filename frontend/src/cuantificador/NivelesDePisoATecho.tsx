/**
 * Los niveles por altura de piso a techo en el Cuantificador (D-662): una pestaña por nivel sobre el plano, la fila del nivel activo y el alta de un nivel.
 *
 * Un nivel es una losa con su altura de piso a techo; la planta (planta baja, planta alta, azotea) conserva sus hojas y su capítulo del presupuesto. El número lo pone el servidor
 * de abajo hacia arriba y se recorre al agregar uno. Elegir un nivel no cambia ningún dato: lo que se trace después nace con su altura. Solo Control de obra escribe; los demás leen.
 * Cambiar la altura de un nivel no toca nada medido: avisa cuántos muros siguen con la de antes y ofrece actualizarlos (menos los que traen su alto a mano).
 */

import { Settings } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { queryClient } from '@/app/queryClient';
import { useGuardarNivelDeObraApiV1ObrasObraIdNivelesNivelIdPut } from '@/api/generado/niveles-de-obra/niveles-de-obra';
import {
  useActualizarMurosDelNivelApiV1NivelesDePisoATechoNivelIdMurosActualizarPost,
  useCambiarNivelApiV1NivelesDePisoATechoNivelIdPut,
  useDarDeAltaNivelApiV1ObrasObraIdNivelesDePisoATechoPost,
  useMurosDelNivelApiV1NivelesDePisoATechoNivelIdMurosGet,
  useNivelesDePisoATechoApiV1ObrasObraIdNivelesDePisoATechoGet,
  useQuitarNivelApiV1NivelesDePisoATechoNivelIdDelete,
} from '@/api/generado/niveles-de-piso-a-techo/niveles-de-piso-a-techo';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { Sheet } from '@/lib/Sheet';
import {
  ALTA_VACIA,
  alturaTecleada,
  avisoDeMuros,
  candidatosDeArranque,
  hojasParaElNivel,
  nombreDeLaPartida,
  nombreDeLaPlanta,
  partesDeLaEtiqueta,
  peticionDeAlta,
  plantasPorDarDeAlta,
  textoDeMetros,
  textoDelArranque,
  type BorradorDeAlta,
} from './nivelesDePisoATecho';
import type { NivelDePisoATecho, NivelesDeLaObra } from './tiposDeNiveles';

/** Lo que cambia al tocar un nivel: sus muros, sus losas, las cantidades que dependen de ellos y las hojas. */
export function refrescarNivelesDePisoATecho(): void {
  void queryClient.invalidateQueries({
    predicate: (q) => /niveles|planos|zonas-de-losa|cuantificacion|trazos|actividades|tomas|rastro/.test(JSON.stringify(q.queryKey)),
  });
}

function mensaje(err: unknown, defecto: string): string {
  return err instanceof Error ? err.message : defecto;
}

export function useNivelesDeLaObra(obraId: string) {
  return useNivelesDePisoATechoApiV1ObrasObraIdNivelesDePisoATechoGet(obraId, { query: { enabled: obraId !== '' } });
}

interface BarraProps {
  readonly niveles: NivelesDeLaObra | undefined;
  readonly plantaId: string | null;
  readonly activoId: string | null;
  readonly puedeEditar: boolean;
  /** Elegir una pestaña: el llamador lleva a la hoja del nivel y lo deja activo para lo que se trace. */
  readonly onElegir: (n: NivelDePisoATecho) => void;
  readonly onAgregar: () => void;
}

/** Una pestaña por nivel, de abajo hacia arriba: «0 CIM +0.00», «1 PB +3.00». Una planta sin niveles dados de alta cuenta como un nivel. */
export function BarraDeNivelesDePisoATecho({ niveles, plantaId, activoId, puedeEditar, onElegir, onAgregar }: BarraProps) {
  const lista = niveles?.niveles ?? [];
  if (lista.length === 0 && !puedeEditar) return null;
  return (
    <div className="niveles" role="group" aria-label="Niveles de la obra" data-testid="barra-de-niveles">
      {lista.map((n) => {
        const activo = n.id !== null ? n.id === activoId : n.planta_id === plantaId && activoId === null;
        const { numero, resto } = partesDeLaEtiqueta(n.etiqueta);
        return (
          <span key={n.id ?? `planta-${n.planta_id}`} className={activo ? 'niveles__nivel is-activo' : 'niveles__nivel'} data-nivel={n.numero}>
            <button
              type="button"
              className="niveles__boton"
              aria-pressed={activo}
              title={`${n.nombre}${n.hoja ? ` · hoja ${n.hoja}` : ''}`}
              onClick={() => onElegir(n)}
            >
              <span className="mono niveles__numero">{numero}</span> {resto}
            </button>
          </span>
        );
      })}
      {puedeEditar && (
        <button type="button" className="btn btn--ghost niveles__mas" onClick={onAgregar}>
          + Nivel
        </button>
      )}
    </div>
  );
}

interface FilaProps {
  readonly nivel: NivelDePisoATecho;
  readonly niveles: NivelesDeLaObra;
  readonly puedeEditar: boolean;
  /** Abre las cotas de la planta del nivel (la planta guarda el piso, el entrepiso y el espesor que sus niveles heredan). */
  readonly onPlanta?: (plantaId: string) => void;
  /** «Dibujar losa»: el polígono que se trace nace como la losa de este nivel. */
  readonly onDibujarLosa?: (n: NivelDePisoATecho) => void;
  readonly onAviso: (texto: string) => void;
  readonly compacta?: boolean;
}

/** La fila de un nivel: su hoja, dónde arranca, su altura de piso a techo (editable), su piso, su partida y su losa. */
export function DatosDelNivel({ nivel, niveles, puedeEditar, onPlanta, onDibujarLosa, onAviso, compacta = false }: FilaProps) {
  const cambiar = useCambiarNivelApiV1NivelesDePisoATechoNivelIdPut<ErrorApi>();
  const quitar = useQuitarNivelApiV1NivelesDePisoATechoNivelIdDelete<ErrorApi>();
  const [altura, setAltura] = useState(() => textoDeAltura(nivel));
  const [error, setError] = useState<string | null>(null);
  const [atrasados, setAtrasados] = useState<number | null>(null);
  const [alturaAnterior, setAlturaAnterior] = useState<string | null>(null);
  const [verMuros, setVerMuros] = useState(false);
  const [confirmarBaja, setConfirmarBaja] = useState<string | null>(null);

  const alturaGuardada = textoDeAltura(nivel);
  useEffect(() => {
    setAltura(alturaGuardada);
  }, [nivel.id, alturaGuardada]);

  if (nivel.id === null) {
    return (
      <div className="nivel-datos" data-testid="datos-del-nivel">
        <div className="nivel-datos__titulo">
          <b>{nivel.nombre}</b>
          <span className="text-mute text-xs"> · sin niveles dados de alta: se mide con las cotas de la planta</span>
        </div>
        {onPlanta && (
          <button type="button" className="btn btn--ghost" onClick={() => onPlanta(nivel.planta_id)}>
            Cotas de la planta {nivel.planta_clave}
          </button>
        )}
      </div>
    );
  }
  const id = nivel.id;
  const hojas = hojasParaElNivel(niveles.hojas, nivel.planta_id);
  const candidatos = candidatosDeArranque(niveles.niveles, niveles.plantas, nivel.planta_id, id);
  const sugerida = nivel.partida_sugerida_id ? niveles.partidas.find((p) => p.id === nivel.partida_sugerida_id) : undefined;

  async function guardar(cambios: Parameters<typeof cambiar.mutateAsync>[0]['data'], previo?: string | null) {
    setError(null);
    try {
      const r = await cambiar.mutateAsync({ nivelId: id, data: cambios });
      refrescarNivelesDePisoATecho();
      const muros = Array.isArray(r.muros_con_la_altura_de_antes) ? r.muros_con_la_altura_de_antes.length : 0;
      setAtrasados(muros);
      setAlturaAnterior(previo ?? null);
      onAviso(`Nivel ${r.numero} guardado.`);
    } catch (err) {
      setError(mensaje(err, 'No se pudo guardar el nivel.'));
    }
  }

  function guardarAltura() {
    const t = alturaTecleada(altura);
    if (!t.ok) {
      setError(t.error);
      return;
    }
    if (t.valor === null || Number(t.valor) === Number(nivel.altura_m)) return;
    void guardar({ altura_libre_m: t.valor }, nivel.altura_m);
  }

  return (
    <div className={compacta ? 'nivel-datos nivel-datos--compacta' : 'nivel-datos'} data-testid="datos-del-nivel" data-nivel={nivel.numero}>
      <div className="nivel-datos__titulo">
        <b>
          Nivel {nivel.numero} · {nivel.nombre}
        </b>
        <span className="text-mute text-xs">
          {' '}
          · planta {nivel.planta_clave} · {nivel.n_muros} {nivel.n_muros === 1 ? 'muro' : 'muros'}
        </span>
      </div>
      <div className="nivel-datos__campos">
        <label className="nivel-datos__campo">
          <span className="text-xs text-mute">Piso a techo</span>
          <span className="nivel-datos__valor">
            <input
              className="input mono nivel-datos__num"
              inputMode="decimal"
              aria-label={`Piso a techo del nivel ${nivel.numero}`}
              value={altura}
              disabled={!puedeEditar || nivel.planta_tipo === 'cimentacion'}
              onChange={(e) => setAltura(e.target.value)}
              onBlur={guardarAltura}
              onKeyDown={(e) => {
                if (e.key === 'Enter') guardarAltura();
              }}
            />{' '}
            m
          </span>
        </label>
        <div className="nivel-datos__campo">
          <span className="text-xs text-mute">Piso</span>
          <span className="mono" data-testid="piso-del-nivel">
            +{Number(nivel.piso_m).toFixed(2)} m{nivel.ajusta_piso ? ' (ajustado)' : ''}
          </span>
        </div>
        <label className="nivel-datos__campo">
          <span className="text-xs text-mute">Hoja</span>
          <select
            className="select"
            aria-label={`Hoja del nivel ${nivel.numero}`}
            value={nivel.plano_id ?? ''}
            disabled={!puedeEditar || hojas.length === 0}
            onChange={(e) => e.target.value !== '' && void guardar({ plano_id: e.target.value })}
          >
            {nivel.plano_id === null && <option value="">Sin hoja</option>}
            {hojas.map((h) => (
              <option key={h.id} value={h.id}>
                {h.nombre}
              </option>
            ))}
          </select>
        </label>
        {nivel.planta_tipo !== 'cimentacion' && (
          <label className="nivel-datos__campo">
            <span className="text-xs text-mute">Arranca en</span>
            <select
              className="select"
              aria-label={`Arranca en, nivel ${nivel.numero}`}
              value={nivel.arranque_elegido ? (nivel.arranca_en[0]?.id ?? '') : ''}
              disabled={!puedeEditar}
              onChange={(e) => void guardar({ arranca_en_id: e.target.value === '' ? null : e.target.value })}
            >
              <option value="">{nivel.arranque_pendiente ? 'Elige el nivel' : 'Se infiere'}</option>
              {candidatos.map((c) => (
                <option key={c.id} value={c.id ?? ''}>
                  {c.etiqueta}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="nivel-datos__campo">
          <span className="text-xs text-mute">Partida de la losa</span>
          <select
            className="select"
            aria-label={`Partida de la losa del nivel ${nivel.numero}`}
            value={nivel.nodo_id ?? ''}
            disabled={!puedeEditar}
            onChange={(e) => void guardar({ nodo_id: e.target.value === '' ? null : e.target.value })}
          >
            <option value="">Sin partida</option>
            {niveles.partidas.map((p) => (
              <option key={p.id} value={p.id}>
                {nombreDeLaPartida(p)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="text-xs nivel-datos__nota" data-testid="arranque-del-nivel">
        {textoDelArranque(nivel)}
        {nivel.nodo_id ? ' · su losa y el acero de los castillos que arrancan sobre ella van a esa partida' : ''}
      </div>
      {nivel.faltas.length > 0 && (
        <ul className="nivel-datos__faltas text-xs" data-testid="faltas-del-nivel">
          {nivel.faltas.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      )}
      {error && <ErrorBanner mensaje={error} />}
      {atrasados !== null && atrasados > 0 && (
        <div className="nivel-datos__aviso text-sm" role="status" data-testid="muros-con-la-altura-de-antes">
          {avisoDeMuros(atrasados, alturaAnterior)}.{' '}
          <button type="button" className="btn btn--ghost" onClick={() => setVerMuros(true)}>
            Ver y actualizar
          </button>
        </div>
      )}
      <div className="nivel-datos__acciones">
        {puedeEditar && onDibujarLosa && nivel.planta_tipo !== 'cimentacion' && (
          <button type="button" className="btn btn--ghost" onClick={() => onDibujarLosa(nivel)}>
            Dibujar losa{nivel.n_poligonos > 0 ? ` (${nivel.n_poligonos} dibujada${nivel.n_poligonos === 1 ? '' : 's'})` : ''}
          </button>
        )}
        {puedeEditar && sugerida && (
          <button type="button" className="btn btn--ghost" onClick={() => void guardar({ nodo_id: sugerida.id })}>
            Usar {nombreDeLaPartida(sugerida)}
          </button>
        )}
        {puedeEditar && nivel.n_muros > 0 && (
          <button type="button" className="btn btn--ghost" onClick={() => setVerMuros(true)}>
            Muros del nivel
          </button>
        )}
        {onPlanta && (
          <button type="button" className="btn btn--ghost" aria-label={`Cotas de la planta ${nivel.planta_clave}`} onClick={() => onPlanta(nivel.planta_id)}>
            <Settings size={13} aria-hidden /> Planta {nivel.planta_clave}
          </button>
        )}
        {puedeEditar && (
          <button
            type="button"
            className="btn btn--ghost"
            onClick={() =>
              void quitar.mutateAsync({ nivelId: id, params: { confirmar: confirmarBaja !== null } }).then(
                () => {
                  setConfirmarBaja(null);
                  refrescarNivelesDePisoATecho();
                  onAviso(`Nivel ${nivel.numero} quitado.`);
                },
                (err: unknown) => {
                  setConfirmarBaja(mensaje(err, 'No se pudo quitar el nivel.'));
                  setError(mensaje(err, 'No se pudo quitar el nivel.'));
                },
              )
            }
          >
            {confirmarBaja !== null ? 'Quitar igual' : 'Quitar nivel'}
          </button>
        )}
      </div>
      {verMuros && <ActualizarMuros nivel={nivel} puedeEditar={puedeEditar} onCerrar={() => setVerMuros(false)} onAviso={onAviso} />}
    </div>
  );
}

function textoDeAltura(n: NivelDePisoATecho): string {
  return n.altura_m === null ? '' : String(Number(n.altura_m));
}

interface ActualizarProps {
  readonly nivel: NivelDePisoATecho;
  readonly puedeEditar: boolean;
  readonly onCerrar: () => void;
  readonly onAviso: (texto: string) => void;
}

/** La vista previa de «actualizar los muros del nivel»: cuáles siguen con otra altura, con sus m² por cara antes y después. Los de alto a mano no se tocan. */
function ActualizarMuros({ nivel, puedeEditar, onCerrar, onAviso }: ActualizarProps) {
  const id = nivel.id ?? '';
  const previa = useMurosDelNivelApiV1NivelesDePisoATechoNivelIdMurosGet(id, { query: { enabled: id !== '' } });
  const actualizar = useActualizarMurosDelNivelApiV1NivelesDePisoATechoNivelIdMurosActualizarPost<ErrorApi>();
  const [error, setError] = useState<string | null>(null);
  const cambian = previa.data?.con_cambio ?? [];
  const antes = cambian.reduce((s, m) => s + Number(m.m2_por_cara_antes), 0);
  const despues = cambian.reduce((s, m) => s + Number(m.m2_por_cara_despues), 0);

  async function alActualizar() {
    setError(null);
    try {
      const r = await actualizar.mutateAsync({ nivelId: id });
      refrescarNivelesDePisoATecho();
      onAviso(`${r.actualizados} ${r.actualizados === 1 ? 'muro actualizado' : 'muros actualizados'} a ${textoDeMetros(nivel.altura_m)}.`);
      onCerrar();
    } catch (err) {
      setError(mensaje(err, 'No se pudieron actualizar los muros.'));
    }
  }

  return (
    <Sheet titulo={`Muros del nivel ${nivel.numero}`} subtitulo={`${nivel.nombre} · ${textoDeMetros(nivel.altura_m)} de piso a techo`} onCerrar={onCerrar}>
      <div className="sheet__body col gap-12" data-testid="muros-del-nivel">
        {error && <ErrorBanner mensaje={error} />}
        {previa.isLoading && <p className="text-mute text-sm">Calculando…</p>}
        {previa.data && cambian.length === 0 && <p className="text-sm">Todos los muros del nivel ya están a {textoDeMetros(nivel.altura_m)}.</p>}
        {cambian.length > 0 && (
          <>
            <p className="text-sm">
              {cambian.length} {cambian.length === 1 ? 'muro sigue' : 'muros siguen'} con otra altura. Pasan de <b className="mono">{antes.toFixed(1)} m²</b> a{' '}
              <b className="mono">{despues.toFixed(1)} m²</b> por cara, sin descontar vanos.
            </p>
            <table className="tabla" aria-label="Muros que cambian">
              <thead>
                <tr>
                  <th>Largo</th>
                  <th>Antes</th>
                  <th>Después</th>
                </tr>
              </thead>
              <tbody>
                {cambian.map((m) => (
                  <tr key={m.trazo_id}>
                    <td className="mono">{textoDeMetros(m.largo_m)}</td>
                    <td className="mono">
                      {textoDeMetros(m.altura_antes_m)} · {Number(m.m2_por_cara_antes).toFixed(1)} m²
                    </td>
                    <td className="mono">
                      {textoDeMetros(m.altura_despues_m)} · {Number(m.m2_por_cara_despues).toFixed(1)} m²
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
        {previa.data && previa.data.con_alto_a_mano > 0 && (
          <p className="text-mute text-xs">
            {previa.data.con_alto_a_mano} {previa.data.con_alto_a_mano === 1 ? 'muro trae' : 'muros traen'} su alto a mano: no se tocan.
          </p>
        )}
      </div>
      <div className="sheet__footer row gap-8" style={{ padding: 12, justifyContent: 'flex-end' }}>
        <button type="button" className="btn btn--ghost" onClick={onCerrar}>
          Cerrar
        </button>
        {puedeEditar && cambian.length > 0 && (
          <button type="button" className="btn btn--primary" disabled={actualizar.isPending} onClick={() => void alActualizar()}>
            {actualizar.isPending ? 'Actualizando…' : `Actualizar ${cambian.length} ${cambian.length === 1 ? 'muro' : 'muros'}`}
          </button>
        )}
      </div>
    </Sheet>
  );
}

interface AltaProps {
  readonly obraId: string;
  readonly niveles: NivelesDeLaObra;
  /** La planta y la hoja con que abre el formulario: las de la hoja que está abierta. */
  readonly plantaId: string | null;
  readonly planoId: string;
  readonly onCerrar: () => void;
  readonly onCreado: (nivel: NivelDePisoATecho) => void;
  readonly onAviso: (texto: string) => void;
}

/** «+ Nivel»: planta, hoja, sobre qué losa arranca, altura de piso a techo y partida. El número sale solo. */
export function AltaDeNivel({ obraId, niveles, plantaId, planoId, onCerrar, onCreado, onAviso }: AltaProps) {
  const [b, setB] = useState<BorradorDeAlta>({ ...ALTA_VACIA, plantaId: plantaId ?? '', planoId });
  const [error, setError] = useState<string | null>(null);
  const crear = useDarDeAltaNivelApiV1ObrasObraIdNivelesDePisoATechoPost<ErrorApi>();
  const guardarPlanta = useGuardarNivelDeObraApiV1ObrasObraIdNivelesNivelIdPut<ErrorApi>();
  const porDarDeAlta = plantasPorDarDeAlta(niveles.catalogo, niveles.plantas);
  const cambiar = (parcial: Partial<BorradorDeAlta>) => setB((x) => ({ ...x, ...parcial }));
  const esDelCatalogo = b.plantaId.startsWith('catalogo:');
  const planta = niveles.plantas.find((p) => p.id === b.plantaId) ?? null;
  const plantaIdReal = esDelCatalogo ? '' : b.plantaId;
  const hojas = hojasParaElNivel(niveles.hojas, plantaIdReal === '' ? null : plantaIdReal);
  const candidatos = candidatosDeArranque(niveles.niveles, niveles.plantas, plantaIdReal === '' ? null : plantaIdReal);

  async function alEnviar(e: FormEvent) {
    e.preventDefault();
    setError(null);
    let plantaDeAlta = b.plantaId;
    try {
      if (esDelCatalogo) {
        // La planta del catálogo que la obra aún no usa se da de alta primero (cimentación = 0, azotea la numera el sistema); sin cotas: el nivel trae su altura.
        const c = niveles.catalogo.find((x) => `catalogo:${x.id}` === b.plantaId);
        if (!c) return;
        const tipo = c.numero_de_nivel === 0 ? 'cimentacion' : 'planta';
        const r = await guardarPlanta.mutateAsync({ obraId, nivelId: c.id, data: { tipo } });
        plantaDeAlta = r.id;
      }
      const p = peticionDeAlta({ ...b, plantaId: plantaDeAlta }, esDelCatalogo ? null : planta);
      if (!p.ok) {
        setError(p.error);
        return;
      }
      const nuevo = await crear.mutateAsync({ obraId, data: p.datos });
      refrescarNivelesDePisoATecho();
      onAviso(`Nivel ${nuevo.numero} agregado.`);
      onCreado(nuevo);
      onCerrar();
    } catch (err) {
      setError(mensaje(err, 'No se pudo agregar el nivel.'));
    }
  }

  return (
    <Sheet titulo="Agregar un nivel" subtitulo="Una losa con su altura de piso a techo" onCerrar={onCerrar}>
      <form onSubmit={(e) => void alEnviar(e)} data-testid="alta-de-nivel">
        <div className="sheet__body col gap-12">
          {error && <ErrorBanner mensaje={error} />}
          <p className="text-mute text-xs">El número sale solo, de abajo hacia arriba: al agregar un nivel, los de arriba se recorren.</p>
          <div className="field">
            <label className="field__label" htmlFor="alta-planta">
              Planta
            </label>
            <select id="alta-planta" className="select" value={b.plantaId} onChange={(e) => cambiar({ plantaId: e.target.value, arrancaEnId: '' })}>
              <option value="">Elige la planta</option>
              {niveles.plantas.map((p) => (
                <option key={p.id} value={p.id}>
                  {nombreDeLaPlanta(p)}
                </option>
              ))}
              {porDarDeAlta.map((c) => (
                <option key={c.id} value={`catalogo:${c.id}`}>
                  {nombreDeLaPlanta(c)} (se da de alta en la obra)
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label className="field__label" htmlFor="alta-hoja">
              Plano
            </label>
            <select id="alta-hoja" className="select" value={b.planoId} onChange={(e) => cambiar({ planoId: e.target.value })}>
              <option value="">Sin plano todavía</option>
              {hojas.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.nombre}
                </option>
              ))}
              {esDelCatalogo && niveles.hojas.filter((h) => h.nivel_de_obra_id === null).map((h) => <option key={h.id} value={h.id}>{h.nombre}</option>)}
            </select>
          </div>
          <div className="field">
            <label className="field__label" htmlFor="alta-arranque">
              Arranca en
            </label>
            <select id="alta-arranque" className="select" value={b.arrancaEnId} onChange={(e) => cambiar({ arrancaEnId: e.target.value })}>
              <option value="">Se infiere de la planta de abajo</option>
              {candidatos.map((c) => (
                <option key={c.id} value={c.id ?? ''}>
                  {c.etiqueta}
                </option>
              ))}
            </select>
            <div className="field__hint">La losa sobre la que se apoya: de ella sale su piso y ahí se paga el acero de sus castillos.</div>
          </div>
          <div className="field">
            <label className="field__label" htmlFor="alta-altura">
              Piso a techo (m)
            </label>
            <input id="alta-altura" className="input mono" inputMode="decimal" value={b.altura} onChange={(e) => cambiar({ altura: e.target.value })} />
            <div className="field__hint">
              {planta?.altura_libre_m ? `Vacía toma la de la planta: ${textoDeMetros(planta.altura_libre_m)}.` : 'La altura que toman los muros del nivel.'}
            </div>
          </div>
          <div className="field">
            <label className="field__label" htmlFor="alta-partida">
              Partida de la losa
            </label>
            <select id="alta-partida" className="select" value={b.nodoId} onChange={(e) => cambiar({ nodoId: e.target.value })}>
              <option value="">Sin partida todavía</option>
              {niveles.partidas.map((p) => (
                <option key={p.id} value={p.id}>
                  {nombreDeLaPartida(p)}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label className="field__label" htmlFor="alta-nombre">
              Nombre (opcional)
            </label>
            <input id="alta-nombre" className="input" value={b.nombre} onChange={(e) => cambiar({ nombre: e.target.value })} />
          </div>
        </div>
        <div className="sheet__footer row gap-8" style={{ padding: 12, justifyContent: 'flex-end' }}>
          <button type="button" className="btn btn--ghost" onClick={onCerrar}>
            Cancelar
          </button>
          <button type="submit" className="btn btn--primary" disabled={crear.isPending || guardarPlanta.isPending}>
            {crear.isPending ? 'Agregando…' : 'Agregar nivel'}
          </button>
        </div>
      </form>
    </Sheet>
  );
}

interface ListaProps {
  readonly obraId: string;
  readonly puedeEditar: boolean;
  readonly onPlanta: (plantaId: string) => void;
  readonly onAviso: (texto: string) => void;
  readonly onAgregar: () => void;
}

/** Todos los niveles de la obra con los mismos campos que la fila del Trazo (pestaña Planos): se muestra y se edita lo mismo. */
export function ListaDeNivelesDeLaObra({ obraId, puedeEditar, onPlanta, onAviso, onAgregar }: ListaProps) {
  const consulta = useNivelesDeLaObra(obraId);
  const datos = consulta.data;
  if (!datos) return null;
  return (
    <section className="planos__niveles" aria-label="Niveles de la obra" data-testid="niveles-de-la-obra">
      <div className="row gap-8" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
        <h3 className="text-sm">Niveles de piso a techo</h3>
        {puedeEditar && (
          <button type="button" className="btn btn--ghost" onClick={onAgregar}>
            + Nivel
          </button>
        )}
      </div>
      {datos.niveles.map((n) => (
        <DatosDelNivel
          key={n.id ?? `planta-${n.planta_id}`}
          nivel={n}
          niveles={datos}
          puedeEditar={puedeEditar}
          onPlanta={onPlanta}
          onAviso={onAviso}
          compacta
        />
      ))}
    </section>
  );
}
