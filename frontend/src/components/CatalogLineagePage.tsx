// 22-Dec owner: the Data Catalog lineage full size on its own page (/catalog/lineage?fqn=<table>[&type=...]) - the
// same diagram as under a chat answer ("Open full size"). 22-Dec owner (2): it fills the whole screen - App.tsx shows
// it without the sidebar, top bar, title and page robot; one slim row (back, name), the legend behind a button, the
// diagram as tall as the window (it follows a resize).
import { ArrowLeft } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useRouter } from '../router'
import CatalogLineageFlow, { lineagePageUrl } from './CatalogLineageFlow'
import { Empty } from './maintenanceParts'

const ROOM = 112 // the slim top row, the diagram's buttons and the margins

function windowHeight() {
  return typeof window !== 'undefined' ? window.innerHeight : 900
}

export default function CatalogLineagePage({ fqn, type }: { fqn: string; type: string }) {
  const name = fqn.split('.').pop() || fqn
  const { navigate } = useRouter()
  const [tall, setTall] = useState(windowHeight)
  useEffect(() => {
    const onResize = () => setTall(windowHeight())
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])
  return (
    <div className="flex h-dvh flex-col gap-2 px-3 py-2" data-catalog-lineage-page="">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/catalog?view=chat" className="inline-flex items-center gap-1 text-[13px] font-semibold text-primary! hover:underline">
          <ArrowLeft aria-hidden="true" className="size-4" />Back to the Data Catalog
        </Link>
        <h2 className="m-0 text-[16px] font-semibold text-heading">Lineage of {name}</h2>
      </div>
      {!fqn ? <Empty>Data unavailable - no table was given to start the lineage from.</Empty>
        : <CatalogLineageFlow fqn={fqn} type={type} height={Math.max(360, tall - ROOM)} foldLegend
            onStart={(f, t) => navigate(lineagePageUrl(f, t), { replace: true })} />}
    </div>
  )
}
