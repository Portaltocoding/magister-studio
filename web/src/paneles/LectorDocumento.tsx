import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { paginasParaLeer, textoParaLeer, urlOriginal, urlPagina } from '../api.ts'
import Cargando, { mensajeDe } from '../componentes/Cargando.tsx'
import Companera from '../componentes/Companera.tsx'
import { aCss } from '../componentes/escala.ts'
import { ampliar, enOrden, guardarPosicion, leerPosicion, type PaginaPdf } from '../componentes/lecturaPdf.ts'
import { TextoLibro } from '../componentes/LectorLibro.tsx'
import MarcoFoco from '../componentes/MarcoFoco.tsx'
import { anterior, asegurarVisible, debeIgnorar, elegirPorLinea, estaProgramado, siguiente, usarParrafoActivo } from '../componentes/parrafos.ts'
import { usarEstrecho } from '../componentes/usarEstrecho.ts'
import { esRutaLeccion, leerRutaRecordada, olvidarRutaRecordada, rutaDeVuelta, rutaFocoDocumento, volverA } from '../componentes/retomar.ts'
import { t } from '../i18n/i18n.ts'
import { usarIdioma } from '../i18n/usarIdioma.ts'

// Leer un documento tuyo en el modo foco (ADR-0027): leer, no examinarse. Un PDF se ve tal cual, página a página y con
// sus diagramas, y encima se lee bloque a bloque (párrafo, título, figura): el activo nítido, lo demás desenfocado si
// «Atenuar» está encendido (tecla L), y la marca de color del margen lo sigue. Lo que no es PDF se lee entero y seguido.
// Sin preguntas ni comprobaciones: se avanza con las flechas, la rueda o un clic. La mascota sí está, junto al bloque
// activo: al pulsarla (o con la tecla A) te ayuda con él o le preguntas algo; primero mira el documento, luego tus otras
// fuentes y la web (ADR-0024).

type Datos = { titulo: string; paginas: PaginaPdf[] } | { titulo: string; texto: string }

const TECLAS_AVANZAR = new Set(['ArrowDown', 'ArrowRight', 'j', ' '])
const TECLAS_VOLVER = new Set(['ArrowUp', 'ArrowLeft', 'k'])
// Menos que esto (una figura sin texto, un número de página suelto) no da para preguntarle a la mascota.
const MIN_TEXTO_MASCOTA = 3

// La tecla A abre la mascota (sin Ctrl, Alt ni Cmd: esas son atajos del navegador).
const esTeclaMascota = (e: KeyboardEvent) => e.key.toLowerCase() === 'a' && !e.ctrlKey && !e.metaKey && !e.altKey

// La mascota del lector: en pantallas anchas, al margen derecho de lo que lees; en las estrechas, en una esquina y con
// el bocadillo saliendo desde abajo. No sabe la idea del documento: el servidor la busca por el texto del párrafo.
function MascotaLector({ versionId, parrafo, texto, abrir, desplazadoHace, estrecho }: {
  versionId: number
  parrafo: HTMLElement | null
  texto?: string
  abrir: number
  desplazadoHace: () => number
  estrecho: boolean
}) {
  if (!parrafo || (texto ?? parrafo.innerText).trim().length < MIN_TEXTO_MASCOTA) return null
  return (
    <Companera
      mid={0}
      rutaParrafo={`/api/foco/documento/${versionId}/parrafo`}
      claveBloque=""
      parrafo={parrafo}
      texto={texto}
      estrecho={estrecho}
      abrir={abrir}
      desplazadoHace={desplazadoHace}
    />
  )
}

export default function LectorDocumento({ versionId }: { versionId: number }) {
  usarIdioma()
  const [datos, setDatos] = useState<Datos | null>(null)
  const [fallo, setFallo] = useState<string | null>(null)
  const [intento, setIntento] = useState(0)

  useEffect(() => {
    let vivo = true
    ;(async () => {
      try {
        const p = await paginasParaLeer(versionId)
        const d: Datos = p.pdf && p.paginas.some((x) => x.bloques.length)
          ? { titulo: p.titulo, paginas: p.paginas }
          : await textoParaLeer(versionId).then((x) => ({ titulo: x.titulo, texto: x.texto }))
        if (vivo) setDatos(d)
      } catch (e) {
        if (vivo) setFallo(t('foco.doc.noAbrir', { motivo: mensajeDe(e) }))
      }
    })()
    return () => {
      vivo = false
    }
  }, [versionId, intento])

  // Al salir (Salir o Esc), a donde estabas: el calendario, Temas, el chat…
  const [desde] = useState(() =>
    rutaDeVuelta({ estado: window.history.state, recordada: leerRutaRecordada(Date.now()), actual: window.location.hash }),
  )
  useEffect(() => {
    olvidarRutaRecordada()
    window.history.replaceState({ ...(window.history.state ?? {}), desde }, '', rutaFocoDocumento(versionId))
    return () => {
      if (esRutaLeccion(window.location.hash)) window.history.replaceState(null, '', desde)
    }
  }, [desde, versionId])
  const salir = useCallback(() => volverA(desde), [desde])

  if (!datos) return <Cargando texto={t('foco.doc.cargando')} error={fallo} reintentar={() => setIntento((x) => x + 1)} />
  return 'paginas' in datos ? (
    <LectorPdf versionId={versionId} titulo={datos.titulo} paginas={datos.paginas} alSalir={salir} />
  ) : (
    <LectorTexto versionId={versionId} titulo={datos.titulo} texto={datos.texto} alSalir={salir} />
  )
}

