"""第十五个程序：多模块链接——dec_io 从"文本拼接库"升级为"目标码库"（.om）。

编年史定位：1960s 链接器线（OS/360 linkage editor，1964）的项目重演——
绑定时机四谱系补上"构建时"：编写时（化石）→翻译时（ASM）→**构建时
（link，本程序）**→运行时（PIC 完全体，fourteenth 已立此存照）。

三幕：
  一、拼接时代回放——assemble(驱动全文 + dec_io 全文)，单模块绝对映像
      （"汇编器顺手做完 ld"a.out 时代的做法，tenth~eleventh 的用法）
  二、模块化时代——两模块各译各的、库落盘 dec_io.om 再读回（"分发"的
      物质形态：库从此是字节+两张账，不再需要源码）、link 三步装配
      （布局/解析/回填）——与第一幕逐字节差分 + 上机差分
  三、立此存照——哪些字节动了：驱动的 3 笔外部欠账（占位 0 → 回填真
      地址）、库的 N 笔搬家说明（+基址，N 由程序现数）；对照纯 PIC 块
      零补丁——绝对库靠账本搬家，PIC 块天生不用修

对应 CLI 工作流（本程序在进程内等价执行，保证确定性）：
  python -m ASM.asm ASM/dec_io.asm --om dec_io.om   # 出库（分发）
  python -m ASM.asm 驱动.asm --om driver.om         # 出驱动
  python -m ASM.link driver.om dec_io.om --run      # 链接 + 上机
"""
# 驱动层脚本自举：脚本已归档 programs/ 子目录，Python 只把脚本目录挂进
# sys.path——仓库根（CPU/ASM 等包的家）须显式补进路径（先于此文件的所有 import）
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import tempfile
from pathlib import Path

from ASM.asm import assemble, assemble_module
from ASM.link import link
from ASM.objfmt import save, load
from CPU.cpu import CPU
from MEM.ram import RAM

TOTAL = 0
FAILS = 0
SP_EMPTY = 0xFC

# 驱动（微 ABI：R5/R6/R7=0/10/48 由驱动设置——它不归库管）：
# 打印 65、换行、lfsr(1)=184 再打印——65 CR 184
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
LIB = (Path(__file__).resolve().parent.parent / "ASM" / "dec_io.asm").read_text(encoding="utf-8")


def check(name, got, want):
    global TOTAL, FAILS
    TOTAL += 1
    mark = "✓" if got == want else "✗"
    print(f"  {mark} {name}")
    if got != want:
        FAILS += 1
        print(f"      got  {got}\n      want {want}")


class _Console(RAM):
    def __init__(self):
        super().__init__()
        self.out = []

    def write(self, addr, value):
        super().write(addr, value)
        if (addr & 0xFF) == 0xFE:
            self.out.append(value)


def run_machine(code):
    cpu = CPU()
    cpu.ram = _Console()
    cpu.ram.load_program(code)
    cpu.clk.attach(cpu.ram)
    n, halted = cpu.run()
    return cpu, n, halted


def ref_lfsr(x):
    """Python 参考实现（与机器零共享代码）：Galois，抽头 0xB8。"""
    return (x >> 1) ^ 0xB8 if x & 1 else x >> 1


def act1():
    print("\n── 第一幕：拼接时代回放（assemble(驱动 + 库全文)，a.out 做法）──")
    code = assemble(DRIVER + LIB)
    cpu, n, h = run_machine(code)
    want = ([ord(c) for c in str(65)] + [13] + [ord(c) for c in str(ref_lfsr(1))])
    check("拼接版·输出 = Python 参考（65 CR 184）", cpu.ram.out, want)
    check("拼接版·停机与 SP 归位", (h, cpu.sp.value), (True, SP_EMPTY))
    print(f"  拼接映像 {len(code)} 字节——单模块、绝对地址、库与驱动同译")
    return code, want


