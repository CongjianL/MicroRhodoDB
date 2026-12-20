/**
 * PR-4 phylogeny explorer model: preorder alignment with explorer.json (fail closed), run1
 * support by bipartition (root split), the two-of-three rule, layouts, colour schemes,
 * placement edge highlighting, search and the figure export.
 */
import { describe, expect, it } from "vitest";
import type { Explorer, MrdbEntry } from "../../src/data/types";
import {
  COLOR_MODES, buildColorScheme, buildExplorerTree, branchSegment, computeLayout, isDescendant, leafRuns, level1Mrcas,
  meetsThresholds, placementTargets, scopeScheme, searchTips, subcladeMrcas, supportOf, visibleRepresentative,
} from "../../src/features/tree/explorerModel";
import { leaves, parseNewick } from "../../src/features/tree/newick";
import { buildTreeModel, TREE_RADIUS } from "../../src/features/tree/TreePreview";
import { exportSvg } from "../../src/features/tree/svgExport";
import { parsePhyloQuery, phyloQueryString } from "../../src/features/tree/phyloQuery";
import { href, parseHash } from "../../src/app/routes";
import { clades, json, newick, tips } from "./helpers";

const ex = () => json<Explorer>("phylogeny/explorer.json");
const T = () => buildExplorerTree(newick(), ex());
const clone = <X,>(x: X): X => JSON.parse(JSON.stringify(x)) as X;

describe("explorer tree alignment", () => {
  it("941 nodes / 471 tips / 470 internal, leaf order identical to the Home preview parse", () => {
    const t = T();
    expect(t.nodes.length).toBe(941);
    expect(t.leafOrder.length).toBe(471);
    expect(t.info.size).toBe(470);
    expect(t.leafOrder.map((p) => t.nodes[p].name)).toEqual(leaves(parseNewick(newick())).map((l) => l.name));
  });

  it("Home preview and explorer read the same frozen rooted Newick", () => {
    expect(ex().meta.frozen_treefile.web_file).toBe("phylogeny/MR_RT_005.rooted.treefile");
    expect(ex().meta.frozen_treefile.path).toBe("refpkg/MR_RT_005/tree/MR_RT_005.rooted.treefile");
  });

  it("fails closed on any mismatch", () => {
    const e1 = clone(ex());
    const [a, b] = Object.keys(e1.tips);
    const pa = e1.tips[a].pre;
    (e1.tips[a] as { pre: number }).pre = e1.tips[b].pre;
    (e1.tips[b] as { pre: number }).pre = pa;
    expect(() => buildExplorerTree(newick(), e1)).toThrow(/preorder/);
    const e2 = clone(ex());
    (e2.nodes[5] as { n_tips: number }).n_tips += 1;
    expect(() => buildExplorerTree(newick(), e2)).toThrow(/tips/);
    const e3 = clone(ex());
    (e3.nodes[7] as { length: number | null }).length = 9.99;
    expect(() => buildExplorerTree(newick(), e3)).toThrow(/branch length/);
    // a Newick with one tip renamed
    const first = Object.keys(ex().tips)[0];
    expect(() => buildExplorerTree(newick().replace(first + ":", "XXXX_RENAMED:"), ex())).toThrow();
  });
});

