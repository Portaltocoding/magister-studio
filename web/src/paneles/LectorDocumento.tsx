import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { paginasParaLeer, textoParaLeer, urlOriginal, urlPagina } from '../api.ts'
import Cargando, { mensajeDe } from '../componentes/Cargando.tsx'
import { aCss } from '../componentes/escala.ts'
import { ampliar, enOrden, fondoDelRecorte, guardarPosicion, leerPosicion, type PaginaPdf } from '../componentes/lecturaPdf.ts'
import { TextoLibro } from '../componentes/LectorLibro.tsx'
import MarcoFoco from '../componentes/MarcoFoco.tsx'
import { anterior, asegurarVisible, debeIgnorar, elegirPorLinea, estaProgramado, siguiente, usarParrafoActivo } from '../componentes/parrafos.ts'
import { esRutaLeccion, leerRutaRecordada, olvidarRutaRecordada, rutaDeVuelta, rutaFocoDocumento, volverA } from '../componentes/retomar.ts'
import { t } from '../i18n/i18n.ts'
import { usarIdioma } from '../i18n/usarIdioma.ts'

// Leer un documento tuyo en el modo foco (ADR-0027): leer, no examinarse. Un PDF se ve tal cual, página a página y con
// sus diagramas, y encima se lee bloque a bloque (párrafo, título, figura): el activo nítido, lo demás desenfocado si
// «Atenuar» está encendido (tecla L), y la marca de color del margen lo sigue. Lo que no es PDF se lee entero y seguido.
// Sin preguntas ni comprobaciones: se avanza con las flechas, la rueda o un clic.

type Datos = { titulo: string; paginas: PaginaPdf[] } | { titulo: string; texto: string }

const TECLAS_AVANZAR = new Set(['ArrowDown', 'ArrowRight', 'j', ' '])
const TECLAS_VOLVER = new Set(['ArrowUp', 'ArrowLeft', 'k'])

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
  const [marca, setMarca] = useState<{ top: number; left: number; height: number } | null>(null)
  const [escala] = useState(escalaDePantalla)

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

  // La marca del margen, a la altura del bloque activo (medida en pantalla y pasada a CSS con el zoom de la interfaz).
  const medir = useCallback(() => {
    const el = bloques.current[u]
    const a = hojas.current?.getBoundingClientRect()
    if (!el || !a) return setMarca(null)
    const r = el.getBoundingClientRect()
    setMarca({ top: Math.round(aCss(r.top - a.top)), left: Math.round(aCss(r.left - a.left)) - 14, height: Math.round(aCss(r.height)) })
  }, [u])
  useLayoutEffect(() => {
    medir()
    if (!hojas.current || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(medir)
    ro.observe(hojas.current)
    return () => ro.disconnect()
  }, [medir])

  // Al terminar de desplazar tú (rueda, trackpad, AvPág), el bloque que cruza la línea del 35 % pasa a ser el activo.
  useEffect(() => {
    if (!cuerpo) return
    let espera = 0
    const elegir = () => {
      if (estaProgramado()) return
      const zona = cuerpo.getBoundingClientRect()
      const rects = bloques.current.map((el) => el?.getBoundingClientRect() ?? { top: -1e9, bottom: -1e9 })
      const k = elegirPorLinea(rects, zona.top + zona.height * 0.35)
      if (k >= 0) setU(k)
    }
    const alDesplazar = () => {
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
      const d = paso(e)
      if (d == null) return false
      e.preventDefault()
      const ahora = uRef.current
      ir(d === Infinity ? total - 1 : d === -Infinity ? 0 : d > 0 ? siguiente(ahora, total) : anterior(ahora))
      return true
    },
    [ir, total],
  )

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
                const fondo = activo ? fondoDelRecorte(c) : null
                const estilo: CSSProperties = {
                  left: pct(c.x),
                  top: pct(c.y),
                  width: pct(c.ancho),
                  height: pct(c.alto),
                  ...(fondo ? { backgroundImage: `url("${src}")`, backgroundSize: fondo.tamano, backgroundPosition: fondo.posicion } : {}),
                }
                return (
                  <div
                    key={k}
                    ref={(el) => {
                      bloques.current[n] = el
                    }}
                    className={`lector-bloque ${b.tipo} ${activo ? 'activo' : ''}`}
                    style={estilo}
                    tabIndex={-1}
                    role={b.tipo === 'figura' ? 'img' : undefined}
                    aria-label={b.texto || t('lector.figura')}
                    aria-current={activo || undefined}
                    onClick={() => {
                      if (!(window.getSelection()?.toString() ?? '').trim()) ir(n)
                    }}
                  />
                )
              })}
            </div>
          )
        })}
        {marca && <div className="foco-marca lector-marca" aria-hidden="true" style={{ top: marca.top, left: marca.left, height: marca.height }} />}
      </div>
    </MarcoFoco>
  )
}

function LectorTexto({ versionId, titulo, texto, alSalir }: { versionId: number; titulo: string; texto: string; alSalir: () => void }) {
  const [papel, setPapel] = useState<HTMLDivElement | null>(null)
  const [cuerpo, setCuerpo] = useState<HTMLDivElement | null>(null)
  const [inicial] = useState(() => leerPosicion(versionId))
  const { u, unidades, mover, ir, marca } = usarParrafoActivo(papel, cuerpo, `doc-${versionId}`, inicial)
  useEffect(() => {
    if (unidades.length) guardarPosicion(versionId, u)
  }, [versionId, u, unidades.length])
  const teclas = useCallback(
    (e: KeyboardEvent, ctx: { menuAbierto: boolean }) => {
      if (debeIgnorar(e, { pantalla: 'idea', menuAbierto: ctx.menuAbierto })) return false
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
        </div>
      </article>
    </MarcoFoco>
  )
}