def act2(code_gold, want):
    print("\n── 第二幕：模块化时代（各译各的 → 库落盘 .om → link 三步装配）──")
    drv = assemble_module(DRIVER, "driver")
    lib = assemble_module(LIB, "dec_io")
    with tempfile.TemporaryDirectory() as tmp:
        om_path = Path(tmp) / "dec_io.om"
        save(lib, om_path)                     # ← 分发：库以字节+账本落盘
        text = om_path.read_text(encoding="utf-8")
        print(f"  dec_io.om 开头（人读 JSON——打开即检查）：")
        print("   ", text[:120].replace("\n", "\n    ") + " …")
        lib2 = load(om_path)                   # ← 使用方：只拿到 .om，无源码
        linked = link(drv, lib2)               # ← 链接器三步：布局/解析/回填
    check("金标准·链接版与拼接版逐字节相同", linked, code_gold)
    cpu, n, h = run_machine(linked)
    check("链接版·输出与拼接版一致", cpu.ram.out, want)
    check("链接版·停机与 SP 归位", (h, cpu.sp.value), (True, SP_EMPTY))
    print(f"  布局：驱动 {len(drv.code)}B@0x00 + 库 {len(lib.code)}B@"
          f"{len(drv.code):#04x}，共 {len(linked)} 字节，无垫字节")


def act3():
    print("\n── 第三幕：立此存照——搬家时哪些字节动了 ──")
    drv = assemble_module(DRIVER, "driver")
    lib = assemble_module(LIB, "dec_io")
    linked = link(drv, lib)
    base = len(drv.code)

    # 驱动段：只有外部欠账从占位 0 变成回填值，其余一字节不动
    changed_drv = sorted(r.at for r in drv.refs)
    for i in range(base):
        if i in changed_drv:
            print(f"    驱动[{i:#04x}] {drv.code[i]:#04x} → {linked[i]:#04x}"
                  f"  ← 欠账回填（{[r.sym for r in drv.refs if r.at == i][0]}）")
    check("驱动段·未记账字节零改动",
          all(drv.code[i] == linked[i] for i in range(base)
              if i not in changed_drv), True)
    check("驱动段·被改笔数 = CALL 条数",
          len(changed_drv), sum(1 for b in drv.code if b == 0xE0))
    # 三笔回填值对账：= 库基址 + 模块内符号偏移（现算，不手写）
    for r in drv.refs:
        check(f"回填·{r.sym}@{r.at:#04x}",
              linked[r.at], (base + lib.symbols[r.sym]) & 0xFF)

    # 库段：N 笔搬家说明逐字节恰 +基址，其余一字节不动
    n_reloc = 0
    for i in range(len(lib.code)):
        if i in lib.relocs:
            n_reloc += 1
            assert linked[base + i] == (lib.code[i] + base) & 0xFF
        else:
            assert linked[base + i] == lib.code[i]
    print(f"    库段：{n_reloc} 笔重定位全部按账本 +基址，其余 "
          f"{len(lib.code) - n_reloc} 字节原样")
    check("库段·重定位笔数 = 账本长度", n_reloc, len(lib.relocs))

    # 对照组：纯 PIC 块——无账可记，链接器一个字节都不碰
    pic = assemble_module("LDR R1, [msg]\nADR R2, msg\nHALT\nmsg: .db 7", "pic")
    check("对照·纯 PIC 块两账皆空", (pic.refs, pic.relocs), ([], []))
    img = link(assemble_module("JMP 3\n.db 0", "leader"), pic)
    check("对照·任意基址字节零改动", img[3:3 + len(pic.code)], pic.code)
    print("    ——绝对库靠账本搬家；PIC 块天生不用修（构建时的活证据）")


def ledger():
    print("\n" + "═" * 62)
    print(f"三幕 {TOTAL} 项断言，{'全部通过 ✓' if FAILS == 0 else f'{FAILS} 项失败 ✗'}")
    print("账本：复用单元从\"有组织的文字\"升格为\"字节 + 元数据\"——")
    print("  库不再以源码形态复用（.asm 文本拼接），而以 .om 目标码分发；")
    print("  绑定时机四谱系集齐：编写时→翻译时→构建时（本站）→运行时（PIC）；")
    print("  金标准差分：模块化装配与源码拼接两条独立路径产出逐字节相同。")


def main():
    print("═" * 62)
    print("第十五幕：多模块链接——1960s 链接器线的项目重演")
    code_gold, want = act1()
    act2(code_gold, want)
    act3()
    ledger()


if __name__ == "__main__":
    main()
