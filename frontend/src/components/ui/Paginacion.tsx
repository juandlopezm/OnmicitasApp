import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'

interface PaginacionProps {
  pagina: number
  limite: number
  total: number
  cargando?: boolean
  onCambiar: (pagina: number) => void
}

/** "Mostrando 21–40 de 135" + Anterior / Siguiente. No se muestra si todo cabe en una página. */
export function Paginacion({ pagina, limite, total, cargando = false, onCambiar }: PaginacionProps) {
  const totalPaginas = Math.max(1, Math.ceil(total / limite))
  if (total <= limite) return null

  const desde = (pagina - 1) * limite + 1
  const hasta = Math.min(pagina * limite, total)

  return (
    <nav className="flex items-center justify-between gap-3 pt-4" aria-label="Paginación">
      <p className="text-sm text-muted-foreground">
        Mostrando {desde}–{hasta} de {total}
      </p>
      <div className="flex items-center gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={cargando || pagina <= 1}
          onClick={() => onCambiar(pagina - 1)}
        >
          <ChevronLeft className="size-4" /> Anterior
        </Button>
        <span className="text-sm tabular-nums">
          {pagina} / {totalPaginas}
        </span>
        <Button
          variant="outline"
          size="sm"
          disabled={cargando || pagina >= totalPaginas}
          onClick={() => onCambiar(pagina + 1)}
        >
          Siguiente <ChevronRight className="size-4" />
        </Button>
      </div>
    </nav>
  )
}
