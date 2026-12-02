import { useCallback, useEffect, useState } from 'react'
import { EVENTO_CAMBIO_APLICADO, pantallaDeTemas, type DocumentoAbrible, type TemaConDocumentos } from '../api.ts'
import AbrirDocumento from '../componentes/AbrirDocumento.tsx'
import Cargando, { mensajeDe, TextoError } from '../componentes/Cargando.tsx'
import { localeActual, pluralT } from '../componentes/formato.ts'
import { t } from '../i18n/i18n.ts'
import { usarIdioma } from '../i18n/usarIdioma.ts'

// Biblioteca › Temas (ADR-0026): tus temas con sus documentos, sin plan de por medio. Cada documento se estudia en modo
// foco o se ve tal cual; cada tema dice cuál es su próxima lectura del calendario. Mover un documento de tema sigue en
// Tus fuentes (o pidiéndoselo al chat).
export default function PanelTemas() {
  usarIdioma()
  const [datos, setDatos] = useState<{ temas: TemaConDocumentos[]; sin_tema: DocumentoAbrible[] } | null>(null)
  const [error, setError] = useState<string | null>(null)

  const cargar = useCallback(() => {
    pantallaDeTemas()
      .then((d) => {
        setDatos(d)
        setError(null)
      })
      .catch((e) => setError(mensajeDe(e)))
  }, [])
  useEffect(() => {
    cargar()
    // Lo que apliques desde el chat o el ayudante (un tema nuevo, documentos movidos, lecturas) se ve sin recargar.
    window.addEventListener(EVENTO_CAMBIO_APLICADO, cargar)
    return () => window.removeEventListener(EVENTO_CAMBIO_APLICADO, cargar)
  }, [cargar])

  if (error && !datos) return <div className="panel"><TextoError texto={error} antes={t('temasPanel.noCarga')} /></div>
  if (!datos) return <Cargando reintentar={cargar} />

  return (
    <div className="panel temas-panel">
      <h1>{t('temasPanel.titulo')}</h1>
      <p className="nota">{t('temasPanel.intro')}</p>
      {datos.temas.length === 0 && <p className="vacio">{t('temasPanel.ninguno')}</p>}
      {datos.temas.map((tema) => (
        <details key={tema.id} className="tema-bloque" open={tema.documentos.length > 0}>
          <summary>
            <strong>{tema.nombre}</strong>{' '}
            <span className="nota-linea">{pluralT(tema.documentos.length, 'temasPanel.documento', 'temasPanel.documentos')}</span>
          </summary>
          {tema.proxima && (
            <p className="nota tema-proxima">
              {t('temasPanel.proxima', {
                fecha: new Date(tema.proxima.fecha + 'T12:00:00').toLocaleDateString(localeActual(), { weekday: 'short', day: 'numeric', month: 'short' }),
                titulo: tema.proxima.titulo,
              })}{' '}
              <a href="#/calendario">{t('temasPanel.verCalendario')}</a>
            </p>
          )}
          {tema.documentos.length === 0 ? <p className="nota">{t('temasPanel.vacio')}</p> : <Lista docs={tema.documentos} />}
        </details>
      ))}
      {datos.sin_tema.length > 0 && (
        <details className="tema-bloque">
          <summary>
            <strong>{t('temasPanel.sinTema')}</strong>{' '}
            <span className="nota-linea">{pluralT(datos.sin_tema.length, 'temasPanel.documento', 'temasPanel.documentos')}</span>
          </summary>
          <p className="nota">{t('temasPanel.sinTemaAyuda')}</p>
          <Lista docs={datos.sin_tema} />
        </details>
      )}
    </div>
  )
}

function Lista({ docs }: { docs: DocumentoAbrible[] }) {
  return (
    <ul className="tema-documentos">
      {docs.map((d) => (
        <li key={d.documento_id}>
          <span className="tema-documento-titulo">{d.titulo}</span>
          {d.version_id == null ? (
            <span className="nota-linea">{t('temasPanel.noDisponible')}</span>
          ) : (
            <AbrirDocumento versionId={d.version_id} leible={d.leible} titulo={d.titulo} />
          )}
        </li>
      ))}
    </ul>
  )
}
