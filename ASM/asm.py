"""迷你汇编器：汇编文本 → 机器码字节列表（两遍扫描）。

语法（刻意最小化）：
    标号       name:            可独占一行，也可与指令同行（l: DEC R0）
    注释       ; 到行尾
    寄存器     R0~R7（大小写不敏感）
    立即数     #5 / #0x1F / #0b101 / #标号（取标号的地址作立即数）
    内存地址   [0x80] 或 [标号]
    跳转目标   标号名或数字（JR 族同样写目标，偏移由汇编器算，越界带行号报错）
    伪指令     .org 0x80        其后内容放到该地址（中间补 0，只许前进）
               .db 1,2,"AB"     直接放数据/字符串（ASCII 展开；串内勿含逗号）
    指令       与 isa.MNEMONICS 一致的全部 46 条（大小写不敏感）

两遍扫描：第一遍定位（位置计数器 LC 数地址、建符号表），第二遍生成
（查表填跳转目标）。编码规则的单一事实源在 isa.py——本模块全部经
isa.I_* 编码，不重复实现任何编码。程序映像从地址 0 开始。

两种汇编态（link.py 站起）：
  assemble()        严格态：单程序、映像从 0、未定义标号即错——
                    "没有链接器的 a.out 时代汇编器"，既有程序全走这条
  assemble_module() 模块态：不假设基址 0，产出 ObjModule（.om）——
                    已定义标号的绝对引用记 relocs（字节装模块内偏移，
                    链接时 +基址）；未定义标号按外部符号记 refs（字节
                    填 0 占位，链接时 +解析地址）；相对指令
                    （JR/CALLR/LDR/ADR）引用外部标号 → 报错（偏移依赖
                    两模块间距离，汇编期算不出，mini 链接器不做
                    跨模块相对）；**.org 在模块态拒绝**（它对绝对地址
                    下令，而模块态没有绝对地址——静默按模块内偏移
                    解释会与拼接版分叉；顺序布局 + 标号可表达同样
                    结构）。严格态零变化：sink 默认 None，记账/拦截
                    路径在 assemble() 里不可达。
"""
import re

from CPU import isa
from .objfmt import ObjModule, Ref   # 模块态产物：字节 + 两张账（包内依赖）


class AsmError(Exception):
    """汇编错误（消息含行号，在汇编期拦截，不等到上机）。"""


class _Stmt:
    """一条解析后的语句：标号 + 助记符 + 操作数字符串列表。"""
    __slots__ = ("no", "label", "mnemonic", "ops")

    def __init__(self, no, label, mnemonic, ops):
        self.no, self.label, self.mnemonic, self.ops = no, label, mnemonic, ops


# ---------- 指令签名表：助记符 → (各操作数形态, 编码器) ----------

_SIGS = {
    "LDI": (("reg", "imm"), isa.I_LDI),
    "MOV": (("reg", "reg"), isa.I_MOV),
    "LD":  (("reg", "addr"), isa.I_LD),
    "ST":  (("reg", "addr"), isa.I_ST),
}
_SIGS.update({name: (("reg", "reg"), lambda r, s, _n=name: isa.I_ALU(_n, r, s))
              for name in isa.ALU_OPS})
_SIGS["ADC"] = (("reg", "reg"), isa.I_ADC)   # 带进位加减：独立编码段 0xA0/0xA8
_SIGS["SBB"] = (("reg", "reg"), isa.I_SBB)
_SIGS.update({name: (("reg",), lambda r, _n=name: isa.I_UN(_n, r))
              for name in isa.UN_OPS})
_SIGS.update({name: (("reg",), lambda r, _n=name: isa.I_UN2(_n, r))
              for name in isa.UN2_OPS})
_SIGS.update({name: (("target",), lambda t, _n=name: isa.I_JMP(_n, t))
              for name in isa.JUMPS})
_SIGS.update({name: (("rtarget",), lambda off, _n=name: isa.I_JR(_n, off))
              for name in isa.JR_OPS})
_SIGS["CALL"] = (("target",), isa.I_CALL)
_SIGS["CALLR"] = (("rtarget",), isa.I_CALLR)   # 相对调用：写目标标号，偏移由汇编器算（同 JR）
_SIGS["LDR"] = (("reg", "raddr"), isa.I_LDR)   # 相对取数：写 [目标标号]，偏移由汇编器算
_SIGS["ADR"] = (("reg", "atarget"), isa.I_ADR)  # 相对取址：写裸目标标号，偏移由汇编器算
_SIGS["RET"] = ((), isa.I_RET)
_SIGS["PUSH"] = (("reg",), isa.I_PUSH)
_SIGS["POP"] = (("reg",), isa.I_POP)
_SIGS["LDX"] = (("reg", "reg"), isa.I_LDX)
_SIGS["STX"] = (("reg", "reg"), isa.I_STX)
_SIGS["HALT"] = ((), isa.I_HALT)

