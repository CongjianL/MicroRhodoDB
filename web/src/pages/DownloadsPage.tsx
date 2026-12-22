import { useState, type ReactNode } from "react";
import { href } from "../app/routes";
import { PageTitle } from "../components/common";
import { ErrorState, LoadingSkeleton } from "../components/States";
import {
  bundle, databaseFiles, detection, installCommands, mirrorAsset, rawFile, reference,
  referenceSets, referenceSetAsset, referenceSetLabel, releaseAsset, releasesPage, databaseCommand,
  structureAssets, treeFiles, TREE_DIR, type ReleaseAsset,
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
      <PageTitle docTitle="Downloads - MicroRhodoDB" lead={`Data and tools for discovering and characterising rhodopsins in MicroRhodoDB ${RELEASE_LABEL}.`}>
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

function FileRow({ label, description, url, bytes, asset, tag }: {
  label: string; description: string; url: string; bytes?: number; asset?: string; tag?: string;
}) {
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-4 border-b border-line py-2">
      <div>
        <a className="font-medium" href={url}>{label}</a>
        <p className="text-ink-2">{description}</p>
      </div>
      <div className="link-row flex flex-col items-end text-ink-2 sm:flex-row sm:items-baseline sm:gap-3">
        {bytes !== undefined ? <span>{fmtBytes(bytes)}</span> : null}
        {asset ? <a href={mirrorAsset(asset, tag)} aria-label={`Mirror for ${label}`}>mirror</a> : null}
      </div>
    </li>
  );
}

function AssetRow({ file }: { file: ReleaseAsset }) {
  return <FileRow {...file} url={releaseAsset(file.name, file.tag)} asset={file.name} />;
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
  const assets = new Map(data.release_files.map((file) => [file.path, file]));
  return (
    <>
      <Section id="dl-database" title="Database">
        <ul>
          {databaseFiles.map((file) => {
            const asset = assets.get(file.path)!;
            return <FileRow key={file.path} {...file} url={asset.url} bytes={asset.bytes}
              asset={file.path.split("/").pop()} tag={RELEASE_LABEL} />;
          })}
        </ul>
        <Command {...databaseCommand} />
      </Section>
      <Section id="dl-identify" title="Discovery kit">
        <p><a href={href.section("identify")}>Identify sequences online</a>, or run <code>mrdb-identify</code> locally with HMMER, DIAMOND, MAFFT and EPA-ng.</p>
        {installCommands.map((block) => <Command key={block.label} {...block} />)}
        <ul><AssetRow file={detection} /></ul>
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
        <ul><AssetRow file={bundle} /></ul>
      </Section>
      <Section id="dl-structures" title="Structures">
        <p>The structure index and archive are historical snapshots of v1.7.0; the current PDB links of each record are in the core
          database and on its record page. The index links to models hosted by AlphaFold DB under <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.</p>
        <ul>{structureAssets.map((file) => <AssetRow key={file.name} file={file} />)}</ul>
      </Section>
      <Section id="dl-tree" title="Phylogenetic tree">
        <p>Explore the reference tree on the <a href={href.phylogeny()}>Phylogeny</a> page.</p>
        <ul>
          {treeFiles.map((file) => <FileRow key={file.path} {...file} url={rawFile(`${TREE_DIR}/${file.path}`)} />)}
          <AssetRow file={reference} />
        </ul>
      </Section>
      <div className="mb-8 max-w-4xl space-y-3 text-sm" data-testid="dl-checksums">
        <p>Checksums and older releases · <a href={data.release.sha256sums_url}>BINARIES.md</a> · <a href={releasesPage}>GitHub releases</a></p>
        <p data-testid="dl-license">Licence: {data.release.license ?? "not recorded"}. The repository{" "}
          <Ext href={data.repository_documents.find((file) => file.path === "LICENSE")?.url ?? data.release.url}>LICENSE</Ext> file contains the CC BY 4.0 text. CITATION.cff declares {data.citation.license ?? "no licence"}.</p>
      </div>
    </>
  );
}
