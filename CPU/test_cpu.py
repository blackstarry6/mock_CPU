"""CPU 整机测试：ISA 编解码 → 单指令 → 分支 → 循环程序差分。

期望值全部由 Python 原生计算生成，延续项目的差分测试风格。
先行小站（link.py 前置）：JR/CALLR/LDR/ADR 四族的程序文本经
assemble() 生成——偏移交给汇编器、不再手拼（相对寻址站三连翻车
的解药）；边界/回绕用例保留手拼字节，即各组的纯字节哨兵。
运行（项目根目录）：python -m CPU.test_cpu
"""
import ast
import math
import sys
from pathlib import Path

from . import isa, control
from .cpu import CPU
from ASM.asm import assemble    # 先行小站：程序文本 → 字节，偏移由汇编器算

TOTAL = 0
FAILS = 0
SP_EMPTY = 0xFC     # 空栈哨兵（端口/栈分家：I/O 阁楼 0xFC~0xFF 避栈）


def check(name, got, want):
    global TOTAL, FAILS
    TOTAL += 1
    if got != want:
        FAILS += 1
        print(f"FAIL [{name}] got {got}, want {want}")


def run_prog(prog, max_instr=10000):
    cpu = CPU(prog)
    n, halted = cpu.run(max_instr)
    return cpu, n, halted


# ---------- 架构护栏：跨包 import 边冻结 ----------

PACKAGES = ("ALU", "COMB", "SEQ", "MEM", "CPU", "ASM")
EXPECTED_EDGES = {"COMB→ALU", "SEQ→ALU", "SEQ→COMB",
                  "CPU→ALU", "CPU→SEQ", "CPU→MEM", "ASM→CPU", "CPU→ASM"}


