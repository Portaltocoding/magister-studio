import { useState } from 'react'
import { crearProyectoDeBorrador } from '../api.ts'
import { errorLegible } from './errores.ts'
import { t } from '../i18n/i18n.ts'
import { usarIdioma } from '../i18n/usarIdioma.ts'
import BarraCuota from './BarraCuota.tsx'
import { anotarCreado, borradorValido, CLAVE_CREADOS, cuerpoProyecto, leerCreados, type BorradorProyecto } from './documentosChat.ts'

const guardados = (): string | null => {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage.getItem(CLAVE_CREADOS)
  } catch {
    return null
  }
}

// «Crear este proyecto»: el chat ha redactado el borrador (nombre e idea) y lo creas tú al pulsar, con el mismo
// `POST /api/proyectos` que la pantalla de Proyectos. El modelo nunca crea nada por su cuenta.
export default function BorradorProyectoTarjeta({ borrador, mensajeId }: { borrador: BorradorProyecto; mensajeId: number | null }) {
  usarIdioma()
  const previo = mensajeId == null ? undefined : leerCreados(guardados())[String(mensajeId)]
  const [creado, setCreado] = useState<number | null>(previo ?? null)
  const [creando, setCreando] = useState(false)
  const [error, setError] = useState<string | null>(null)
  if (!borradorValido(borrador)) return null

  const crear = async () => {
    setCreando(true)
    setError(null)
    try {
      const p = await crearProyectoDeBorrador(cuerpoProyecto(borrador))
      setCreado(p.id)
      if (mensajeId != null)
        try {
          localStorage.setItem(CLAVE_CREADOS, anotarCreado(guardados(), mensajeId, p.id))
        } catch {
          /* sin almacenamiento: el botón vuelve al recargar, y ya está creado */
        }
    } catch (e) {
      setError(errorLegible(String((e as Error).message)).mensaje)
    } finally {
      setCreando(false)
    }
  }

  return (
    <div className="doc-chat doc-proyecto">
      <div className="doc-cabecera">
        <span className="doc-tipo">{t('proyecto.borrador.etq')}</span>
        <strong className="doc-titulo">{borrador.nombre}</strong>
      </div>
      {creado != null ? (
        <>
          <p className="nota" role="status">
            {t('proyecto.borrador.creado')}
          </p>
          <div className="doc-botones">
            <a className="boton" href={`#/proyectos/${creado}`}>
              {t('proyecto.borrador.abrir')}
            </a>
          </div>
        </>
      ) : (
        <>
          <div className="doc-botones">
            <button type="button" className="boton" disabled={creando} onClick={crear}>
              {creando ? t('proyecto.borrador.creando') : t('proyecto.borrador.crear')}
            </button>
          </div>
          <BarraCuota accion={{ accion: 'proyecto' }} />
          {error && (
            <p className="nota" role="alert">
              {t('proyecto.borrador.error', { detalle: error })}
            </p>
          )}
        </>
      )}
    </div>
  )
}
