# ML 工作区

开始 ML 工作前先读 [AGENTS.md](AGENTS.md)。本次只整理 ML 内部，未启动 GPU、加载模型或训练。

```text
ml/
├── src/             纠错、数据生成、XML 修改与验收代码
├── scripts/         历史远程运行入口
├── data/            corpus 原始语料、raw 来源、processed 处理后数据
├── models/          checkpoints 训练权重、pretrained 预训练依赖
├── experiments/     baselines / pitch / correction / validation
├── reports/         计划、验收、失败分析、费用与收尾记录
├── docs/            history / model_comparisons / research
├── notebooks/       四份 Notebook 原件
├── archive/         backups / staging
└── demo/            历史演示和预测示例
```

| 要找的内容 | 入口 |
| --- | --- |
| 每轮最佳模型、保留理由与 SHA | [models](models/README.md) |
| 每轮配置、词表、预测、指标和日志 | [experiments](experiments/README.md) |
| 训练池、冻结验收、配对诊断 | [data](data/README.md) |
| 当前纠错和整谱验收实现 | [src](src/README.md) |
| 历史计划、结果和失败结论 | [reports](reports/README.md) |
| 方法说明、模型对比、OMR 笔记 | [docs](docs/README.md) |
| 这次目录变更及校验 | [整理报告](reports/ml_organization_20261115/README.md) |
| 2026-11-29 废弃脚本与重复归档清理 | [删除清单、保留位置与校验](reports/script_cleanup_20261129/cleanup.json) |

2026-11-29 清理删除了 8 份重复源码快照、1 个已完成任务的旧 demo 生成脚本，以及 staging 中重复的 Notebook 和完全重复的停机归档包。历史清单保持原样；旧路径对应的保留副本及 SHA 见清理记录。demo 继续读取已生成的素材，当前源码、Colab 入口与诊断脚本保留。

`models` 中保留 18 份训练/诊断权重和 1 份预训练基座。`best` 表示该实验的选模结果；失败实验的 best 仍只用于诊断，没有因整理而晋升。

旧数据和模型路径通过相对链接继续可读：`dataset`、`data/runs` 中的实验入口、`data/pretrained`、`data/backups`、`data/staging`，以及四个旧 Notebook 路径和 `remote_pitch_round.py`。它们指向分类目录内的实际文件，不占一份额外模型空间。日常按上表查找即可。

代码原件现位于 `src/correction_*`，`ml/__init__.py` 保持 `ml.correction_*` 导入名可用。源码中的根目录与脚本搜索路径已相应调整，算法和训练配置未改变。

备份或转移此布局时，保留整个 ML 目录及相对链接，尤其不要把单独的 checkpoint 当作完整模型：配套配置、tokenizer、词表、冻结骨干可能位于 `experiments` 或 `models/pretrained`。新实验使用独立目录和新的代码清单，旧实验协议/哈希记录保留历史含义。
