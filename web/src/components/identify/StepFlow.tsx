import { useState, type ReactNode } from "react";
import { defaultStep, IDENTIFICATION_STEPS, STATE_LABELS, STEP_LABELS, type Step, type StepState } from "../../lib/identifyResults";
import { stateClasses, StepChip, StepIcon } from "./ResultUi";

const BOX_LABELS = { ...STEP_LABELS, domain: "Domain", lysine: "Lysine", motif: "Motif" };

export function StepFlow({ states, tmDisabled, details, values }: {
  states: Record<Step, StepState>;
  tmDisabled: boolean;
  details: Record<Step, ReactNode>;
  values: Record<Step, [string | null | undefined, string | null | undefined]>;
}) {
  const [selected, select] = useState(() => defaultStep(states, tmDisabled));
  return <section aria-labelledby="identify-steps" className="card space-y-3 p-4">
    <div className="flex flex-wrap items-baseline gap-x-3">
      <h3 className="text-lg" id="identify-steps">Identification steps</h3>
      <p className="text-sm text-ink-2">Select a step for its details</p>
    </div>
    <div role="group" aria-labelledby="identify-steps" className="grid grid-cols-2 gap-2 min-[760px]:grid-cols-7 min-[760px]:gap-3">
      {IDENTIFICATION_STEPS.map((step, i) => {
        const state = states[step];
        const [value, sub] = values[step];
        return <div key={step} className="relative min-w-0">
          <button type="button" aria-pressed={step === selected} aria-controls="identify-step-details" onClick={() => select(step)}
            className={`flex h-full w-full min-w-0 flex-col gap-1 rounded-lg border px-1.5 py-2 text-left aria-pressed:ring-2 aria-pressed:ring-accent ${stateClasses[state]}`}>
            <span className="flex items-start gap-1 text-xs font-semibold">
              <StepIcon state={state} />{BOX_LABELS[step]}<span className="sr-only"> · {STATE_LABELS[state]}</span>
            </span>
            <strong className="text-sm leading-tight wrap-anywhere">{value ?? STATE_LABELS[state]}</strong>
            {sub ? <span className="text-xs leading-tight text-ink-2 wrap-anywhere">{sub}</span> : null}
          </button>
          {i < IDENTIFICATION_STEPS.length - 1 ? <span aria-hidden="true"
            className="absolute top-1/2 left-full hidden w-3 -translate-y-1/2 text-center text-xs text-ink-2 min-[760px]:block">›</span> : null}
        </div>;
      })}
    </div>
    <div id="identify-step-details" aria-live="polite" aria-atomic="true" className="rounded-lg bg-subtle px-3 py-2.5 text-sm">
      <h4 className="flex flex-wrap items-center gap-2 text-sm">{STEP_LABELS[selected]} <StepChip state={states[selected]} /></h4>
      <div className="mt-1 text-ink-2 empty:hidden">{details[selected]}</div>
    </div>
  </section>;
}
