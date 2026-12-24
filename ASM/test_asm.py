"""汇编器测试：编码差分 / 标号与伪指令 / 错误用例 / 端到端上机。

运行（项目根目录）：python -m ASM.test_asm
"""
import sys

from .asm import assemble, AsmError
from CPU import isa
from CPU.cpu import CPU

TOTAL = 0
FAILS = 0


def check(name, got, want):
    global TOTAL, FAILS
    TOTAL += 1
    if got != want:
        FAILS += 1
        print(f"FAIL [{name}] got {got}, want {want}")


# ---------- ① 编码差分：与 isa.I_* 两套独立路径必须一致 ----------

def test_encode_diff():
    for r in range(8):
        check(f"LDI R{r}", assemble(f"LDI R{r}, #90"), isa.I_LDI(r, 90))
        check(f"MOV R{r}", assemble(f"MOV R{r}, R3"), isa.I_MOV(r, 3))
        check(f"LD R{r}", assemble(f"LD R{r}, [0x20]"), isa.I_LD(r, 0x20))
        check(f"ST R{r}", assemble(f"ST R{r}, [0x30]"), isa.I_ST(r, 0x30))
        for name in isa.ALU_OPS:
            check(f"{name} R{r}", assemble(f"{name} R{r}, R7"), isa.I_ALU(name, r, 7))
        for name in isa.UN_OPS:
            check(f"{name} R{r}", assemble(f"{name} R{r}"), isa.I_UN(name, r))
        for name in isa.UN2_OPS:
            check(f"{name} R{r}", assemble(f"{name} R{r}"), isa.I_UN2(name, r))
    for r in range(8):
        check(f"ADC R{r}", assemble(f"ADC R{r}, R7"), isa.I_ADC(r, 7))
        check(f"SBB R{r}", assemble(f"SBB R{r}, R7"), isa.I_SBB(r, 7))
    check("ADC 编码段 0xA0", assemble("ADC R0, R1"), [0xA0, 1])
    check("SBB 编码段 0xA8", assemble("SBB R0, R1"), [0xA8, 1])
    check("NOT 编码段 0xB0", assemble("NOT R0"), [0xB0, 0])
    check("ROL 编码段 0xB8", assemble("ROL R0"), [0xB8, 0])
    check("ROR 编码段 0xC0", assemble("ROR R0"), [0xC0, 0])
    for name in isa.JUMPS:
        check(f"{name}", assemble(f"{name} 0x42"), isa.I_JMP(name, 0x42))
    for name in isa.JR_OPS:                       # 写目标 0x42，偏移 = 0x42−(0+2) = 0x40
        check(f"{name}", assemble(f"{name} 0x42"), isa.I_JR(name, 0x40))
    check("CALL", assemble("CALL 0x42"), isa.I_CALL(0x42))
    check("CALLR 编码段 0xD0", assemble("CALLR 0x42"), isa.I_CALLR(0x42 - 2))
    for r in range(8):                                  # LDR 0x42：偏移 = 0x42−(0+2)
        check(f"LDR R{r}", assemble(f"LDR R{r}, [0x42]"), isa.I_LDR(r, 0x42 - 2))
    for r in range(8):                                  # ADR 0x42：同 raddr 数学
        check(f"ADR R{r}", assemble(f"ADR R{r}, 0x42"), isa.I_ADR(r, 0x42 - 2))
    check("RET", assemble("RET"), isa.I_RET())
    for r in range(8):
        check(f"PUSH R{r}", assemble(f"PUSH R{r}"), isa.I_PUSH(r))
        check(f"POP R{r}", assemble(f"POP R{r}"), isa.I_POP(r))
    for r in range(8):
        check(f"LDX R{r}", assemble(f"LDX R{r}, R3"), isa.I_LDX(r, 3))
        check(f"STX R{r}", assemble(f"STX R{r}, R3"), isa.I_STX(r, 3))
    for r in range(8):
        check(f"LDX 指针R{r}", assemble(f"LDX R2, R{r}"), isa.I_LDX(2, r))
        check(f"STX 指针R{r}", assemble(f"STX R2, R{r}"), isa.I_STX(2, r))
    check("HALT", assemble("HALT"), isa.I_HALT())
    check("十六进制立即数", assemble("LDI R0, #0x5A"), isa.I_LDI(0, 0x5A))
    check("小写与注释", assemble("ldi r2, #7 ; 装载\n"), isa.I_LDI(2, 7))


# ---------- ② 标号与伪指令 ----------

