import argparse
import csv
import re
from pathlib import Path
from typing import Any

import jiwer

from backend.testing.measure_latency import RATE, RESULTS_DIR, format_transcript, load_audio, load_engine, run

DATASET_DIR = Path(__file__).parent / "dataset"


def normalize(text: str) -> str:
    text = re.sub(r"[^\w\s]", " ", text.lower())
    return " ".join(text.split())


def score(reference: str, hypothesis: str) -> dict[str, Any]:
    ref = normalize(reference)
    hyp = normalize(hypothesis)
    words = jiwer.process_words(ref, hyp)
    chars = jiwer.process_characters(ref, hyp)
    return {
        "wer": round(words.wer, 4),
        "cer": round(chars.cer, 4),
        "substitutions": words.substitutions,
        "deletions": words.deletions,
        "insertions": words.insertions,
        "reference_words": words.hits + words.substitutions + words.deletions,
        "char_errors": chars.substitutions + chars.deletions + chars.insertions,
        "reference_chars": chars.hits + chars.substitutions + chars.deletions,
        "alignment": jiwer.visualize_alignment(words, show_measures=False, skip_correct=False),
    }


def load_dataset(folder: Path) -> list[tuple[Path, str]]:
    pairs = []
    for wav in sorted(folder.glob("*.wav")):
        reference = wav.with_suffix(".txt")
        if not reference.exists():
            print(f"Skipping {wav.name}: missing {reference.name}")
            continue
        pairs.append((wav, reference.read_text(encoding="utf-8")))
    return pairs


def overall(rows: list[dict[str, Any]], label: str) -> dict[str, Any]:
    errors = sum(r["substitutions"] + r["deletions"] + r["insertions"] for r in rows)
    words = sum(r["reference_words"] for r in rows)
    return {
        "label": label,
        "sample": "ALL",
        "audio_sec": round(sum(r["audio_sec"] for r in rows), 1),
        "wer": round(errors / words, 4),
        "cer": round(sum(r["char_errors"] for r in rows) / sum(r["reference_chars"] for r in rows), 4),
        "substitutions": sum(r["substitutions"] for r in rows),
        "deletions": sum(r["deletions"] for r in rows),
        "insertions": sum(r["insertions"] for r in rows),
        "reference_words": words,
        "e2e_mean_ms": round(sum(r["e2e_mean_ms"] for r in rows) / len(rows)),
        "e2e_p95_ms": max(r["e2e_p95_ms"] for r in rows),
        "under_target_pct": round(sum(r["under_target_pct"] for r in rows) / len(rows), 1),
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--dataset", type=Path, default=DATASET_DIR)
    p.add_argument("--model", default="small")
    p.add_argument("--language", default="id")
    p.add_argument("--label", default="baseline")
    args = p.parse_args()

    pairs = load_dataset(args.dataset)
    if not pairs:
        raise SystemExit(f"No .wav + .txt pairs found in {args.dataset}")

    engine = load_engine(args.model, args.language)
    out_dir = RESULTS_DIR / args.label
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    for wav, reference in pairs:
        audio = load_audio(wav)
        latency, segments = run(audio, engine)
        hypothesis = " ".join(s["text"] for s in segments)
        metrics = score(reference, hypothesis)

        (out_dir / f"{wav.stem}_transcript.txt").write_text(format_transcript(segments), encoding="utf-8")
        (out_dir / f"{wav.stem}_alignment.txt").write_text(metrics.pop("alignment"), encoding="utf-8")

        row = {"label": args.label, "sample": wav.stem, "audio_sec": round(len(audio) / RATE, 1), **metrics}
        row.update({k: latency[k] for k in ("e2e_mean_ms", "e2e_p95_ms", "under_target_pct")})
        rows.append(row)
        print(f"{wav.stem:20s} WER {row['wer']:.1%}  CER {row['cer']:.1%}  e2e p95 {row['e2e_p95_ms']} ms")

    summary = overall(rows, args.label)
    print(f"{'ALL':20s} WER {summary['wer']:.1%}  CER {summary['cer']:.1%}  e2e p95 {summary['e2e_p95_ms']} ms")

    fields = list(summary.keys()) + ["char_errors", "reference_chars"]
    with open(out_dir / "evaluation.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows + [summary])
    print(f"Saved {out_dir}")


if __name__ == "__main__":
    main()