def _cross_package_edges():
    """扫描六个包的实际 import，收集跨包依赖边（集合）。

    护栏的由来：README 曾写"跨包 import 仅 6 条"，ASM 加入带来第 7 条
    （ASM→CPU）后没人更新——自称精确的定量断言被岁月悄悄证伪。与其
    口头承诺"耦合面收窄"，不如让测试盯住：新增一条边必须同时改这里
    和 README，耦合的扩张从"悄悄发生"变成"显式决定"。
    第 8 条（CPU→ASM）系先行小站所立：test_cpu 用 assemble() 生成程序
    字节（偏移不再手拼）——测试码的"源码生成器"边。内核文件（isa/
    control/cpu）依赖方向不变，CPU↔ASM 在包级成对偶、两头皆在测试侧。
    只认 from X[.Y] import 形式（项目无裸 import 包）；相对导入（from .）
    是包内依赖；根目录示例脚本是驱动层、不在分层体系内，均不计。
    """
    root = Path(__file__).resolve().parent.parent
    edges = set()
    for pkg in PACKAGES:
        for py in (root / pkg).glob("*.py"):
            for node in ast.walk(ast.parse(py.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom) and node.module:
                    head = node.module.split(".")[0]
                    if head in PACKAGES and head != pkg:
                        edges.add(f"{pkg}→{head}")
    return edges


# ---------- ① ISA：全量编解码往返 ----------

def test_isa():
    for r in range(8):
        check(f"LDI R{r}", isa.decode(*isa.I_LDI(r, 0x5A)), ("LDI", r, 0x5A))
        check(f"MOV R{r}", isa.decode(*isa.I_MOV(r, 3)), ("MOV", r, 3))
        check(f"LD R{r}", isa.decode(*isa.I_LD(r, 0x20)), ("LD", r, 0x20))
        check(f"ST R{r}", isa.decode(*isa.I_ST(r, 0x30)), ("ST", r, 0x30))
        for name in isa.ALU_OPS:
            check(f"{name} R{r}", isa.decode(*isa.I_ALU(name, r, 7)), (name, r, 7))
        for name in isa.UN_OPS:
            check(f"{name} R{r}", isa.decode(*isa.I_UN(name, r)), (name, r, None))
        for name in isa.UN2_OPS:
            check(f"{name} R{r}", isa.decode(*isa.I_UN2(name, r)), (name, r, None))
    for name in isa.JUMPS:
        check(f"{name}", isa.decode(*isa.I_JMP(name, 0x42)), (name, None, 0x42))
    for name in isa.JR_OPS:
        check(f"{name}", isa.decode(*isa.I_JR(name, -6)), (name, None, 0xFA))
    check("CALL", isa.decode(*isa.I_CALL(0x42)), ("CALL", None, 0x42))
    check("RET", isa.decode(*isa.I_RET()), ("RET", None, None))
    for r in range(8):
        check(f"PUSH R{r}", isa.decode(*isa.I_PUSH(r)), ("PUSH", r, None))
        check(f"POP R{r}", isa.decode(*isa.I_POP(r)), ("POP", r, None))
    for r in range(8):
        check(f"LDX R{r}", isa.decode(*isa.I_LDX(r, 3)), ("LDX", r, 3))
        check(f"STX R{r}", isa.decode(*isa.I_STX(r, 3)), ("STX", r, 3))
    for r in range(8):
        check(f"ADC R{r}", isa.decode(*isa.I_ADC(r, 7)), ("ADC", r, 7))
        check(f"SBB R{r}", isa.decode(*isa.I_SBB(r, 7)), ("SBB", r, 7))
    for r in range(8):
        check(f"LDX 指针R{r}", isa.decode(*isa.I_LDX(2, r)), ("LDX", 2, r))
        check(f"STX 指针R{r}", isa.decode(*isa.I_STX(2, r)), ("STX", 2, r))
    check("HALT", isa.decode(*isa.I_HALT()), ("HALT", None, None))
    check("操作码表与控制表对齐", set(isa.MNEMONICS) == set(control.MICROCODE), True)
    check("跨包 import 边冻结（恰 8 条）", _cross_package_edges(), EXPECTED_EDGES)
    try:
        isa.decode(0xFE, 0)
        ok = False
    except ValueError:
        ok = True
    check("非法操作码抛异常", ok, True)


# ---------- ② 单指令基本行为 ----------

def test_single():
    cpu, _, h = run_prog(isa.I_LDI(3, 0x7F) + isa.I_HALT())
    check("LDI 装载", cpu.rf.read(3), 0x7F)
    check("正常停机", h, True)
    check("SP 初始 0xFC（端口/栈分家）", CPU().sp.value, SP_EMPTY)

    cpu, _, _ = run_prog(isa.I_LDI(0, 9) + isa.I_MOV(5, 0) + isa.I_HALT())
    check("MOV 传送", cpu.rf.read(5), 9)

    cpu, _, _ = run_prog(isa.I_LDI(2, 0x66) + isa.I_ST(2, 0x80)
                         + isa.I_LD(4, 0x80) + isa.I_HALT())
    check("ST→LD 往返", cpu.rf.read(4), 0x66)
    check("内存内容", cpu.ram.read(0x80), 0x66)

    # ADD 回绕：1+255=256 → 0，Z=1 C=1
    cpu, _, _ = run_prog(isa.I_LDI(0, 1) + isa.I_LDI(1, 255)
                         + isa.I_ALU("ADD", 0, 1) + isa.I_HALT())
    check("ADD 回绕", cpu.rf.read(0), 0)
    check("ADD 后 Z=1", cpu.flags()["Z"], 1)
    check("ADD 后 C=1", cpu.flags()["C"], 1)

    # SUB 借位：3-5 → 254，C=0（有借位）
    cpu, _, _ = run_prog(isa.I_LDI(0, 3) + isa.I_LDI(1, 5)
                         + isa.I_ALU("SUB", 0, 1) + isa.I_HALT())
    check("SUB 借位", cpu.rf.read(0), (3 - 5) & 0xFF)
    check("SUB 后 C=0", cpu.flags()["C"], 0)

    # CMP：只更新标志，不动寄存器；标志跨非标志指令保持
    cpu, _, _ = run_prog(isa.I_LDI(0, 7) + isa.I_LDI(1, 7)
                         + isa.I_ALU("CMP", 0, 1) + isa.I_LDI(2, 5) + isa.I_HALT())
    check("CMP 不写回", cpu.rf.read(0), 7)
    check("CMP 相等 Z=1", cpu.flags()["Z"], 1)
    check("标志跨 LDI 保持", cpu.flags()["Z"], 1)

    # 单目组合：SHL+INC+DEC
    cpu, _, _ = run_prog(isa.I_LDI(0, 0x0F) + isa.I_UN("SHL", 0)
                         + isa.I_UN("INC", 0) + isa.I_UN("DEC", 0) + isa.I_HALT())
    check("SHL/INC/DEC 组合", cpu.rf.read(0), 0x1E)

    cpu, _, _ = run_prog(isa.I_LDI(0, 3) + isa.I_UN("SHR", 0) + isa.I_HALT())
    check("SHR", cpu.rf.read(0), 1)

    # MUL：200×100=20000，低字节 0x20，C=1（积超 8 位）
    cpu, _, _ = run_prog(isa.I_LDI(0, 200) + isa.I_LDI(1, 100)
                         + isa.I_ALU("MUL", 0, 1) + isa.I_HALT())
    check("MUL 低字节", cpu.rf.read(0), 20000 & 0xFF)
    check("MUL 后 C=1", cpu.flags()["C"], 1)

    # PC 顺序推进：3 条指令后停在 6
    cpu, _, _ = run_prog(isa.I_LDI(0, 1) + isa.I_LDI(1, 2)
                         + isa.I_ALU("ADD", 0, 1) + isa.I_HALT())
    check("PC 顺序推进", cpu.state()["pc"], 6)
    check("指令计数", cpu.state()["instrs"], 3)


# ---------- ③ 分支：条件真假各走一遍 ----------

def _branch_case(setup, jump_name, taken):
    """构造：setup → 条件跳转 → 毒药 LDI R1 → HALT；taken 时 R1 应为 0。"""
    prog = (setup
            + isa.I_JMP(jump_name, 0x08)   # 0x04 起（setup 占 2~4 字节）
            + isa.I_LDI(1, 0xEE)           # 毒药：仅落空时执行
            + isa.I_HALT())
    return run_prog(prog)


def test_branches():
    # Z 标志：7-7 → Z=1 → JZ 跳、JNZ 落空
    setup = isa.I_LDI(0, 7) + isa.I_ALU("CMP", 0, 0)      # 占 0x00-0x03
    cpu, _, h = _branch_case(setup, "JZ", True)
    check("JZ 跳过毒药", cpu.rf.read(1), 0)
    check("JZ 停机", h, True)
    cpu, _, _ = _branch_case(setup, "JNZ", False)
    check("JNZ 落空执行毒药", cpu.rf.read(1), 0xEE)

    # C 标志：3-5 有借位 C=0 → JNC 跳、JC 落空（毒药用 R7，避开操作数 R1）
    setup = isa.I_LDI(0, 3) + isa.I_LDI(1, 5) + isa.I_ALU("CMP", 0, 1)  # 0x00-0x05
    prog = (setup + isa.I_JMP("JNC", 0x0A) + isa.I_LDI(7, 0xEE) + isa.I_HALT())
    cpu, _, h = run_prog(prog)
    check("JNC 跳过毒药", cpu.rf.read(7), 0)
    check("JNC 停机", h, True)
    prog = (setup + isa.I_JMP("JC", 0x0A) + isa.I_LDI(7, 0xEE) + isa.I_HALT())
    cpu, _, _ = run_prog(prog)
    check("JC 落空执行毒药", cpu.rf.read(7), 0xEE)

    # N 标志：0x80+1=0x81 → N=1 → JN 跳
    setup = isa.I_LDI(0, 0x80) + isa.I_UN("INC", 0)       # 0x00-0x03
    cpu, _, _ = _branch_case(setup, "JN", True)
    check("JN 跳过毒药", cpu.rf.read(1), 0)

    # V 标志：0x7F+1 正溢出 → V=1 → JV 跳（毒药用 R7）
    setup = isa.I_LDI(0, 0x7F) + isa.I_LDI(1, 1) + isa.I_ALU("ADD", 0, 1)  # 0x00-0x05
    prog = (setup + isa.I_JMP("JV", 0x0A) + isa.I_LDI(7, 0xEE) + isa.I_HALT())
    cpu, _, h = run_prog(prog)
    check("JV 跳过毒药", cpu.rf.read(7), 0)
    check("JV 停机", h, True)

    # JMP 无条件：向前跳
    cpu, _, _ = run_prog(isa.I_JMP("JMP", 0x06) + isa.I_LDI(1, 0xEE)
                         + isa.I_HALT())
    check("JMP 无条件跳", cpu.rf.read(1), 0)


# ---------- ④ 循环程序差分（期望值由 Python 计算） ----------

def test_loop_sum():
    """1+2+...+n，n=1..12。"""
    for n in range(1, 13):
        prog = (isa.I_LDI(0, n) + isa.I_LDI(1, 0)
                + isa.I_ALU("ADD", 1, 0)      # 0x04
                + isa.I_UN("DEC", 0)
                + isa.I_JMP("JNZ", 0x04)
                + isa.I_HALT())
        cpu, _, h = run_prog(prog)
        check(f"累加 1..{n}", cpu.rf.read(1), (n * (n + 1) // 2) & 0xFF)
        check(f"累加 1..{n} 停机", h, True)


def test_loop_mul():
    """R2 = R0 × R1（循环加法），与 Python 差分。"""
    for a, b in [(7, 6), (13, 11), (0, 9), (3, 0), (16, 16), (200, 100)]:
        prog = (isa.I_LDI(0, a) + isa.I_LDI(1, b) + isa.I_LDI(2, 0)
                + isa.I_ALU("ADD", 2, 1)      # 0x06
                + isa.I_UN("DEC", 0)
                + isa.I_JMP("JNZ", 0x06)
                + isa.I_HALT())
        cpu, _, h = run_prog(prog)
        check(f"{a}×{b} 循环乘法", cpu.rf.read(2), (a * b) & 0xFF)
        check(f"{a}×{b} 停机", h, True)


def test_fibonacci():
    """迭代斐波那契 k=1..13，结果 mod 256。"""
    for k in range(1, 14):
        prog = (isa.I_LDI(0, k) + isa.I_LDI(1, 0) + isa.I_LDI(2, 1)
                + isa.I_MOV(3, 1)             # 0x06: t = a
                + isa.I_MOV(1, 2)             # 0x08: a = b
                + isa.I_ALU("ADD", 2, 3)      # 0x0A: b += t
                + isa.I_UN("DEC", 0)
                + isa.I_JMP("JNZ", 0x06)
                + isa.I_HALT())
        cpu, _, h = run_prog(prog)
        a, b = 0, 1
        for _ in range(k):
            a, b = b, (a + b) & 0xFF
        check(f"fib({k})", cpu.rf.read(1), a)
        check(f"fib({k}) 停机", h, True)


# ---------- ⑤ 子程序：CALL/RET 与硬件栈 ----------

def test_subroutines():
    """调用/返回、多处调用、嵌套、递归；SP 必须全程归位。"""
    # 基本：调用 → 执行 → 返回到 CALL 的下一条
    prog = (isa.I_LDI(0, 7) +
            isa.I_CALL(0x08) +              # 0x02
            isa.I_LDI(1, 1) +               # 0x04：返回后应执行（返回点正确的证据）
            isa.I_HALT() +                  # 0x06
            isa.I_LDI(2, 9) + isa.I_RET())  # 0x08: 子程序
    cpu, _, h = run_prog(prog)
    check("调用·子程序执行", cpu.rf.read(2), 9)
    check("调用·返回点正确", cpu.rf.read(1), 1)
    check("调用·SP 归位", cpu.sp.value, SP_EMPTY)

    # 同一子程序被两处调用：各自返回各自的现场
    prog = (isa.I_CALL(0x0A) +              # 0x00 → 回 0x02
            isa.I_CALL(0x0A) +              # 0x02 → 回 0x04
            isa.I_HALT() +                  # 0x04
            [0, 0, 0, 0] +                  # 0x06-0x09 填充
            isa.I_UN("INC", 4) + isa.I_RET())   # 0x0A: 子程序
    cpu, _, h = run_prog(prog)
    check("两处调用·各回各家", (cpu.rf.read(4), cpu.sp.value, h), (2, SP_EMPTY, True))

    # 嵌套 A→B→C：三层返回地址同时入栈，LIFO 逐层解开
    prog = (isa.I_LDI(1, 1) + isa.I_LDI(2, 2) + isa.I_LDI(3, 3) +
            isa.I_CALL(0x0E) +              # 0x06: A 调 B
            isa.I_ST(1, 0x92) +             # 0x08: B 返回后执行（A 还活着）
            isa.I_HALT() +                  # 0x0A
            [0, 0] +                        # 0x0C-0D 填充
            isa.I_CALL(0x14) +              # 0x0E: B 调 C
            isa.I_ST(2, 0x91) +             # 0x10: C 返回后执行（B 还活着）
            isa.I_RET() +                   # 0x12
            isa.I_ST(3, 0x90) + isa.I_RET())   # 0x14: C
    cpu, _, h = run_prog(prog)
    check("嵌套·C 执行", cpu.ram.read(0x90), 3)
    check("嵌套·B 在 C 返回后继续", cpu.ram.read(0x91), 2)
    check("嵌套·A 在 B 返回后继续", cpu.ram.read(0x92), 1)
    check("嵌套·SP 归位", cpu.sp.value, SP_EMPTY)

    # 递归求和 sum(1..n)：下降前先累加（R1 += R0），无需调用后局部变量
    for n, want in [(1, 1), (5, 15), (10, 55), (50, 1275 & 0xFF)]:
        prog = (isa.I_LDI(0, n) + isa.I_LDI(1, 0) + isa.I_LDI(5, 0) +
                isa.I_CALL(0x0A) +          # 0x06
                isa.I_HALT() +              # 0x08
                isa.I_ALU("CMP", 0, 5) +    # 0x0A: 子程序 sum：n==0？
                isa.I_JMP("JZ", 0x14) +     # 0x0C → 直达 RET
                isa.I_ALU("ADD", 1, 0) +    # 0x0E: R1 += n
                isa.I_UN("DEC", 0) +        # 0x10
                isa.I_CALL(0x0A) +          # 0x12: 递归
                isa.I_RET())                # 0x14
        cpu, _, h = run_prog(prog)
        check(f"递归 sum({n})", (cpu.rf.read(1), cpu.sp.value, h), (want, SP_EMPTY, True))


# ---------- ⑥ PUSH/POP：栈上保存/恢复现场，fib 验收 ----------

def test_push_pop():
    """往返与 LIFO、跨调用保存现场、定义直译版阶乘、两次递归的 fib。"""
    # 往返 + LIFO：后进先出
    prog = (isa.I_LDI(0, 0x5A) +
            isa.I_PUSH(0) +                # 压 0x5A
            isa.I_LDI(0, 0) +
            isa.I_PUSH(0) +                # 压 0
            isa.I_POP(1) +                 # 先弹出的是后进的 0
            isa.I_POP(2) +                 # 再弹出先进的 0x5A
            isa.I_HALT())
    cpu, _, h = run_prog(prog)
    check("LIFO·后进先出", cpu.rf.read(1), 0)
    check("LIFO·先进后出", cpu.rf.read(2), 0x5A)
    check("LIFO·SP 归位", cpu.sp.value, SP_EMPTY)

    # 跨调用保存现场：子程序内部毁掉 R0，靠 PUSH/POP 完璧归赵
    prog = (isa.I_LDI(0, 77) +
            isa.I_CALL(0x06) +             # 0x02
            isa.I_HALT() +                 # 0x04
            isa.I_PUSH(0) +                # 0x06: keep 子程序
            isa.I_LDI(0, 0) + isa.I_UN("INC", 0) +   # 随意毁 R0
            isa.I_POP(0) + isa.I_RET())
    cpu, _, h = run_prog(prog)
    check("跨调用·R0 恢复", (cpu.rf.read(0), cpu.sp.value, h), (77, SP_EMPTY, True))

    # 定义直译版阶乘：乘法在递归之后（无 PUSH/POP 时算出 0 的那个版本）
    for n in range(8):
        prog = (isa.I_LDI(5, 0) + isa.I_LDI(0, n) + isa.I_LDI(1, 1) +
                isa.I_CALL(0x0A) +          # 0x06
                isa.I_HALT() +              # 0x08
                isa.I_ALU("CMP", 0, 5) +    # 0x0A: fact
                isa.I_JMP("JZ", 0x18) +
                isa.I_PUSH(0) +             # ★ 存本层 n
                isa.I_UN("DEC", 0) +
                isa.I_CALL(0x0A) +
                isa.I_POP(0) +              # ★ 取回本层 n
                isa.I_ALU("MUL", 1, 0) +
                isa.I_RET())                # 0x18
        cpu, _, h = run_prog(prog)
        check(f"阶乘 {n}!", (cpu.rf.read(1), cpu.sp.value, h),
              (math.factorial(n) & 0xFF, SP_EMPTY, True))

    # fib 验收：两次递归调用，n 与第一次结果都要活过第二次调用
    for n, want in [(0, 0), (1, 1), (2, 1), (3, 2), (4, 3), (5, 5), (7, 13), (10, 55)]:
        prog = (isa.I_LDI(5, 0) + isa.I_LDI(6, 1) + isa.I_LDI(0, n) +
                isa.I_CALL(0x0A) +          # 0x06
                isa.I_HALT() +              # 0x08
                isa.I_ALU("CMP", 0, 5) +    # 0x0A: fib：n==0？
                isa.I_JMP("JZ", 0x28) +     # → zero
                isa.I_ALU("CMP", 0, 6) +    # n==1？
                isa.I_JMP("JZ", 0x2C) +     # → one
                isa.I_PUSH(0) +             # ★ 存 n
                isa.I_UN("DEC", 0) +
                isa.I_CALL(0x0A) +          # R1 = fib(n-1)
                isa.I_POP(0) +              # 取回 n
                isa.I_PUSH(1) +             # ★ 存第一次结果
                isa.I_UN("DEC", 0) + isa.I_UN("DEC", 0) +
                isa.I_CALL(0x0A) +          # R1 = fib(n-2)
                isa.I_POP(2) +              # 取回第一次结果
                isa.I_ALU("ADD", 1, 2) +    # R1 = 两者之和
                isa.I_RET() +               # 0x26
                isa.I_LDI(1, 0) + isa.I_RET() +   # 0x28: zero
                isa.I_LDI(1, 1) + isa.I_RET())    # 0x2C: one
        cpu, _, h = run_prog(prog)
        check(f"fib({n})", (cpu.rf.read(1), cpu.sp.value, h), (want, SP_EMPTY, True))


# ---------- ⑦ 寄存器间接寻址 LDX/STX ----------

def test_indirect():
    """单次读写、指针步进、双指针拷贝、与自修改版的逐字节差分。"""
    # 单次读写：R3 当指针
    prog = (isa.I_LDI(3, 0x80) +
            isa.I_LDI(0, 0x5A) +
            isa.I_STX(0, 3) +               # mem[R3] ← R0
            isa.I_LDI(1, 0) +
            isa.I_LDX(1, 3) +               # R1 ← mem[R3]
            isa.I_HALT())
    cpu, _, h = run_prog(prog)
    check("间接·写入", cpu.ram.read(0x80), 0x5A)
    check("间接·读回", (cpu.rf.read(1), h), (0x5A, True))

    # 指针步进填表：0xC0..0xC3 各填 0x77（INC 指针即可，无补丁）
    prog = (isa.I_LDI(3, 0xC0) +            # 0x00: 指针
            isa.I_LDI(4, 4) +               # 0x02: 计数
            isa.I_LDI(0, 0x77) +            # 0x04: 值
            isa.I_STX(0, 3) +               # 0x06: 循环头
            isa.I_UN("INC", 3) +            # 0x08: 指针+1——普通数据操作
            isa.I_UN("DEC", 4) +            # 0x0A
            isa.I_JMP("JNZ", 0x06) +        # 0x0C
            isa.I_HALT())                   # 0x0E
    cpu, _, h = run_prog(prog)
    check("步进填表", [cpu.ram.read(0xC0 + i) for i in range(4)], [0x77] * 4)

    # 双指针拷贝：16 字节 0x40 → 0x60（自修改时代 9 条/格，现在 6 条/格）
    prog = (isa.I_LDI(2, 0x40) +            # 0x00: src 指针
            isa.I_LDI(3, 0x60) +            # 0x02: dst 指针
            isa.I_LDI(4, 16) +              # 0x04: 计数
            isa.I_LDX(0, 2) +               # 0x06: R0 ← mem[R2]
            isa.I_STX(0, 3) +               # 0x08: mem[R3] ← R0
            isa.I_UN("INC", 2) +            # 0x0A
            isa.I_UN("INC", 3) +            # 0x0C
            isa.I_UN("DEC", 4) +            # 0x0E
            isa.I_JMP("JNZ", 0x06) +        # 0x10
            isa.I_HALT())                   # 0x12
    src = [(i * 37 + 11) & 0xFF for i in range(16)]
    cpu = CPU(prog)
    for i, v in enumerate(src):             # 烧入源数据
        cpu.ram.data[0x40 + i] = v
    n, h = cpu.run()
    dst = [cpu.ram.read(0x60 + i) for i in range(16)]
    check("双指针拷贝·内容", dst, src)
    check("双指针拷贝·条数", (n, h), (3 + 16 * 6, True))   # 3 设置 + 16×6

    # ★ 差分验收：自修改版填表（sixth_munch 原版核心）vs 间接版，64 格逐字节比对
    old_prog = (                        # —— 自修改版（与 sixth_munch.py 相同，原文件不动）——
        isa.I_LDI(5, 8) +               # 0x00
        isa.I_LDI(1, 0) +               # 0x02
        isa.I_LDI(6, 0xC0) +            # 0x04
        isa.I_LDI(0, 0) +               # 0x06: y 头
        isa.I_MOV(3, 0) +               # 0x08: x 头
        isa.I_ALU("XOR", 3, 1) +        # 0x0A
        isa.I_ST(3, 0xC0) +             # 0x0C ← 自修改目标
        isa.I_UN("INC", 6) +            # 0x0E
        isa.I_ST(6, 0x0D) +             # 0x10 ← 补丁
        isa.I_UN("INC", 0) +            # 0x12
        isa.I_ALU("CMP", 0, 5) +        # 0x14
        isa.I_JMP("JNZ", 0x08) +        # 0x16
        isa.I_UN("INC", 1) +            # 0x18
        isa.I_ALU("CMP", 1, 5) +        # 0x1A
        isa.I_JMP("JNZ", 0x06) +        # 0x1C
        isa.I_HALT())                   # 0x1E
    new_prog = (                        # —— 间接版：STX 一条顶 ST+补丁两条 ——
        isa.I_LDI(5, 8) +               # 0x00
        isa.I_LDI(1, 0) +               # 0x02
        isa.I_LDI(6, 0xC0) +            # 0x04
        isa.I_LDI(0, 0) +               # 0x06: y 头
        isa.I_MOV(3, 0) +               # 0x08: x 头
        isa.I_ALU("XOR", 3, 1) +        # 0x0A
        isa.I_STX(3, 6) +               # 0x0C ★ 间接存储，无补丁
        isa.I_UN("INC", 6) +            # 0x0E
        isa.I_UN("INC", 0) +            # 0x10
        isa.I_ALU("CMP", 0, 5) +        # 0x12
        isa.I_JMP("JNZ", 0x08) +        # 0x14
        isa.I_UN("INC", 1) +            # 0x16
        isa.I_ALU("CMP", 1, 5) +        # 0x18
        isa.I_JMP("JNZ", 0x06) +        # 0x1A
        isa.I_HALT())                   # 0x1C
    cpu_old, n_old, h_old = run_prog(old_prog)
    cpu_new, n_new, h_new = run_prog(new_prog)
    fb_old = [cpu_old.ram.read(0xC0 + i) for i in range(64)]
    fb_new = [cpu_new.ram.read(0xC0 + i) for i in range(64)]
    check("差分·64 格逐字节一致", fb_new, fb_old)
    check("差分·两版正常停机", (h_old, h_new), (True, True))
    check("差分·指令数（旧 547 → 新 483，每格省 1 条）", (n_old, n_new), (547, 483))


# ---------- ⑧ 带进位加减 ADC/SBB：进位跨指令接力 ----------

def test_carry():
    """微码进位来源、单字节进/借位、SUB 接线回归、标志粘性、16 位差分。"""
    # 微码层：带进位指令与普通加减只差 c_from 一个字段——表格即文档
    add, adc = control.MICROCODE["ADD"], control.MICROCODE["ADC"]
    sub, sbb = control.MICROCODE["SUB"], control.MICROCODE["SBB"]
    check("微码·ADD 与 ADC 只差 c_from", add[:6] == adc[:6], True)
    check("微码·ADC 的进位接 C 标志", adc.c_from, "FLAG")
    check("微码·SUB 与 SBB 只差 c_from", sub[:6] == sbb[:6], True)
    check("微码·SBB 的进位接 C 标志", sbb.c_from, "FLAG")
    check("微码·SUB 的 cin 接 1（补码 +1）", sub.c_from, "ONE")
    check("微码·CMP/INC/DEC 的 cin", (control.MICROCODE["CMP"].c_from,
          control.MICROCODE["INC"].c_from, control.MICROCODE["DEC"].c_from),
          ("ONE", "ZERO", "ONE"))

    # ADC 吃进上一条 ADD 的进位：255+1 → C=1，高字节 0+0+C=1
    prog = (isa.I_LDI(0, 255) + isa.I_LDI(1, 1) + isa.I_ALU("ADD", 0, 1)
            + isa.I_LDI(4, 0) + isa.I_LDI(3, 0) + isa.I_ADC(4, 3) + isa.I_HALT())
    cpu, _, h = run_prog(prog)
    check("ADC·吃进位", (cpu.rf.read(0), cpu.rf.read(4), h), (0, 1, True))
    check("ADC·0+0+1 无新进位", cpu.flags()["C"], 0)

    # ADC 在无进位时不多加：1+2 → C=0，10+20+C=30
    prog = (isa.I_LDI(0, 1) + isa.I_LDI(1, 2) + isa.I_ALU("ADD", 0, 1)
            + isa.I_LDI(4, 10) + isa.I_LDI(3, 20) + isa.I_ADC(4, 3) + isa.I_HALT())
    cpu, _, _ = run_prog(prog)
    check("ADC·无进位不多加", cpu.rf.read(4), 30)

    # SBB 借位链：0−1 → 255 C=0，高字节 0−0−借位 = 255（16 位 0−1 = 0xFFFF）
    prog = (isa.I_LDI(0, 0) + isa.I_LDI(1, 1) + isa.I_ALU("SUB", 0, 1)
            + isa.I_LDI(4, 0) + isa.I_LDI(3, 0) + isa.I_SBB(4, 3) + isa.I_HALT())
    cpu, _, _ = run_prog(prog)
    check("SBB·借位链 16 位 0−1", (cpu.rf.read(0), cpu.rf.read(4)), (255, 255))
    check("SBB·再借位 C=0", cpu.flags()["C"], 0)

    # SBB 在无借位时就是普通减法：5−3 → C=1，10−4−0=6
    prog = (isa.I_LDI(0, 5) + isa.I_LDI(1, 3) + isa.I_ALU("SUB", 0, 1)
            + isa.I_LDI(4, 10) + isa.I_LDI(3, 4) + isa.I_SBB(4, 3) + isa.I_HALT())
    cpu, _, _ = run_prog(prog)
    check("SBB·无借位即普通减", cpu.rf.read(4), 6)

    # SUB 接线回归：cin 必须恰好接 1（否则悄悄变成 a−b−1）
    for a, b in [(5, 3), (100, 55), (0, 1), (200, 100)]:
        prog = (isa.I_LDI(0, a) + isa.I_LDI(1, b) + isa.I_ALU("SUB", 0, 1) + isa.I_HALT())
        cpu, _, _ = run_prog(prog)
        check(f"SUB 回归 {a}−{b}", (cpu.rf.read(0), cpu.flags()["C"]),
              ((a - b) & 0xFF, int(a >= b)))
    cpu, _, _ = run_prog(isa.I_LDI(0, 3) + isa.I_LDI(1, 5)
                         + isa.I_ALU("CMP", 0, 1) + isa.I_HALT())
    check("CMP 回归·借位 C=0", cpu.flags()["C"], 0)
    cpu, _, _ = run_prog(isa.I_LDI(0, 0) + isa.I_UN("DEC", 0) + isa.I_HALT())
    check("DEC 回归·0−1=255", cpu.rf.read(0), 255)   # C 的行为已改"保持"，见下组
    cpu, _, _ = run_prog(isa.I_LDI(0, 255) + isa.I_UN("INC", 0) + isa.I_HALT())
    check("INC 回归·255+1=0", cpu.rf.read(0), 0)

    # 标志粘性：C 跨过不动标志的指令存活，ADC 取到的仍是旧值
    prog = (isa.I_LDI(0, 255) + isa.I_LDI(1, 1) + isa.I_ALU("ADD", 0, 1)   # C=1
            + isa.I_LDI(2, 5) + isa.I_LD(3, 0x00) + isa.I_LDI(4, 6)       # 全都不动标志
            + isa.I_ADC(2, 4) + isa.I_HALT())                             # 5+6+旧 C=12
    cpu, _, _ = run_prog(prog)
    check("标志粘性·ADC 取旧 C", cpu.rf.read(2), 12)

    # ADC 的有符号溢出：127 + 0 + C=1 = 128 → V=1（V=c6⊕C 对带进位加法同样成立）
    prog = (isa.I_LDI(0, 255) + isa.I_LDI(1, 1) + isa.I_ALU("ADD", 0, 1)   # C=1
            + isa.I_LDI(0, 127) + isa.I_LDI(1, 0) + isa.I_ADC(0, 1) + isa.I_HALT())
    cpu, _, _ = run_prog(prog)
    check("ADC 溢出 127+0+C", (cpu.rf.read(0), cpu.flags()["V"], cpu.flags()["N"]),
          (128, 1, 1))

    # 进位跨两条 ADC 接力：24 位 0x0000FF + 0x000001 = 0x010000
    prog = (isa.I_LDI(0, 0xFF) + isa.I_LDI(1, 0x01)
            + isa.I_ALU("ADD", 0, 1)                                      # 字节 0：00，C=1
            + isa.I_LDI(1, 0) + isa.I_LDI(2, 0) + isa.I_ADC(2, 1)         # 字节 1：01，C=0
            + isa.I_LDI(3, 0) + isa.I_ADC(3, 1)                           # 字节 2：00
            + isa.I_HALT())
    cpu, _, _ = run_prog(prog)
    check("24 位进位接力 0xFF+1", (cpu.rf.read(0), cpu.rf.read(2), cpu.rf.read(3)),
          (0, 1, 0))

    # ★ 16 位差分矩阵：ADD/ADC、SUB/SBB 与 Python 逐例比对
    #   布局与 fourth_multibyte(v1/v2) 相同：低字节在前，结果看 (低, 高, 进位/借位)
    CASES = [(0x01FF, 0x0002), (0x00FF, 0x0001), (0xFFFF, 0x0001), (0x0000, 0x0001),
             (0x1234, 0xCDEF), (60000, 10000), (0x8000, 0x7FFF), (0x0000, 0x0000)]
    for a, b in CASES:
        prog = (isa.I_LDI(0, a & 0xFF) + isa.I_LDI(1, b & 0xFF)
                + isa.I_ALU("ADD", 0, 1)                                  # 低字节，C=c0
                + isa.I_LDI(2, a >> 8) + isa.I_LDI(3, b >> 8)
                + isa.I_ADC(2, 3) + isa.I_HALT())                         # 高字节 +c0
        cpu, _, h = run_prog(prog)
        s = a + b
        check(f"16 位加 {a:#06x}+{b:#06x}",
              (cpu.rf.read(0), cpu.rf.read(2), cpu.flags()["C"], h),
              (s & 0xFF, (s >> 8) & 0xFF, int(s > 0xFFFF), True))
        prog = (isa.I_LDI(0, a & 0xFF) + isa.I_LDI(1, b & 0xFF)
                + isa.I_ALU("SUB", 0, 1)                                  # 低字节，C=0 即借位
                + isa.I_LDI(2, a >> 8) + isa.I_LDI(3, b >> 8)
                + isa.I_SBB(2, 3) + isa.I_HALT())                         # 高字节 −借位
        cpu, _, h = run_prog(prog)
        d = a - b
        check(f"16 位减 {a:#06x}−{b:#06x}",
              (cpu.rf.read(0), cpu.rf.read(2), 1 - cpu.flags()["C"], h),
              (d & 0xFF, (d >> 8) & 0xFF, int(a < b), True))


# ---------- ⑨ INC/DEC 保持 C/V：进位链中间可安全步进指针 ----------

def test_inc_dec_carry():
    """INC/DEC 只写 Z/N，C/V 保持（对齐 x86 INC 保全 CF / 6502 INX 不碰 C）。

    动机：指针步进（INC）与循环计数（DEC）是循环的必需品，而它们曾把
    C 顺手踩掉——多精度加法的指针循环因此写不出来（fourth_multibyte_v2
    第二幕：0xFF+1 曾算出 0x01010000）。本组锁定修复后的语义。
    """
    # 微码层：INC/DEC 的 flags 字段为 "ZN"
    check("微码·INC 只写 Z/N", control.MICROCODE["INC"].flags, "ZN")
    check("微码·DEC 只写 Z/N", control.MICROCODE["DEC"].flags, "ZN")

    # C 保持（双向）：预设 C=1 → INC 后仍 1；预设 C=0 → DEC 后仍 0
    prog = (isa.I_LDI(0, 255) + isa.I_LDI(1, 1) + isa.I_ALU("ADD", 0, 1)  # C=1
            + isa.I_LDI(2, 5) + isa.I_UN("INC", 2) + isa.I_HALT())        # 5→6
    cpu, _, _ = run_prog(prog)
    check("INC·C 保持=1", (cpu.rf.read(2), cpu.flags()["C"]), (6, 1))
    prog = (isa.I_LDI(0, 0) + isa.I_LDI(1, 1) + isa.I_ALU("SUB", 0, 1)    # C=0
            + isa.I_LDI(2, 5) + isa.I_UN("DEC", 2) + isa.I_HALT())        # 5→4
    cpu, _, _ = run_prog(prog)
    check("DEC·C 保持=0", (cpu.rf.read(2), cpu.flags()["C"]), (4, 0))

    # V 保持：预设 V=1（127+1 有符号溢出）→ INC 别的寄存器后 V 仍 1
    prog = (isa.I_LDI(0, 127) + isa.I_LDI(1, 1) + isa.I_ALU("ADD", 0, 1)  # V=1
            + isa.I_LDI(2, 5) + isa.I_UN("INC", 2) + isa.I_HALT())
    cpu, _, _ = run_prog(prog)
    check("INC·V 保持=1", cpu.flags()["V"], 1)

    # Z/N 照写：INC 1→2 时 Z=0；DEC 1→0 时 Z=1（循环语义不丢）
    prog = (isa.I_LDI(0, 1) + isa.I_UN("INC", 0) + isa.I_LDI(1, 1)
            + isa.I_UN("DEC", 1) + isa.I_HALT())
    cpu, _, _ = run_prog(prog)
    check("INC/DEC·Z 照写", (cpu.rf.read(0), cpu.rf.read(1), cpu.flags()["Z"]),
          (2, 0, 1))
    cpu, _, _ = run_prog(isa.I_LDI(0, 0x7F) + isa.I_UN("INC", 0) + isa.I_HALT())
    check("INC·N 照写", (cpu.rf.read(0), cpu.flags()["N"]), (0x80, 1))

    # ★ 新能力最小复现：进位链中间插 INC（修复前这条必挂）
    #   即 fourth_multibyte_v2 第二幕的最小化：ADD 产 C=1 → 指针步进 → ADC 接力
    prog = (isa.I_LDI(0, 255) + isa.I_LDI(1, 1) + isa.I_ALU("ADD", 0, 1)  # C=1
            + isa.I_LDI(5, 0xC0) + isa.I_UN("INC", 5)                     # 指针步进
            + isa.I_LDI(2, 0) + isa.I_LDI(3, 0) + isa.I_ADC(2, 3)         # 0+0+C=1
            + isa.I_HALT())
    cpu, _, _ = run_prog(prog)
    check("★进位链中间插 INC·ADC 仍吃到 C=1", (cpu.rf.read(2), cpu.rf.read(5)),
          (1, 0xC1))

    # 回绕检测能力未丢：INC 255→0 时 Z=1 接得住（旧靠 C，新靠 Z）
    cpu, _, _ = run_prog(isa.I_LDI(0, 255) + isa.I_UN("INC", 0) + isa.I_HALT())
    check("INC 回绕·Z=1 仍可检测", (cpu.rf.read(0), cpu.flags()["Z"]), (0, 1))


# ---------- ⑩ 位操作单目 NOT/ROL/ROR：穿 C 的旋转与取反 ----------

def test_bitops():
    """NOT/ROL/ROR（ISA 身份新补；ROL/ROR 为穿 C 的链式旋转，6502 同款）。"""
    # 微码：NOT 保链（"ZN"——无转出位可言）；ROL/ROR 的 cin 接 C（FLAG 客户）
    check("微码·NOT 只写 Z/N", control.MICROCODE["NOT"].flags, "ZN")
    check("微码·ROL cin 接 C", control.MICROCODE["ROL"].c_from, "FLAG")
    check("微码·ROR cin 接 C", control.MICROCODE["ROR"].c_from, "FLAG")

    # 经 C 的旋转：C 绕入空位、转出位回 C
    prog = (isa.I_LDI(0, 255) + isa.I_LDI(1, 1) + isa.I_ALU("ADD", 0, 1)  # C=1
            + isa.I_LDI(2, 0x00) + isa.I_UN2("ROL", 2) + isa.I_HALT())    # 1 绕入 bit0
    cpu, _, _ = run_prog(prog)
    check("ROL·C=1 绕入 bit0", (cpu.rf.read(2), cpu.flags()["C"]), (0x01, 0))
    prog = (isa.I_LDI(0, 255) + isa.I_LDI(1, 1) + isa.I_ALU("ADD", 0, 1)  # C=1
            + isa.I_LDI(2, 0x00) + isa.I_UN2("ROR", 2) + isa.I_HALT())    # 1 绕入 bit7
    cpu, _, _ = run_prog(prog)
    check("ROR·C=1 绕入 bit7", (cpu.rf.read(2), cpu.flags()["C"]), (0x80, 0))
    cpu, _, _ = run_prog(isa.I_LDI(0, 0x80) + isa.I_UN2("ROL", 0) + isa.I_HALT())
    check("ROL·b7 转出进 C", (cpu.rf.read(0), cpu.flags()["C"]), (0x00, 1))

    # NOT：取反 + 保 C
    cpu, _, _ = run_prog(isa.I_LDI(0, 0x0F) + isa.I_UN2("NOT", 0) + isa.I_HALT())
    check("NOT 0x0F", (cpu.rf.read(0), cpu.flags()["N"]), (0xF0, 1))
    prog = (isa.I_LDI(0, 255) + isa.I_LDI(1, 1) + isa.I_ALU("ADD", 0, 1)  # C=1
            + isa.I_LDI(2, 0x0F) + isa.I_UN2("NOT", 2) + isa.I_HALT())
    cpu, _, _ = run_prog(prog)
    check("NOT·C 保持=1", (cpu.rf.read(2), cpu.flags()["C"]), (0xF0, 1))

    # ★ 16 位移位链：SHL lo / ROL hi（左）与 SHR hi / ROR lo（右）
    #   ——多字节数第一次能移位（此前 fifth_division 只能靠分支舞蹈绕行）
    CASES16 = [0x0001, 0x0080, 0x00FF, 0x1234, 0xABCD, 0x8000, 0xFFFF]
    for a in CASES16:
        prog = (isa.I_LDI(0, a & 0xFF) + isa.I_LDI(1, a >> 8)
                + isa.I_UN("SHL", 0) + isa.I_UN2("ROL", 1) + isa.I_HALT())
        cpu, _, h = run_prog(prog)
        w = a << 1
        check(f"16 位左移 {a:#06x}",
              (cpu.rf.read(0), cpu.rf.read(1), cpu.flags()["C"], h),
              (w & 0xFF, (w >> 8) & 0xFF, w >> 16, True))
        prog = (isa.I_LDI(0, a & 0xFF) + isa.I_LDI(1, a >> 8)
                + isa.I_UN("SHR", 1) + isa.I_UN2("ROR", 0) + isa.I_HALT())
        cpu, _, h = run_prog(prog)
        w = a >> 1
        check(f"16 位右移 {a:#06x}",
              (cpu.rf.read(0), cpu.rf.read(1), cpu.flags()["C"], h),
              (w & 0xFF, w >> 8, a & 1, True))

    # ★ NEG 惯用法：NOT + INC = 0 − a（补码的定义本身：取反加一）
    for a in (0, 1, 5, 127, 128, 200, 255):
        prog = (isa.I_LDI(0, a) + isa.I_UN2("NOT", 0) + isa.I_UN("INC", 0) + isa.I_HALT())
        cpu, _, _ = run_prog(prog)
        check(f"NEG({a}) = NOT+INC", cpu.rf.read(0), (-a) & 0xFF)


# ---------- ⑪ 相对跳转 JR 族：控制流位置无关（PIC 雏形） ----------

def test_jr():
    """JR 族：目标 = 下一条地址 + 带符号偏移；与绝对跳转共存（6502 分支族同款）。

    先行小站：程序文本经 assemble() 生成——偏移由汇编器从标号算出，
    不再手拼；±127/跨 0 边界保留手拼字节，即本组的纯字节哨兵。
    """
    # 微码：R 前缀哨兵，与绝对族条件逐一对应
    check("微码·JR 族 = R+绝对族条件",
          [control.MICROCODE[n].jump for n in isa.JR_OPS], ["R" + j for j in isa.JUMPS])

    # 向前：JR 跳过毒药（skip 标号即目标）
    cpu, _, h = run_prog(assemble("JR skip\nLDI R1, #0xEE\nskip: HALT"))
    check("JR 向前跳过毒药", (cpu.rf.read(1), h), (0, True))

    # 向后：JRNZ 倒数循环与 JNZ 版差分（同一算法，只换跳转族）
    countdown = ("LDI R0, #5\nLDI R1, #0\nloop: ADD R1, R0\nDEC R0\n"
                 "{jmp} loop\nHALT")
    cpu_r, _, _ = run_prog(assemble(countdown.format(jmp="JRNZ")))
    cpu_a, _, _ = run_prog(assemble(countdown.format(jmp="JNZ")))
    check("JRNZ 循环 ≡ JNZ 循环", (cpu_r.rf.read(1), cpu_a.rf.read(1)), (15, 15))

    # 条件：Z 真跳 / Z 假落空 / C=0（借位）JRNC 跳
    setup = "LDI R0, #7\nCMP R0, R0\n"                    # Z=1
    cpu, _, _ = run_prog(assemble(setup + "JRZ skip\nLDI R1, #0xEE\nskip: HALT"))
    check("JRZ 条件真·跳", cpu.rf.read(1), 0)
    cpu, _, _ = run_prog(assemble(setup + "JRNZ skip\nLDI R1, #0xEE\nskip: HALT"))
    check("JRNZ 条件假·落空", cpu.rf.read(1), 0xEE)
    setup = "LDI R0, #3\nLDI R1, #5\nCMP R0, R1\n"        # C=0（借位）
    cpu, _, _ = run_prog(assemble(setup + "JRNC skip\nLDI R7, #0xEE\nskip: HALT"))
    check("JRNC 借位·跳", cpu.rf.read(7), 0)

    # 偏移边界：+127 与 −128（目标格直接烧 HALT——字节哨兵，保留手拼）
    cpu = CPU(isa.I_JR("JR", 127))                                       # 0x02+127 = 0x81
    cpu.ram.data[0x81] = 0xF0
    cpu.run()
    check("JR +127 边界", (cpu.pc.value, cpu.halted), (0x81, True))
    cpu = CPU(isa.I_JMP("JMP", 0x90) + [0] * (0x90 - 2) + isa.I_JR("JR", -128))
    cpu.ram.data[0x12] = 0xF0                                            # 0x92−128 = 0x12
    cpu.run()
    check("JR −128 边界", (cpu.pc.value, cpu.halted), (0x12, True))

    # 跨 0 回绕：0x00 处 JR −4 → 0x02−4 = 0xFE（mod 256）（字节哨兵）
    cpu = CPU(isa.I_JR("JR", -4))
    cpu.ram.data[0xFE] = 0xF0
    cpu.run()
    check("JR 跨 0 回绕", (cpu.pc.value, cpu.halted), (0xFE, True))

    # JR 不动标志（同绝对跳转；跳到下一条 = 偏移 0）
    prog = assemble("LDI R0, #255\nLDI R1, #1\nADD R0, R1\n"
                    "JR next\nnext: HALT")                # C=1、Z=1 照旧
    cpu, _, _ = run_prog(prog)
    check("JR 不动标志", (cpu.flags()["C"], cpu.flags()["Z"]), (1, 1))

    # ★ 位置无关：同一块 JR 代码摆在 0x00 与 0x40，行为一致
    blk = assemble(countdown.format(jmp="JRNZ"))
    cpu_lo, _, _ = run_prog(blk)
    cpu_hi, _, _ = run_prog(isa.I_JMP("JMP", 0x40) + [0] * (0x40 - 2) + blk)
    check("★位置无关·两基址同结果", (cpu_lo.rf.read(1), cpu_hi.rf.read(1)), (15, 15))


def test_callr():
    """相对调用 CALLR：CALL 的压栈半 + JR 的相对半——调用随代码走（PIC 调用）。

    先行小站：程序文本经 assemble() 生成（CALLR 写目标标号）；
    +127 边界保留手拼字节，即本组纯字节哨兵。
    """
    # 微码：RCALL 哨兵（CALL 加 R 前缀，JR 族 R 惯例的延续）
    check("微码·CALLR = RCALL", control.MICROCODE["CALLR"].jump, "RCALL")

    # 基本调用：向前调 sub，返回点正确 + SP 归位
    # 布局：LDI 0x00 | CALLR 0x02 | HALT 0x04 | sub: LDI 0x06, RET 0x08
    prog = assemble("LDI R2, #0\nCALLR sub\nHALT\nsub: LDI R2, #0x55\nRET")
    cpu, _, h = run_prog(prog)
    check("基本调用·执行", cpu.rf.read(2), 0x55)
    check("基本调用·返回点与停机", (cpu.pc.value, h, cpu.sp.value), (4, True, SP_EMPTY))

    # 负偏移：向后调用低址 sub（JMP 先越过 sub 到 main）
    # 布局：JMP 0x00→main 0x06 | sub: LDI 0x02, RET 0x04 | main: CALLR 0x06, HALT 0x08
    prog = assemble("JMP main\nsub: LDI R2, #0x55\nRET\nmain: CALLR sub\nHALT")
    cpu, _, h = run_prog(prog)
    check("负偏移·执行与归位", (cpu.rf.read(2), h, cpu.sp.value), (0x55, True, SP_EMPTY))

    # 嵌套：CALLR→CALLR→RET×2，返回地址 LIFO 照旧
    prog = assemble("LDI R3, #1\nCALLR sub1\nHALT\n"
                    "sub1: INC R3\nCALLR sub2\nRET\nsub2: INC R3\nRET")
    cpu, _, h = run_prog(prog)
    check("嵌套两层·LIFO 解开", (cpu.rf.read(3), h, cpu.sp.value), (3, True, SP_EMPTY))

    # 等价性差分：CALL 版与 CALLR 版原地跑，寄存器终态全等
    sub = "sub: LDI R2, #0x33\nINC R2\nRET"               # 两版共用同一 sub 文本
    prog_abs = assemble("CALL sub\nHALT\n" + sub)         # CALL 目标=sub 头
    prog_rel = assemble("CALLR sub\nHALT\n" + sub)
    cpu_a, _, h_a = run_prog(prog_abs)
    cpu_r, _, h_r = run_prog(prog_rel)
    check("等价差分·两种调用终态一致",
          ([cpu_a.rf.read(i) for i in range(8)], h_a, cpu_a.sp.value),
          ([cpu_r.rf.read(i) for i in range(8)], h_r, cpu_r.sp.value))
    check("等价差分·子程序真的执行了（0x33+1）", (cpu_a.rf.read(2), cpu_r.rf.read(2)), (0x34, 0x34))

    # ★ 搬迁活证据（twelfth 第三幕的翻案）：同一字节搬到新基址
    #   绝对 CALL 版：副本死（CALL 字节指回出生地）
    #   相对 CALLR 版：副本活——控制流与取 PC 全部随代码走
    cpu_a0, _, h_a0 = run_prog(prog_abs)                # 原址：两版都活
    cpu_r0, _, h_r0 = run_prog(prog_rel)
    check("搬迁前·两版都活", (h_a0, h_r0), (True, True))
    BASE = 0x40
    cpu_r1 = CPU(prog_rel, base=BASE); cpu_r1.run()     # 副本：只有相对版活
    check("★搬迁后·CALLR 版活", (cpu_r1.rf.read(2), cpu_r1.sp.value), (0x34, SP_EMPTY))
    cpu_a1 = CPU(prog_abs, base=BASE); cpu_a1.run()     # 绝对版：CALL 指回出生地
    check("★搬迁后·CALL 版死", cpu_a1.halted, False)

    # 取 PC 魔术全成功：CALLR next + 读栈 → R0 = 真实当前位置（副本上也对）
    # 布局：CALLR 0x00 | next: LD 0x02 | 停 0x04；读首层压栈格 0xFB（空栈 0xFC）
    prog = assemble("CALLR next\nnext: LD R0, [0xFB]\nHALT")
    cpu0, _, _ = run_prog(prog)
    check("取PC·原址", cpu0.rf.read(0), 0x02)
    cpu1 = CPU(prog, base=0x40); cpu1.run()
    check("★取PC·搬迁后自动是新家地址", cpu1.rf.read(0), 0x42)

    # 边界：+127 调用（目标格烧 RET），返回后 HALT（字节哨兵，保留手拼）
    prog = isa.I_CALLR(127) + isa.I_HALT()              # 目标 0x02+127 = 0x81
    cpu = CPU(prog)
    cpu.ram.data[0x81:0x83] = [0xE1, 0x00]              # RET
    cpu.run()
    check("+127 边界·返回停机", (cpu.pc.value, cpu.halted, cpu.sp.value), (2, True, SP_EMPTY))


def test_reladdr():
    """PC 相对寻址 LDR/ADR：数据随代码走——PIC 完全体的数据半边。

    先行小站：程序文本经 assemble() 生成（LDR 写 [标号]、ADR 写裸标号
    ——偏移全由汇编器算；四字节表求和正是当年 +14/+13/+10/+7 手拼
    三连翻车现场）；+127 边界与 _rel 回绕单元保留手拼/直测，即本组
    字节哨兵。
    """
    # 微码：入口哨兵对齐（LDR 取内容 / ADR 只算地址）
    check("微码·LDR = PC_REL", control.MICROCODE["LDR"].a_from, "PC_REL")
    check("微码·ADR = PC_ADDR", control.MICROCODE["ADR"].a_from, "PC_ADDR")

    # 基本取数：向前偏移取数据、负偏移取到指令字节本身（数据与代码同住一块）
    # 布局：LDR 0x00 | here: LDR 0x02（负偏移指回自身格） | HALT 0x04 | data 0x06
    prog = assemble("LDR R0, [data]\nhere: LDR R1, [here]\nHALT\n"
                    "data: .db 0x77")
    cpu, _, h = run_prog(prog)
    check("LDR 向前·取数据", cpu.rf.read(0), 0x77)
    check("LDR 负偏移·取指令字节", cpu.rf.read(1), 0xD9)
    check("LDR 不动标志", h, True)

    # ADR 取址精确值：R6 = 下一条 + 偏移（不碰内存——数据格留给 LDR 验证）
    prog = assemble("ADR R6, data\nHALT\ndata: .db 0x5A")
    cpu, _, _ = run_prog(prog)
    check("ADR 取址·精确值", cpu.rf.read(6), 0x04)

    # ★ 位置无关双基址（THE 活证据）：同一块字节 0x00 与 0x40，数据随块走
    blk = assemble("LDR R0, [data]\nHALT\ndata: .db 0x5A")    # R0 = mem[data]
    cpu_lo, _, _ = run_prog(blk)
    cpu_hi = CPU(blk, base=0x40); cpu_hi.run()
    check("★LDR 双基址·同数据", (cpu_lo.rf.read(0), cpu_hi.rf.read(0)), (0x5A, 0x5A))

    # ★ ADR+STX 位置无关写：写进自己块内的槽——新家槽更新、老家无损
    # 布局：ADR 0x00 | LDI 0x02 | STX 0x04 | HALT 0x06 | slot 0x08
    prog = assemble("ADR R6, slot\nLDI R1, #0x42\nSTX R1, R6\nHALT\n"
                    "slot: .db 0")
    SLOT = 8
    cpu, _, _ = run_prog(prog)
    check("ADR+STX·写进自己槽", cpu.ram.read(SLOT), 0x42)
    cpu2 = CPU(prog, base=0x40); cpu2.run()
    check("★搬迁后写新家槽", cpu2.ram.read((0x40 + SLOT) & 0xFF), 0x42)
    check("★老家槽无损", cpu2.ram.read(SLOT), 0x00)

    # 偏移边界：+127 取数（数据格烧在目标处，字节哨兵保留手拼）
    prog = isa.I_LDR(0, 127) + isa.I_HALT()               # 目标 0x02+127 = 0x81
    cpu = CPU(prog)
    cpu.ram.data[0x81] = 0x33
    cpu.run()
    check("LDR +127 边界", cpu.rf.read(0), 0x33)
    # 跨 0 回绕（单元级）：统一双字节指令无法横跨 0 地址放置，回绕数学用 _rel 直测
    # —— pc=0xFF、偏移 -3：下一条 0x01，(0x01-3) & 0xFF = 0xFE
    cpu = CPU()
    cpu.pc.load(0xFF); cpu.clk.tick()
    check("LDR 回绕数学·_rel 单元", cpu._rel(-3), 0xFE)

    # 四字节表求和差分：LDR 按表求和 vs Python 现算（表在指令流后、随块搬迁）
    #   汇编器无表达式语法（[tab+1] 非法）——表项各立标号、单字节 .db 链
    #   布局：八条指令 16 字节、表头 0x10；偏移 +14/+13/+10/+7 全由标号算出
    tab = [3, 1, 4, 1]
    text = ("LDR R0, [tab0]\n"
            "LDR R1, [tab1]\nADD R0, R1\n"
            "LDR R1, [tab2]\nADD R0, R1\n"
            "LDR R1, [tab3]\nADD R0, R1\n"
            "HALT\n"
            + "".join(f"tab{i}: .db {v}\n" for i, v in enumerate(tab)))
    prog = assemble(text)
    want = sum(tab)
    cpu, _, h = run_prog(prog)
    check("四字节表求和·原址", (cpu.rf.read(0), h), (want, True))
    cpu2 = CPU(prog, base=0x40); cpu2.run()
    check("四字节表求和·搬迁后同值", (cpu2.rf.read(0), cpu2.halted), (want, True))


def main():
    for name, fn in [
        ("ISA 编解码往返", test_isa),
        ("单指令基本行为", test_single),
        ("条件分支", test_branches),
        ("子程序 CALL/RET", test_subroutines),
        ("PUSH/POP 与 fib 验收", test_push_pop),
        ("寄存器间接寻址 LDX/STX", test_indirect),
        ("带进位加减 ADC/SBB", test_carry),
        ("INC/DEC 保持 C/V", test_inc_dec_carry),
        ("位操作单目 NOT/ROL/ROR", test_bitops),
        ("相对跳转 JR 族", test_jr),
        ("相对调用 CALLR", test_callr),
        ("相对寻址 LDR/ADR", test_reladdr),
        ("循环累加差分", test_loop_sum),
        ("循环乘法差分", test_loop_mul),
        ("斐波那契差分", test_fibonacci),
    ]:
        fn()
        print(f"  {name} 完成")
    if FAILS:
        print(f"\n共 {TOTAL} 项断言，{FAILS} 项失败 ✗")
        sys.exit(1)
    print(f"\n共 {TOTAL} 项断言，全部通过 ✓")


if __name__ == "__main__":
    main()
