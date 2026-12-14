import type { JobStatus } from "../lib/identifyServer";
import { fmtInt } from "../lib/format";

export const JOB_STATUS_LABELS = { queued: "Queued", running: "Running", done: "Finished", failed: "Failed", expired: "Expired" };

export function IdentifyJobStatus({ status, position, stage, error, waitingForProteome, live = false }: {
  status: keyof typeof JOB_STATUS_LABELS;
  position?: number | null;
  stage?: JobStatus["stage"];
  error?: string | null;
  waitingForProteome?: boolean;
  live?: boolean;
}) {
  const tone = status === "done" ? "text-teal" : status === "running" ? "text-accent"
    : status === "failed" ? "text-danger" : "text-ink-2";
  return (
    <div className="space-y-1">
      <div role={live ? "status" : undefined} className="space-y-1">
        <p className={`flex items-center gap-2 text-base font-semibold ${tone}`}>
          {status === "running" ? <span aria-hidden="true" className="size-4 shrink-0 animate-spin rounded-full border-2 border-current border-r-transparent" /> : null}
          {JOB_STATUS_LABELS[status]}{status === "queued" && position != null ? ` · position ${position}` : ""}
        </p>
        {status === "queued" && waitingForProteome ? <p>May wait for a proteome scan in progress.</p> : null}
        {status === "running" ? <>
          {stage?.stage === "scan" && stage.proteinsTotal !== undefined && stage.proteinsScanned !== undefined ? <>
            <p>{stage.label} · {fmtInt(stage.proteinsScanned)} of {fmtInt(stage.proteinsTotal)} proteins scanned</p>
            <progress max={stage.proteinsTotal} value={stage.proteinsScanned} aria-label="Proteome scan progress"
              className="identify-progress block h-1.5 w-full" />
          </> : stage ? <>
            <p>Step {stage.step} of {stage.of} · {stage.label}</p>
            <progress max={stage.of} value={stage.step} aria-label="Identification progress" className="identify-progress block h-1.5 w-full" />
          </> : null}
          <p className="text-xs text-ink-2">We will notify you here when your results are ready.</p>
        </> : null}
      </div>
      {status === "failed" ? <p role={live ? "alert" : undefined}>{error ?? "The server could not complete identification."}</p> : null}
    </div>
  );
}