_LABEL_RE = re.compile(r"^([A-Za-z_]\w*)\s*:\s*(.*)$")
_IDENT_RE = re.compile(r"[A-Za-z_]\w*")


class _ModuleSink:
    """模块态记账员：绝对引用的欠账（ref）与搬家说明（reloc）。

    只在三个绝对分支的顶层调用里使用；相对分支解析符号值的递归调用
    不带 sink——相对字节不记账（位置无关，链接器永不修）。
    """

    def __init__(self):
        self.refs, self.relocs = [], []

    def ref(self, at, sym):
        self.refs.append(Ref(at, sym))

    def reloc(self, at):
        self.relocs.append(at)


# ---------- 解析 ----------

def _parse(source):
    """源文本 → 语句列表（剥注释、提标号、拆助记符与操作数）。"""
    stmts = []
    for no, raw in enumerate(source.splitlines(), 1):
        text = raw.split(";", 1)[0].strip()
        if not text:
            continue
        label = None
        m = _LABEL_RE.match(text)
        if m:
            label, text = m.group(1), m.group(2).strip()
        if not text:
            stmts.append(_Stmt(no, label, None, []))
            continue
        parts = text.split(None, 1)
        mnemonic = parts[0].upper()
        ops = [o.strip() for o in parts[1].split(",")] if len(parts) > 1 else []
        stmts.append(_Stmt(no, label, mnemonic, ops))
    return stmts


def _num(no, tok):
    try:
        return int(tok, 0)                     # 自动识别 0x / 0b / 十进制
    except ValueError:
        raise AsmError(f"第 {no} 行：非法数字 {tok!r}") from None


def _reg(no, tok):
    m = re.fullmatch(r"[Rr]([0-7])", tok)
    if not m:
        raise AsmError(f"第 {no} 行：非法寄存器 {tok!r}（应为 R0~R7）")
    return int(m.group(1))


def _db_bytes(no, item):
    """.db 的单项：带引号按字符串展开，否则按数字。"""
    if len(item) >= 2 and item[0] == '"' and item[-1] == '"':
        return [ord(c) & 0xFF for c in item[1:-1]]
    return [_num(no, item) & 0xFF]


# ---------- 第一遍：定位（建符号表） ----------

def _pass1(stmts, module_mode=False):
    symbols = {}
    lc = 0
    for st in stmts:
        if st.label is not None:
            if st.label in symbols:
                raise AsmError(f"第 {st.no} 行：标号 {st.label!r} 重复定义")
            symbols[st.label] = lc             # 标号 = 此刻的 LC，本身占 0 字节
        if st.mnemonic is None:
            continue
        if st.mnemonic == ".ORG":
            if module_mode:
                # 模块态没有绝对地址（基址链接时才定），.org 语义悬空——
                # 静默按"模块内偏移"解释会与拼接版分叉，故在翻译第一步
                # 拒绝（行号此刻还活着）。段化站（COFF）会给它新身份。
                raise AsmError(f"第 {st.no} 行：模块态不支持 .org——地址由"
                               f"链接器布局决定，顺序布局 + 标号可表达"
                               f"同样的结构（如 'code…\\nmsg: .db 7'）")
            if len(st.ops) != 1:
                raise AsmError(f"第 {st.no} 行：.org 恰需一个地址")
            addr = _num(st.no, st.ops[0])
            if addr < lc:
                raise AsmError(f"第 {st.no} 行：.org 只许前进（{addr} < {lc}）")
            lc = addr
        elif st.mnemonic == ".DB":
            for item in st.ops:
                lc += len(_db_bytes(st.no, item))
        elif st.mnemonic in _SIGS:
            kinds = _SIGS[st.mnemonic][0]
            if len(st.ops) != len(kinds):
                raise AsmError(f"第 {st.no} 行：{st.mnemonic} 恰需 "
                               f"{len(kinds)} 个操作数，得到 {len(st.ops)} 个")
            lc += 2                            # 统一双字节：步长恒为 2
        else:
            raise AsmError(f"第 {st.no} 行：未知助记符 {st.mnemonic!r}")
    return symbols


