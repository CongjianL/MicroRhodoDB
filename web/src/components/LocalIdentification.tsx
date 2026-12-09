const INSTALL_DOCS = "https://github.com/CongjianL/MicroRhodoDB#identify-your-own-sequences";

export function LocalIdentification() {
  return <>Run <a href={INSTALL_DOCS}><code>mrdb-identify</code> locally</a>. It writes TSV (for reading) and JSON (for programs).</>;
}
