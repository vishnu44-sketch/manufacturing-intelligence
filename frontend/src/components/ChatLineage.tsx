// 22-Dec owner: "show lineage for X" in the Data Catalog's Chat tab draws X's lineage right under the answer - the
// shared diagram (CatalogLineageFlow -> flow/LineageFlow.tsx), compact, with "Open full size" (/catalog/lineage).
// Only the table the question is about. Loaded lazily by PageHelpWidget (docked Chat tab only), so the other pages'
// robot stays light.
import CatalogLineageFlow from './CatalogLineageFlow'

export default function ChatLineage({ fqn, name }: { fqn: string; name: string }) {
  return (
    <div className="mt-2 flex flex-col gap-2 rounded-xl border bg-card p-3" data-help-lineage={fqn}>
      <span className="text-[12.5px] font-semibold text-heading">Lineage of {name}</span>
      <CatalogLineageFlow fqn={fqn} compact />
    </div>
  )
}