def test_labels_directives():
    src = """
        LDI R0, #5
        LDI R1, #0
    loop:
        ADD R1, R0
        DEC R0
        JNZ loop        ; 后向引用
        JMP next        ; 前向引用
    next:
        HALT
    """
    got = assemble(src)
    want = (isa.I_LDI(0, 5) + isa.I_LDI(1, 0) + isa.I_ALU("ADD", 1, 0)
            + isa.I_UN("DEC", 0) + isa.I_JMP("JNZ", 0x04)
            + isa.I_JMP("JMP", 0x0C) + isa.I_HALT())
    check("标号程序整体", got, want)
    check("loop 解析为 0x04", got[9], 0x04)      # 第 5 条指令（JNZ）的操作数字节
    check("next 解析为 0x0C", got[11], 0x0C)
    check(".db 数据与字符串", assemble('.db 1, 0x41, "AB"'), [1, 0x41, 0x41, 0x42])
    check(".org 前进补零", assemble("HALT\n.org 0x04\n.db 9"), [0xF0, 0, 0, 0, 9])
    check("标号与指令同行", assemble("l: DEC R0\nJNZ l"),
          isa.I_UN("DEC", 0) + isa.I_JMP("JNZ", 0))
    check("JR 向前标号", assemble("JR skip\nLDI R1, #1\nskip: HALT")[:2], [0xC8, 0x02])
    check("JRNZ 向后标号", assemble("l: DEC R0\nJRNZ l")[2:], [0xCA, 0xFC])
    check("#标号 立即数", assemble("LDI R0, #msg\nHALT\nmsg: .db 7")[:2], [0x00, 0x04])
    # 位置无关的字节级证明：同一块代码摆到 0x00 与 0x80
    blk = "blk:\n LDI R0, #5\n LDI R1, #0\nlp: ADD R1, R0\n DEC R0\n {} lp\n HALT\n"
    for j, same in (("JRNZ", True), ("JNZ", False)):
        a = assemble(blk.format(j))
        b = assemble("JMP blk\n.org 0x80\n" + blk.format(j))[0x80:]
        check(f"PIC·{j} 两基址字节{'相同' if same else '不同'}", a == b, same)


def test_label_rename():
    """蜕变测试：标号改名（引用同步改）→ 机器码逐字节不变。

    其他断言验证"标号解析对不对"，这条验证"名字本身没有泄漏进机器码"——
    名字只是翻译期的脚手架，查表换成地址后即抹除。
    """
    base = assemble("loop: DEC R0\nJNZ loop")
    for name in ("looop", "My_42nd_Label_", "_", "x"):
        check(f"标号改名不变性 {name!r}",
              assemble(f"{name}: DEC R0\nJNZ {name}"), base)


# ---------- ③ 错误用例：必须带行号地炸 ----------

def test_errors():
    def raises(src, keyword):
        try:
            assemble(src)
            return False
        except AsmError as e:
            return keyword in str(e)

    check("未定义标号", raises("JNZ nowhere", "未定义标号"), True)
    check("重复标号", raises("a: HALT\na: HALT", "重复定义"), True)
    check("寄存器越界", raises("LDI R8, #1", "非法寄存器"), True)
    check("未知助记符", raises("FOO R0", "未知助记符"), True)
    check("操作数数量", raises("ADD R0", "操作数"), True)
    check("ADC 操作数数量", raises("ADC R0, R1, R2", "操作数"), True)
    check("立即数缺 #", raises("LDI R0, 5", "# 前缀"), True)
    check("地址缺括号", raises("LD R0, 0x80", "方括号"), True)
    check(".org 后退", raises("HALT\n.org 0", "只许前进"), True)
    check("错误含行号", raises("LDI R0, #1\nFOO", "第 2 行"), True)
    check("JR 偏移越界", raises("JR far\n.org 0xA0\nfar: HALT", "超出 ±127"), True)
    check("CALLR 偏移越界", raises("CALLR far\n.org 0xA0\nfar: HALT", "超出 ±127"), True)
    check("LDR 偏移越界", raises("LDR R0, [far]\n.org 0xA0\nfar: HALT", "超出 ±127"), True)
    check("LDR 缺方括号", raises("LDR R0, msg", "方括号"), True)
    check("ADR 偏移越界", raises("ADR R0, far\n.org 0xA0\nfar: HALT", "超出 ±127"), True)
    check("#标号未定义", raises("LDI R0, #nowhere", "未定义标号"), True)


# ---------- ④ 端到端：汇编 → 上机 → 与 Python 对账 ----------

