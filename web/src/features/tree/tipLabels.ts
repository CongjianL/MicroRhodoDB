import { tipInfo, type XTree } from "./explorerModel";

export const TREE_FONT = "Liberation Sans, Arimo, Arial, sans-serif";

export function fullTipLabel(tree: XTree, pre: number): string {
  const organism = tipInfo(tree, pre)?.organism;
  return tree.nodes[pre].name + (organism ? ` ${organism}` : "");
}

export function widestLabel(labels: readonly string[], fontSize: number): number {
  const ctx = typeof document === "undefined" ? null : document.createElement("canvas").getContext("2d");
  if (ctx) ctx.font = `700 ${fontSize}px ${TREE_FONT}`;
  return Math.ceil(labels.reduce((width, label) => Math.max(width,
    ctx?.measureText(label).width ?? Array.from(label).length * fontSize), 0));
}
