import { useEffect, useSyncExternalStore, type ReactNode } from "react";
import { href, routeTitle } from "../app/routes";
import { identifyJobs } from "../lib/identifyJobs";
import { PageTitle } from "./common";

export const IDENTIFY_JOBS_TITLE = routeTitle({ name: "identify-jobs" });

export function useIdentifyJobs() {
  return useSyncExternalStore(identifyJobs.subscribe, identifyJobs.getSnapshot);
}

export function IdentifyLayout({ active, children }: { active: "new" | "jobs"; children: ReactNode }) {
  const { jobs, storageAvailable } = useIdentifyJobs();
  useEffect(() => identifyJobs.prune(), []);
  const tabClass = (selected: boolean) => `border-b-3 px-4 py-2.5 no-underline ${selected
    ? "border-accent font-semibold text-ink" : "border-transparent text-ink-2"}`;
  return (
    <div className="container-page pt-6">
      <PageTitle docTitle={active === "jobs" ? IDENTIFY_JOBS_TITLE : "Identify - MicroRhodoDB"}
        lead="Find out whether protein sequences are microbial rhodopsins, place them in a clade and get a function hint.">
        Identify
      </PageTitle>
      <nav aria-label="Identify" className="mb-5 flex gap-1 border-b border-line">
        <a href={href.section("identify")} aria-current={active === "new" ? "page" : undefined} className={tabClass(active === "new")}>New job</a>
        <a href={href.identifyJobs()} aria-current={active === "jobs" ? "page" : undefined} className={tabClass(active === "jobs")}>
          Your jobs <span className="badge badge-info ml-1">{jobs.length}</span>
        </a>
      </nav>
      {storageAvailable ? null : <p className="mb-4 rounded-md border border-warn-line bg-warn-soft p-3 text-sm">
        Jobs will not be remembered in this browser. They are available until you reload or close this tab.
      </p>}
      {children}
    </div>
  );
}
