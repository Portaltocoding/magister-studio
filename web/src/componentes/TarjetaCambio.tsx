import { useEffect, useRef, useState } from 'react'
import { EVENTO_CAMBIO_APLICADO, decidirCambio, type CambioAplicado, type CambioAsesor, type LineaCambio } from '../api.ts'
import { mensajeDe } from './Cargando.tsx'
import BarraCuota from './BarraCuota.tsx'
import { t } from '../i18n/i18n.ts'

// La tarjeta del cambio que propone el asesor (ADR-0017), en su ventana y en Estudio libre: nada se toca hasta que
// pulsas «Aplicar», y lo aplicado se puede deshacer.
export const tituloCambio = (estado: CambioAsesor['estado']): string => t(`asesor.cambio.${estado}`)

// El cambio que ofreció el asesor: nada se toca hasta que pulsas «Aplicar», y lo aplicado se puede deshacer.
export default function TarjetaCambio({ cambio, alCambiar, alRepetir, enfocar = false }: {
  cambio: CambioAsesor
  alCambiar: (c: CambioAsesor) => void
  alRepetir: () => void
  // Acaba de llegar a lo que preguntaste: «Aplicar» coge el foco si no estás escribiendo otra cosa.
  enfocar?: boolean
}) {
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Las lecciones cuyos apuntes encola: sus líneas son las que «Deshacer» no deshace (NO_SE_DESHACE en asesor/cambios.py).
  const preparar = (cambio.lineas as LineaCambio[]).filter((l) => l.deshace === false).length
  const caja = useRef<HTMLDivElement | null>(null)
  const aplicar = useRef<HTMLButtonElement | null>(null)
  const devolverFoco = useRef(false)
  useEffect(() => {
    if (!enfocar || cambio.estado !== 'propuesta') return
    const a = document.activeElement
    const escribiendo = a instanceof HTMLInputElement && a.value.trim() !== ''
    if (!a || a === document.body || (a.closest('.asesor-chat') && !escribiendo)) aplicar.current?.focus()
    // eslint-disable-next-line react-hooks/exhaustive-deps -- solo cuando aparece
  }, [enfocar])
  // Al aplicar, descartar o deshacer, el botón pulsado desaparece: el foco pasa al siguiente (o a la tarjeta).
  useEffect(() => {
    if (ocupado || !devolverFoco.current) return
    devolverFoco.current = false
    const a = document.activeElement
    if (a && a !== document.body && !caja.current?.contains(a)) return
    ;(caja.current?.querySelector<HTMLButtonElement>('button:not(:disabled)') ?? caja.current)?.focus()
  }, [ocupado, cambio.estado])
  const hacer = async (que: 'aplicar' | 'descartar' | 'deshacer') => {
    devolverFoco.current = !!caja.current?.contains(document.activeElement)
    setOcupado(true)
    setError(null)
    try {
      const c = await decidirCambio(cambio.id, que)
      alCambiar(c)
      if (c.estado === 'aplicada' || c.estado === 'deshecha') {
        const detail: CambioAplicado = { proyecto_id: c.proyecto_id, nuevos: c.nuevos, plan_id: c.plan_id ?? null }
        window.dispatchEvent(new CustomEvent(EVENTO_CAMBIO_APLICADO, { detail }))
      }
    } catch (e) {
      setError(mensajeDe(e))
    } finally {
      setOcupado(false)
    }
  }
  return (
    <div ref={caja} tabIndex={-1} className={`asesor-cambio ${cambio.estado}`} role="group" aria-label={tituloCambio(cambio.estado)}>
      <p className="asesor-cambio-etq" role="status">
        {cambio.estado === 'aplicada' ? '✓ ' : ''}
        {tituloCambio(cambio.estado)}
      </p>
      {/* Lo que hace, contado por el código a partir de las acciones validadas (no lo que el asesor prometió antes). */}
      {cambio.en_breve && <p className="asesor-cambio-breve">{cambio.en_breve}</p>}
      <ul>
        {(cambio.lineas as LineaCambio[]).map((l, i) => (
          <li key={i}>
            {l.texto}
            {l.motivo && <small>{l.motivo}</small>}
            {l.deshace === false && <small>{t('asesor.noSeDeshace')}</small>}
          </li>
        ))}
      </ul>
      {cambio.pendiente && <p className="asesor-cambio-aviso">{t('asesor.seQuedaFuera', { texto: cambio.pendiente })}</p>}
      {cambio.consultado.length > 0 && <p className="asesor-cambio-consultado">{t('asesor.heMirado', { lista: cambio.consultado.join(t('asesor.y')) })}</p>}
      {/* Cómo lo ha pensado: qué miró y por qué, vuelta a vuelta (spec del ayudante con herramientas). */}
      {cambio.razonamiento && cambio.razonamiento.length > 0 && (
        <details className="asesor-cambio-razonamiento">
          <summary>{t('asesor.comoLoHaPensado')}</summary>
          <ul>
            {cambio.razonamiento.map((r, i) => (
              <li key={i}>{t('asesor.miroPorque', { que: r.que, por_que: r.por_que })}</li>
            ))}
          </ul>
        </details>
      )}
      {cambio.estado === 'caducada' && cambio.motivo_estado && <p className="nota">{cambio.motivo_estado}</p>}
      {cambio.estado === 'caducada' && (
        <div className="asesor-cambio-botones">
          <button type="button" className="suave" onClick={alRepetir}>
            {t('asesor.otraVez')}
          </button>
        </div>
      )}
      {error && <p className="nota" role="alert">{error}</p>}
      {/* Preparar apuntes es lo único que no se deshace (y lo único caro): lo que gastarían, antes de «Aplicar». */}
      {cambio.estado === 'propuesta' && preparar > 0 && <BarraCuota accion={{ accion: 'material', lecciones: preparar }} compacta />}
      {/* Lo que solo prepara apuntes no se deshace: sin botón de «Deshacer». */}
      {(cambio.estado === 'propuesta' || (cambio.estado === 'aplicada' && cambio.deshacible !== false)) && (
        <div className="asesor-cambio-botones">
          {cambio.estado === 'propuesta' ? (
            <>
              <button ref={aplicar} type="button" disabled={ocupado} onClick={() => void hacer('aplicar')}>
                {ocupado ? t('asesor.aplicando') : t('asesor.aplicar')}
              </button>
              <button type="button" className="suave" disabled={ocupado} onClick={() => void hacer('descartar')}>
                {t('asesor.descartar')}
              </button>
            </>
          ) : (
            <button type="button" className="suave" disabled={ocupado} onClick={() => void hacer('deshacer')}>
              {ocupado ? t('asesor.deshaciendo') : t('asesor.deshacer')}
            </button>
          )}
        </div>
      )}
    </div>
  )
}
