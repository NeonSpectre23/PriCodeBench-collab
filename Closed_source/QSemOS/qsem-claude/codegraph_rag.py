"""
CodeGraph RAG 检索模块 (QSemOS 版)

通过 codegraph explore CLI 获取相关代码上下文，
剥离目标函数体（防止泄漏答案）后格式化为 prompt 上下文块。

用法:
  from codegraph_rag import CodeGraphRetriever
  cg = CodeGraphRetriever("/path/to/repo")
  context = cg.retrieve("func_name")
"""
import re
import subprocess
from functools import lru_cache
from pathlib import Path


class CodeGraphRetriever:
    """CodeGraph 语义图检索器。"""

    def __init__(self, repo_root: Path, cache_size: int = 512):
        self._repo_root = Path(repo_root)
        self._cache_size = cache_size

    def retrieve(self, func_name: str) -> str | None:
        raw = self._fetch(func_name)
        if not raw:
            return None
        cleaned = self._strip_bodies_in_source_blocks(raw, func_name)
        return self._format_context(cleaned, func_name)

    @lru_cache(maxsize=512)
    def _fetch(self, func_name: str) -> str | None:
        try:
            result = subprocess.run(
                ["codegraph", "explore", func_name],
                cwd=str(self._repo_root),
                capture_output=True, text=True, timeout=30,
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout
            return None
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None

    @staticmethod
    def _strip_bodies_in_source_blocks(text: str, func_name: str) -> str:
        def _strip_one(match):
            prefix = match.group(1)
            code = match.group(2)
            suffix = match.group(3)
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
        lines = []
        lines.append("/*")
        lines.append(" * ===== CodeGraph: Related Code Context =====")
        lines.append(" * The following context was retrieved from the")
        lines.append(" * codebase's semantic graph and may help")
        lines.append(" * understand APIs, call patterns, and types.")
        lines.append(" */")
        lines.append("")

        blast = _extract_section(text, "Blast radius")
        if blast:
            filtered = []
            for line in blast.split("\n"):
                if line.strip().startswith(f"- `{func_name}` "):
                    continue
                filtered.append(line)
            if filtered:
                lines.append("// ---- Blast Radius ----")
                lines.append("")
                lines.extend(filtered)
                lines.append("")

        src_blocks = _extract_source_blocks(text, func_name)
        if src_blocks:
            lines.append("// ---- Related Source Code ----")
            lines.append("// (Target function body omitted)")
            lines.append("")
            lines.extend(src_blocks)

        if len(lines) <= 7:
            return ""
        return "\n".join(lines)


def _strip_func_body(code: str, func_name: str) -> str:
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
    pattern = re.compile(
        rf'\*\*{re.escape(title)}\*\*(.*?)(?=\n\*\*|\Z)',
        re.DOTALL,
    )
    match = pattern.search(text)
    if match:
        return match.group(1).strip()
    return None


def _extract_source_blocks(text: str, skip_func: str) -> list[str]:
    blocks = []
    pattern = re.compile(
        r'\*\*`([^`]+)`\*\*\s*—\s*(.*?)\n+```c\n(.*?)```',
        re.DOTALL,
    )
    for match in pattern.finditer(text):
        file_path = match.group(1)
        symbols = match.group(2).strip()
        code = match.group(3).strip()
        block_parts = [
            f"// File: {file_path}",
            f"// Symbols: {symbols}",
            code,
        ]
        blocks.append("\n".join(block_parts))
    return blocks
