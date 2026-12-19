"""Rewrite Path of Building's LuaJIT syntax extensions into plain Lua 5.1 / LuaJIT:
compound assignment (x += 1), optional chaining (a?.b, a?[k], a?.:m()) and const declarations."""
import re

OPS = (" += ", " -= ", " *= ", " /= ", " ..= ", " %= ", " ^= ")
COMPOUND = re.compile(r'(^[ \t]*|\b(?:do|then|else)[ \t]+)([A-Za-z_]\w*(?:\.[A-Za-z_]\w*|\[[^\]\n]+\])*)'
                      r'[ \t]*(\+|-|\*|/|%|\.\.|\^)=[ \t]*(.*?)(?=[ \t]+(?:end|elseif|else)\b|[ \t]*;|[ \t]*$)', re.M)
KEYWORD_RE = re.compile(r"\b(function|if|elseif|else|then|end|do|while|for|repeat|until|continue)\b")


def _code_mask(code: str) -> list[bool]:
    """True for characters that are code (not inside strings or comments)."""
    n, i = len(code), 0
    mask = [True] * n
    while i < n:
        c = code[i]
        if code.startswith("--", i):
            m = re.match(r"--\[(=*)\[", code[i:])
            if m:
                end = code.find("]" + m.group(1) + "]", i)
                end = n if end < 0 else end + len(m.group(1)) + 2
            else:
                end = code.find("\n", i)
                end = n if end < 0 else end
            for k in range(i, end):
                mask[k] = False
            i = end
        elif c in "\"'":
            j = i + 1
            while j < n and code[j] != c:
                j += 2 if code[j] == "\\" else 1
            for k in range(i, min(j + 1, n)):
                mask[k] = False
            i = j + 1
        elif c == "[" and re.match(r"\[(=*)\[", code[i:]):
            m = re.match(r"\[(=*)\[", code[i:])
            end = code.find("]" + m.group(1) + "]", i)
            end = n if end < 0 else end + len(m.group(1)) + 2
            for k in range(i, end):
                mask[k] = False
            i = end
        else:
            i += 1
    return mask


def _balanced(code, i, open_c, close_c):
    depth = 0
    while i < len(code):
        if code[i] == open_c:
            depth += 1
        elif code[i] == close_c:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(code) - 1


def _balanced_back(code, i, open_c, close_c):
    depth = 0
    while i >= 0:
        if code[i] == close_c:
            depth += 1
        elif code[i] == open_c:
            depth -= 1
            if depth == 0:
                return i
        i -= 1
    return 0


def _optional_chain_once(code: str) -> str | None:
    mask = _code_mask(code)
    for m in re.finditer(r"\?(?=[.\[])", code):
        q = m.start()
        if not mask[q] or code.startswith("?..", q):
            continue
        # operand before the '?'
        s = q - 1
        while s >= 0:
            ch = code[s]
            if ch.isalnum() or ch in "_.:":
                s -= 1
            elif ch == "]":
                s = _balanced_back(code, s, "[", "]") - 1
            elif ch == ")":
                s = _balanced_back(code, s, "(", ")") - 1
            else:
                break
        start = s + 1
        operand = code[start:q]
        if not operand or operand[0] in ".:":
            continue
        # chain after the '?'
        e = q + 1
        while e < len(code):
            if code.startswith("?.", e) or code.startswith("?[", e):
                e += 1
                continue
            ch = code[e]
            if ch == "." and not code.startswith("..", e):
                e += 1
                while e < len(code) and (code[e].isalnum() or code[e] == "_"):
                    e += 1
            elif ch == "[":
                e = _balanced(code, e, "[", "]") + 1
            elif ch == ":":
                e += 1
                while e < len(code) and (code[e].isalnum() or code[e] == "_"):
                    e += 1
            elif ch == "(":
                e = _balanced(code, e, "(", ")") + 1
            else:
                break
        rest = code[q + 1:e]
        if rest.startswith(".[") or rest.startswith(".:"):  # a?.[k] and a?.:method()
            rest = rest[1:]
        repl = f"(function(__t) if __t == nil then return nil end return __t{rest} end)({operand})"
        return code[:start] + repl + code[e:]
    return None


def _lambdas(code: str) -> str:
    """|a, b| -> expr   becomes   function(a, b) return expr end"""
    for _ in range(100):
        mask = _code_mask(code)
        m = next((m for m in re.finditer(r"\|([A-Za-z_][\w, ]*)?\|\s*->\s*", code) if mask[m.start()]), None)
        if not m:
            return code
        e, depth = m.end(), 0
        while e < len(code):
            ch = code[e]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif (ch == "," and depth == 0) or ch == "\n":
                break
            e += 1
        expr = code[m.end():e].rstrip()
        code = code[:m.start()] + f"function({m.group(1) or ''}) return {expr} end " + code[e:].lstrip(" ")
    return code


def _continues(code: str) -> str:
    """continue  ->  goto continue_N, with ::continue_N:: just before the loop's end."""
    if not re.search(r"\bcontinue\b", code):
        return code
    mask = _code_mask(code)
    stack: list[list] = []  # [kind, label or None]
    edits: list[tuple[int, int, str]] = []
    counter = 0
    for m in KEYWORD_RE.finditer(code):
        i, kw = m.start(), m.group(1)
        if not mask[i] or (i > 0 and code[i - 1] in ".:") or (kw == "continue" and (
                re.search(r"\bgoto\s+$", code[max(0, i - 12):i]) or code[i - 2:i] == "::")):
            continue
        if kw in ("function", "if", "repeat"):
            stack.append([kw, None])
        elif kw in ("while", "for"):
            stack.append(["loop-pending", None])
        elif kw == "do":
            if stack and stack[-1][0] == "loop-pending":
                stack[-1][0] = "loop"
            else:
                stack.append(["do", None])
        elif kw in ("end", "until"):
            if stack:
                kind, label = stack.pop()
                if label:
                    edits.append((i, i, f"::{label}:: "))
        elif kw == "continue":
            for frame in reversed(stack):
                if frame[0] in ("loop", "repeat"):
                    if not frame[1]:
                        counter += 1
                        frame[1] = f"__visr_continue_{counter}"
                    edits.append((i, m.end(), f"goto {frame[1]}"))
                    break
                if frame[0] == "function":
                    break
    for a, b, text in sorted(edits, reverse=True):
        code = code[:a] + text + code[b:]
    return code


CONST_DECL = re.compile(r"^(\s*)const(\s+[A-Za-z_])", re.M)


def rewrite(code: str) -> str:
    if "const" in code:  # `const x = ...` declarations: plain locals in stock Lua
        code = CONST_DECL.sub(r"\1local\2", code)
    if "->" in code:
        code = _lambdas(code)
    code = _continues(code)
    if any(op in code for op in OPS):
        lines = code.split("\n")
        for i, line in enumerate(lines):
            if any(op in line for op in OPS) and not line.lstrip().startswith("--"):
                for _ in range(10):
                    new = COMPOUND.sub(lambda m: f"{m.group(1)}{m.group(2)} = {m.group(2)} {m.group(3)} ({m.group(4)})", line)
                    if new == line:
                        break
                    line = new
                lines[i] = line
        code = "\n".join(lines)
    if "?." in code or "?[" in code:
        for _ in range(500):
            new = _optional_chain_once(code)
            if new is None:
                break
            code = new
    return code
