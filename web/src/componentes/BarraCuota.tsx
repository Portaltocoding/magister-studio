// La barra de uso: cuánto llevas de tu sesión (la ventana de 5 horas de la suscripción) y de la semana, sin hablar de
// tokens. Si se le pasa una acción (un vídeo de 6 minutos, el material de una lección), marca encima, rayado, lo que se
// comería antes de aceptarla. Los datos los da el propio Claude tras cada respuesta; la estimación sale de tu uso real.
import { useEffect, useState } from 'react'
import { pedir } from '../api.ts'
import { idiomaActual, t } from '../i18n/i18n.ts'
import { usarIdioma } from '../i18n/usarIdioma.ts'

interface Ventana {
  uso: number
  // null: la ventana ya se renovó y aún no se sabe cuándo vuelve a hacerlo (llega con la próxima respuesta).
  reinicia: number | null
}
interface Estado {
  sesion: Ventana | null
  semana: Ventana | null
}
interface Estimacion {
  sesion: { extra: number | null; calibrada: boolean }
  semana: { extra: number | null; calibrada: boolean }
}

export type Accion =
  | { accion: 'video'; minutos: number }
  // `lecciones`: el material de varias a la vez (el asesor preparando varias lecciones).
  | { accion: 'material'; lecciones?: number }
  | { accion: 'diapositivas' }
  | { accion: 'mensaje' }
  | { accion: 'proyecto' }
  | { accion: 'nivel' }
  // Un documento que se pide en el chat (PDF de apuntes, fichas o diapositivas): una llamada que lo escribe todo.
  | { accion: 'documento' }
  | { accion: 'plan' }
  // Buscar fuentes para una lección: dos llamadas (las consultas y el juez que lee lo encontrado); con `lecciones`, para
  // varias (aceptar un plan y buscar fuentes).
  | { accion: 'research'; lecciones?: number }

const loc = () => (idiomaActual() === 'en' ? 'en-GB' : 'es-ES')
const pct = (x: number) => Math.round(x * 100)
const POCO = 0.05 // menos del 5 % de la sesión: una línea en vez de las barras

function cuando(epoch: number | null, semana: boolean): string {
  if (epoch == null) return ''
  const d = new Date(epoch * 1000)
  const hora = d.toLocaleTimeString(loc(), { hour: '2-digit', minute: '2-digit' })
  const hoy = new Date().toDateString() === d.toDateString()
  if (!semana && hoy) return t('cuota.aLas', { hora })
  return t('cuota.elDiaALas', { dia: d.toLocaleDateString(loc(), { weekday: 'long' }), hora })
}

function Fila({ nombre, v, extra, semana, compacta }: { nombre: string; v: Ventana; extra: number | null; semana: boolean; compacta: boolean }) {
  const usado = Math.min(1, v.uso)
  const mas = extra ? Math.min(1 - usado, extra) : 0
  const pasa = extra != null && v.uso + extra > 1
  const renovacion = v.reinicia == null ? t('cuota.recienRenovada') : t('cuota.seRenueva', { cuando: cuando(v.reinicia, semana) })
  const texto = t('cuota.usado', { nombre, pct: pct(v.uso), renovacion })
  return (
    <div className={`cuota-fila ${pasa ? 'cuota-pasa' : ''}`} title={texto}>
      {!compacta && <span className="cuota-nombre">{nombre}</span>}
      <span className="cuota-barra" role="meter" aria-label={texto} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct(v.uso)}>
        <span className="cuota-usado" style={{ width: `${usado * 100}%` }} />
        {mas > 0 && <span className="cuota-extra" style={{ left: `${usado * 100}%`, width: `${Math.max(1.5, mas * 100)}%` }} />}
      </span>
      {!compacta && (
        <span className="cuota-dato">
          {pct(v.uso)} %{extra != null && <strong> +{extra < 0.005 ? '<1' : pct(extra)} %</strong>}
          <small> · {renovacion}</small>
        </span>
      )}
    </div>
  )
}

export default function BarraCuota({ accion, compacta = false }: { accion?: Accion; compacta?: boolean }) {
  usarIdioma()
  const [estado, setEstado] = useState<Estado | null>(null)
  const [estimacion, setEstimacion] = useState<Estimacion | null>(null)
  const clave = accion ? JSON.stringify(accion) : ''

  useEffect(() => {
    let vigente = true
    const leer = () =>
      pedir<Estado>('/api/cuota')
        .then((e) => vigente && setEstado(e))
        .catch(() => undefined)
    leer()
    // Cada respuesta del tutor actualiza la cuota: se relee cada minuto.
    const t = setInterval(leer, 60_000)
    return () => {
      vigente = false
      clearInterval(t)
    }
  }, [])

  useEffect(() => {
    if (!accion) return setEstimacion(null)
    let vigente = true
    const q = new URLSearchParams({
      accion: accion.accion,
      ...('minutos' in accion ? { minutos: String(accion.minutos) } : {}),
      ...('lecciones' in accion && accion.lecciones && accion.lecciones > 1 ? { lecciones: String(accion.lecciones) } : {}),
    })
    pedir<Estimacion>(`/api/cuota/estimar?${q}`)
      .then((e) => vigente && setEstimacion(e))
      .catch(() => vigente && setEstimacion(null))
    return () => {
      vigente = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [clave])

  if (!estado?.sesion && !estado?.semana) {
    if (compacta) return null
    return <p className="nota cuota-vacia">{t('cuota.vacia')}</p>
  }
  const pasa = estimacion && estado.sesion && estimacion.sesion.extra != null && estado.sesion.uso + estimacion.sesion.extra > 1
  // Si gasta poco y te sobra sesión, basta una línea: las barras, para lo que de verdad pesa.
  const extra = estimacion?.sesion.extra
  // En compacto, un gasto pequeño no se ve en la barra (es una raya de menos de un píxel): se dice con palabras.
  if (compacta && estado.sesion && extra != null && extra < POCO && estado.sesion.uso < 0.8)
    return <small className="nota cuota-poco">{t('cuota.gastaCompacto', { x: extra < 0.005 ? t('cuota.menos1') : t('cuota.un', { n: pct(extra) }) })}</small>
  if (!compacta && estado.sesion && extra != null && extra < POCO && estado.sesion.uso < 0.8)
    return (
      <p className="nota cuota-poco" title={t('cuota.semanaTitulo', { n: estado.semana ? pct(estado.semana.uso) : '—' })}>
        {t('cuota.gastaPoco', { x: extra < 0.005 ? t('cuota.menos1') : t('cuota.un', { n: pct(extra) }), n: pct(estado.sesion.uso) })}
      </p>
    )
  return (
    <div className={`cuota ${compacta ? 'cuota-compacta' : ''}`}>
      {estado.sesion && <Fila nombre={t('cuota.sesion')} v={estado.sesion} extra={estimacion?.sesion.extra ?? null} semana={false} compacta={compacta} />}
      {estado.semana && <Fila nombre={t('cuota.semana')} v={estado.semana} extra={estimacion?.semana.extra ?? null} semana compacta={compacta} />}
      {!compacta && estimacion && (
        <p className="nota cuota-nota">
          {pasa
            ? t('cuota.noCabe')
            : estimacion.sesion.extra == null && estimacion.semana.extra == null
              ? t('cuota.aunNo')
              : t('cuota.rayado')}
          {estimacion.sesion.calibrada ? '' : t('cuota.aprox')}
        </p>
      )}
    </div>
  )
}