describe("support: run1 by bipartition", () => {
  it("every rooted-file label is the run1 value of its branch", () => {
    const t = T();
    expect(ex().meta.n_label_disagreements).toBe(0);
    for (const n of ex().nodes.filter((x) => x.support_displayed)) {
      expect(n.label_agrees, `pre ${n.pre}`).toBe(true);
      expect(supportOf(t, n.pre)!.label, `pre ${n.pre}`).toBe(n.rooted_label);
    }
  });

  it("468 branches carry support; root and ingroup root child carry none (root split shown once)", () => {
    const t = T();
    const shown = [...t.info.keys()].filter((p) => supportOf(t, p) !== null);
    expect(shown.length).toBe(468);
    const rs = ex().root_split;
    expect(rs).toMatchObject({ edge_id: "E0599", nodes: [1, 28], displayed_on: 1, run1_label: "95.8/100" });
    expect(supportOf(t, 0)).toBeNull();
    expect(supportOf(t, 28)).toBeNull();
    expect(supportOf(t, 1)!.label).toBe("95.8/100");
    expect(t.nodes[1].nTips).toBe(14);
    expect(t.nodes[28].nTips).toBe(457);
    expect(t.nodes[0].children).toEqual([1, 28]);
  });

  it("shows each clade's run1 support at its MRCA; MR_CLD5_018 is below 95 in run1 and passes in the other two searches", () => {
    const t = T();
    expect(clades().subclades.length).toBe(28);
    const below: string[] = [];
    for (const c of [...clades().level1, ...clades().subclades]) {
      const v = supportOf(t, c.mrca_node)!;
      expect(v.label, c.clade_id).toBe(c.support_audit.iqtree_run1_label);
      if (!meetsThresholds(v, 80, 95)) below.push(c.clade_id);
    }
    expect(below).toEqual(["MR_CLD5_018"]);
    expect(clades().level1.find((c) => c.clade_id === "MR_CLD5_018")!.support_audit).toMatchObject({ ufboot_searches: [91, 98, 99], searches_passed: 2, meets_clade_rule: true });
  });

  it("clade MRCAs in explorer.json agree with clades.json", () => {
    const t = T();
    const m1 = level1Mrcas(t);
    const m2 = subcladeMrcas(t);
    for (const c of clades().level1) expect(m1.get(c.clade_id), c.clade_id).toBe(c.mrca_node);
    for (const c of clades().subclades) expect(m2.get(c.clade_id), c.clade_id).toBe(c.mrca_node);
  });
});

describe("layouts", () => {
  const none = new Set<number>();
  for (const layout of ["rect", "radial"] as const) {
    for (const branch of ["prop", "uniform"] as const) {
      it(`${layout} / ${branch}: all 471 tips, monotone slots, depth mapping`, () => {
        const t = T();
        const L = computeLayout(t, { layout, branch, rootPre: 0, collapsed: none }, { w: 800, h: 600 });
        expect(L.leaves.length).toBe(471);
        expect(L.visible.length).toBe(941);
        for (let i = 1; i < L.leaves.length; i++) expect(L.slot[L.leaves[i]]).toBeGreaterThan(L.slot[L.leaves[i - 1]]);
        for (const p of [5, 100, 846]) {
          const d = branch === "prop" ? t.nodes[p].depthProp : t.nodes[p].depthUnit;
          expect(L.rad[p]).toBeCloseTo(d * L.scale, 6);
        }
        if (branch === "uniform") expect(Number.isInteger(L.maxDepth)).toBe(true);
      });
    }
  }

  it("collapse and subtree views", () => {
    const t = T();
    const L = computeLayout(t, { layout: "rect", branch: "prop", rootPre: 0, collapsed: new Set([846]) }, { w: 800, h: 600 });
    expect(L.leaves.length).toBe(471 - 48 + 1);
    expect(L.collapseExtent.has(846)).toBe(true);
    const S = computeLayout(t, { layout: "radial", branch: "prop", rootPre: 846, collapsed: new Set() }, { w: 800, h: 600 });
    expect(S.leaves.length).toBe(48);
    expect(S.rad[846]).toBe(0);
    // tips outside the subtree have no position
    expect(Number.isNaN(S.rad[t.leafOrder[0]])).toBe(true);
    expect(isDescendant(t, t.tipPre.get("R4X8C7")!, 846)).toBe(true);
    // a tip hidden in a collapsed clade is represented by the collapsed node
    expect(visibleRepresentative(t, L, t.tipPre.get("R4X8C7")!)).toBe(846);
  });

  it("clade strip: each level-1 group and the outgroup form one contiguous run", () => {
    const t = T();
    const L = computeLayout(t, { layout: "rect", branch: "prop", rootPre: 0, collapsed: new Set() }, { w: 800, h: 600 });
    const runs = leafRuns(t, L, buildColorScheme(t, "clade"));
    for (const c of clades().level1) expect(runs.filter((r) => r.key === c.clade_id).map((r) => r.n), c.clade_id).toEqual([c.n_tips_in_tree]);
    expect(runs.filter((r) => r.key === "outgroup").map((r) => r.n)).toEqual([14]);
  });
});

