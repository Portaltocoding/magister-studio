import { useEffect, useState } from 'react'

// Pantallas estrechas: no hay margen para la mascota; baja al pie y su bocadillo sale desde abajo.
export function usarEstrecho(): boolean {
  const consulta = '(max-width: 1000px)'
  const [estrecho, setEstrecho] = useState(() => window.matchMedia?.(consulta).matches ?? false)
  useEffect(() => {
    const m = window.matchMedia?.(consulta)
    if (!m) return
    const cambio = () => setEstrecho(m.matches)
    m.addEventListener('change', cambio)
    return () => m.removeEventListener('change', cambio)
  }, [])
  return estrecho
}