// La tecla, si es de moverse: +1, -1, al principio (-Infinity) o al final (Infinity). null si no es de moverse.
function paso(e: KeyboardEvent): number | null {
  if (TECLAS_AVANZAR.has(e.key) && !(e.key === ' ' && e.shiftKey)) return 1
  if (TECLAS_VOLVER.has(e.key) || (e.key === ' ' && e.shiftKey)) return -1
  if (e.key === 'Home') return -Infinity
  if (e.key === 'End') return Infinity
  return null
}

interface Foco {
  salta: boolean
  src: string
  left: number
  top: number
  width: number
  height: number
  fondoAncho: number
  fondoAlto: number
  fondoX: number
  fondoY: number
  derecha: number // el borde derecho de la página, para la mascota
}

// Dejar el ratón quieto este rato sobre un bloque (moviéndolo tú, no desplazando) lo hace el activo.
const ESPERA_RATON_MS = 450

// Más píxeles en una pantalla densa (retina, o la interfaz con zoom): el texto de la página no se ve borroso.
const escalaDePantalla = () => ((window.devicePixelRatio || 1) >= 1.5 ? 3 : 2)
const pct = (n: number) => `${n * 100}%`

function LectorPdf({ versionId, titulo, paginas, alSalir }: { versionId: number; titulo: string; paginas: PaginaPdf[]; alSalir: () => void }) {
  const unidades = useMemo(() => enOrden(paginas), [paginas])
  const inicioDe = useMemo(() => {
    const salida: number[] = []
    let n = 0
    for (const p of paginas) {
      salida.push(n)
      n += p.bloques.length
    }
    return salida
  }, [paginas])
  const total = unidades.length
  const [u, setU] = useState(() => Math.min(leerPosicion(versionId), Math.max(0, total - 1)))
  const uRef = useRef(u)
  uRef.current = u
  useEffect(() => guardarPosicion(versionId, u), [versionId, u])
  const [cuerpo, setCuerpo] = useState<HTMLDivElement | null>(null)
  const hojas = useRef<HTMLDivElement | null>(null)
  const bloques = useRef<(HTMLDivElement | null)[]>([])
  const [foco, setFoco] = useState<Foco | null>(null)
  const [escala] = useState(escalaDePantalla)
  const estrecho = usarEstrecho()
  const [abrirMascota, setAbrirMascota] = useState(0)

  const ir = useCallback(
    (n: number, ms = 420) => {
      const k = Math.max(0, Math.min(n, total - 1))
      setU(k)
      const el = bloques.current[k]
      if (!el) return
      el.focus({ preventScroll: true })
      if (cuerpo) asegurarVisible(el, cuerpo, ms)
    },
    [total, cuerpo],
  )

  // Al abrir, donde lo dejaste, sin animación.
  const colocado = useRef(false)
  useLayoutEffect(() => {
    if (colocado.current || !cuerpo) return
    colocado.current = true
    ir(uRef.current, 0)
  }, [cuerpo, ir])

  // El foco: un solo recuadro que viaja de bloque en bloque (se desliza y cambia de tamaño), con el trozo nítido de la
  // página dentro y la marca de color pegada a su izquierda. Medido en pantalla y pasado a CSS con el zoom de la interfaz.
  // Al cambiar de página salta sin animación: la imagen de dentro es otra y, deslizándose, se vería descuadrada.
  const paginaAntes = useRef<number | null>(null)
  const medir = useCallback(() => {
    const el = bloques.current[u]
    const hoja = el?.parentElement
    const a = hojas.current?.getBoundingClientRect()
    if (!el || !hoja || !a) return setFoco(null)
    const r = el.getBoundingClientRect()
    const p = hoja.getBoundingClientRect()
    const pagina = unidades[u]?.pagina ?? 0
    const salta = paginaAntes.current != null && paginaAntes.current !== pagina
    paginaAntes.current = pagina
    const px = (n: number) => Math.round(aCss(n) * 10) / 10
    setFoco({
      salta,
      src: urlPagina(versionId, pagina + 1, escala),
      left: px(r.left - a.left),
      top: px(r.top - a.top),
      width: px(r.width),
      height: px(r.height),
      fondoAncho: px(p.width),
      fondoAlto: px(p.height),
      fondoX: px(p.left - r.left),
      fondoY: px(p.top - r.top),
      derecha: px(p.right - a.left),
    })
  }, [u, unidades, versionId, escala])
  useLayoutEffect(() => {
    medir()
    if (!hojas.current || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(medir)
    ro.observe(hojas.current)
    return () => ro.disconnect()
  }, [medir])

  // Al terminar de desplazar tú (rueda, trackpad, AvPág), el bloque que cruza la línea del 35 % pasa a ser el activo.
  // Lo que desplaza el propio lector (al pasar de bloque con las flechas) no cuenta, ni siquiera el último golpe de esa
  // ráfaga: si contara, el bloque al que acabas de ir podía cambiarse por el de al lado («se va el selector»).
  const ultimoScroll = useRef(0)
  useEffect(() => {
    if (!cuerpo) return
    let espera = 0
    let delLector = false
    const elegir = () => {
      const ignorar = delLector || estaProgramado()
      delLector = false
      if (ignorar) return
      const zona = cuerpo.getBoundingClientRect()
      const rects = bloques.current.map((el) => el?.getBoundingClientRect() ?? { top: -1e9, bottom: -1e9 })
      const k = elegirPorLinea(rects, zona.top + zona.height * 0.35)
      if (k >= 0) setU(k)
    }
    const alDesplazar = () => {
      ultimoScroll.current = Date.now()
      if (estaProgramado()) delLector = true
      window.clearTimeout(espera)
      espera = window.setTimeout(elegir, 160)
    }
    cuerpo.addEventListener('scroll', alDesplazar, { passive: true })
    return () => {
      window.clearTimeout(espera)
      cuerpo.removeEventListener('scroll', alDesplazar)
    }
  }, [cuerpo])

  const teclas = useCallback(
    (e: KeyboardEvent, ctx: { menuAbierto: boolean }) => {
      if (debeIgnorar(e, { pantalla: 'idea', menuAbierto: ctx.menuAbierto })) return false
      if (esTeclaMascota(e)) {
        e.preventDefault()
        setAbrirMascota((x) => x + 1)
        return true
      }
      const d = paso(e)
      if (d == null) return false
      e.preventDefault()
      const ahora = uRef.current
      ir(d === Infinity ? total - 1 : d === -Infinity ? 0 : d > 0 ? siguiente(ahora, total) : anterior(ahora))
      return true
    },
    [ir, total],
  )

  // El ratón quieto un momento sobre un bloque lo hace el activo (sin desplazar nada). Solo cuenta moverlo tú: al
  // desplazar con la rueda los bloques pasan por debajo del ratón, y eso no debe cambiar el que lees.
  const conRaton = useMemo(() => typeof window.matchMedia !== 'function' || window.matchMedia('(hover: hover)').matches, [])
  const raton = useRef<{ n: number; espera: number } | null>(null)
  const soltarRaton = useCallback(() => {
    if (raton.current) window.clearTimeout(raton.current.espera)
    raton.current = null
  }, [])
  const posarRaton = useCallback(
    (n: number) => {
      if (raton.current?.n === n || n === uRef.current) return
      soltarRaton()
      const espera = window.setTimeout(() => {
        const quieto = Date.now() - ultimoScroll.current > ESPERA_RATON_MS
        if (raton.current?.n === n && quieto && !(window.getSelection()?.toString() ?? '').trim()) setU(n)
        raton.current = null
      }, ESPERA_RATON_MS)
      raton.current = { n, espera }
    },
    [soltarRaton],
  )
  useEffect(() => soltarRaton, [soltarRaton])

  const actual = unidades[u]
  return (
    <MarcoFoco
      titulo={titulo}
      zen
      progreso={total ? (u + 1) / total : 0}
      alSalir={alSalir}
      teclas={teclas}
      alCuerpo={setCuerpo}
      pasos={actual && <span className="lector-cuenta">{t('lector.pagina', { n: actual.pagina + 1, total: paginas.length })}</span>}
      herramientas={
        <a className="foco-boton" href={urlOriginal(versionId)} target="_blank" rel="noopener">
          {t('doc.abrir.original')}
        </a>
      }
    >
      <div className="lector-pdf" ref={hojas}>
        {paginas.map((p, i) => {
          const src = urlPagina(versionId, i + 1, escala)
          return (
            <div key={i} className="lector-pagina" style={{ aspectRatio: `1 / ${p.proporcion}` }}>
              <img src={src} alt="" loading={Math.abs(i - (actual?.pagina ?? 0)) <= 1 ? 'eager' : 'lazy'} decoding="async" draggable={false} />
              {p.bloques.map((b, k) => {
                const n = inicioDe[i] + k
                const activo = n === u
                const c = ampliar(b, 0.006)
                return (
                  <div
                    key={k}
                    ref={(el) => {
                      bloques.current[n] = el
                    }}
                    className={`lector-bloque ${b.tipo} ${activo ? 'activo' : ''}`}
                    style={{ left: pct(c.x), top: pct(c.y), width: pct(c.ancho), height: pct(c.alto) }}
                    tabIndex={-1}
                    role={b.tipo === 'figura' ? 'img' : undefined}
                    aria-label={b.texto || t('lector.figura')}
                    aria-current={activo || undefined}
                    onClick={() => {
                      if (!(window.getSelection()?.toString() ?? '').trim()) ir(n)
                    }}
                    onMouseMove={conRaton ? () => posarRaton(n) : undefined}
                    onMouseLeave={conRaton ? soltarRaton : undefined}
                  />
                )
              })}
            </div>
          )
        })}
        {foco && (
          <div
            className={`lector-foco ${foco.salta ? 'salta' : ''}`}
            aria-hidden="true"
            style={{
              left: foco.left,
              top: foco.top,
              width: foco.width,
              height: foco.height,
              backgroundImage: `url("${foco.src}")`,
              backgroundSize: `${foco.fondoAncho}px ${foco.fondoAlto}px`,
              backgroundPosition: `${foco.fondoX}px ${foco.fondoY}px`,
            }}
          />
        )}
        {foco && actual && (
          <div
            className={estrecho ? 'lector-mascota estrecha' : 'lector-mascota'}
            style={estrecho ? undefined : { left: foco.derecha, top: foco.top, height: foco.height }}
          >
            <MascotaLector
              versionId={versionId}
              parrafo={bloques.current[u] ?? null}
              texto={actual.texto}
              abrir={abrirMascota}
              desplazadoHace={() => Date.now() - ultimoScroll.current}
              estrecho={estrecho}
            />
          </div>
        )}
      </div>
    </MarcoFoco>
  )
}

function LectorTexto({ versionId, titulo, texto, alSalir }: { versionId: number; titulo: string; texto: string; alSalir: () => void }) {
  const [papel, setPapel] = useState<HTMLDivElement | null>(null)
  const [cuerpo, setCuerpo] = useState<HTMLDivElement | null>(null)
  const [inicial] = useState(() => leerPosicion(versionId))
  const { u, unidades, mover, ir, marca, ultimoScroll } = usarParrafoActivo(papel, cuerpo, `doc-${versionId}`, inicial)
  const estrecho = usarEstrecho()
  const [abrirMascota, setAbrirMascota] = useState(0)
  useEffect(() => {
    if (unidades.length) guardarPosicion(versionId, u)
  }, [versionId, u, unidades.length])
  const teclas = useCallback(
    (e: KeyboardEvent, ctx: { menuAbierto: boolean }) => {
      if (debeIgnorar(e, { pantalla: 'idea', menuAbierto: ctx.menuAbierto })) return false
      if (esTeclaMascota(e)) {
        e.preventDefault()
        setAbrirMascota((x) => x + 1)
        return true
      }
      const d = paso(e)
      if (d == null) return false
      e.preventDefault()
      if (d === Infinity) ir(unidades.length - 1)
      else if (d === -Infinity) ir(0)
      else mover(d)
      return true
    },
    [ir, mover, unidades.length],
  )
  return (
    <MarcoFoco titulo={titulo} zen progreso={unidades.length ? (u + 1) / unidades.length : 0} alSalir={alSalir} teclas={teclas} alCuerpo={setCuerpo}>
      <article className="foco-idea foco-lectura" style={{ '--ancho-papel': '64ch' } as CSSProperties}>
        <h1>{titulo}</h1>
        <div className="foco-papel-envoltura" ref={setPapel}>
          <TextoLibro markdown={texto} className="foco-papel" />
          {marca && <div className="foco-marca" aria-hidden="true" style={{ top: marca.top, height: marca.height }} />}
          <div className={estrecho ? 'lector-mascota estrecha' : undefined}>
            <MascotaLector
              versionId={versionId}
              parrafo={unidades[u] ?? null}
              abrir={abrirMascota}
              desplazadoHace={() => Date.now() - ultimoScroll.current}
              estrecho={estrecho}
            />
          </div>
        </div>
      </article>
    </MarcoFoco>
  )
}