describe("colour schemes", () => {
  it("clade colours equal the Home preview colours", () => {
    const t = T();
    const s = buildColorScheme(t, "clade");
    const home = buildTreeModel(newick(), tips(), TREE_RADIUS).colorOf;
    for (const [g, c] of home) expect(s.color.get(g), g).toBe(c);
  });

  it("every mode accounts for all 471 tips and lists the 14 outgroup tips separately", () => {
    const t = T();
    for (const m of COLOR_MODES) {
      const s = buildColorScheme(t, m.id);
      const nIn = s.entries.reduce((a, e) => a + e.nIngroup, 0);
      const nOut = s.entries.reduce((a, e) => a + e.nOutgroup, 0);
      expect(nIn + nOut, m.id).toBe(471);
      expect(nOut, m.id).toBe(14);
      expect(new Set(s.entries.map((e) => e.key)).size).toBe(s.entries.length);
    }
  });

  it("subtree legends count only the subtree's tips (MR_CLD5_009 at pre 846: 48 tips, no outgroup)", () => {
    const t = T();
    const s = scopeScheme(t, buildColorScheme(t, "subclade"), 846);
    const byKey = Object.fromEntries(s.entries.map((e) => [e.key, e.nIngroup]));
    expect(s.entries.reduce((a, e) => a + e.nIngroup + e.nOutgroup, 0)).toBe(48);
    expect(s.entries.reduce((a, e) => a + e.nOutgroup, 0)).toBe(0);
    expect(byKey).toMatchObject({ "MR_CLD5_009.01": 22, "MR_CLD5_009.02": 22 });
    // colours are those of the whole-tree scheme
    const full = buildColorScheme(t, "subclade");
    for (const e of s.entries) expect(e.color).toBe(full.color.get(e.key) ?? e.color);
    expect(scopeScheme(t, full, 0)).toBe(full);
  });

  it("the 2 tips absent from the corpus are shown as such, never with invented annotations", () => {
    const t = T();
    const absent = Object.entries(ex().tips).filter(([, x]) => !x.in_corpus).map(([a]) => a).sort();
    expect(absent).toEqual(["QBQ84355", "QBQ84358"]);
    const f = buildColorScheme(t, "function");
    const e = buildColorScheme(t, "evidence");
    for (const a of absent) {
      const x = ex().tips[a];
      expect(x).toMatchObject({ mrdb_acc: null, func_class: null, evidence_level: null, clade_state: null, tip_role: "boundary_schizorhodopsin", level1: "MR_CLD5_001" });
      expect(f.keyOfTip.get(x.pre)).toBe("not_in_corpus");
      expect(e.keyOfTip.get(x.pre)).toBe("not_in_corpus");
    }
    const og = Object.values(ex().tips).filter((x) => x.tip_role === "outgroup_heliorhodopsin");
    expect(og.length).toBe(14);
    expect(og.every((x) => x.in_corpus && x.clade_state === "outgroup_reference_tip")).toBe(true);
  });
});

describe("placements and edges", () => {
  it("every DB edge maps to a rooted branch; only the root split maps to two", () => {
    const t = T();
    const L = computeLayout(t, { layout: "rect", branch: "prop", rootPre: 0, collapsed: new Set() }, { w: 800, h: 600 });
    const m = ex().edge_map;
    expect(Object.keys(m).length).toBe(939);
    const multi = Object.entries(m).filter(([, v]) => v.length !== 1);
    expect(multi).toEqual([["E0599", [1, 28]]]);
    for (const [eid] of Object.entries(m)) for (const p of placementTargets(t, eid)) expect(branchSegment(t, L, p), eid).not.toBeNull();
    expect(placementTargets(t, "E9999")).toEqual([]);
    expect(placementTargets(t, null)).toEqual([]);
  });

  it("a placed record highlights its best_edge branch; placements are never tips", () => {
    const t = T();
    const r = json<MrdbEntry>("records/MRDB000101.json");
    const s = r.sources.find((x) => x.source_acc === r.representative_source_acc)!;
    const pl = s.phylogeny.placement as unknown as { best_edge: string; clade_call_qc: string; subclade_call: string };
    expect(s.phylogeny.is_reference_tip).toBe(false);
    expect(t.tipPre.has(s.source_acc)).toBe(false);
    const tg = placementTargets(t, pl.best_edge);
    expect(tg.length).toBe(1);
    expect(isDescendant(t, tg[0], level1Mrcas(t).get("MR_CLD5_007")!)).toBe(true);
    expect(pl.clade_call_qc).toBe("assigned");
  });
});

