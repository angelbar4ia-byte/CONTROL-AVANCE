/**
 * Los niveles por altura de piso a techo en el Cuantificador (D-662): una pestaña por nivel sobre el plano, la fila del nivel activo y el alta de un nivel.
 *
 * Un nivel es una losa con su altura de piso a techo; la planta (planta baja, planta alta, azotea) conserva sus hojas y su capítulo del presupuesto. El número lo pone el servidor
 * de abajo hacia arriba y se recorre al agregar uno. Elegir un nivel no cambia ningún dato: lo que se trace después nace con su altura. Solo Control de obra escribe; los demás leen.
 * Cambiar la altura de un nivel no toca nada medido: avisa cuántos muros siguen con la de antes y ofrece actualizarlos (menos los que traen su alto a mano).
 */

import { useEffect, useRef, useState, type FormEvent } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { queryClient } from '@/app/queryClient';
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
  arranqueInferido,
  avisoDeMuros,
  candidatosDeArranque,
  dosDecimales,
  nivelDeAbajoSinAlta,
  hojasParaElNivel,
  nombreDeLaPartida,
  nombreDeLaPlanta,
  partesDeLaEtiqueta,
  peticionDeAlta,
  plantasPorDarDeAlta,
  textoDeMetros,
  textoDelArranque,
  tituloDeCotas,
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
  /** En la pestaña Planos: una línea por nivel que se abre con los mismos campos. */
  readonly compacta?: boolean;
}

/** Un campo que falta se marca en el campo mismo: borde y una frase corta en su lista («Elige la losa»). */
function claseDelCampo(falta: boolean): string {
  return falta ? 'select nivel-linea__select is-falta' : 'select nivel-linea__select';
}

/**
 * Los datos de un nivel en UNA línea bajo las pestañas: piso a techo, piso, plano, sobre qué arranca, losa (partida) y las acciones; lo menos usado va en «⋯». Lo que falta se
 * marca en el campo, no en una lista. En teléfono la línea es «4.20 m · piso +0.00» y se abre a los campos; en Planos cada nivel es una línea que abre lo mismo.
 */
