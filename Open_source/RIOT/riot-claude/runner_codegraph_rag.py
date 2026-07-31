"""
RIOT-Claude CodeGraph RAG — 独立入口脚本

不修改 runner.py / agent.py 任何代码，通过子类覆写 _build_prompt 注入 CodeGraph 上下文。
结果写入 results/rag_codegraph/<model>/results.jsonl，与自研 RAG 互不干扰。

用法:
  python3 runner_codegraph_rag.py --check
  python3 runner_codegraph_rag.py --batch 10 --model deepseek-v4-pro
  python3 runner_codegraph_rag.py --failed-from results/deepseek-v4-pro/results.jsonl --model deepseek-v4-pro
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from config import *
from codegraph_rag import CodeGraphRetriever
from agent import ClaudeAgent
import runner


# ======================================================================
# CodeGraph RAG Agent — 唯一差异：_build_prompt 注入 CodeGraph 上下文
# ======================================================================

class CodegraphRagAgent(ClaudeAgent):
    """ClaudeAgent 子类，覆写 _build_prompt 注入 CodeGraph 上下文。
    其余 12 步流程与原始 agent 完全相同。"""

    def __init__(self, repo_root, trajectory_dir=None):
        super().__init__(repo_root, trajectory_dir=trajectory_dir)
        self._cg_retriever = CodeGraphRetriever(repo_root)

    def _build_prompt(self, task):
        prompt_base = super()._build_prompt(task)
        # 注入 CodeGraph 上下文（注释中间，保持 prompt 结构完整）
        ctx = self._cg_retriever.retrieve(task["sut_function"])
        if ctx:
            prompt_base = ctx + "\n\n" + prompt_base
        return prompt_base


# ======================================================================
# 依赖检查
# ======================================================================

def _check_all():
    """检查所有依赖（含 codegraph CLI + .codegraph 索引）。"""
    ok = True

    def check(label, condition, detail=""):
        nonlocal ok
        s = "OK" if condition else "FAIL"
        print(f"  [{s}] {label}" + (f"  — {detail}" if detail and not condition else ""))
        if not condition:
            ok = False

    r = subprocess.run(["docker", "info"], capture_output=True, text=True)
    check("Docker daemon", r.returncode == 0, "Start Docker Desktop")

    r = subprocess.run(["docker", "image", "inspect", DOCKER_IMAGE], capture_output=True, text=True)
    check(f"Docker image '{DOCKER_IMAGE}'", r.returncode == 0, f"docker build -t {DOCKER_IMAGE} .")

    ts_lib = BENCH_ROOT / "build" / "my-languages.so"
    check("tree-sitter grammar", ts_lib.exists(), f"Expected at {ts_lib}")

    check("Claude settings", CLAUDE_SETTINGS_SRC.exists(), "Run: claude login")

    expected = ["core", "sys", "cpu", "drivers", "Makefile"]
    missing = [d for d in expected if not (RIOT_ROOT / d).exists()]
    check("RIOT repo structure", len(missing) == 0, f"Missing: {', '.join(missing)}")

    for f in DEFAULT_TASK_FILES:
        check(f"Dataset '{Path(f).name}'", Path(f).exists())

    r = subprocess.run(["codegraph", "--version"], capture_output=True, text=True)
    check("codegraph CLI", r.returncode == 0, "npm i -g @colbymchenry/codegraph")

    check(".codegraph/ index", (RIOT_ROOT / ".codegraph").exists(),
          f"codegraph init -i --languages c (in {RIOT_ROOT})")

    return ok


# ======================================================================
# CLI
# ======================================================================

def main():
    parser = argparse.ArgumentParser(
        description="RIOT-Claude CodeGraph RAG Benchmark Runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --check
  %(prog)s --batch 10 --model deepseek-v4-pro
  %(prog)s --failed-from results/deepseek-v4-pro/results.jsonl --model deepseek-v4-pro
  %(prog)s --task-id 1
        """,
    )
    parser.add_argument("--task-id", type=str, help="要运行的 task ID")
    parser.add_argument("--batch", type=int, help="批量运行前 N 个 task")
    parser.add_argument("--start", type=str, default=None,
        help="从指定 task_id 开始（配合 --batch 使用）")
    parser.add_argument("--resume", action="store_true",
        help="跳过 results.jsonl 中已通过的 task")
    parser.add_argument("--data", type=str, nargs="+",
        help="JSONL 数据集文件路径（可指定多个）")
    parser.add_argument("--check", action="store_true",
        help="验证所有外部依赖后退出")
    parser.add_argument("--model", type=str, default=None,
        help="模型名，结果写入 results/rag_codegraph/<model>/")
    parser.add_argument("--failed-from", type=str, default=None,
        help="只运行 baseline 中失败的 task")
    args = parser.parse_args()

    if args.check:
        print("=== CodeGraph RAG — Dependency Check ===\n")
        ok = _check_all()
        print("\nAll checks passed." if ok else "\nFix issues above before running.")
        sys.exit(0 if ok else 1)

    if not args.task_id and not args.batch and not args.failed_from:
        parser.error("Either --task-id or --batch (or --failed-from) is required")

    # 结果路径路由 → results/rag_codegraph/<model>/
    model_traj_dir = None
    if args.model:
        model_results_dir = RESULTS_DIR / "rag_codegraph" / args.model
        model_traj_dir = TRAJECTORY_DIR / "rag_codegraph" / args.model
    else:
        model_results_dir = RESULTS_DIR / "rag_codegraph_raw"
        model_traj_dir = TRAJECTORY_DIR / "rag_codegraph_raw"
    model_results_dir.mkdir(parents=True, exist_ok=True)
    model_traj_dir.mkdir(parents=True, exist_ok=True)
    runner.RESULT_FILE = model_results_dir / "results.jsonl"
    runner._current_result_file = runner.RESULT_FILE

    # Monkey-patch agent 模块的 TRAJECTORY_DIR，确保轨迹日志写入独立目录
    # agent.py 的 _record_trajectory 和 verify 输出硬编码了 TRAJECTORY_DIR
    # 但不影响 agent.py 文件本身——只是运行时修改内存中的模块变量
    import agent as _agent_mod
    _agent_mod.TRAJECTORY_DIR = model_traj_dir

    # 数据集
    task_files = [Path(f) for f in args.data] if args.data else runner.TASK_FILES

    # Agent（子类，自动注入 CodeGraph 上下文）
    agent = CodegraphRagAgent(RIOT_ROOT, trajectory_dir=model_traj_dir)

    if args.batch or args.failed_from:
        runner._batch_main(task_files, agent, n=args.batch,
                           resume=args.resume, start_task_id=args.start,
                           failed_from=args.failed_from)
        return

    if args.resume:
        finished = runner.load_finished_tasks()
        if str(args.task_id) in finished:
            print(f"[SKIP] task {args.task_id} already finished")
            return

    task = runner.load_task_by_id(args.task_id, task_files)
    if task is None:
        print(f"[ERROR] task not found: {args.task_id}")
        return

    runner.run_task(agent, task, dataset_paths=task_files)


if __name__ == "__main__":
    main()
