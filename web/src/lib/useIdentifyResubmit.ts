import { useEffect, useRef, useState } from "react";
import { pushHash } from "../app/navigation";
import { href } from "../app/routes";
import { storeIdentifyDraft } from "./identifyDraft";
import { expireIdentifyJob, isExpired, type IdentifyJob } from "./identifyJobs";
import { IdentifyApiError, identifyApi } from "./identifyServer";

export function useIdentifyResubmit() {
  const request = useRef<AbortController | null>(null);
  const [resubmitting, setResubmitting] = useState(false);
  useEffect(() => () => request.current?.abort(), []);

  async function resubmit(job: IdentifyJob, setMessage: (message: string) => void) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setResubmitting(true);
    setMessage("");
    let sequencesGone = isExpired(job);
    try {
      let fasta = "";
      if (!sequencesGone) {
        if (!identifyApi) throw new IdentifyApiError("Online identification is unavailable on this site.");
        try {
          fasta = await identifyApi.queries(job.id, controller.signal);
        } catch (error) {
          if (controller.signal.aborted) return;
          if (!(error instanceof IdentifyApiError) || error.status !== 404) throw error;
          expireIdentifyJob(job.id);
          sequencesGone = true;
        }
      }
      if (controller.signal.aborted) return;
      storeIdentifyDraft({ fasta, name: job.name, options: job.options, search: job.search, sequencesGone });
      pushHash(href.section("identify"));
    } catch (error) {
      if (!controller.signal.aborted) setMessage(error instanceof Error ? error.message : "Could not retrieve the sequences.");
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setResubmitting(false);
    }
  }

  return { resubmitting, resubmit };
}
