"""
CodeGraph RAG 检索模块

通过 codegraph explore CLI 获取相关代码上下文，
剥离目标函数体（防止泄漏答案）后格式化为 prompt 上下文块。

作为自研 RAG (FTS5 + FAISS) 的对照实验使用：
  python3 runner.py --rag --rag-backend codegraph --batch 538

与自研 RAG 的唯一差异在检索方式，其余 12 步 pipeline 完全一致。
"""
import re
import subprocess
from functools import lru_cache
from pathlib import Path


class CodeGraphRetriever:
    """CodeGraph 语义图检索器。

    缓存已检索的函数（LRU），避免重复调用 codegraph explore。
    """

    def __init__(self, repo_root: Path, cache_size: int = 512):
        self._repo_root = Path(repo_root)
        self._cache_size = cache_size

    def retrieve(self, func_name: str) -> str | None:
        """检索目标函数的 CodeGraph 上下文。

        流程：
          1. subprocess.run(["codegraph", "explore", func_name])
          2. 从源码块中剥离目标函数体（防止泄漏答案）
          3. 格式化为简明的上下文块

        Args:
            func_name: 目标函数名（如 "mtd_init"）
        Returns:
            格式化后的上下文字符串，或 None（检索失败/无输出）
        """
        raw = self._fetch(func_name)
        if not raw:
            return None
        # 只在源码块上做 body stripping，避免误匹配 blast radius 中的引用
        cleaned = self._strip_bodies_in_source_blocks(raw, func_name)
        return self._format_context(cleaned, func_name)

    # ---- 内部 ----

    @lru_cache(maxsize=512)
    def _fetch(self, func_name: str) -> str | None:
        """执行 codegraph explore 并返回原始输出。"""
        try:
            result = subprocess.run(
                ["codegraph", "explore", func_name],
                cwd=str(self._repo_root),
                capture_output=True, text=True, timeout=30,
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout
            return None
        except FileNotFoundError:
            return None
        except subprocess.TimeoutExpired:
            return None

    @staticmethod
    def _strip_bodies_in_source_blocks(text: str, func_name: str) -> str:
        """在 ```c ... ``` 源码块中剥离目标函数的函数体。

        codegraph explore 返回的源码块包含原始（未 mask）的函数体，
        直接注入 prompt 会泄漏答案。本函数找到每个源码块，
        在其中搜索目标函数定义并用大括号匹配找到 body，替换为
        { /* CODE OMITTED */ }。

        只在源码块内操作，避免误匹配 blast radius 等 Markdown 文本。

        Returns:
            处理后的文本（仅源码块内的函数体被替换）
        """

        def _strip_one(match):
            prefix = match.group(1)   # 源码块头（```c\n）
            code = match.group(2)     # 源码内容
            suffix = match.group(3)   # 源码块尾（\n```）

            stripped = _strip_func_body(code, func_name)
            return prefix + stripped + suffix

        return re.sub(
            r'(```c\n)(.*?)(\n```)',
            _strip_one,
            text,
            flags=re.DOTALL,
        )

    @staticmethod
    def _format_context(text: str, func_name: str) -> str:
        """将 codegraph 输出整理为简洁的上下文块。

        提取三个最有用的部分：
          1. Blast radius — 调用者和受影响的测试
          2. Relationships — 调用链
          3. 相关函数的源码块（不包含目标函数自身）
        """
        lines = []
        lines.append("/*")
        lines.append(" * ===== CodeGraph: Related Code Context =====")
        lines.append(" * The following context was retrieved from the")
        lines.append(" * codebase's semantic graph and may help")
        lines.append(" * understand APIs, call patterns, and types.")
        lines.append(" */")
        lines.append("")

        # 提取 Blast radius 小节
        blast = _extract_section(text, "Blast radius")
        if blast:
            # 去掉目标函数自身那行（只留调用者和测试信息）
            filtered = []
            for line in blast.split("\n"):
                if line.strip().startswith(f"- `{func_name}` "):
                    continue
                filtered.append(line)
            if filtered:
                lines.append("// ---- Blast Radius ----")
                lines.append("// Functions that call or are called by this one,")
                lines.append("// and the tests that cover them.")
                lines.append("")
                lines.extend(filtered)
                lines.append("")

        # 提取 Relationships 小节中的 calls
        rel_section = _extract_section(text, "Relationships")
        if rel_section:
            calls = _extract_subsections(rel_section, "calls:")
            if calls:
                lines.append("// ---- Call Chain ----")
                lines.append("// Direct call relationships in the codebase.")
                lines.append("")
                for call_line in calls.split("\n"):
                    call_line = call_line.strip()
                    if call_line and "→" in call_line:
                        lines.append(f"//   {call_line}")
                lines.append("")

        # 提取源码块（去掉目标函数自身的源码）
        # codegraph 的源码块以 "**`path`** — symbols" 的 markdown 格式呈现
        src_blocks = _extract_source_blocks(text, func_name)
        if src_blocks:
            lines.append("// ---- Related Source Code ----")
            lines.append("// Source code of related functions and types.")
            lines.append("// (Target function body omitted — implement it yourself)")
            lines.append("")
            lines.extend(src_blocks)

        if len(lines) <= 7:
            return ""

        return "\n".join(lines)


# ======================================================================
# 辅助函数
# ======================================================================


def _strip_func_body(code: str, func_name: str) -> str:
    """在一段源码中剥离目标函数的函数体（{ body } → { /* CODE OMITTED */ }）。

    只在源码块内操作（由 _strip_bodies_in_source_blocks 调用），
    因此无需担心 blast radius 等 Markdown 文本中的函数名误匹配。
    用大括号匹配精确找到 body。

    注意 codegraph 输出的源码带行号前缀（如 "60\\t{...}"），
    因此函数签名和 `{` 之间可能有行号，不能用空白匹配简单跳过。
    """
    pattern = re.compile(
        rf'\b{re.escape(func_name)}\s*\([^)]*\)[^{{]*(\{{)',
        re.DOTALL,
    )
    match = pattern.search(code)
    if not match:
        return code

    start = match.start(1)
    depth, pos = 0, start
    while pos < len(code):
        if code[pos] == '{':
            depth += 1
        elif code[pos] == '}':
            depth -= 1
            if depth == 0:
                return code[:start + 1] + ' /* CODE OMITTED */ ' + code[pos:]
        pos += 1
    return code


def _extract_section(text: str, title: str) -> str | None:
    """从 codegraph 输出中提取指定小节的文本。

    小节以 "**{title}**" 开头，以 "**{next_title}**" 或文件末尾结束。
    """
    pattern = re.compile(
        rf'\*\*{re.escape(title)}\*\*(.*?)(?=\n\*\*|\Z)',
        re.DOTALL,
    )
    match = pattern.search(text)
    if match:
        return match.group(1).strip()
    return None


def _extract_subsections(text: str, sub_title: str) -> str | None:
    """从 Relationships 等小节中提取子节（如 calls: / references:）。"""
    pattern = re.compile(
        rf'\*\*{re.escape(sub_title)}\*\*(.*?)(?=\n\*\*|\Z)',
        re.DOTALL,
    )
    match = pattern.search(text)
    if match:
        return match.group(1).strip()
    return None


def _extract_source_blocks(text: str, skip_func: str) -> list[str]:
    """提取 codegraph 输出的源码块，跳过目标函数所在的文件。

    codegraph 的源码块格式：
      **`path/file.c`** — fn1(function), fn2(function)

    我们保留源码块，但自动跳过目标函数自身的函数体
    （_strip_own_body 已处理）。

    Returns:
        格式化后的源码块文本列表
    """
    blocks = []
    # 匹配每个源码文件块
    # 格式: **`path/file.c`** — symbols\n\n```c\n...\n```
    pattern = re.compile(
        r'\*\*`([^`]+)`\*\*\s*—\s*(.*?)\n+```c\n(.*?)```',
        re.DOTALL,
    )
    for match in pattern.finditer(text):
        file_path = match.group(1)
        symbols = match.group(2).strip()
        code = match.group(3).strip()

        # 格式化：文件路径 + 符号列表 + 代码（body 已被 _strip_own_body 替换）
        block_parts = [
            f"// File: {file_path}",
            f"// Symbols: {symbols}",
            code,
        ]
        blocks.append("\n".join(block_parts))

    return blocks
