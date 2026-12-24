"""链接器测试：金标准差分 / 三步数学 / 敌对用例 / 序列化往返。

金标准（全站之王）：link(assemble_module(驱动), assemble_module(dec_io))
与 assemble(驱动文本 + dec_io 文本) 逐字节相同——参考实现（源码拼接，
严格态汇编器）与被测实现（模块态 + 链接器）零共享代码路径。
适用域：后置模块内部无 .org（dec_io 正是）；偏移/位置全部 Python 现算，
无一来自手算（相对寻址站三连翻车的教训）。
运行（项目根目录）：python -m ASM.test_link
"""
import sys
import tempfile
from pathlib import Path

from .asm import assemble, assemble_module, AsmError
from .link import link, LinkError
from .objfmt import ObjModule, save, load
from CPU.cpu import CPU

TOTAL = 0
FAILS = 0
SP_EMPTY = 0xFC

DRIVER = """LDI R5, #0
LDI R6, #10
LDI R7, #48
LDI R0, #65
CALL print_dec
LDI R0, #13
ST R0, [0xFE]
LDI R0, #1
CALL lfsr
CALL print_dec
HALT
"""
LIB = (Path(__file__).resolve().parent / "dec_io.asm").read_text(encoding="utf-8")


def check(name, got, want):
    global TOTAL, FAILS
    TOTAL += 1
    if got != want:
        FAILS += 1
        print(f"FAIL [{name}] got {got}, want {want}")


def _run(code):
    """纯 CPU 上机（同 test_asm 先例：包内测试断言终态，不挂设备——
    控制台输出对账归驱动层 fifteenth_linker）。"""
    cpu = CPU(code)
    n, halted = cpu.run()
    return cpu, n, halted


# ---------- ① 金标准差分：链接版逐字节 === 源码拼接版 ----------

def test_gold_standard():
    gold = assemble(DRIVER + LIB)                        # 参考实现：拼接 + 严格态
    drv, lib = assemble_module(DRIVER, "driver"), assemble_module(LIB, "dec_io")
    got = link(drv, lib)
    check("金标准·逐字节相同", got, gold)

    # 表示断言：驱动的外部欠账 = 全部 CALL 的操作数字节（位置 Python 现算）
    call_at = [i + 1 for i, b in enumerate(drv.code) if b == 0xE0]
    check("驱动 refs 位置 = CALL 操作数字节", [r.at for r in drv.refs], call_at)
    check("驱动 refs 符号序", [r.sym for r in drv.refs],
          ["print_dec", "lfsr", "print_dec"])

    # 重定位数学（加法不覆盖，在真 dec_io 数据上验）：链接字节 = 模块内偏移 + 基址
    base = len(drv.code)
    for at in lib.relocs:
        check(f"reloc@{at:#04x} = 模块偏移+基址", got[base + at],
              (lib.code[at] + base) & 0xFF)

    # 外部引用回填：CALL 字节 = 库基址 + 模块内符号偏移（全部现算）
    pd = (base + lib.symbols["print_dec"]) & 0xFF
    check("CALL print_dec 回填值", got[call_at[0]], pd)
    lf = (base + lib.symbols["lfsr"]) & 0xFF
    check("CALL lfsr 回填值", got[call_at[1]], lf)

    # 导出符号表 = 单独汇编时的标号地址（模块内偏移从 0 数起，天然一致）
    solo = assemble(LIB)
    check("dec_io 符号表 print_dec", lib.symbols["print_dec"] < len(solo), True)


# ---------- ② 上机差分：链接版与拼接版终态全等 ----------

def test_run_diff():
    gold = assemble(DRIVER + LIB)
    linked = link(assemble_module(DRIVER, "driver"), assemble_module(LIB, "dec_io"))
    states = []
    for label, code in (("拼接版", gold), ("链接版", linked)):
        cpu, n, h = _run(code)
        states.append(([cpu.rf.read(i) for i in range(8)],
                       cpu.sp.value, h, cpu.pc.value))
    check("上机差分·两版终态全等（寄存器/SP/停机/PC）", states[0], states[1])
    check("上机差分·停机", states[0][2], True)
    check("上机差分·SP 归位", states[0][1], SP_EMPTY)
    # 控制台输出对 Python 参考版的差分在 fifteenth_linker（驱动层，挂设备）


# ---------- ③ 重定位数学：同一模块两基址，操作数恰差基址 ----------

