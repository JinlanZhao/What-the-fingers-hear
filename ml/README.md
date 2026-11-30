# ML Workspace

Before starting ML work, read [AGENTS.md](AGENTS.md). This round only reorganized ML internals — no GPU was started, no model was loaded, and no training was run.

```text
ml/
├── src/             Correction, data generation, XML modification, and validation code
├── scripts/         Historical remote run entry points
├── data/            corpus raw data, raw sources, processed post-processing data
├── models/          checkpoints training weights, pretrained pre-trained dependencies
├── experiments/     baselines / pitch / correction / validation
├── reports/         Plans, validation, failure analysis, cost and wrap-up records
├── docs/            history / model_comparisons / research
├── notebooks/       Four original notebooks
├── archive/         backups / staging
└── demo/            Historical demos and prediction examples
```

| Looking for | Entry point |
| --- | --- |
| Best model per round, retention rationale, and SHA | [models](models/README.md) |
| Config, vocabulary, predictions, metrics, and logs per round | [experiments](experiments/README.md) |
| Training pool, frozen validation, paired diagnostics | [data](data/README.md) |
| Current correction and full-score validation implementation | [src](src/README.md) |
| Historical plans, results, and failure conclusions | [reports](reports/README.md) |
| Method descriptions, model comparisons, OMR notes | [docs](docs/README.md) |
| This directory restructuring and verification | [Organization report](reports/ml_organization_20261115/README.md) |
| 2026-11-29 deprecated scripts and duplicate archive cleanup | [Deletion list, retained locations, and verification](reports/script_cleanup_20261129/cleanup.json) |

The 2026-11-29 cleanup removed 8 duplicate source code snapshots, 1 old demo generation script from a completed task, as well as duplicate notebooks in staging and fully redundant shutdown archive packages. Historical listings remain unchanged; retained copies and SHAs corresponding to old paths are documented in the cleanup record. The demo continues to read previously generated assets; current source code, Colab entry points, and diagnostic scripts are retained.

`models` retains 18 training/diagnostic weights and 1 pre-trained base model. `best` indicates the model selection result for that experiment; the `best` from failed experiments is still used only for diagnostics and was not promoted during reorganization.

Old data and model paths remain readable via relative symlinks: `dataset`, experiment entries in `data/runs`, `data/pretrained`, `data/backups`, `data/staging`, the four old notebook paths, and `remote_pitch_round.py`. They point to actual files within the categorized directories and do not occupy additional model storage space. For daily use, refer to the table above.

Source originals are now located at `src/correction_*`; `ml/__init__.py` keeps the `ml.correction_*` import names available. Root directory and script search paths in the source code have been adjusted accordingly; algorithms and training configurations were not changed.

When backing up or transferring this layout, preserve the entire ML directory along with its relative symlinks. In particular, do not treat individual checkpoints as complete models: accompanying configs, tokenizers, vocabularies, and frozen backbones may reside in `experiments` or `models/pretrained`. New experiments use independent directories and new code manifests; old experiment protocols and hash records retain their historical meaning.
