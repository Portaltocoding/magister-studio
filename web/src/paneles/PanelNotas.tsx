import { useEffect, useMemo, useState } from 'react'
import { t, type Clave } from '../i18n/i18n.ts'
import Markdown from '../componentes/Markdown.tsx'
import rehypeKatex from 'rehype-katex'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import { borrarDocumentoChat, borrarNota, comentarNota, EVENTO_DOCUMENTOS, EVENTO_NOTAS, listarDocumentosChat, listarNotas, type Nota } from '../api.ts'
import { botones, hayVideo, urlVideo, type DocumentoChat } from '../componentes/documentosChat.ts'
import Vacio, { irARuta } from '../componentes/Vacio.tsx'
import { TextoError } from '../componentes/Cargando.tsx'
import { usarIdioma } from '../i18n/usarIdioma.ts'
import { localeActual } from '../componentes/formato.ts'

// Mis notas: lo que guardaste de Estudio libre. Se buscan, se comentan, se borran y se descargan en Markdown.

const LARGA = 700 // a partir de aquí la nota sale recogida, con «Ver entera»

const fecha = (iso: string) => new Date(iso).toLocaleDateString(localeActual(), { day: 'numeric', month: 'short', year: 'numeric' })

function descargar(notas: Nota[]) {
  const partes = [`# ${t('notas.titulo')}`, '']
  for (const n of notas) {
    partes.push(`## ${fecha(n.creada_en)}${n.origen ? ` · ${n.origen}` : ''}`, '', n.texto.trim(), '')
    if (n.comentario) partes.push(`> ${n.comentario.replace(/\n/g, '\n> ')}`, '')
    partes.push('---', '')
  }
  const url = URL.createObjectURL(new Blob([partes.join('\n')], { type: 'text/markdown;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = t('notas.archivo')
  a.click()
  URL.revokeObjectURL(url)
}

function Tarjeta({ n, alCambiar }: { n: Nota; alCambiar: () => void }) {
  const [abierta, setAbierta] = useState(n.texto.length <= LARGA)
  const [comentario, setComentario] = useState(n.comentario ?? '')
  const [guardado, setGuardado] = useState(false)
  return (
    <article className="nota-tarjeta">
      <div className="nota-cabecera">
        <span className="nota-tipo">{n.completa ? t('notas.entera') : t('notas.trozo')}</span>
        <span className="nota-meta">
          {fecha(n.creada_en)}
          {n.origen &&
            (n.conversacion_id ? (
              <>
                {t('notas.de')}
                <a href={`#/conversacion/${n.conversacion_id}`}>«{n.origen}»</a>
              </>
            ) : (
              <>{t('notas.deBorrada', { origen: n.origen })}</>
            ))}
        </span>
        <button
          type="button"
          className="boton-mini nota-borrar"
          aria-label={t('notas.borrarAria')}
          onClick={async () => {
            if (!confirm(t('notas.confirmar'))) return
            await borrarNota(n.id)
            alCambiar()
          }}
        >
          {t('notas.borrar')}
        </button>
      </div>
      <div className={`nota-texto ${abierta ? '' : 'recogida'}`}>
        <Markdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>
          {n.texto}
        </Markdown>
      </div>
      {!abierta && (
        <button type="button" className="nota-ver" onClick={() => setAbierta(true)}>
          {t('notas.verEntera')}
        </button>
      )}
      <label className="nota-comentario">
        <span>{t('notas.comentario')} {guardado && <small>{t('notas.guardado')}</small>}</span>
        <textarea
          rows={2}
          placeholder={t('notas.comentarioPh')}
          value={comentario}
          onChange={(e) => {
            setComentario(e.target.value)
            setGuardado(false)
          }}
          onBlur={async () => {
            if ((n.comentario ?? '') === comentario.trim()) return
            await comentarNota(n.id, comentario.trim() || null)
            setGuardado(true)
          }}
        />
      </label>
    </article>
  )
}

// «Documentos del chat»: los PDF, fichas y diapositivas que pediste en Estudio libre, con su descarga y su borrado.
function DocumentosDelChat({ docs, alCambiar }: { docs: DocumentoChat[]; alCambiar: () => void }) {
  if (!docs.length) return null
  return (
    <section className="notas-docs" aria-labelledby="notas-docs-t">
      <h2 id="notas-docs-t">{t('notas.docs.titulo')}</h2>
      <p className="nota">{t('notas.docs.intro')}</p>
      <ul className="notas-docs-lista">
        {docs.map((d) => (
          <li key={d.id} className="nota-doc">
            <div className="nota-doc-datos">
              <span className="nota-tipo">{t(`doc.tipo.${d.tipo}` as Clave)}</span>
              <strong>{d.titulo || t('doc.sinTitulo')}</strong>
              <span className="nota-meta">
                {d.creado_en ? fecha(d.creado_en) : ''}
                {d.origen && d.conversacion_id ? (
                  <>
                    {t('notas.docs.de')}
                    <a href={`#/conversacion/${d.conversacion_id}`}>«{d.origen}»</a>
                  </>
                ) : null}
              </span>
              {d.estado === 'pendiente' && <small className="nota">{t('notas.docs.preparando')}</small>}
              {d.estado === 'fallido' && <small className="nota">{t('notas.docs.fallido')}</small>}
            </div>
            <div className="doc-botones">
              {hayVideo(d) && (
                <a className="boton-mini" href={urlVideo(d.id)}>
                  {t('doc.verVideo')}
                </a>
              )}
              {botones(d).map((b) => (
                <a
                  key={b.nombre}
                  className="boton-mini"
                  href={b.url}
                  {...(b.modo === 'abrir' ? { target: '_blank', rel: 'noreferrer' } : { download: '' })}
                >
                  {b.nombre === 'html' ? t('doc.abrir') : b.nombre === 'pdf' ? t('doc.descargarPdf') : t('doc.descargarMd')}
                </a>
              ))}
              <button
                type="button"
                className="boton-mini nota-borrar"
                aria-label={t('notas.docs.borrarAria')}
                onClick={async () => {
                  if (!confirm(t('notas.docs.confirmar'))) return
                  await borrarDocumentoChat(d.id).catch(() => undefined)
                  alCambiar()
                }}
              >
                {t('notas.docs.borrar')}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default function PanelNotas() {
  usarIdioma() // los textos siguen al idioma
  const [notas, setNotas] = useState<Nota[] | null>(null)
  const [docs, setDocs] = useState<DocumentoChat[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busca, setBusca] = useState('')

  const cargarDocs = () =>
    listarDocumentosChat()
      .then(setDocs)
      .catch(() => undefined) // sin la lista de documentos, las notas se ven igual
  const cargar = () =>
    listarNotas()
      .then((ns) => {
        setNotas(ns)
        setError(null)
      })
      .catch((e) => setError(String((e as Error).message)))
  useEffect(() => {
    cargar()
    cargarDocs()
    window.addEventListener(EVENTO_NOTAS, cargar)
    window.addEventListener(EVENTO_DOCUMENTOS, cargarDocs)
    return () => {
      window.removeEventListener(EVENTO_NOTAS, cargar)
      window.removeEventListener(EVENTO_DOCUMENTOS, cargarDocs)
    }
  }, [])

  const vistas = useMemo(() => {
    const q = busca.trim().toLowerCase()
    if (!notas || !q) return notas ?? []
    return notas.filter((n) => `${n.texto} ${n.comentario ?? ''} ${n.origen ?? ''}`.toLowerCase().includes(q))
  }, [notas, busca])

  if (error) return <div className="panel"><TextoError texto={error} antes={t('notas.noCarga')} /></div>
  if (!notas) return <div className="panel" />
  if (!notas.length && !docs.length)
    return (
      <div className="panel">
        <Vacio
          etiqueta={t('vacio.notas.etq')}
          titulo={t('vacio.notas.titulo')}
          texto={t('vacio.notas.texto')}
          pasos={[
            { titulo: t('vacio.notas.p1.t'), texto: t('vacio.notas.p1.x') },
            { titulo: t('vacio.notas.p2.t'), texto: t('vacio.notas.p2.x') },
            { titulo: t('vacio.notas.p3.t'), texto: t('vacio.notas.p3.x') },
          ]}
          acciones={[{ texto: t('vacio.notas.ir'), principal: true, alPulsar: () => irARuta('#/libre') }]}
        />
      </div>
    )
  return (
    <div className="panel notas">
      <h1>{t('notas.titulo')}</h1>
      <p className="nota">{t('notas.intro')}</p>
      <div className="notas-barra">
        <input type="search" placeholder={t('notas.buscar')} aria-label={t('notas.buscar')} value={busca} onChange={(e) => setBusca(e.target.value)} />
        <button type="button" className="boton" onClick={() => descargar(vistas)}>
          {vistas.length === notas.length ? t('notas.descargarTodas') : t('notas.descargarEstas', { n: vistas.length })}
        </button>
      </div>
      {!vistas.length && notas.length > 0 && <p className="nota">{t('notas.ninguna', { busca })}</p>}
      <div className="notas-lista">
        {vistas.map((n) => (
          <Tarjeta key={n.id} n={n} alCambiar={cargar} />
        ))}
      </div>
      <DocumentosDelChat docs={docs} alCambiar={cargarDocs} />
    </div>
  )
}
