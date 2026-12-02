import { useState } from 'react'
import { aplicarTemas } from '../api.ts'
import { errorLegible } from './errores.ts'
import { t } from '../i18n/i18n.ts'
import { usarIdioma } from '../i18n/usarIdioma.ts'
import {
  anotarAplicada,
  CLAVE_APLICADAS,
  faltaParaAplicar,
  leerAplicadas,
  propuestaValida,
  quitarDocumento,
  quitarLectura,
  renombrar,
  type PropuestaTemas,
  type ResultadoAplicar,
} from './temasChat.ts'

const guardadas = (): string | null => {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage.getItem(CLAVE_APLICADAS)
  } catch {
    return null
  }
}

// La propuesta de temas del chat (spec 2026-12-02): la revisas (quitar documentos o lecturas, renombrar un tema nuevo) y
// la aplicas tú con el botón. Nada se crea ni se mueve antes.
export default function PropuestaTemasTarjeta({ inicial, mensajeId, alAplicar }: { inicial: PropuestaTemas; mensajeId: number | null; alAplicar?: () => void }) {
  usarIdioma()
  const previo = mensajeId == null ? undefined : leerAplicadas(guardadas())[String(mensajeId)]
  const [p, setP] = useState<PropuestaTemas>(inicial)
  const [hecho, setHecho] = useState<ResultadoAplicar | null>(previo ?? null)
  const [aplicando, setAplicando] = useState(false)
  const [error, setError] = useState<string | null>(null)
  if (!propuestaValida(inicial)) return null

  const falta = faltaParaAplicar(p)
  const aplicar = async () => {
    setAplicando(true)
    setError(null)
    try {
      const r = await aplicarTemas(p)
      setHecho(r)
      alAplicar?.()
      if (mensajeId != null)
        try {
          localStorage.setItem(CLAVE_APLICADAS, anotarAplicada(guardadas(), mensajeId, r))
        } catch {
          /* sin almacenamiento: al recargar vuelve el botón, y aplicarlo otra vez no duplica temas */
        }
    } catch (e) {
      setError(errorLegible(String((e as Error).message)).mensaje)
    } finally {
      setAplicando(false)
    }
  }

  if (hecho) {
    const docs = hecho.temas.reduce((n, x) => n + x.documentos, 0)
    return (
      <div className="doc-chat temas-chat">
        <div className="doc-cabecera">
          <span className="doc-tipo">{t('temas.chat.etq')}</span>
        </div>
        <p className="nota" role="status">
          {t('temas.chat.hecho', { temas: hecho.temas.map((x) => x.nombre).join(', ') || '—', docs, lecturas: hecho.lecturas })}
        </p>
        <div className="doc-botones">
          <a className="boton-mini" href="#/temas">
            {t('temas.chat.verFuentes')}
          </a>
          {hecho.lecturas > 0 && (
            <a className="boton-mini" href="#/calendario">
              {t('temas.chat.verCalendario')}
            </a>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="doc-chat temas-chat">
      <div className="doc-cabecera">
        <span className="doc-tipo">{t('temas.chat.etq')}</span>
      </div>
      {p.temas.map((tema, i) => (
        <div className="temas-chat-tema" key={i}>
          <label className="temas-chat-nombre">
            <span className="doc-tipo">{tema.tema_id === null ? t('temas.chat.nuevo') : t('temas.chat.existe')}</span>
            {tema.tema_id === null ? (
              <input value={tema.nombre} maxLength={200} onChange={(e) => setP(renombrar(p, i, e.target.value))} aria-label={t('temas.chat.nombre')} />
            ) : (
              <strong className="doc-titulo">{tema.nombre}</strong>
            )}
          </label>
          {tema.documentos.length > 0 && (
            <ul className="temas-chat-lista">
              {tema.documentos.map((d) => (
                <li key={d.documento_id}>
                  <span>{d.titulo}</span>
                  <button type="button" className="boton-mini boton-secundario" onClick={() => setP(quitarDocumento(p, d.documento_id))}
                    aria-label={t('temas.chat.quitar', { titulo: d.titulo })}>
                    ✕
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
      {p.lecturas.length > 0 && (
        <div className="temas-chat-tema">
          <span className="doc-tipo">{t('temas.chat.lecturas', { n: p.lecturas.length })}</span>
          <ul className="temas-chat-lista">
            {p.lecturas.map((l, i) => (
              <li key={`${l.documento_id}-${l.fecha}`}>
                <span>
                  <time dateTime={l.fecha}>{l.fecha}</time>
                  {l.hora ? ` · ${l.hora}` : ''} · {l.titulo}
                </span>
                <button type="button" className="boton-mini boton-secundario" onClick={() => setP(quitarLectura(p, i))}
                  aria-label={t('temas.chat.quitar', { titulo: l.titulo })}>
                  ✕
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="doc-botones">
        <button type="button" className="boton" disabled={aplicando || falta !== null} onClick={aplicar}>
          {aplicando ? t('temas.chat.aplicando') : t('temas.chat.aplicar')}
        </button>
        {falta && <small className="nota">{t(falta === 'sin_nombre' ? 'temas.chat.faltaNombre' : 'temas.chat.vacia')}</small>}
      </div>
      {error && (
        <p className="nota" role="alert">
          {t('temas.chat.error', { detalle: error })}
        </p>
      )}
    </div>
  )
}
