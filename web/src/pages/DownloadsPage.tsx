import { useState, type ReactNode } from "react";
import { href } from "../app/routes";
import { PageTitle } from "../components/common";
import { ErrorState, LoadingSkeleton } from "../components/States";
import {
  bundle, databaseFiles, detection, installCommands, mirrorAsset, rawFile, reference,
  referenceSets, referenceSetAsset, referenceSetLabel, releaseAsset, RELEASE_DIR, sqlite, treeFiles, TREE_DIR,
} from "../data/downloadCatalog";
import { loadDownloads, useResource } from "../data/loaders";
import { RELEASE_LABEL } from "../data/release";
import type { Downloads } from "../data/types";
import { copyText, Ext } from "../features/entry/ui";
import { fmtBytes } from "../lib/citation";

export default function DownloadsPage() {
  const res = useResource(loadDownloads);
  return (
    <div className="container-page pt-6">
      <PageTitle docTitle="Downloads - MicroRhodoDB" lead={`MicroRhodoDB ${RELEASE_LABEL}: the database, the identification tool and the reference tree.`}>
        Downloads
      </PageTitle>
      {res.state === "loading" ? <LoadingSkeleton lines={8} /> : null}
      {res.state === "error" ? <ErrorState error={res.error} retry={res.retry} what="the download list" /> : null}
      {res.state === "ready" ? <Body data={res.data} /> : null}
    </div>
  );
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} data-testid={id} className="mb-8 max-w-4xl space-y-3 text-sm">
      <h2 id={id} className="text-xl">{title}</h2>
      {children}
    </section>
  );
}

function FileRow({ label, description, url, bytes, asset }: {
  label: string; description: string; url: string; bytes?: number; asset?: string;
}) {
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-4 border-b border-line py-2">
      <div>
        <a className="font-medium" href={url}>{label}</a>
        <p className="text-ink-2">{description}</p>
      </div>
      <div className="link-row flex flex-col items-end text-ink-2 sm:flex-row sm:items-baseline sm:gap-3">
        {bytes !== undefined ? <span>{fmtBytes(bytes)}</span> : null}
        {asset ? <a href={mirrorAsset(asset)} aria-label={`Mirror for ${label}`}>mirror</a> : null}
      </div>
    </li>
  );
}

function ArchiveRow({ archive }: { archive: typeof bundle }) {
  return <FileRow {...archive} url={releaseAsset(archive.name)} asset={archive.name} />;
}

function Command({ label, command }: typeof installCommands[number]) {
  const [message, setMessage] = useState("");
  return (
    <div className="card p-3">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="font-medium">{label}</h3>
        <button type="button" className="btn btn-secondary btn-sm" aria-label={`Copy ${label}`}
          onClick={async () => setMessage(await copyText(command) ? "Copied." : "Select the command to copy it.")}>Copy</button>
      </div>
      <pre className="whitespace-pre-wrap break-all rounded bg-subtle p-2 text-xs"><code>{command}</code></pre>
      <span role="status">{message}</span>
    </div>
  );
}

function Body({ data }: { data: Downloads }) {
  const sizes = new Map(data.release_files.map((file) => [file.path, file.bytes]));
  const assets = [sqlite.asset, bundle.name, detection.name, reference.name, ...referenceSets.map(s => referenceSetAsset(s.level))];
  return (
    <>
      <Section id="dl-database" title="Database">
        <p>Export filtered subsets as TSV or FASTA from <a href={href.browse()}>Browse</a>.</p>
        <ul>
          <FileRow {...sqlite} url={releaseAsset(sqlite.asset)} bytes={sizes.get(sqlite.path)} />
          {databaseFiles.map((file) => <FileRow key={file.path} {...file} url={rawFile(`${RELEASE_DIR}/${file.path}`)} bytes={sizes.get(file.path)} />)}
        </ul>
      </Section>
      <Section id="dl-identify" title="Identification tool">
        <p><a href={href.section("identify")}>Identify sequences online</a>, or run <code>mrdb-identify</code> locally with HMMER, DIAMOND, MAFFT and EPA-ng.</p>
        {installCommands.map((block) => <Command key={block.label} {...block} />)}
        <ul><ArchiveRow archive={bundle} /><ArchiveRow archive={detection} /></ul>
        <h3 id="dl-reference-sets" className="font-medium">Reference sets</h3>
        <table className="data-table" aria-labelledby="dl-reference-sets">
          <thead><tr><th scope="col">Evidence level</th><th scope="col">Records</th><th scope="col">FASTA</th></tr></thead>
          <tbody>{referenceSets.map(({ level, records, bytes }) => {
            const name = referenceSetAsset(level);
            return <tr key={level}>
              <th scope="row">{referenceSetLabel(level)}</th><td>{records.toLocaleString("en-US")}</td>
              <td><a href={releaseAsset(name)} aria-label={`Download ${referenceSetLabel(level)} FASTA`}>Download</a>{" · "}
                <a href={mirrorAsset(name)} aria-label={`Mirror for ${referenceSetLabel(level)} FASTA`}>mirror</a>{" "}
                <span className="text-ink-2">({fmtBytes(bytes)})</span></td>
            </tr>;
          })}</tbody>
        </table>
      </Section>
      <Section id="dl-tree" title="Phylogenetic tree">
        <p>Explore the reference tree on the <a href={href.phylogeny()}>Phylogeny</a> page.</p>
        <ul>
          {treeFiles.map((file) => <FileRow key={file.path} {...file} url={rawFile(`${TREE_DIR}/${file.path}`)} />)}
          <ArchiveRow archive={reference} />
        </ul>
      </Section>
      <Section id="dl-checksums" title="Checksums and releases">
        <p>Verify release files against <a href={rawFile(`${RELEASE_DIR}/SHA256SUMS`)}>SHA256SUMS</a>. The following assets have individual <code>.sha256</code> sidecars.</p>
        <ul className="list-disc space-y-1 pl-5">
          {assets.map((name) => <li key={name} className="link-row break-all">
            <a href={releaseAsset(`${name}.sha256`)}>{name}.sha256</a>{" · "}
            <a href={mirrorAsset(`${name}.sha256`)} aria-label={`Mirror for ${name}.sha256`}>mirror</a>
          </li>)}
        </ul>
        <p><a href={rawFile(`${RELEASE_DIR}/RELEASE_NOTES_${RELEASE_LABEL}.md`)}>Release notes for {RELEASE_LABEL}</a>. See <a href={href.section("citation")}>Citation</a> to cite the data release.</p>
        <p data-testid="dl-license">Licence: {data.release.license ?? "not recorded"} (as stored in the release metadata). The repository{" "}
          <Ext href={data.repository_documents.find((file) => file.path === "LICENSE")?.url ?? data.release.url}>LICENSE</Ext> file contains the CC BY 4.0 text. CITATION.cff declares {data.citation.license ?? "no licence"}.</p>
        <h3 className="font-medium">Release history</h3>
        <ul className="flex flex-wrap gap-x-4 gap-y-1">
          {data.release_history.slice().reverse().map((release) => <li key={release.release} className="link-row">
            <Ext href={release.url}>{release.release}</Ext>{release.current ? " (current)" : ""}
          </li>)}
        </ul>
      </Section>
    </>
  );
}
