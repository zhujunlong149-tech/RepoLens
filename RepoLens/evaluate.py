"""Compare local retrieval modes. Gold labels are never passed to Index.search."""
import argparse
import json
from pathlib import Path
from repolens import HERE, Index


def evaluate(idx, cases, expand):
    rows = []
    for case in cases:
        if isinstance(expand, str):
            from retrieval import retrieve
            hits = retrieve(idx, case["query"], expand)["hits"]
        else:
            hits = idx.search(case["query"], expand=expand)
        ref = case["target"]
        path, line = ref["path"], ref["line"]
        if path not in idx.files or not 1 <= line <= len(idx.files[path]) or ref["match"] not in idx.files[path][line-1]:
            raise ValueError(f"参考位置失效，请检查仓库版本或重新标注 {case['id']}")
        rank = next((n for n, h in enumerate(hits, 1)
                     if h["path"] == path and h["start"] <= line <= h["end"]), None)
        rows.append(dict(id=case["id"], split=case["split"], rank=rank,
                         results=[{k: v for k, v in h.items() if k != "lines"} for h in hits]))
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root")
    parser.add_argument("--cases", type=Path, default=HERE/"cases.jsonl")
    parser.add_argument("--out", type=Path, default=HERE/"report.json")
    parser.add_argument("--semantic",action="store_true",help="Include local E5 and hybrid retrieval")
    args = parser.parse_args()
    idx = Index(args.root)
    cases = [json.loads(s) for s in args.cases.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
    report = {"files": len(idx.files), "blocks": len(idx.blocks)}
    modes = [("lexical", False), ("glossary", True)]
    if args.semantic:
        modes += [("vector", "vector"), ("hybrid", "hybrid")]
    for name, expand in modes:
        rows = evaluate(idx, cases, expand)
        report[name] = rows
        for split in ("dev", "holdout", "all"):
            subset = [r for r in rows if split == "all" or r["split"] == split]
            print(name, split, "Top-1", sum(r["rank"] == 1 for r in subset),
                  "Top-3", sum(bool(r["rank"]) for r in subset), "/", len(subset))
        print([(r["id"], r["rank"]) for r in rows])
    if args.semantic:
        report["ast_blocks"] = len(idx.semantic.blocks)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