# ---------- 第二遍：生成（查表编码） ----------

def _operand(no, kind, tok, symbols, here=0, sink=None):
    if kind == "reg":
        return _reg(no, tok)
    if kind == "imm":
        if not tok.startswith("#"):
            raise AsmError(f"第 {no} 行：立即数需要 # 前缀（如 #5），得到 {tok!r}")
        inner = tok[1:].strip()
        if _IDENT_RE.fullmatch(inner):         # #标号：取标号地址作立即数（绝对引用）
            if inner not in symbols:
                if sink is None:
                    raise AsmError(f"第 {no} 行：未定义标号 {inner!r}")
                sink.ref(here + 1, inner)      # 外部符号：占位 0，链接期修
                return 0
            if sink is not None:
                sink.reloc(here + 1)           # 本模块符号：装偏移，链接期 +基址
            return symbols[inner]
        return _num(no, inner)
    if kind == "addr":
        if not (tok.startswith("[") and tok.endswith("]")):
            raise AsmError(f"第 {no} 行：地址需要方括号（如 [0x80]），得到 {tok!r}")
        inner = tok[1:-1].strip()
        if _IDENT_RE.fullmatch(inner):         # [标号] 也允许（绝对引用）
            if inner not in symbols:
                if sink is None:
                    raise AsmError(f"第 {no} 行：未定义标号 {inner!r}")
                sink.ref(here + 1, inner)
                return 0
            if sink is not None:
                sink.reloc(here + 1)
            return symbols[inner]
        return _num(no, inner)
    if kind == "rtarget":                      # JR 族：写目标，偏移由汇编器算
        if sink is not None and _IDENT_RE.fullmatch(tok) and tok not in symbols:
            raise AsmError(f"第 {no} 行：相对跳转不支持跨模块（标号 {tok!r} "
                           f"未在本模块定义）——跨模块请用绝对 JMP（链接器可修）")
        target = _operand(no, "target", tok, symbols)   # 递归不带 sink：相对字节不记账
        off = target - (here + 2)              # 从下一条指令量起（6502 同款）
        if not -128 <= off <= 127:
            raise AsmError(f"第 {no} 行：相对跳转偏移 {off:+d} 超出 ±127"
                           f"（目标 {target:#04x}）——远跳请用绝对 JMP")
        return off
    if kind == "raddr":                        # LDR：写 [目标]，带方括号，偏移由汇编器算
        if not (tok.startswith("[") and tok.endswith("]")):
            raise AsmError(f"第 {no} 行：相对取数需要方括号（如 [msg]），得到 {tok!r}")
        inner = tok[1:-1].strip()
        if sink is not None and _IDENT_RE.fullmatch(inner) and inner not in symbols:
            raise AsmError(f"第 {no} 行：相对取数不支持跨模块（标号 {inner!r} "
                           f"未在本模块定义）——跨模块请用 LDI #标号 + LDX")
        target = _operand(no, "target", inner, symbols)
        off = target - (here + 2)
        if not -128 <= off <= 127:
            raise AsmError(f"第 {no} 行：相对取数偏移 {off:+d} 超出 ±127"
                           f"（目标 {target:#04x}）——远取请用 LDI #标号 + LDX")
        return off
    if kind == "atarget":                      # ADR：写裸目标标号，偏移由汇编器算
        if sink is not None and _IDENT_RE.fullmatch(tok) and tok not in symbols:
            raise AsmError(f"第 {no} 行：相对取址不支持跨模块（标号 {tok!r} "
                           f"未在本模块定义）——跨模块请用 LDI #标号")
        target = _operand(no, "target", tok, symbols)
        off = target - (here + 2)
        if not -128 <= off <= 127:
            raise AsmError(f"第 {no} 行：相对取址偏移 {off:+d} 超出 ±127"
                           f"（目标 {target:#04x}）——远址请用 LDI #标号")
        return off
    # kind == "target"（绝对跳转/调用目标）
    if _IDENT_RE.fullmatch(tok):
        if tok not in symbols:
            if sink is None:
                raise AsmError(f"第 {no} 行：未定义标号 {tok!r}")
            sink.ref(here + 1, tok)
            return 0
        if sink is not None:
            sink.reloc(here + 1)
        return symbols[tok]
    return _num(no, tok)


