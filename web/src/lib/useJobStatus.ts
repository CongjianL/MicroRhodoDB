import { useEffect, useRef, useState } from "react";
import { IdentifyApiError, invalidIdentifyResponse, type createIdentifyApi, type JobStatus } from "./identifyServer";

type Api = ReturnType<typeof createIdentifyApi>;
const POLL_START_MS = 2000;
const POLL_MAX_MS = 10_000;
const POLL_HIDDEN_MS = 60_000;
const MAX_POLL_FAILURES = 4;
const MAX_TIMER_MS = 2_147_483_647;

export function useJobStatus(api: Api | null, id: string, attempt: number, expires?: string) {
  const [job, setJob] = useState<JobStatus | null>(null);
  const [error, setError] = useState<{ message: string; retrying: boolean; canRetry: boolean; status: number | null } | null>(null);
  const deadline = useRef(expires);
  deadline.current = expires;
  useEffect(() => {
    if (!api) return;
    const client = api;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let inFlight = false;
    let finished = false;
    let failures = 0;
    let delay = POLL_START_MS;
    let nextPoll = Date.now();
    let nextHiddenPoll = nextPoll + POLL_HIDDEN_MS;

    function schedule() {
      clearTimeout(timer);
      if (finished || inFlight || controller.signal.aborted) return;
      const due = document.hidden ? Math.max(nextPoll, nextHiddenPoll) : nextPoll;
      timer = setTimeout(poll, Math.max(0, due - Date.now()));
    }

    async function poll() {
      if (deadline.current && Date.parse(deadline.current) <= Date.now()) return;
      inFlight = true;
      let wait = delay;
      try {
        const current = await client.status(id, controller.signal);
        if (controller.signal.aborted) return;
        failures = 0;
        setError(null);
        setJob(current);
        finished = current.status === "done" || current.status === "failed";
      } catch (cause) {
        if (controller.signal.aborted) return;
        const failure = cause instanceof IdentifyApiError ? cause : invalidIdentifyResponse();
        const permanent = failure.status !== null && failure.status < 500 && failure.status !== 429;
        wait = Math.max(wait, (failure.retryAfter ?? 0) * 1000);
        finished = permanent || ++failures >= MAX_POLL_FAILURES || wait > MAX_TIMER_MS;
        if (permanent) setJob(null);
        setError({ message: failure.message, retrying: !finished, canRetry: finished && !permanent, status: failure.status });
      } finally {
        inFlight = false;
        const now = Date.now();
        nextPoll = now + wait;
        nextHiddenPoll = now + POLL_HIDDEN_MS;
        delay = Math.min(delay + POLL_START_MS, POLL_MAX_MS);
        schedule();
      }
    }

    // Wait for each response before scheduling the next poll, including any server retry delay.
    document.addEventListener("visibilitychange", schedule);
    schedule();
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", schedule);
    };
  }, [api, id, attempt]);
  return { job, error };
}
