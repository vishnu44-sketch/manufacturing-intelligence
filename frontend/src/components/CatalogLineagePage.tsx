// 22-Dec owner: the Data Catalog lineage full size on its own page (/catalog/lineage?fqn=<table>[&type=...]) - the
// same diagram as under a chat answer ("Open full size"), with room for zoom, pan and the side panel.
import { ArrowLeft } from 'lucide-react'
import { Link, useRouter } from '../router'
import CatalogLineageFlow, { lineagePageUrl } from './CatalogLineageFlow'
import { Empty } from './maintenanceParts'

export default function CatalogLineagePage({ fqn, type }: { fqn: string; type: string }) {
  const name = fqn.split('.').pop() || fqn
  const { navigate } = useRouter()
  return (
    <div className="flex flex-col gap-3" data-catalog-lineage-page="">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/catalog?view=chat" className="inline-flex items-center gap-1 text-[13px] font-semibold text-primary! hover:underline">
          <ArrowLeft aria-hidden="true" className="size-4" />Back to the Data Catalog
        </Link>
        <h2 className="m-0 text-[17px] font-semibold text-heading">Lineage of {name}</h2>
      </div>
      {!fqn ? <Empty>Data unavailable - no table was given to start the lineage from.</Empty>
        : <CatalogLineageFlow fqn={fqn} type={type} height={Math.max(480, (typeof window !== 'undefined' ? window.innerHeight : 900) - 260)}
            onStart={(f, t) => navigate(lineagePageUrl(f, t), { replace: true })} />}
    </div>
  )
}