def _pass2(stmts, symbols, sink=None, module_mode=False):
    out = []
    for st in stmts:
        if st.mnemonic is None:
            continue
        if st.mnemonic == ".ORG":
            if module_mode:
                raise AsmError(f"第 {st.no} 行：模块态不支持 .org——地址由"
                               f"链接器布局决定，顺序布局 + 标号可表达"
                               f"同样的结构（如 'code…\\nmsg: .db 7'）")
            addr = _num(st.no, st.ops[0])
            out.extend([0] * (addr - len(out)))     # 前进补零
            continue
        if st.mnemonic == ".DB":
            for item in st.ops:
                out.extend(_db_bytes(st.no, item))
            continue
        kinds, enc = _SIGS[st.mnemonic]
        args = [_operand(st.no, k, t, symbols, len(out), sink)  # len(out) 即当前地址
                for k, t in zip(kinds, st.ops)]
        out.extend(enc(*args))
    return out


def assemble(source):
    """严格态：汇编源文本 → 机器码字节列表（映像从地址 0 起）。"""
    stmts = _parse(source)
    return _pass2(stmts, _pass1(stmts))


def assemble_module(source, name="main"):
    """模块态：汇编源文本 → ObjModule（不假设基址 0）。

    code 里的字节全是模块内偏移语义（占位 0 或模块内标号偏移），
    链接器 link() 负责三步（布局/解析/回填）把它们装配成绝对映像。
    **模块态不支持 .org**（汇编期带行号拒绝）：.org 对绝对地址下令，
    而模块态没有绝对地址（基址链接时才定）——静默按"模块内偏移"
    解释会与拼接版语义分叉，故在翻译第一步拦截；顺序布局 + 标号
    可表达同样的结构（"数据与代码分开住"留待 COFF 段化站给 .org
    一个语义完整的新身份）。
    """
    stmts = _parse(source)
    symbols = _pass1(stmts, module_mode=True)
    sink = _ModuleSink()
    code = _pass2(stmts, symbols, sink, module_mode=True)
    return ObjModule(name, code, symbols, sink.refs, sink.relocs)


def assemble_file(path):
    with open(path, encoding="utf-8") as f:
        return assemble(f.read())


if __name__ == "__main__":
    # CLI：python -m ASM.asm 源文件.asm [--run] [--om 输出.om]
    #   默认：严格态汇编并打印机器码 + 反汇编（只翻译，不执行）
    #   --run：翻译后直接上机执行（带指令跟踪），打印最终状态
    #   --om：模块态汇编并落盘目标模块（"分发"动作——dec_io 从文本库
    #         变字节库；与 --run 互斥：含外部引用的模块要先链接才能跑）
    import sys

    from CPU.isa import disasm

    run = "--run" in sys.argv
    om_out = None
    if "--om" in sys.argv:
        i = sys.argv.index("--om")
        if i + 1 >= len(sys.argv):
            print("--om 需要跟一个输出路径（如 dec_io.om）")
            sys.exit(2)
        om_out = sys.argv[i + 1]
        if run:
            print("--run 与 --om 互斥：目标模块先链接（ASM.link）再上机")
            sys.exit(2)
    args = [a for a in sys.argv[1:] if not a.startswith("--")
            and a != om_out]
    if len(args) != 1:
        print("用法：python -m ASM.asm 源文件.asm [--run] [--om 输出.om]")
        sys.exit(2)

    if om_out:
        from pathlib import Path

        from . import objfmt

        with open(args[0], encoding="utf-8") as f:
            mod = assemble_module(f.read(), name=Path(om_out).stem)
        objfmt.save(mod, om_out)
        print(f"{args[0]} → {om_out}：{len(mod.code)} 字节，"
              f"符号 {len(mod.symbols)}，外部引用 {len(mod.refs)}，"
              f"重定位点 {len(mod.relocs)}")
        sys.exit(0)

    code = assemble_file(args[0])

    if run:
        from CPU.cpu import CPU

        cpu = CPU(code)
        n, halted = cpu.run(trace=True)
        print(f"\n执行 {n} 条指令，停机={halted}")
        print(f"寄存器：{[cpu.rf.read(i) for i in range(8)]}")
        print(f"标志：  {cpu.flags()}")
        sys.exit(0)

    print(" 地址   机器码     反汇编")
    for i in range(0, len(code) - 1, 2):
        op, arg = code[i], code[i + 1]
        try:
            text = disasm(op, arg)
        except ValueError:
            text = "（数据/非法）"
        print(f"{i:#06x}:  {op:02X} {arg:02X}     {text}")
