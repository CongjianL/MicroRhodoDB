import { useEffect, useState } from "react";
import { replaceHash } from "../app/navigation";
import { href } from "../app/routes";
import { PageTitle } from "../components/common";
import { takeSearchFasta } from "../lib/identifyHandoff";
import { IdentifySubmit } from "./IdentifySubmit";

export default function IdentifyPage({ params }: { params: URLSearchParams }) {
  const [searchFasta, setSearchFasta] = useState("");
  useEffect(() => {
    const fasta = takeSearchFasta();
    if (fasta !== null) setSearchFasta(fasta);
  }, []);
  useEffect(() => {
    if (params.has("tab")) replaceHash(href.section("identify"));
  }, [params]);

  return (
    <div className="container-page pt-6">
      <PageTitle docTitle="Identify - MicroRhodoDB" lead="Submit protein sequences to see their detection, classification and function hints.">
        Identify
      </PageTitle>
      <IdentifySubmit initialFasta={searchFasta} />
    </div>
  );
}
