# RIOT — CodeGraph RAG 运行说明

## 环境

- 仓库: `~/PriCodeBench-collab/Open_source/RIOT/`
- 脚本: `~/PriCodeBench-collab/Open_source/RIOT/riot-claude/`
- 数据集: `riot_tasks_with_commands.c.verified.jsonl` + `.h.verified.jsonl` (538 tasks)

## 步骤

### 1. 初始化 CodeGraph

```bash
cd ~/PriCodeBench-collab/Open_source/RIOT
echo "riot-claude/" > .codegraphignore
codegraph init 
```

> 确保 `.codegraph/` 被 `.gitignore` 保护，防止 `git clean -fd` 删除。
> 详见根目录 README 的"常见问题"。

### 2. 运行实验

```bash
cd ~/PriCodeBench-collab/Open_source/RIOT/riot-claude

# 跑 baseline 失败的 50 个 task
python3 runner_codegraph_rag.py \
    --failed-from results/deepseek-v4-pro/results.jsonl \
    --model deepseek-v4-pro

# 或者跑 GLM 5.1 失败的 task
python3 runner_codegraph_rag.py \
    --failed-from results/glm-5.1/results.jsonl \
    --model glm-5.1

# 断点续跑
python3 runner_codegraph_rag.py \
    --failed-from results/deepseek-v4-pro/results.jsonl \
    --model deepseek-v4-pro \
    --resume

# 单 task 测试
python3 runner_codegraph_rag.py --task-id 1
```

### 3. 输出位置

| 内容 | 路径 |
|------|------|
| 结果 | `results/rag_codegraph/<model>/results.jsonl` |
| 轨迹 | `trajectory/rag_codegraph/<model>/task_*.log` |