def test_end_to_end():
    src = """
        LDI R0, #5
        LDI R1, #1
    loop:
        MUL R1, R0
        DEC R0
        JNZ loop
        HALT
    """
    cpu = CPU(assemble(src))
    n, halted = cpu.run()
    check("阶乘 停机", halted, True)
    check("阶乘 5!=120", cpu.rf.read(1), 120)

    src = """
        LDI R0, #5
        LDI R1, #0
    loop:
        ADD R1, R0
        DEC R0
        JNZ loop
        ST  R1, [0x90]     ; 结果存数据区
        LD  R2, [msg]      ; 从数据区取一个字符（地址用标号！）
        HALT
    .org 0x80
    msg:
        .db "HI"
    """
    cpu = CPU(assemble(src))
    n, halted = cpu.run()
    check("累加 停机", halted, True)
    check("累加 R1=15", cpu.rf.read(1), 15)
    check("存内存 0x90", cpu.ram.read(0x90), 15)
    check("取数据区字符", cpu.rf.read(2), ord("H"))

    # 子程序与递归：标号解析 CALL/RET，递归求和 1..10
    src = """
        LDI R0, #10
        LDI R1, #0
        LDI R5, #0
        CALL sum
        HALT
    sum:                    ; sum(n)：R1 += n 后递归，n==0 直达 RET
        CMP R0, R5
        JZ  done
        ADD R1, R0
        DEC R0
        CALL sum            ; 递归——栈自动记路，标号自动解析
    done:
        RET
    """
    cpu = CPU(assemble(src))
    n, halted = cpu.run()
    check("递归 停机", halted, True)
    check("递归 sum(10)=55", cpu.rf.read(1), 55)
    check("递归 SP 归位", cpu.sp.value, 0xFC)

    # PUSH/POP 验收：递归 fib（两次递归调用，靠栈保存现场）
    src = """
        LDI R5, #0
        LDI R6, #1
        LDI R0, #10
        CALL fib
        HALT
    fib:                    ; 进 R0=n，出 R1=fib(n)
        CMP  R0, R5         ; n==0？
        JZ   zero
        CMP  R0, R6         ; n==1？
        JZ   one
        PUSH R0             ; ★ 存 n
        DEC  R0
        CALL fib            ; R1 = fib(n-1)
        POP  R0
        PUSH R1             ; ★ 存第一次结果
        DEC  R0
        DEC  R0
        CALL fib            ; R1 = fib(n-2)
        POP  R2
        ADD  R1, R2
        RET
    zero: LDI R1, #0
        RET
    one:  LDI R1, #1
        RET
    """
    cpu = CPU(assemble(src))
    n, halted = cpu.run()
    check("递归 fib(10)=55", cpu.rf.read(1), 55)
    check("递归 fib SP 归位", cpu.sp.value, 0xFC)
    check("递归 fib 停机", halted, True)

    # 寄存器间接寻址：LDX/STX 拷贝字符串，指针步进靠 INC——全程无自修改补丁
    src = """
        LDI R2, #0x80     ; 源指针 → msg 数据区
        LDI R3, #0x90     ; 目的指针
        LDI R4, #3        ; 计数
    loop:
        LDX R0, R2        ; R0 ← mem[R2]（地址来自指针寄存器）
        STX R0, R3        ; mem[R3] ← R0
        INC R2            ; 指针步进 = 普通加一，不修任何指令
        INC R3
        DEC R4
        JNZ loop
        HALT
    .org 0x80
    msg:
        .db "ASM"
    """
    cpu = CPU(assemble(src))
    n, halted = cpu.run()
    got = [cpu.ram.read(0x90 + i) for i in range(3)]
    check("间接拷贝·内容", got, [ord(c) for c in "ASM"])
    check("间接拷贝·停机", halted, True)

    # 带进位链的 16 位加法（ADC 的招牌场景）：0x00FF + 0x0001 = 0x0100
    src = """
        LDI R0, #0xFF     ; 低字节
        LDI R1, #0x01
        ADD R0, R1        ; → 0x00，C=1
        LDI R2, #0x00     ; 高字节
        LDI R3, #0x00
        ADC R2, R3        ; → 0x01，吃掉进位
        HALT
    """
    cpu = CPU(assemble(src))
    n, halted = cpu.run()
    check("16 位加·低字节回绕", cpu.rf.read(0), 0x00)
    check("16 位加·高字节吃进位", cpu.rf.read(2), 0x01)
    check("16 位加·停机", halted, True)

    # 16 位移位链（ROL 穿 C）：0x00FF << 1 = 0x01FE
    src = """
        LDI R0, #0xFF     ; 低字节
        LDI R1, #0x00     ; 高字节
        SHL R0            ; → 0xFE，C=1
        ROL R1            ; C 绕入 → 0x01
        HALT
    """
    cpu = CPU(assemble(src))
    n, halted = cpu.run()
    check("16 位移位·低字节", cpu.rf.read(0), 0xFE)
    check("16 位移位·高字节吃 C", cpu.rf.read(1), 0x01)
    check("16 位移位·停机", halted, True)

    # 相对调用 CALLR：同一字节原址活、搬迁后照活（汇编文本版的活证据）
    src = """
        CALLR get            ; 相对调用：压返回地址 + 跳下一条+偏移
        HALT
    get:
        LDI R2, #0x55
        RET
    """
    code = assemble(src)
    cpu = CPU(code); cpu.run()
    check("CALLR 原址·执行", (cpu.rf.read(2), cpu.halted), (0x55, True))
    cpu = CPU(code, base=0x40); cpu.run()          # ★ 同一字节搬到 0x40
    check("★CALLR 搬迁后照活", (cpu.rf.read(2), cpu.halted, cpu.sp.value), (0x55, True, 0xFC))

    # CALLR 递归：sum(1..5)——调用点在递归里，整段代码可搬迁
    src = """
        LDI R0, #5
        LDI R1, #0
        LDI R5, #0
        CALLR sum
        HALT
    sum:
        CMP R0, R5
        JZ  done
        ADD R1, R0
        DEC R0
        CALLR sum           ; 递归的相对调用
    done:
        RET
    """
    code = assemble(src)
    cpu = CPU(code); cpu.run()
    check("CALLR 递归 sum(5)=15", cpu.rf.read(1), 15)
    check("CALLR 递归 SP 归位", (cpu.sp.value, cpu.halted), (0xFC, True))

    # 相对寻址端到端：PIC 块（LDR 读 + ADR/STX 写）双基址上机对账
    src = """
        LDR R0, [msg]      ; 相对取数：R0 = mem[下一条+偏移]
        ADR R6, slot       ; 相对取址：R6 = slot 的位置（不碰内存）
        LDI R1, #0x42
        STX R1, R6         ; 位置无关写：写进自己块内的槽
        HALT
    msg: .db 0x5A
    slot: .db 0
    """
    code = assemble(src)
    SLOT = len(code) - 1                       # slot 是末字节
    cpu = CPU(code); cpu.run()
    check("PIC 块原址·读", cpu.rf.read(0), 0x5A)
    check("PIC 块原址·写自槽", cpu.ram.read(SLOT), 0x42)
    cpu2 = CPU(code, base=0x40); cpu2.run()    # ★ 同一字节搬到 0x40
    check("★PIC 块搬迁·读随家走", cpu2.rf.read(0), 0x5A)
    check("★PIC 块搬迁·写新家槽", cpu2.ram.read((0x40 + SLOT) & 0xFF), 0x42)
    check("★PIC 块搬迁·老家无损", (cpu2.ram.read(SLOT), cpu2.halted), (0, True))