export function DatosDelNivel({ nivel, niveles, puedeEditar, onPlanta, onDibujarLosa, onAviso, compacta = false }: FilaProps) {
  const cambiar = useCambiarNivelApiV1NivelesDePisoATechoNivelIdPut<ErrorApi>();
  const quitar = useQuitarNivelApiV1NivelesDePisoATechoNivelIdDelete<ErrorApi>();
  const [altura, setAltura] = useState(() => textoDeAltura(nivel));
  const [error, setError] = useState<string | null>(null);
  const [atrasados, setAtrasados] = useState<number | null>(null);
  const [alturaAnterior, setAlturaAnterior] = useState<string | null>(null);
  const [verMuros, setVerMuros] = useState(false);
  const [confirmarBaja, setConfirmarBaja] = useState<string | null>(null);
  const [abierto, setAbierto] = useState(false);
  const [menu, setMenu] = useState(false);
  // Enter y salir del campo mandan el mismo valor: solo se guarda una vez (si no, la segunda respuesta, ya sin muros atrasados, borraría el aviso).
  const enviada = useRef<string | null>(null);

  const alturaGuardada = textoDeAltura(nivel);
  useEffect(() => {
    setAltura(alturaGuardada);
    enviada.current = null;
  }, [nivel.id, alturaGuardada]);

  if (nivel.id === null) return <NivelSinAlta nivel={nivel} niveles={niveles} puedeEditar={puedeEditar} compacta={compacta} onAviso={onAviso} />;
  const id = nivel.id;
  const hojas = hojasParaElNivel(niveles.hojas, nivel.planta_id);
  const candidatos = candidatosDeArranque(niveles.niveles, niveles.plantas, nivel.planta_id, id);
  const sugerida = nivel.partida_sugerida_id ? niveles.partidas.find((p) => p.id === nivel.partida_sugerida_id) : undefined;
  // Lo que falta llega del servidor como dato: no se reconoce por la frase.
  const sinPartida = nivel.falta_partida;
  const sinAltura = nivel.falta_altura;
  const inferido = arranqueInferido(nivel);
  const abajoSinAlta = nivelDeAbajoSinAlta(niveles.niveles, nivel);
  const otrasFaltas = nivel.faltas;
  const plantaDelNivel = niveles.plantas.find((p) => p.id === nivel.planta_id);
  const tituloDelMenu = plantaDelNivel ? tituloDeCotas(plantaDelNivel.clave, plantaDelNivel.descripcion) : `Cotas de la planta ${nivel.planta_clave}`;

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
      enviada.current = null;
      setError(mensaje(err, 'No se pudo guardar el nivel.'));
    }
  }

  function guardarAltura() {
    const t = alturaTecleada(altura);
    if (!t.ok) {
      setError(t.error);
      return;
    }
    if (t.valor === null || Number(t.valor) === Number(nivel.altura_m) || enviada.current === t.valor) return;
    enviada.current = t.valor;
    void guardar({ altura_libre_m: t.valor }, nivel.altura_m);
  }

  const quitarNivel = () =>
    void quitar.mutateAsync({ nivelId: id, params: { confirmar: confirmarBaja !== null } }).then(
      () => {
        setConfirmarBaja(null);
        setMenu(false);
        refrescarNivelesDePisoATecho();
        onAviso(`Nivel ${nivel.numero} quitado.`);
      },
      (err: unknown) => {
        // «Quitar igual» solo cuando el servidor pide confirmar (409: hay muros o niveles encima); cualquier otro error no deja listo el segundo clic.
        setConfirmarBaja((err as ErrorApi).status === 409 ? mensaje(err, 'Confirma para quitar el nivel.') : null);
        setError(mensaje(err, 'No se pudo quitar el nivel.'));
      },
    );

  const resumen = `${dosDecimales(nivel.altura_m) || 'Sin altura'}${nivel.altura_m === null ? '' : ' m'} · piso +${Number(nivel.piso_m).toFixed(2)}`;
  const dibujada = nivel.n_poligonos > 0;
  const clases = ['nivel-linea', compacta ? 'nivel-linea--compacta' : '', abierto ? 'is-abierto' : ''].filter(Boolean).join(' ');

  return (
    <div className={clases} data-testid="datos-del-nivel" data-nivel={nivel.numero}>
      <button
        type="button"
        className="nivel-linea__resumen"
        aria-expanded={abierto}
        data-testid="resumen-del-nivel"
        onClick={() => setAbierto(!abierto)}
      >
        {compacta && (
          <span className="nivel-linea__textos">
            <span className="nivel-linea__titulo">
              <span className="mono nivel-linea__etiqueta">
                {partesDeLaEtiqueta(nivel.etiqueta).numero} <b>{partesDeLaEtiqueta(nivel.etiqueta).resto}</b>
              </span>
              <span className="text-mute"> · {nivel.nombre}</span>
            </span>
            {nivel.nodo_id && <span className="nivel-linea__partida text-mute">{niveles.partidas.find((p) => p.id === nivel.nodo_id)?.nombre ?? ''}</span>}
          </span>
        )}
        {!compacta && <span className="mono">{resumen}</span>}
        {(sinPartida || sinAltura || nivel.arranque_pendiente || abajoSinAlta) && <span className="nivel-linea__punto" aria-label="Le falta algo" />}
        <span aria-hidden className="nivel-linea__flecha">{abierto ? '▴' : '▾'}</span>
      </button>
      <div className="nivel-linea__campos">
        <label className="nivel-linea__campo">
          <span className="nivel-linea__rotulo">Piso a techo</span>
          <input
            className={sinAltura ? 'input mono nivel-linea__num is-falta' : 'input mono nivel-linea__num'}
            inputMode="decimal"
            aria-label={`Piso a techo del nivel ${nivel.numero}`}
            placeholder={sinAltura ? 'Falta' : ''}
            value={altura}
            disabled={!puedeEditar || nivel.planta_tipo === 'cimentacion'}
            onChange={(e) => setAltura(e.target.value)}
            onBlur={guardarAltura}
            onKeyDown={(e) => {
              if (e.key === 'Enter') guardarAltura();
            }}
          />
          <span className="nivel-linea__rotulo">m</span>
        </label>
        <span className="nivel-linea__campo">
          <span className="nivel-linea__rotulo">Piso</span>
          <span className="mono" data-testid="piso-del-nivel">
            +{Number(nivel.piso_m).toFixed(2)}
            {nivel.ajusta_piso ? ' (ajustado)' : ''}
          </span>
        </span>
        <label className="nivel-linea__campo">
          <span className="nivel-linea__rotulo">Plano</span>
          <select
            className="select nivel-linea__select"
            aria-label={`Plano del nivel ${nivel.numero}`}
            value={nivel.plano_id ?? ''}
            disabled={!puedeEditar || hojas.length === 0}
            onChange={(e) => e.target.value !== '' && void guardar({ plano_id: e.target.value })}
          >
            {nivel.plano_id === null && <option value="">Sin plano</option>}
            {hojas.map((h) => (
              <option key={h.id} value={h.id}>
                {h.nombre}
              </option>
            ))}
          </select>
        </label>
        {nivel.planta_tipo !== 'cimentacion' && (
          <label className="nivel-linea__campo">
            <span className="nivel-linea__rotulo">Arranca en</span>
            <select
              className={claseDelCampo(nivel.arranque_pendiente)}
              aria-label={`Arranca en, nivel ${nivel.numero}`}
              value={nivel.arranque_elegido ? (nivel.arranca_en[0]?.id ?? '') : ''}
              disabled={!puedeEditar}
              onChange={(e) => void guardar({ arranca_en_id: e.target.value === '' ? null : e.target.value })}
            >
              <option value="">
                {nivel.arranque_pendiente ? 'Elige sobre cuál' : abajoSinAlta ? `Nivel ${abajoSinAlta.numero} sin dar de alta` : (inferido ?? 'Sin nivel abajo')}
              </option>
              {candidatos.map((c) => (
                <option key={c.id} value={c.id ?? ''}>
                  {c.etiqueta}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="nivel-linea__campo">
          <span className="nivel-linea__rotulo">Losa</span>
          <select
            className={claseDelCampo(sinPartida)}
            aria-label={`Partida de la losa del nivel ${nivel.numero}`}
            value={nivel.nodo_id ?? ''}
            disabled={!puedeEditar}
            onChange={(e) => void guardar({ nodo_id: e.target.value === '' ? null : e.target.value })}
          >
            <option value="">{sinPartida ? 'Elige la losa' : 'Sin partida'}</option>
            {niveles.partidas.map((p) => (
              <option key={p.id} value={p.id}>
                {nombreDeLaPartida(p)}
              </option>
            ))}
          </select>
          {puedeEditar && sugerida && sinPartida && (
            <button type="button" className="btn btn--ghost nivel-linea__sugerida" onClick={() => void guardar({ nodo_id: sugerida.id })}>
              Usar {nombreDeLaPartida(sugerida)}
            </button>
          )}
        </label>
        {puedeEditar && onDibujarLosa && !dibujada && (
          <button type="button" className="btn btn--ghost nivel-linea__accion" onClick={() => onDibujarLosa(nivel)}>
            Dibujar losa
          </button>
        )}
        <span className="nivel-linea__menu">
          <button
            type="button"
            className="btn btn--ghost nivel-linea__accion"
            aria-label={`Más acciones del nivel ${nivel.numero}`}
            aria-haspopup="menu"
            aria-expanded={menu}
            onClick={() => setMenu(!menu)}
          >
            ⋯
          </button>
          {menu && (
            <div className="nivel-linea__lista" role="menu">
              {nivel.n_muros > 0 && (
                <button type="button" role="menuitem" className="nivel-linea__item" onClick={() => { setMenu(false); setVerMuros(true); }}>
                  Muros del nivel ({nivel.n_muros})
                </button>
              )}
              {puedeEditar && onDibujarLosa && dibujada && (
                <button type="button" role="menuitem" className="nivel-linea__item" onClick={() => { setMenu(false); onDibujarLosa(nivel); }}>
                  Dibujar otra losa
                </button>
              )}
              {onPlanta && (
                <button type="button" role="menuitem" className="nivel-linea__item" aria-label={tituloDelMenu} onClick={() => { setMenu(false); onPlanta(nivel.planta_id); }}>
                  {tituloDelMenu}
                </button>
              )}
              {puedeEditar && (
                <button type="button" role="menuitem" className="nivel-linea__item" onClick={quitarNivel}>
                  {confirmarBaja !== null ? 'Quitar igual' : 'Quitar nivel'}
                </button>
              )}
            </div>
          )}
        </span>
      </div>
      {(otrasFaltas.length > 0 || abajoSinAlta) && (
        <div className="text-xs nivel-linea__nota" data-testid="faltas-del-nivel">
          {[...(abajoSinAlta ? [textoDelArranque(nivel, niveles.niveles)] : []), ...otrasFaltas].join(' · ')}
        </div>
      )}
      {error && <ErrorBanner mensaje={error} />}
      {/* El aviso de muros se ve aunque la línea esté recogida (teléfono). */}
      {atrasados !== null && atrasados > 0 && (
        <div className="nivel-datos__aviso text-sm" role="status" data-testid="muros-con-la-altura-de-antes">
          {avisoDeMuros(atrasados, alturaAnterior)}.{' '}
          <button type="button" className="btn btn--ghost" onClick={() => setVerMuros(true)}>
            Ver y actualizar
          </button>
        </div>
      )}
      {verMuros && <ActualizarMuros nivel={nivel} puedeEditar={puedeEditar} onCerrar={() => setVerMuros(false)} onAviso={onAviso} />}
    </div>
  );
}

interface SinAltaProps {
  readonly nivel: NivelDePisoATecho;
  readonly niveles: NivelesDeLaObra;
  readonly puedeEditar: boolean;
  readonly compacta: boolean;
  readonly onAviso: (texto: string) => void;
}

/** Una planta de la obra sin niveles dados de alta: se da de alta ahí mismo, con los mismos campos; el primer guardado crea el nivel. */
function NivelSinAlta({ nivel, niveles, puedeEditar, compacta, onAviso }: SinAltaProps) {
  const crear = useDarDeAltaNivelApiV1ObrasObraIdNivelesDePisoATechoPost<ErrorApi>();
  const planta = niveles.plantas.find((p) => p.id === nivel.planta_id) ?? null;
  const [altura, setAltura] = useState('');
  const [nodoId, setNodoId] = useState('');
  const [error, setError] = useState<string | null>(null);
  const pideAltura = nivel.planta_tipo === 'planta' && planta?.altura_libre_m === null;
  const falta = nivel.faltas[0] ?? '';

  async function darDeAlta() {
    setError(null);
    const p = peticionDeAlta({ ...ALTA_VACIA, plantaId: nivel.planta_id, altura, nodoId }, planta);
    if (!p.ok) {
      setError(p.error);
      return;
    }
    try {
      await crear.mutateAsync({ obraId: niveles.obra_id, data: p.datos as Parameters<typeof crear.mutateAsync>[0]['data'] });
      refrescarNivelesDePisoATecho();
      onAviso(`Nivel ${nivel.numero} dado de alta.`);
    } catch (err) {
      setError(mensaje(err, 'No se pudo dar de alta el nivel.'));
    }
  }

  return (
    <div className={compacta ? 'nivel-linea nivel-linea--compacta is-abierto' : 'nivel-linea is-abierto'} data-testid="datos-del-nivel" data-nivel={nivel.numero}>
      <div className="nivel-linea__campos">
        <span className="mono nivel-linea__etiqueta">
          {partesDeLaEtiqueta(nivel.etiqueta).numero} <b>{partesDeLaEtiqueta(nivel.etiqueta).resto}</b>
        </span>
        {pideAltura && puedeEditar && (
          <label className="nivel-linea__campo">
            <span className="nivel-linea__rotulo">Piso a techo</span>
            <input className="input mono nivel-linea__num is-falta" inputMode="decimal" aria-label={`Piso a techo del nivel ${nivel.numero}`} placeholder="Falta" value={altura} onChange={(e) => setAltura(e.target.value)} />
            <span className="nivel-linea__rotulo">m</span>
          </label>
        )}
        {puedeEditar && nivel.planta_tipo !== 'azotea' && (
          <label className="nivel-linea__campo">
            <span className="nivel-linea__rotulo">Losa</span>
            <select className="select nivel-linea__select is-falta" aria-label={`Partida de la losa del nivel ${nivel.numero}`} value={nodoId} onChange={(e) => setNodoId(e.target.value)}>
              <option value="">Elige la losa</option>
              {niveles.partidas.map((p) => (
                <option key={p.id} value={p.id}>
                  {nombreDeLaPartida(p)}
                </option>
              ))}
            </select>
          </label>
        )}
        {puedeEditar && (
          <button type="button" className="btn btn--primary nivel-linea__accion" disabled={crear.isPending} onClick={() => void darDeAlta()}>
            Dar de alta el nivel {nivel.numero}
          </button>
        )}
      </div>
      {falta && <div className="text-xs nivel-linea__nota">{falta}</div>}
      {error && <ErrorBanner mensaje={error} />}
    </div>
  );
}

function textoDeAltura(n: NivelDePisoATecho): string {
  return n.altura_m === null ? '' : dosDecimales(n.altura_m);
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
  const porDarDeAlta = plantasPorDarDeAlta(niveles.catalogo, niveles.plantas);
  const cambiar = (parcial: Partial<BorradorDeAlta>) => setB((x) => ({ ...x, ...parcial }));
  const esDelCatalogo = b.plantaId.startsWith('catalogo:');
  const planta = niveles.plantas.find((p) => p.id === b.plantaId) ?? null;
  const plantaIdReal = esDelCatalogo ? '' : b.plantaId;
  const delCatalogo = esDelCatalogo ? (niveles.catalogo.find((x) => `catalogo:${x.id}` === b.plantaId) ?? null) : null;
  const hojas = hojasParaElNivel(niveles.hojas, plantaIdReal === '' ? null : plantaIdReal);
  // La hoja que estaba abierta solo vale si es de la planta elegida o no tiene planta: al cambiar de planta se suelta.
  const planoDelAlta = hojas.some((h) => h.id === b.planoId) ? b.planoId : '';
  const candidatos = candidatosDeArranque(niveles.niveles, niveles.plantas, plantaIdReal === '' ? null : plantaIdReal);

  async function alEnviar(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const p = peticionDeAlta({ ...b, planoId: planoDelAlta }, planta);
      if (!p.ok) {
        setError(p.error);
        return;
      }
      const nuevo = await crear.mutateAsync({ obraId, data: p.datos });
      // Con una planta del catálogo, la planta y el nivel se dieron de alta juntos.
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
              <optgroup label="Plantas de la obra">
                {niveles.plantas.map((p) => (
                  <option key={p.id} value={p.id}>
                    {nombreDeLaPlanta(p)}
                  </option>
                ))}
              </optgroup>
              {porDarDeAlta.some((c) => c.parece_planta) && (
                <optgroup label="Del catálogo">
                  {porDarDeAlta
                    .filter((c) => c.parece_planta)
                    .map((c) => (
                      <option key={c.id} value={`catalogo:${c.id}`}>
                        {nombreDeLaPlanta(c)} (se da de alta con el nivel)
                      </option>
                    ))}
                </optgroup>
              )}
              {porDarDeAlta.some((c) => !c.parece_planta) && (
                <optgroup label="Otros capítulos">
                  {porDarDeAlta
                    .filter((c) => !c.parece_planta)
                    .map((c) => (
                      <option key={c.id} value={`catalogo:${c.id}`}>
                        {nombreDeLaPlanta(c)} (se da de alta con el nivel)
                      </option>
                    ))}
                </optgroup>
              )}
            </select>
          </div>
          <div className="field">
            <label className="field__label" htmlFor="alta-hoja">
              Plano
            </label>
            <select id="alta-hoja" className="select" value={planoDelAlta} onChange={(e) => cambiar({ planoId: e.target.value })}>
              <option value="">Sin plano todavía</option>
              {hojas.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.nombre}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label className="field__label" htmlFor="alta-arranque">
              Arranca en
            </label>
            <select id="alta-arranque" className="select" value={b.arrancaEnId} onChange={(e) => cambiar({ arrancaEnId: e.target.value })}>
              <option value="">Nivel de abajo</option>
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
              {planta?.altura_libre_m
                ? `Vacía toma la de la planta: ${textoDeMetros(planta.altura_libre_m)}.`
                : delCatalogo
                  ? 'La altura que toman los muros del nivel. El número y el tipo de la planta salen de su lugar en el catálogo.'
                  : 'La altura que toman los muros del nivel.'}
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
          <button type="submit" className="btn btn--primary" disabled={crear.isPending}>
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
        <h3 className="text-sm">Niveles</h3>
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
