"""
QSem-Claude CodeGraph RAG — 独立入口脚本

不修改 runner.py / agent.py 任何代码，通过子类覆写 _build_prompt 注入 CodeGraph 上下文。
结果写入 results/rag_codegraph/<model>/，轨迹写入 trajectory/rag_codegraph/<model>/。

用法:
  python3 runner_codegraph_rag.py --check
  python3 runner_codegraph_rag.py --task-id 1
  python3 runner_codegraph_rag.py --failed-from results/deepseek-v4-pro/results.jsonl --model deepseek-v4-pro
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from config import *
from codegraph_rag import CodeGraphRetriever
from agent import QSemAgent
import runner


class QSemCodegraphAgent(QSemAgent):
    """QSemAgent 子类，覆写 _build_prompt 注入 CodeGraph 上下文。"""

    def __init__(self, repo_root, trajectory_dir=None):
        super().__init__(repo_root, trajectory_dir=trajectory_dir)
        self._cg_retriever = CodeGraphRetriever(repo_root)

    def _build_prompt(self, task):
        prompt_base = super()._build_prompt(task)
        ctx = self._cg_retriever.retrieve(task["sut_function"])
        if ctx:
            prompt_base = ctx + "\n\n" + prompt_base
        return prompt_base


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
    check(f"Docker image '{DOCKER_IMAGE}'", r.returncode == 0, "docker build -t ...")

    check("QSemOS repo structure", QSemOS_ROOT.exists())
    check("src/ directory", (QSemOS_ROOT / "src").exists())
    check("check_tests/ directory", CHECK_TESTS_DIR.exists())

    check("Dataset", DATASET_PATH.exists())
    check("Claude settings", CLAUDE_SETTINGS_SRC.exists(), "Run: claude login")

    try:
        import tree_sitter
        import tree_sitter_c
        check("tree-sitter", True)
    except ImportError:
        check("tree-sitter", False, "pip install tree-sitter tree-sitter-c")

    r = subprocess.run(["codegraph", "--version"], capture_output=True, text=True)
    check("codegraph CLI", r.returncode == 0, "npm i -g @colbymchenry/codegraph")

    check(".codegraph/ index", (QSemOS_ROOT / ".codegraph").exists(),
          "codegraph init -i --languages c")

    return ok


def main():
    parser = argparse.ArgumentParser(
        description="QSem-Claude CodeGraph RAG Benchmark Runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--task-id", type=str, help="要运行的 task ID")
    parser.add_argument("--batch", type=int, help="批量运行前 N 个 task")
    parser.add_argument("--start", type=str, default=None,
        help="从指定 task_id 开始")
    parser.add_argument("--resume", action="store_true",
        help="跳过已通过的 task")
    parser.add_argument("--data", type=str, nargs="+",
        help="JSONL 数据集文件路径")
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

    # 结果 + 轨迹路径路由
    if args.model:
        model_results_dir = RESULTS_DIR / "rag_codegraph" / args.model
        model_traj_dir = TRAJECTORY_DIR / "rag_codegraph" / args.model
    else:
        model_results_dir = RESULTS_DIR / "rag_codegraph_raw"
        model_traj_dir = TRAJECTORY_DIR / "rag_codegraph_raw"
    model_results_dir.mkdir(parents=True, exist_ok=True)
    model_traj_dir.mkdir(parents=True, exist_ok=True)
    runner._current_result_file = model_results_dir / "results.jsonl"

    # QSemAgent 已正确处理 self.trajectory_dir，无需 monkey-patch
    task_files = [Path(f) for f in args.data] if args.data else runner.TASK_FILES
    agent = QSemCodegraphAgent(QSemOS_ROOT, trajectory_dir=model_traj_dir)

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

    runner.run_task(agent, task)


if __name__ == "__main__":
    main()