# ---------- ⑤ 命令行入口：翻译错误打一行就退，不吐 traceback ----------

def test_cli_error():
    import os
    import subprocess
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "bad.asm"
        src.write_text(".org 0x40\nLDI R0, #1\n", encoding="utf-8")     # 模块态不支持 .org
        p = subprocess.run(
            [sys.executable, "-m", "ASM.asm", str(src), "--om", str(Path(d) / "bad.om")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(Path(__file__).resolve().parent.parent),
            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    err = p.stderr.strip()
    check("CLI 翻译错误·退非零", p.returncode != 0, True)
    check("CLI 翻译错误·只打一行", len(err.splitlines()) if err else 0, 1)
    check("CLI 翻译错误·无 traceback", "Traceback" in err, False)


def main():
    for name, fn in [
        ("编码差分", test_encode_diff),
        ("标号与伪指令", test_labels_directives),
        ("标号改名不变性", test_label_rename),
        ("错误用例", test_errors),
        ("端到端上机", test_end_to_end),
        ("命令行入口", test_cli_error),
    ]:
        fn()
        print(f"  {name} 完成")
    if FAILS:
        print(f"\n共 {TOTAL} 项断言，{FAILS} 项失败 ✗")
        sys.exit(1)
    print(f"\n共 {TOTAL} 项断言，全部通过 ✓")


if __name__ == "__main__":
    main()