def test_reloc_math():
    # pub 在偏移 2（非零，杜绝"0+base 恰好蒙对"）；期望值全部由 symbols 现算
    lib = assemble_module("LDI R0, #1\npub: RET\ninner: JMP pub\nRET", "lib")
    check("lib relocs 位置", lib.relocs, [5])           # JMP@0x04 的操作数字节
    alone = link(lib)                                    # 基址 0：偏移原样
    check("单独链接·JMP 目标 = 符号表值", alone[5], lib.symbols["pub"])
    leader = assemble_module("PAD: .db 1,2,3", "pad")    # 3 字节：奇基址
    got = link(leader, lib)                              # lib 落基址 3
    check("带头链接·JMP 目标 = 符号+基址", got[3 + 5],
          (lib.symbols["pub"] + 3) & 0xFF)
    # 全段扫描：除 reloc 点外一字节不动（位级证据）
    for i, b in enumerate(lib.code):
        want = b if i not in lib.relocs else (b + 3) & 0xFF
        check(f"带头链接·字节{i} 恰按账本修", got[3 + i], want)
    # 外部引用：driver 的 CALL pub → 占位 0 + 解析地址（加法即覆盖）
    drv = assemble_module("CALL pub\nHALT", "drv")
    img = link(drv, lib)
    check("CALL pub 回填 = 库基址+符号", img[1],
          (len(drv.code) + lib.symbols["pub"]) & 0xFF)


# ---------- ④ 敌对用例：错误分层与指名道姓 ----------

def test_hostile():
    # 符号冲突：两个模块抢同一个名字 → 指名双方
    a = assemble_module("dup: HALT", "mod_a")
    b = assemble_module("dup: HALT", "mod_b")
    try:
        link(a, b)
        check("符号冲突·应报错", "未报错", "LinkError")
    except LinkError as e:
        check("符号冲突·指名两个模块", ("mod_a" in str(e)) and ("mod_b" in str(e)), True)
    # 未定义引用：typo 在汇编期不报（与合法外部引用无法区分），链接期抓
    drv = assemble_module("CALL pritn_dec\nHALT", "driver")
    lib = assemble_module(LIB, "dec_io")
    try:
        link(drv, lib)
        check("typo 引用·应报错", "未报错", "LinkError")
    except LinkError as e:
        check("typo 引用·带模块名与偏移",
              ("driver" in str(e)) and ("pritn_dec" in str(e)), True)
    # 超内存：地图纪律先行
    b1 = ObjModule("b1", [0] * 200, {}, [], [])
    b2 = ObjModule("b2", [0] * 200, {}, [], [])
    try:
        link(b1, b2)
        check("超内存·应报错", "未报错", "LinkError")
    except LinkError as e:
        check("超内存·报上限", "256" in str(e), True)
    # 空参数
    try:
        link()
        check("空链接·应报错", "未报错", "LinkError")
    except LinkError:
        check("空链接·LinkError", True, True)
    # .org 模块态拒绝（12-21 评审②）：金标准适用域从 docstring 升格为
    # 汇编期执法——.org 对绝对地址下令，模块态没有绝对地址，静默按
    # "模块内偏移"解释会与拼接版语义分叉（table 落 基址+org 而非 org）
    try:
        assemble_module("HALT\n.org 0x40\ntable: .db 7\n")
        check(".org 模块态·应报错", "未报错", "AsmError")
    except AsmError as e:
        check(".org 模块态·带行号与替代写法",
              ("第 2 行" in str(e)) and ("模块态不支持 .org" in str(e))
              and ("标号" in str(e)), True)
    # 红绿对照：严格态同文本照常通过（.org 是严格态正当指令，tenth 系
    # 帧缓冲烧写的用法不受影响）——HALT 头 + 垫零 + .db 7 落绝对 0x40
    code = assemble("HALT\n.org 0x40\ntable: .db 7\n")
    check(".org 严格态·照常落绝对地址",
          (len(code), code[0x40]), (0x41, 7))


# ---------- ⑤ PIC 空表活证据：纯相对模块链接器一个字节都不碰 ----------

