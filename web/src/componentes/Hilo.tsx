import Pensando from './Pensando.tsx'
import { Children, isValidElement, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import Markdown, { type Components } from './Markdown.tsx'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import { Diagrama, Opciones, TestRapido } from './Interactivo.tsx'
import { conKatex, tieneMates, usarKatex } from './katexPerezoso.ts'
import { AgendarTarjeta, PreguntaTarjeta } from './Preguntas.tsx'
import { ModoTarjeta, RecordarTarjeta } from './Modos.tsx'
import Revelar from './Revelar.tsx'
import DiagramaPedido from './DiagramaPedido.tsx'
import { bloquesDiagrama } from './bloquesDiagrama.ts'
import type { Espera } from './usarConversacion.ts'
import type { CitaInfo } from '../api.ts'
import { PanelCita } from '../Cita.tsx'
import { conMarcas } from './marcas.ts'
import Valorar from './Valorar.tsx'
import Acciones, { type AccionArnes } from './Acciones.tsx'
import { ACEPTA, type Adjunto } from './usarAdjuntos.ts'
import { textoDeAvance } from './adjuntosPuro.ts'
import { BotonGuardar, GuardarMarcado, usarGuardadas } from './GuardarNota.tsx'
import { demasiadoLargo, largoMensaje, LIMITE_MENSAJE } from './turnos.ts'
import DocumentoChatTarjeta from './DocumentoChat.tsx'
import BorradorProyectoTarjeta from './BorradorProyecto.tsx'
import TarjetaCambio from './TarjetaCambio.tsx'
import type { CambioAsesor } from '../api.ts'
import PropuestaTemasTarjeta from './PropuestaTemas.tsx'
import type { PropuestaTemas } from './temasChat.ts'
import FocoDocumentoBotones from './FocoDocumentoBotones.tsx'
import type { DocumentoFoco } from './focoDocumento.ts'
import type { BorradorProyecto, DocumentoChat } from './documentosChat.ts'
import { t } from '../i18n/i18n.ts'
import { usarIdioma } from '../i18n/usarIdioma.ts'

export interface Burbuja {
  clave: string
  rol: 'usuario' | 'tutor'
  contenido: string
  estado: 'completo' | 'interrumpido' | 'error' | 'llegando'
  tiempos?: { primero: number | null; total: number }
  citas?: CitaInfo[]
  traza?: string
  voto?: boolean | null
  sinFuentes?: boolean
  acciones?: AccionArnes[]
  // Dijiste «guárdalo»: la respuesta anterior acaba de ir a Mis notas.
  notaGuardada?: boolean
  // Marcado «esto no cuenta para el tutor».
  noCuenta?: boolean
  // Los documentos que el chat preparó a petición en esta respuesta, y el borrador de proyecto con su botón.
  documentos?: DocumentoChat[]
  proyecto?: BorradorProyecto
  // «Abrir en modo foco» (ADR-0024): los documentos adjuntos que se pueden estudiar sin plan.
  foco?: DocumentoFoco[]
  // La propuesta de temas («haz un tema», «mételos en X») con su botón «Aplicar».
  temas?: PropuestaTemas
  // El cambio que ofreció el tutor con un bloque `cambio` (el ayudante): preparándose, preparado o el porqué de que no.
  cambio?: CambioAsesor
  preparandoCambio?: string
  avisoCambio?: string
}

interface Props {
  burbujas: Burbuja[]
  escribiendo: boolean
  alEnviar: (texto: string) => void
  alParar: () => void
  placeholder?: string
  pie?: ReactNode
  // Lo que va debajo de la caja de escribir (las opciones del chat): lo principal, escribir, queda arriba.
  bajoCaja?: ReactNode
  deshabilitado?: boolean
  // Adjuntar ficheros: si se pasa, sale el clip y se puede arrastrar sobre la caja.
  alAdjuntar?: (ficheros: File[]) => void
  adjuntos?: Adjunto[]
  alQuitarAdjunto?: (id: number) => void
  // Por qué no se ha podido adjuntar algo (tipo, tamaño, repetido): se dice, nunca se calla.
  avisoAdjuntar?: string | null
  // Lo que está haciendo el tutor («Buscando en tus fuentes»): va dentro de la burbuja que espera.
  fase?: string | null
  espera?: Espera
  // Estudio libre: cada respuesta se puede guardar en Mis notas, entera o el trozo que marques.
  guardable?: boolean
}

// Lo que «Parar» tarda en poder pulsarse tras enviar (el segundo clic de un doble clic llega antes).
const PARAR_TRAS_ENVIAR_MS = 500

const estadoAdjunto = (e: Adjunto['estado']): string => t(`hilo.adj.${e}`)

// El texto del tutor. Los componentes de Markdown se fijan por burbuja (useMemo): si se crearan en cada
// fotograma mientras el texto aparece, los diagramas y los tests se volverían a montar sin parar.
function CuerpoTutor({
  b,
  escribiendo,
  alEnviar,
  alCita,
}: {
  b: Burbuja
  escribiendo: boolean
  alEnviar: (texto: string) => void
  alCita: (c: { id: number; info: CitaInfo | undefined }) => void
}) {
  const completo = b.estado !== 'llegando'
  // El texto que ha llegado, leído al pintar cada bloque sin rehacer los componentes en cada trozo (reiniciaría dibujos).
  const contenido = useRef(b.contenido)
  contenido.current = b.contenido
  const componentes = useMemo<Components>(
    () => ({
      // ```test, ```opciones y ```svg se convierten en botones y dibujos.
      pre: ({ children }) => {
        const hijo = Children.toArray(children)[0]
        if (isValidElement<{ className?: string; children?: ReactNode }>(hijo)) {
          const clase = hijo.props.className ?? ''
          const texto = String(hijo.props.children ?? '')
          if (clase.includes('language-cambio')) return null // el encargo es para el servidor: lo que ves es la tarjeta
          if (clase.includes('language-test')) return <TestRapido texto={texto} completo={completo} />
          if (clase.includes('language-svg')) return <Diagrama svg={texto} completo={completo} />
          if (clase.includes('language-diagrama')) {
            // El encargo se pide en cuanto su bloque se cierra, aunque el resto de la respuesta siga llegando. Solo cuenta un
            // bloque con su cierre ya en el texto y el mismo encargo entero: buscar el trozo a medio llegar lo encontraba
            // antes en la respuesta, lo daba por cerrado y pedía un dibujo por cada trozo (un bucle de llamadas).
            const hecho = bloquesDiagrama(contenido.current).find((d) => d.encargo === texto.trim())
            return <DiagramaPedido encargo={texto.trim()} contexto={hecho?.contexto ?? ''} cerrado={!!hecho} />
          }
          if (clase.includes('language-pregunta'))
            return <PreguntaTarjeta texto={texto} completo={completo} alResponder={escribiendo ? undefined : alEnviar} />
          if (clase.includes('language-agendar')) return <AgendarTarjeta texto={texto} completo={completo} />
          if (clase.includes('language-recordar')) return <RecordarTarjeta texto={texto} completo={completo} />
          if (clase.includes('language-modo')) return <ModoTarjeta texto={texto} completo={completo} />
          if (clase.includes('language-opciones')) return <Opciones texto={texto} activo={completo && !escribiendo} alElegir={alEnviar} />
          // De las llamadas: los conceptos que apuntó el tutor y el apartado que enseñó en la pizarra.
          if (clase.includes('language-concepto'))
            return (
              <dl className="conceptos-llamada">
                {texto
                  .split('\n')
                  .map((l) => l.replace(/^[-*\s]+/, '').match(/^\*{0,2}([^:]{2,60}?)\*{0,2}\s*:\s*(.+)$/))
                  .filter((m): m is RegExpMatchArray => !!m)
                  .map((m) => (
                    <div key={m[1]}>
                      <dt>{m[1]}</dt>
                      <dd>{m[2]}</dd>
                    </div>
                  ))}
              </dl>
            )
          if (clase.includes('language-ficha')) return <p className="nota">En la pizarra: el apartado {texto.trim()} de tus apuntes.</p>
        }
        return <pre>{children}</pre>
      },
      a: ({ href, children }) => {
        const m = href?.match(/^#cita-(\d+)$/)
        if (!m)
          return (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
            </a>
          )
        const id = Number(m[1])
        const info = b.citas?.find((c) => c.fragmento_id === id)
        return (
          <button
            type="button"
            className={info?.dudosa ? 'marca-cita cita-dudosa' : 'marca-cita'}
            title={info?.dudosa ? t('hilo.citaDudosa') : t('hilo.verFuente')}
            onClick={() => alCita({ id, info })}
          >
            {id}
            {info?.dudosa ? '?' : ''}
          </button>
        )
      },
    }),
    [b.citas, completo, escribiendo, alEnviar, alCita],
  )
  const katex = usarKatex(tieneMates(b.contenido))
  return (
    <Revelar texto={conMarcas(b.contenido)} animar={b.estado === 'llegando'}>
      {(visible) => (
        <Markdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={conKatex(katex)} components={componentes}>
          {visible}
        </Markdown>
      )}
    </Revelar>
  )
}

// El hilo de una conversación: lo usan Estudio libre, el diagnóstico y la sesión de tutor.
export default function Hilo({
  burbujas,
  escribiendo,
  alEnviar,
  alParar,
  placeholder,
  pie,
  bajoCaja,
  deshabilitado,
  alAdjuntar,
  adjuntos,
  alQuitarAdjunto,
  avisoAdjuntar,
  fase,
  espera,
  guardable = false,
}: Props) {
  const { idioma } = usarIdioma() // el hilo vuelve a pintarse al cambiar el idioma
  const guardadas = usarGuardadas(guardable)
  const zonaMensajes = useRef<HTMLDivElement>(null)
  const [encima, setEncima] = useState(false)
  const [borrador, setBorrador] = useState('')
  const caja = useRef<HTMLTextAreaElement>(null)
  const final = useRef<HTMLDivElement>(null)
  const [cita, setCita] = useState<{ id: number; info?: CitaInfo } | null>(null)

  const pegado = useRef(true)

  // La caja crece sola con lo que escribes, hasta un límite; a partir de ahí, se desplaza por dentro.
  useEffect(() => {
    const c = caja.current
    if (!c) return
    c.style.height = 'auto'
    c.style.height = `${Math.min(c.scrollHeight, 220)}px`
  }, [borrador])

  // Otras partes (el selector de modo) pueden dejarte un texto empezado en el cuadro.
  useEffect(() => {
    const al = (e: Event) => {
      setBorrador((e as CustomEvent<string>).detail)
      window.setTimeout(() => {
        const c = caja.current
        if (c) {
          c.focus()
          c.setSelectionRange(c.value.length, c.value.length)
        }
      }, 0)
    }
    window.addEventListener('magister-escribir', al)
    return () => window.removeEventListener('magister-escribir', al)
  }, [])

  useEffect(() => {
    const zona = final.current?.closest('.central')
    if (!zona) return
    const alDesplazar = () => {
      pegado.current = zona.scrollTop + zona.clientHeight >= zona.scrollHeight - 160
    }
    zona.addEventListener('scroll', alDesplazar, { passive: true })
    return () => zona.removeEventListener('scroll', alDesplazar)
  }, [])

  // Sigue al texto mientras crece (también cuando aparece a ritmo de lectura) hasta el fondo de verdad,
  // por debajo de la caja de escribir. Si subes para releer, deja de seguir hasta que vuelvas abajo.
  useEffect(() => {
    const zona = final.current?.closest('.central')
    const lista = final.current?.closest('.hilo')
    if (!zona || !lista) return
    const seguir = () => {
      if (pegado.current) zona.scrollTo({ top: zona.scrollHeight })
    }
    const obs = new ResizeObserver(seguir)
    obs.observe(lista)
    return () => obs.disconnect()
  }, [])

  useEffect(() => {
    const ultima = burbujas[burbujas.length - 1]
    // Al enviar tú un mensaje, siempre abajo.
    if (ultima?.rol === 'usuario') pegado.current = true
  }, [burbujas])

  // El servidor no admite mensajes de más de 20.000 caracteres: se avisa y no se envía (recortar en la caja lo haría sin decirlo).
  const largo = demasiadoLargo(borrador)

  // `escribiendo` llega con el siguiente render: dos clics (o Intro y clic) en el mismo instante lo verían aún en false
  // y mandarían la pregunta dos veces. Esta marca se pone al momento y dura hasta que el hilo empieza a responder
  // (o 1 s, si el envío no llega a arrancar: crear la conversación falló).
  const enviadoEn = useRef(0)
  // «Parar» sale en el mismo sitio que «Enviar»: el segundo clic de un doble clic caería en él y cortaría la respuesta.
  // Durante un momento tras enviar no se puede pulsar; luego sí, también con el teclado.
  // Se ajusta en el mismo render en que empieza a escribir (no en un efecto): si no, «Parar» se pintaba un instante
  // ya pulsable.
  const [pararListo, setPararListo] = useState(!escribiendo)
  const [escribiaAntes, setEscribiaAntes] = useState(escribiendo)
  if (escribiaAntes !== escribiendo) {
    setEscribiaAntes(escribiendo)
    setPararListo(!escribiendo)
  }
  useEffect(() => {
    if (!escribiendo) {
      enviadoEn.current = 0
      return
    }
    const t = window.setTimeout(() => setPararListo(true), PARAR_TRAS_ENVIAR_MS)
    return () => window.clearTimeout(t)
  }, [escribiendo])
  // Intro (o Enviar) mientras responde: se dice por qué no sale, en vez de no hacer nada.
  const [avisoOcupado, setAvisoOcupado] = useState(false)
  useEffect(() => {
    if (!avisoOcupado) return
    const t = window.setTimeout(() => setAvisoOcupado(false), 4000)
    return () => window.clearTimeout(t)
  }, [avisoOcupado])
  useEffect(() => {
    if (!escribiendo) setAvisoOcupado(false)
  }, [escribiendo])

  const mandar = () => {
    const texto = borrador.trim()
    if (!texto || deshabilitado || largo) return
    if (escribiendo) {
      setAvisoOcupado(true)
      return
    }
    if (Date.now() - enviadoEn.current < 1000) return
    enviadoEn.current = Date.now()
    setBorrador('')
    alEnviar(texto)
    caja.current?.focus()
  }

  const alTeclear = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      mandar()
    }
  }

  return (
    <div className="hilo">
      <div className="mensajes" aria-live="polite" aria-busy={escribiendo} ref={zonaMensajes}>
        {guardable && <GuardarMarcado zona={zonaMensajes} />}
        {/* Clave por posición: al acabar, la burbuja cambia de id y no debe volver a montarse (cortaría el texto que aparece). */}
        {burbujas.map((b, i) => {
          const mid = b.clave.startsWith('m-') ? Number(b.clave.slice(2)) : null
          return (
          <div
            key={i}
            className={`burbuja burbuja-${b.rol} burbuja-${b.estado}${b.rol === 'tutor' && b.estado === 'llegando' && !b.contenido ? ' burbuja-esperando' : ''}`}
            data-mensaje={mid ?? undefined}
          >
            {b.notaGuardada && (
              <p className="aviso-nota">
                {t('hilo.guardadoEn')} <a href="#/notas">{t('hilo.misNotas')}</a>
              </p>
            )}
            {b.rol === 'tutor' && b.estado === 'llegando' && !b.contenido ? (
              <Esperando fase={fase} espera={espera} alParar={alParar} />
            ) : b.estado === 'error' ? (
              <p role="alert">{b.contenido}</p>
            ) : b.rol === 'tutor' ? (
              <CuerpoTutor b={b} escribiendo={escribiendo} alEnviar={alEnviar} alCita={setCita} />
            ) : (
              <p className="propio">{b.contenido}</p>
            )}
            {b.rol === 'usuario' && b.noCuenta && (
              <small className="nota" title={t('hilo.noCuentaTitulo')}>
                {t('hilo.noCuenta')}
              </small>
            )}
            {b.estado === 'interrumpido' && <small className="nota">{t('hilo.interrumpido')}</small>}
            {b.acciones && b.acciones.length > 0 && b.estado === 'completo' && <Acciones acciones={b.acciones} />}
            {b.rol === 'tutor' && b.documentos?.map((d) => <DocumentoChatTarjeta key={d.id} inicial={d} alReintentar={escribiendo ? undefined : alEnviar} />)}
            {b.rol === 'tutor' && b.proyecto && <BorradorProyectoTarjeta borrador={b.proyecto} mensajeId={mid} />}
            {b.rol === 'tutor' && b.preparandoCambio && (
              <p className="nota" role="status">
                {b.preparandoCambio}
              </p>
            )}
            {b.rol === 'tutor' && b.avisoCambio && <p className="nota">{t('asesor.noPudePreparar', { motivo: b.avisoCambio })}</p>}
            {b.rol === 'tutor' && b.cambio && (
              <CambioEnHilo
                key={b.cambio.id}
                inicial={b.cambio}
                pedido={burbujas.slice(0, i).reverse().find((x) => x.rol === 'usuario')?.contenido}
                alEnviar={escribiendo ? undefined : alEnviar}
              />
            )}
            {b.rol === 'tutor' && b.temas && <PropuestaTemasTarjeta key={mid ?? b.clave} inicial={b.temas} mensajeId={mid} />}
            {b.rol === 'tutor' && b.foco && b.foco.length > 0 && <FocoDocumentoBotones documentos={b.foco} />}
            {guardable && b.rol === 'tutor' && b.estado === 'completo' && mid != null && b.contenido.trim() && (
              <BotonGuardar mensajeId={mid} texto={b.contenido} guardada={guardadas.has(mid)} />
            )}
            {b.rol === 'tutor' && b.traza && b.estado === 'completo' && (
              <Valorar traza={b.traza} inicial={b.voto ?? null} alPedirOtra={escribiendo ? undefined : alEnviar} />
            )}
          </div>
          )
        })}
        <div ref={final} />
      </div>
      {cita && <PanelCita id={cita.id} info={cita.info} alCerrar={() => setCita(null)} />}
      {pie}
      <form
        className={`entrada entrada-hilo ${encima ? 'soltar' : ''}`}
        onDragOver={(e) => {
          if (!alAdjuntar) return
          e.preventDefault()
          setEncima(true)
        }}
        onDragLeave={() => setEncima(false)}
        onDrop={(e) => {
          if (!alAdjuntar) return
          e.preventDefault()
          setEncima(false)
          alAdjuntar(Array.from(e.dataTransfer.files))
        }}
        onSubmit={(e) => {
          e.preventDefault()
          mandar()
        }}
      >
        {adjuntos && adjuntos.length > 0 && (
          <ul className="adjuntos">
            {adjuntos.map((a) => (
              <li key={a.id} className={`adjunto ${a.estado}`} title={a.detalle ?? ''}>
                <span className="adjunto-icono" aria-hidden>
                  {a.estado === 'listo' ? '✓' : a.estado === 'error' ? '!' : '…'}
                </span>
                <span className="adjunto-nombre">{a.nombre}</span>
                <small>
                  {(a.estado === 'indexando' && textoDeAvance(a.progreso)) || estadoAdjunto(a.estado)}
                  {a.estado === 'error' && a.detalle ? `: ${a.detalle}` : ''}
                </small>
                {alQuitarAdjunto && (
                  <button type="button" aria-label={t('hilo.quitar', { nombre: a.nombre })} onClick={() => alQuitarAdjunto(a.id)}>
                    ×
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
        {alAdjuntar && (
          <label className="adjuntar" title={t('hilo.adjuntarTitulo')} aria-label={t('hilo.adjuntar')}>
            <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden>
              <path d="M10 4.5v11M4.5 10h11" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
            </svg>
            <input
              type="file"
              hidden
              multiple
              accept={ACEPTA}
              onChange={(e) => {
                alAdjuntar(Array.from(e.target.files ?? []))
                e.target.value = ''
              }}
            />
          </label>
        )}
        <textarea
          ref={caja}
          rows={1}
          value={borrador}
          onChange={(e) => setBorrador(e.target.value)}
          onKeyDown={alTeclear}
          placeholder={placeholder ?? t('hilo.placeholder')}
          aria-label={t('hilo.tuMensaje')}
          disabled={deshabilitado}
        />
        {escribiendo ? (
          <button type="button" className="boton" onClick={alParar} disabled={!pararListo} title={t('hilo.pararTitulo')}>
            {t('hilo.parar')}
          </button>
        ) : (
          <button type="submit" className="boton boton-principal" disabled={!borrador.trim() || deshabilitado || largo}>
            {t('hilo.enviar')}
          </button>
        )}
      </form>
      {bajoCaja}
      {avisoAdjuntar && (
        <p className="nota" role="alert">
          {avisoAdjuntar}
        </p>
      )}
      {avisoOcupado && (
        <p className="nota" role="status">
          {t('hilo.ocupado')}
        </p>
      )}
      {largo && (
        <p className="nota" role="alert">
          {t('hilo.largo', { largo: largoMensaje(borrador.trim()).toLocaleString(idioma === 'en' ? 'en-GB' : 'es-ES'), max: LIMITE_MENSAJE.toLocaleString(idioma === 'en' ? 'en-GB' : 'es-ES') })}
          {alAdjuntar ? t('hilo.largoAdjuntar') : ''}.
        </p>
      )}
    </div>
  )
}

// Mientras llega la respuesta. Una pregunta difícil hace que el modelo razone un minuto o más antes de escribir
// (medido: 61 s con una de filosofía de máster), y sin nada que mirar parece colgado. Por eso:
// - los pasos hechos (✓) y el actual, con un punto que late con cada señal real del modelo mientras razona;
// - si tarda, frases con gracia sobre el tema («Delirando un poco…») y el guion de por dónde irá la respuesta;
// - si dejan de llegar señales 30 s, se dice: entonces sí puede haberse colgado.
const SIN_SENAL_MS = 30_000

function Esperando({ fase, espera, alParar }: { fase?: string | null; espera?: Espera; alParar: () => void }) {
  const [ahora, setAhora] = useState(() => Date.now())
  const [inicio] = useState(() => Date.now())
  useEffect(() => {
    const t = window.setInterval(() => setAhora(Date.now()), 1000)
    return () => window.clearInterval(t)
  }, [])
  const segundos = Math.floor((ahora - inicio) / 1000)
  const pasos = espera?.pasos ?? []
  const razonando = (espera?.pulsos ?? 0) > 0
  const frases = espera?.frases ?? []
  const frase = frases.length ? frases[Math.floor(segundos / 4) % frases.length] : null
  const actual = frase ?? (razonando ? t('hilo.razonando') : fase ?? t('hilo.pensando'))
  const colgada = razonando && espera?.ultimo != null && ahora - espera.ultimo > SIN_SENAL_MS
  if (!pasos.length && segundos < 3) return <Pensando texto={fase ? `${fase}…` : `${t('hilo.pensando')}…`} />
  return (
    <div className="espera" aria-live="polite">
      <ol className="espera-pasos">
        {pasos.slice(0, -1).map((p) => (
          <li key={p} className="hecho">
            {p}
          </li>
        ))}
        <li className="actual">
          <span key={espera?.pulsos ?? 0} className={`espera-pulso ${razonando ? 'late' : ''}`} aria-hidden />
          <span className={frase ? 'espera-frase' : undefined}>{actual.replace(/…$/, '')}…</span>
          {segundos >= 5 && <small> {segundos} s</small>}
        </li>
      </ol>
      {espera?.guion && (
        <div className="espera-guion">
          <small>{t('hilo.guion')}</small>
          <Markdown>{espera.guion}</Markdown>
        </div>
      )}
      {colgada && (
        <p className="espera-colgada" role="alert">
          {t('hilo.colgada', { s: Math.round((ahora - (espera?.ultimo ?? ahora)) / 1000) })}{' '}
          <button type="button" className="boton-mini" onClick={alParar}>
            {t('hilo.parar')}
          </button>
        </p>
      )}
    </div>
  )
}

// La tarjeta del cambio en el hilo: lleva su propio estado (aplicar, descartar, deshacer). «Prepararlo otra vez», cuando
// caduca, vuelve a mandar lo que pediste.
function CambioEnHilo({ inicial, pedido, alEnviar }: { inicial: CambioAsesor; pedido?: string; alEnviar?: (texto: string) => void }) {
  const [cambio, setCambio] = useState(inicial)
  return <TarjetaCambio cambio={cambio} alCambiar={setCambio} alRepetir={() => pedido && alEnviar?.(pedido)} />
}
