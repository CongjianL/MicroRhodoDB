import { useEffect, useState } from "react";
import { replaceHash } from "../app/navigation";
import { href } from "../app/routes";
import { IdentifyLayout } from "../components/IdentifyLayout";
import { takeIdentifyDraft, type IdentifyDraft } from "../lib/identifyDraft";
import { takeSearchFasta } from "../lib/identifyHandoff";
import { IdentifySubmit } from "./IdentifySubmit";

export default function IdentifyPage({ params }: { params: URLSearchParams }) {
  const [initial, setInitial] = useState<{ fasta: string; draft?: IdentifyDraft } | null>(null);
  useEffect(() => {
    const draft = takeIdentifyDraft();
    const fasta = takeSearchFasta();
    setInitial((previous) => previous ?? { fasta: draft?.fasta ?? fasta ?? "", draft: draft ?? undefined });
  }, []);
  useEffect(() => {
    if (params.has("tab")) replaceHash(href.section("identify"));
  }, [params]);

  return (
    <IdentifyLayout active="new">
      <p className="mb-3 text-sm text-ink-2">Identification uses the v1.7.0 data.</p>
      {initial ? <IdentifySubmit initialFasta={initial.fasta} draft={initial.draft} /> : null}
    </IdentifyLayout>
  );
}