def test_pic_empty():
    # 直线块（流程先过物理关：无分支截断，LDR/ADR 必被执行）：
    #   LDR@0 | ADR@2 | HALT@4 | msg@6 —— 全相对，数据在代码后、停机之后
    pic = assemble_module("LDR R1, [msg]\nADR R2, msg\nHALT\nmsg: .db 7", "pic")
    check("纯相对块·refs 空", pic.refs, [])
    check("纯相对块·relocs 空", pic.relocs, [])
    leader = assemble_module("JMP 3\n.db 0", "leader")    # 3 字节：pic 落奇基址 3
    img = link(leader, pic)
    check("任意基址·字节原样（零补丁）", img[3:3 + len(pic.code)], pic.code)
    # 上机：块搬到奇基址 3 照跑——LDR 读随块搬家的 msg、ADR 报新家地址
    cpu, n, h = _run(img)
    msg_home = (pic.symbols["msg"] + 3) & 0xFF            # msg 的新家（现算）
    check("奇基址·块行为正确（LDR 取数）", (cpu.rf.read(1), h), (7, True))
    check("奇基址·ADR 新家地址", cpu.rf.read(2), msg_home)


# ---------- ⑥ 奇长度模块：无垫字节，指令落奇地址也能跑 ----------

def test_odd_len():
    data = assemble_module("PAD: .db 1,2,3", "odd")       # 3 字节（奇）
    drv = assemble_module("LDI R0, #9\nHALT", "even")
    img = link(drv, data)
    gold = assemble("LDI R0, #9\nHALT\nPAD: .db 1,2,3")   # 拼接版：无对齐垫
    check("奇长度边界·逐字节 = 拼接版", img, gold)
    check("奇长度·总长无垫字节", len(img), 7)
    # 指令落奇地址（物理可能性：JMP 落点过 .db，入口仍为 0）
    odd_pc = assemble_module("JMP work\n.db 1,2,3\n"
                             "work: LDI R0, #9\nHALT", "oddpc")
    cpu, n, h = _run(link(odd_pc))
    check("奇地址指令·执行正确", (cpu.rf.read(0), h, cpu.pc.value), (9, True, 7))


# ---------- ⑦ 序列化往返：.om 文件（分发动作的物质形态） ----------

def test_roundtrip():
    drv = assemble_module(DRIVER, "driver")
    back = type(drv).from_json(drv.to_json())
    check("JSON 往返·全等", back, drv)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "dec_io.om"
        save(drv, path)
        loaded = load(path)
        check("文件往返·全等", loaded, drv)
        text = path.read_text(encoding="utf-8")
        check("文件是人读 JSON", text.startswith("{") and '"name"' in text, True)


# ---------- ⑧ 跨模块相对：汇编期带行号拒绝；严格态消息不变 ----------

def test_cross_relative():
    for src, kind in ((f"JR { '_x'}", "JR"),
                      ("CALLR _x", "CALLR"),
                      ("LDR R0, [_x]", "LDR"),
                      ("ADR R0, _x", "ADR")):
        try:
            assemble_module(src + "\nHALT\n")
            check(f"{kind} 跨模块·应报错", "未报错", "AsmError")
        except AsmError as e:
            check(f"{kind} 跨模块·带行号与提示",
                  ("第 1 行" in str(e)) and ("跨模块" in str(e)), True)
    # 严格态零变化：未定义标号照旧报"未定义标号"（消息逐字保留）
    try:
        assemble("JR nowhere")
        check("严格态未定义·应报错", "未报错", "AsmError")
    except AsmError as e:
        check("严格态消息·逐字保留", "未定义标号" in str(e), True)


# ---------- ⑨ 命令行入口：链接错误打一行就退，不吐 traceback ----------

def test_cli_error():
    import os
    import subprocess

    with tempfile.TemporaryDirectory() as d:
        drv, lib = Path(d) / "drv.om", Path(d) / "lib.om"
        save(assemble_module("CALL pritn_dec\nHALT", "driver"), drv)
        save(assemble_module(LIB, "dec_io"), lib)
        p = subprocess.run(
            [sys.executable, "-m", "ASM.link", str(drv), str(lib)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(Path(__file__).resolve().parent.parent),
            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    err = p.stderr.strip()
    check("CLI 链接错误·退非零", p.returncode != 0, True)
    check("CLI 链接错误·只打一行", len(err.splitlines()) if err else 0, 1)
    check("CLI 链接错误·点名未定义的符号", "pritn_dec" in err, True)


def main():
    for name, fn in [
        ("金标准差分", test_gold_standard),
        ("上机差分", test_run_diff),
        ("重定位数学", test_reloc_math),
        ("敌对用例", test_hostile),
        ("PIC 空表活证据", test_pic_empty),
        ("奇长度模块", test_odd_len),
        ("序列化往返", test_roundtrip),
        ("跨模块相对拒绝", test_cross_relative),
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
