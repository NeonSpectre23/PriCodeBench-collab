# QSemOS — CodeGraph RAG 运行说明

## 环境

- 仓库: `~/PriCodeBench-collab/Closed_source/QSemOS/`
- 脚本: `~/PriCodeBench-collab/Closed_source/QSemOS/qsem-claude/`
- 数据集: `~/PriCodeBench-collab/Closed_source/PrivateAPIEval_agent.jsonl`

## 步骤

### 1. 初始化 CodeGraph

```bash
cd ~/PriCodeBench-collab/Closed_source/QSemOS
echo "qsem-claude/" > .codegraphignore
codegraph init 
```

### 2. 运行实验

```bash
cd ~/PriCodeBench-collab/Closed_source/QSemOS/qsem-claude

# 跑 baseline 失败的 task
python3 runner_codegraph_rag.py \
    --failed-from results/deepseek-v4-pro/results.jsonl \
    --model deepseek-v4-pro

# 断点续跑
python3 runner_codegraph_rag.py \
    --failed-from results/deepseek-v4-pro/results.jsonl \
    --model deepseek-v4-pro \
    --resume

# 单 task 测试
python3 runner_codegraph_rag.py --task-id 1
```

### 3. 输出位置

| 内容 | 路径                                            |
| -- | --------------------------------------------- |
| 结果 | `results/rag_codegraph/<model>/results.jsonl` |
| 轨迹 | `trajectory/rag_codegraph/<model>/task_*.log` |
