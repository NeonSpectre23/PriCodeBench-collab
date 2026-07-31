# CodeGraph RAG 实验

基于 [CodeGraph](https://github.com/colbymchenry/codegraph) 语义图索引的 RAG 增强实验，
作为自研 RAG（FTS5 + FAISS）的对照基线。

## 实验目的

对比两种 RAG 方法在 OS 代码补全任务上的效果：

| 维度    | 自研 RAG (`rag/`)             | CodeGraph RAG                       |
| ----- | --------------------------- | ----------------------------------- |
| 检索方式  | SQLite FTS5 精确 + FAISS 密集向量 | CodeGraph 语义图探索                     |
| 上下文类型 | 函数签名 / 类型定义 / 调用模式 / 模块代码   | Blast radius / 调用链 / 相关源码           |
| 结果目录  | `results/rag/<model>/`      | `results/rag_codegraph/<model>/`    |
| 轨迹目录  | `trajectory/task_*.log`     | `trajectory/rag_codegraph/<model>/` |

**核心原则**：两种 RAG 只在 `_build_prompt()` 一步不同，其余 12 步 pipeline
（Docker 沙箱、权限锁定、AST 校验、编译测试）完全一致，保证对照公平。

## 目录结构

```
codegraph_rag/
├── README.md            ← 本文档
├── ANALYSIS.md          ← 实验结果分析（跑完后填写）
├── run_riot.md          ← RIOT 实验运行说明
└── run_qsem.md          ← QSemOS 实验运行说明
```

## 环境依赖

| 依赖                    | 说明                                      |
| --------------------- | --------------------------------------- |
| WSL2 Ubuntu           | 运行环境                                    |
| Docker Desktop        | WSL2 backend                            |
| `riot-sandbox:latest` | Docker 沙箱镜像                             |
| `codegraph` CLI       | `npm i -g @colbymchenry/codegraph`      |
| `.codegraph/` 索引      | `codegraph init -i --languages c`       |
| tree-sitter           | `pip install tree-sitter tree-sitter-c` |
| Claude settings       | `~/.claude/settings.json`（含 API Key）    |

## 快速开始

### 1. 初始化 CodeGraph 索引（已实现）

```bash
# RIOT
cd ~/PriCodeBench-collab/Open_source/RIOT
echo "riot-claude/" > .codegraphignore
codegraph init -i --languages c

# QSemOS
cd ~/PriCodeBench-collab/Closed_source/QSemOS
echo "qsem-claude/" > .codegraphignore
codegraph init -i --languages c
```

> ⚠️ **注意**：`codegraph init` 会在仓库根目录生成 `.codegraph/`（\~145MB 数据库）。
> 框架的 `git clean -fd` 可能删除它，请确保：
>
> - `.codegraph/` 已加入 `.gitignore`，或
> - 已提交到 git（跟踪文件不会被 `git clean` 删除）

### 2. 运行实验

```bash
# RIOT
cd ~/PriCodeBench-collab/Open_source/RIOT/riot-claude
python3 runner_codegraph_rag.py \
    --failed-from results/deepseek-v4-pro/results.jsonl \
    --model deepseek-v4-pro

# QSemOS
cd ~/PriCodeBench-collab/Closed_source/QSemOS/qsem-claude
python3 runner_codegraph_rag.py \
    --failed-from results/deepseek-v4-pro/results.jsonl \
    --model deepseek-v4-pro
```

### 3. 断点续跑

所有脚本支持 `--resume`，跳过已通过的 task：

```bash
python3 runner_codegraph_rag.py \
    --failed-from results/deepseek-v4-pro/results.jsonl \
    --model deepseek-v4-pro \
    --resume
```

## 运行参数

| 参数                   | 说明                 |
| -------------------- | ------------------ |
| `--task-id ID`       | 运行单个 task          |
| `--batch N`          | 批量运行前 N 个 task     |
| `--failed-from FILE` | 只运行指定结果文件中失败的 task |
| `--model NAME`       | 模型名，决定结果/轨迹子目录     |
| `--resume`           | 跳过已通过的 task        |
| `--check`            | 检查所有依赖后退出          |

## 脚本文件

| 脚本                        | 位置                    | 作用                     |
| ------------------------- | --------------------- | ---------------------- |
| `codegraph_rag.py`        | `RIOT/riot-claude/`   | CodeGraph 检索模块（RIOT）   |
| `codegraph_rag.py`        | `QSemOS/qsem-claude/` | CodeGraph 检索模块（QSemOS） |
| `runner_codegraph_rag.py` | `RIOT/riot-claude/`   | CLI 入口（RIOT）           |
| `runner_codegraph_rag.py` | `QSemOS/qsem-claude/` | CLI 入口（QSemOS）         |

## 关键实现

### 检索流程

```
task["sut_function"] = "mtd_init"
    ↓
CodeGraphRetriever.retrieve("mtd_init")
    ↓
subprocess.run(["codegraph", "explore", "mtd_init"])
    ↓
剥离目标函数体（防泄漏答案）: { body } → { /* CODE OMITTED */ }
    ↓
格式化上下文块 → 注入 prompt 开头
```

### 防泄漏设计

- 目标函数体用大括号匹配剥离，防止 CodeGraph 返回的源码泄漏答案
- 只在 ` ```c ` 源码块内做剥离，避免误匹配 blast radius 等 Markdown 文本
- `@lru_cache` 缓存已检索函数，避免重复调用 `codegraph explore`

## 常见问题

### `.codegraph/` 每次跑完任务都消失

原因：`agent.py` 每跑一个 task 前后都调用 `git clean -fd`，会删除未跟踪文件。

解决：

1. 将 `.codegraph/` 加入 `.gitignore`，或
2. 提交到 git，或
3. 修改 `git_utils.py` 的 `git clean` 命令，加 `-e ".codegraph"`

### 轨迹日志重叠

RIOT 的 `agent.py` 硬编码了 `TRAJECTORY_DIR`。独立入口脚本通过
`_agent_mod.TRAJECTORY_DIR = model_traj_dir` 做运行时 monkey-patch，
将轨迹写入 `trajectory/rag_codegraph/<model>/`，与 baseline 隔离。

QSemOS 的 `agent.py` 已正确支持 `self.trajectory_dir`，无需 monkey-patch。

## 结果分析

实验完成后，将结果复制到 `ANALYSIS.md` 中，进行分析。分析维度：

- &#x20;挽回率