describe("search", () => {
  it("finds tips by accession, MRDB accession and organism; exact hits first", () => {
    const t = T();
    expect(searchTips(t, "R4X8C7")[0].acc).toBe("R4X8C7");
    const x = ex().tips["A0A021VV84"];
    expect(searchTips(t, x.mrdb_acc!)[0].acc).toBe("A0A021VV84");
    expect(searchTips(t, "neurospora").length).toBeGreaterThan(0);
    expect(searchTips(t, "a")).toEqual([]);
  });
});

describe("routes and query", () => {
  it("#/phylogeny is a real page; #/clade without id opens it", () => {
    expect(parseHash("#/phylogeny").name).toBe("phylogeny");
    expect(parseHash("#/clade").name).toBe("phylogeny");
    expect(parseHash("#/phylogeny/x").name).toBe("not-found");
    expect(href.phylogeny("tip=A")).toBe("#/phylogeny?tip=A");
    const r = parseHash("#/phylogeny?layout=radial&color=function&support=1");
    expect(r.name === "phylogeny" && r.params.get("layout")).toBe("radial");
  });

  it("query round trip, defaults omitted, invalid values rejected", () => {
    const q = parsePhyloQuery(new URLSearchParams("layout=radial&bl=uniform&color=evidence&tip=A0A021VV84&node=846&clade=mr_cld5_009&placement=MRDB000101&support=1&sh=70&uf=90&collapsed=31,846,846,0,99999"), 941);
    expect(q).toMatchObject({ layout: "radial", bl: "uniform", color: "evidence", tip: "A0A021VV84", node: 846, clade: "MR_CLD5_009", placement: "MRDB000101", support: true, sh: 70, uf: 90, collapsed: [31, 846] });
    expect(parsePhyloQuery(new URLSearchParams(phyloQueryString(q)), 941)).toEqual(q);
    expect(phyloQueryString({})).toBe("");
    const bad = parsePhyloQuery(new URLSearchParams("layout=x&color=nope&node=-1&sh=200&clade=foo&placement=P02945"), 941);
    expect(bad).toMatchObject({ layout: "rect", color: "clade", node: 0, sh: 80, clade: null, placement: null });
    const edge = parsePhyloQuery(new URLSearchParams(phyloQueryString({ edge: "E0517", label: "q|one", placement: "MRDB000101" })));
    expect(edge).toMatchObject({ edge: "E0517", label: "q|one", placement: "MRDB000101" });
  });
});

describe("figure export", () => {
  it("labels every tip, includes legend, provenance and the note on a clade that does not meet the rule", () => {
    const t = T();
    const out = exportSvg(t, {
      opts: { layout: "rect", branch: "prop", rootPre: 0, collapsed: new Set() },
      scheme: buildColorScheme(t, "clade"), cladeScheme: buildColorScheme(t, "clade"), failingGroups: new Set(["MR_CLD5_009"]),
      support: { show: true, sh: 80, uf: 95 }, tip: null, placement: [1, 28], title: "test", provenance: ["prov line"],
    });
    expect(out.svg.startsWith("<svg")).toBe(true);
    expect(out.svg.match(/<svg/g)!.length).toBe(1);
    expect(out.svg.trim().endsWith("</svg>")).toBe(true);
    for (const acc of Object.keys(ex().tips)) expect(out.svg.includes(`>${acc} `) || out.svg.includes(`>${acc}<`), acc).toBe(true);
    expect(out.svg).toContain("prov line");
    expect(out.svg).toContain("Clade rule not met");
    expect(out.svg).toContain("95.7/91");
    expect(out.svg).not.toContain(">100/100</text><circle cx=\"NaN");
    expect(out.svg).not.toContain("NaN");
    const r = exportSvg(t, {
      opts: { layout: "radial", branch: "uniform", rootPre: 846, collapsed: new Set() },
      scheme: buildColorScheme(t, "function"), cladeScheme: buildColorScheme(t, "clade"), failingGroups: new Set(),
      support: { show: false, sh: 80, uf: 95 }, tip: t.tipPre.get("R4X8C7")!, placement: [], title: "t", provenance: [],
    });
    expect(r.svg).not.toContain("NaN");
    expect((r.svg.match(/<text [^>]*rotate/g) ?? []).length).toBe(48);
  });
});
