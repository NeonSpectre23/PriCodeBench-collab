# CodeGraph RAG 实验结果分析

> - CodeGraph RAG: `results/rag_codegraph/<model>/results.jsonl`

## 一、挽回率

| 闭源数据集           | 重跑任务数 | 挽回 | 挽回率 |
| --------------- | ----- | -- | --- |
| deepseek-v4-pro | 40    | 30 | 75% |
| glm-5.1         | 44    | 32 | 73% |

| 开源数据集           | 重跑任务数 | 挽回 | 挽回率 |
| --------------- | ----- | -- | --- |
| deepseek-v4-pro | 50    | 22 | 44% |
| glm-5.1         | 63    | 39 | 62% |

