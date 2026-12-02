import { useEffect, useRef, useState } from 'react'
import { ErrorApi, EVENTO_DOCUMENTOS, verDocumentoChat } from '../api.ts'
import { t, type Clave } from '../i18n/i18n.ts'
import { usarIdioma } from '../i18n/usarIdioma.ts'
import BarraCuota from './BarraCuota.tsx'
import {
  botones,
  faseDe,
  fraccion,
  hayQueSeguir,
  hayVideo,
  motivoDeFallo,
  pausaSiguiente,
  porDelante,
  urlVideo,
  type DocumentoChat,
} from './documentosChat.ts'

// El documento que el chat prepara a petición («dame el PDF», «las fichas», «unas diapositivas»): mientras se hace, su
// progreso y lo que gasta de cuota; cuando está listo, un botón por cada fichero (y «Abrir» para las diapositivas en HTML,
// «Ver vídeo» para un vídeo: abre el reproductor de la app).
// El estado se pregunta al servidor mientras esté pendiente (la lógica de cuándo y qué botones, en documentosChat.ts).
export default function DocumentoChatTarjeta({ inicial, alReintentar }: { inicial: DocumentoChat; alReintentar?: (texto: string) => void }) {
  usarIdioma()
  const [d, setD] = useState<DocumentoChat>(inicial)
  const intento = useRef(0)

  useEffect(() => setD((previo) => (previo.id === inicial.id && previo.estado !== 'pendiente' ? previo : inicial)), [inicial])

  useEffect(() => {
    if (!hayQueSeguir(d)) return
    let vigente = true
    const id = window.setTimeout(async () => {
      try {
        const nuevo = await verDocumentoChat(d.id)
        if (!vigente) return
        intento.current += 1 // cada vuelta espera un poco más (hasta 6 s)
        setD(nuevo)
        if (!hayQueSeguir(nuevo)) window.dispatchEvent(new Event(EVENTO_DOCUMENTOS))
      } catch (e) {
        if (!vigente) return
        // Borrado mientras se hacía: ya no hay nada que seguir. Otro fallo (red): se vuelve a intentar más tarde.
        if (e instanceof ErrorApi && e.codigo === 404) return setD({ ...d, estado: 'fallido', error: 'cancelado' })
        intento.current += 1
        setD({ ...d })
      }
    }, pausaSiguiente(intento.current))
    return () => {
      vigente = false
      window.clearTimeout(id)
    }
  }, [d])

  const tipo = t(`doc.tipo.${d.tipo}` as Clave)
  if (d.estado === 'pendiente') {
    const fase = faseDe(d.progreso?.nodo)
    const f = fraccion(d.progreso)
    const delante = porDelante(d.progreso)
    return (
      <div className="doc-chat doc-pendiente" role="status" aria-live="polite">
        <div className="doc-cabecera">
          <span className="doc-tipo">{tipo}</span>
          <span className="doc-fase">{delante ? t('doc.enCola', { n: delante }) : fase ? t(`doc.fase.${fase}` as Clave) : t('doc.preparando')}</span>
        </div>
        <span className="doc-barra" role="progressbar" aria-label={t('doc.progresoAria')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={f == null ? undefined : Math.round(f * 100)}>
          <span className={f == null ? 'doc-barra-vaga' : ''} style={f == null ? undefined : { width: `${Math.max(6, f * 100)}%` }} />
        </span>
        <BarraCuota accion={{ accion: 'documento' }} />
      </div>
    )
  }
  if (d.estado === 'fallido') {
    const m = motivoDeFallo(d)
    return (
      <div className="doc-chat doc-fallido" role="alert">
        <p>{m.detalle ? t('doc.error.detalle', { detalle: m.detalle }) : t(m.clave)}</p>
        {alReintentar && (
          <button type="button" className="boton-mini" onClick={() => alReintentar(t(`doc.pedido.${d.tipo}` as Clave))}>
            {t('doc.reintentar')}
          </button>
        )}
      </div>
    )
  }
  return (
    <div className="doc-chat doc-listo">
      <div className="doc-cabecera">
        <span className="doc-tipo">{tipo}</span>
        <strong className="doc-titulo">{d.titulo || t('doc.sinTitulo')}</strong>
      </div>
      <div className="doc-botones">
        {hayVideo(d) && (
          <a className="boton" href={urlVideo(d.id)}>
            {t('doc.verVideo')}
          </a>
        )}
        {botones(d).map((b) => (
          <a
            key={b.nombre}
            className={`boton${b.nombre === 'pdf' ? '' : ' boton-secundario'}`}
            href={b.url}
            {...(b.modo === 'abrir' ? { target: '_blank', rel: 'noreferrer' } : { download: '' })}
          >
            {b.nombre === 'html' ? t('doc.abrir') : b.nombre === 'pdf' ? t('doc.descargarPdf') : t('doc.descargarMd')}
          </a>
        ))}
      </div>
      <small className="nota">{t('doc.verEnNotas')}</small>
    </div>
  )
}
