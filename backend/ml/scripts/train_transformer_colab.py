"""Fine-tune a multilingual transformer (MuRIL / IndicBERT) for complaint classification - run on GOOGLE COLAB (GPU).

This is the "proposed transformer" to compare against the CPU TF-IDF model.
It is NOT required to run the app.

Colab steps:
  1. Runtime -> Change runtime type -> T4 GPU
  2. Upload backend/ml/data/synthetic_complaints.csv (and any real CSVs) to Colab
  3. !pip install -q transformers datasets accelerate scikit-learn pandas
  4. !python train_transformer_colab.py --csv synthetic_complaints.csv --model google/muril-base-cased
     (alternatives: ai4bharat/IndicBERTv2-MLM-only, bert-base-multilingual-cased, xlm-roberta-base)
  5. Download the printed metrics (and optionally the saved model folder).

Notes
* MuRIL was pre-trained on Indian languages AND their transliterated (romanised) text,
  which makes it a good fit for Tanglish.
* Uses the same template-held-out split as ml/scripts/common.py for a fair comparison.
* Only report these numbers after you have actually run it.
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd


def template_split(df: pd.DataFrame, seed: int = 42, test_size: float = 0.2):
    from sklearn.model_selection import GroupShuffleSplit

    gss = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
    tr, te = next(gss.split(df, groups=df["template_id"]))
    return df.iloc[tr].reset_index(drop=True), df.iloc[te].reset_index(drop=True)


def main() -> None:
    from datasets import Dataset
    from sklearn.metrics import accuracy_score, classification_report, f1_score
    from transformers import (AutoModelForSequenceClassification, AutoTokenizer, DataCollatorWithPadding, Trainer,
                              TrainingArguments)

    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="synthetic_complaints.csv")
    ap.add_argument("--model", default="google/muril-base-cased")
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--out", default="civicai_transformer")
    args = ap.parse_args()

    df = pd.read_csv(args.csv, keep_default_na=False)
    labels = sorted(df["complaint_category"].unique())
    l2i = {l: i for i, l in enumerate(labels)}
    tr, te = template_split(df)
    tok = AutoTokenizer.from_pretrained(args.model)

    def to_ds(d: pd.DataFrame) -> Dataset:
        ds = Dataset.from_dict({"text": d["complaint_text"].tolist(), "label": [l2i[x] for x in d["complaint_category"]]})
        return ds.map(lambda b: tok(b["text"], truncation=True, max_length=96), batched=True)

    model = AutoModelForSequenceClassification.from_pretrained(args.model, num_labels=len(labels),
                                                               id2label=dict(enumerate(labels)), label2id=l2i)
    targs = TrainingArguments(output_dir=args.out, num_train_epochs=args.epochs, per_device_train_batch_size=32,
                              per_device_eval_batch_size=64, learning_rate=3e-5, weight_decay=0.01, eval_strategy="epoch",
                              save_strategy="no", logging_steps=50, report_to=[], fp16=True)

    def metrics(p):
        pred = np.argmax(p.predictions, axis=1)
        return {"accuracy": accuracy_score(p.label_ids, pred), "macro_f1": f1_score(p.label_ids, pred, average="macro")}

    trainer = Trainer(model=model, args=targs, train_dataset=to_ds(tr), eval_dataset=to_ds(te), tokenizer=tok,
                      data_collator=DataCollatorWithPadding(tok), compute_metrics=metrics)
    trainer.train()
    pred = np.argmax(trainer.predict(to_ds(te)).predictions, axis=1)
    y = [l2i[x] for x in te["complaint_category"]]
    report = {"model": args.model, "split": "template", "accuracy": accuracy_score(y, pred),
              "macro_f1": f1_score(y, pred, average="macro"),
              "by_language": {lang: f1_score(np.array(y)[m], pred[m], average="macro")
                              for lang in te["language"].unique() for m in [(te["language"] == lang).values]},
              "per_class": classification_report(y, pred, target_names=labels, output_dict=True, zero_division=0)}
    print(json.dumps(report, indent=2))
    json.dump(report, open(f"{args.out}_report.json", "w"), indent=2)
    trainer.save_model(args.out)
    tok.save_pretrained(args.out)


if __name__ == "__main__":
    main()
