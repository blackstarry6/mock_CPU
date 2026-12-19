"""第十三个程序：相对调用 CALLR——取 PC 魔术从半成功到全成功。

编年史第五幕的第二块砖（控制流半边收尾）：CALL 把"压返回地址"和"跳
绝对目标"捆在一起卖——前者天然位置无关（返回地址由硬件按 PC+2 现算），
后者把代码钉死在出生地。twelfth 第三幕用绝对 CALL 取 PC：值取对了，
控制流却被拐回原址，原址一炸副本即死——半成功。CALLR = CALL 的压栈半
+ JR 的相对半（0xD0：压返回地址 + 跳下一条+带符号偏移），调用从此随
代码走——位置无关的控制流三件套（跳 JR、返回 RET、调用 CALLR）齐了。
史实同款：x86 近调用 E8 rel32、ARM BL 一律 PC 相对。

三幕：
  第一幕  复现半成功——绝对 CALL 版取 PC 作对照组：原址跑值对、停机
          正常；同一字节搬到 0x40，CALL 的目标字节仍指出生地，旧址
          铺炸弹，副本一调即死（twelfth 第三幕的翻拍）
  第二幕  翻案——CALLR 版同一程序同一字节：原址与 0x40 副本都活，
          且搬迁后 R0 取到的自动是新家地址（"值"与"工具"都随代码走）
  第三幕  PIC 块闭环——CALLR 递归求和 + JR 族分支 + CALLR 取 PC 的
          自包含块，LFSR 抽三个基址烧写运行：三次行为一致（R1=15、
          R2=基址+here 偏移、SP 归位、停机）——控制流半边完全体立此
          存照；数据半边（相对数据寻址）仍缺，留白明示——下一站

运行：python thirteenth_callr.py
"""
# 驱动层脚本自举：脚本已归档 programs/ 子目录，Python 只把脚本目录挂进
# sys.path——仓库根（CPU/ASM 等包的家）须显式补进路径（先于此文件的所有 import）
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ASM.asm import assemble
from CPU.cpu import CPU

BOMB = 0xD1         # 非法操作码当炸弹（CALLR 的邻座 0xD1 尚未出生）
SP_EMPTY = 0xFC
SP_ONE = 0xFB       # 取 PC 魔术读栈不弹：一次调用后栈顶留在此格


def machine(image, base=0, fill=0, start=None):
    """铺好内存的 CPU：image 烧在 base 起，fill 铺底，start 设入口。"""
    cpu = CPU()
    cpu.ram.data[:] = [fill] * len(cpu.ram.data)
    for i, b in enumerate(image):
        cpu.ram.data[(base + i) & 0xFF] = b
    if start is not None:
        cpu.pc.load(start)
        cpu.clk.tick()
    return cpu


def run_safe(cpu, steps=2000):
    """跑至多 steps 拍：踩炸弹返回 'dead'、停机返回 'halt'、否则 'alive'。"""
    for _ in range(steps):
        try:
            if not cpu.step():
                return "halt"
        except ValueError:
            return "dead"
    return "alive"


# 取 PC 魔术的两版剧本（除调用指令外逐字节同构）：
#   绝对版：CALL here（目标字节写死原址） / 相对版：CALLR here（偏移随块走）
#   here: LD R0,[0xFB] 读栈顶——栈顶正是 CALL/CALLR 压的返回地址 = here 的地址
SRC_ABS = """
        CALL here
    here:
        LD  R0, [0xFB]
        HALT
"""
SRC_REL = """
        CALLR here
    here:
        LD  R0, [0xFB]
        HALT
"""


def main():
    print("=" * 62)
    print("第一幕：复现半成功——绝对 CALL 版取 PC（twelfth 第三幕翻拍）")
    print("=" * 62)
    abs_img = assemble(SRC_ABS)
    print(f"绝对版字节: {' '.join(f'{b:02X}' for b in abs_img)}")

    cpu = machine(abs_img)                       # 原址：炸弹场上烧块
    end = run_safe(cpu)
    print(f"原址运行: 结局={end}  R0=0x{cpu.rf.read(0):02X}"
          f"（取到 here 的地址 0x02——值是对的）")
    assert end == "halt" and cpu.rf.read(0) == 0x02 and cpu.sp.value == SP_ONE
    print("✓ 原址全对：值对、停机（取 PC 读栈不弹，SP 停在栈顶格）")

    cpu = machine(abs_img, base=0x40, fill=BOMB, start=0x40)   # 副本入口 0x40，旧址是炸弹场
    end = run_safe(cpu)
    print(f"搬迁运行: 结局={end}"
          f"——CALL 目标字节仍指 0x02（出生地），旧址即炸弹场")
    assert end == "dead"
    print("✓ 半成功复现：值还没来得及取，控制流先被拐回原址炸死\n")

    print("=" * 62)
    print("第二幕：翻案——CALLR 版，同一字节原址与副本都活")
    print("=" * 62)
    rel_img = assemble(SRC_REL)
    print(f"相对版字节: {' '.join(f'{b:02X}' for b in rel_img)}"
          f"（与绝对版只差第一格：D0 vs E0+地址）")

    cpu = machine(rel_img)
    end = run_safe(cpu)
    print(f"原址运行: 结局={end}  R0=0x{cpu.rf.read(0):02X}")
    assert end == "halt" and cpu.rf.read(0) == 0x02 and cpu.sp.value == SP_ONE

    cpu = machine(rel_img, base=0x40, fill=BOMB, start=0x40)   # ★ 同一字节搬 0x40
    end = run_safe(cpu)
    print(f"搬迁运行: 结局={end}  R0=0x{cpu.rf.read(0):02X}"
          f"（=新家的 here 地址 0x42——值自动跟着代码走）")
    assert end == "halt" and cpu.rf.read(0) == 0x42 and cpu.sp.value == SP_ONE
    print("✓ 翻案成立：值与工具都随代码走——取 PC 魔术全成功\n")

    print("=" * 62)
    print("第三幕：PIC 块闭环——LFSR 三基址，三次行为逐字节一致")
    print("=" * 62)
    blk_src = """
        LDI R0, #5
        LDI R1, #0
        LDI R5, #0
        CALLR sum            ; 相对调用递归求和（栈自动记路）
        CALLR here           ; 取 PC：压 here 的真实地址
    here:
        LD  R2, [0xFB]       ; R2 = here 的当前地址（搬迁后自动是新家）
        HALT
    sum:
        CMP R0, R5
        JRZ done             ; JR 族分支——同样位置无关
        ADD R1, R0
        DEC R0
        CALLR sum
    done:
        RET
    """
    blk = assemble(blk_src)
    here_off = blk.index(0x12)          # LD R2 的操作码出现处即 here 的偏移
    print(f"自包含块 {len(blk)} 字节（CALLR×3 + JRZ + 取 PC），here 偏移 = {here_off}")

    x = 0x2A                            # LFSR 抽三个互异基址（块 0x1A 字节，避开 I/O 阁楼）
    bases = []
    while len(bases) < 3:
        x = (x * 5 + 1) & 0xFF
        b = x & 0x7F                    # ≤ 0x7F：块+栈余量安全
        if b not in bases and b + len(blk) <= 0xF0:
            bases.append(b)
    print(f"LFSR 抽中基址: {[hex(b) for b in bases]}")

    for base in bases:
        cpu = machine(blk, base=base, fill=BOMB, start=base)
        end = run_safe(cpu)
        got = (end, cpu.rf.read(1), cpu.rf.read(2), cpu.sp.value)
        want = ("halt", 15, (base + here_off) & 0xFF, SP_ONE)
        print(f"基址 0x{base:02X}: 结局={end}  R1={cpu.rf.read(1)}"
              f"  R2=0x{cpu.rf.read(2):02X}（=基址+{here_off}）  SP=0x{cpu.sp.value:02X}")
        assert got == want, f"基址 0x{base:02X}: got {got}, want {want}"
    print("✓ 三基址行为逐字节一致：递归、分支、取 PC 全部位置无关")

    print("\n" + "=" * 62)
    print("收官：位置无关的控制流三件套已齐——")
    print("  跳转 JR 族（第十二站）· 返回 RET（天生位置无关）· 调用 CALLR（本站）")
    print("  编年史第五幕控制流半边合璧；数据半边（相对数据寻址）是最后一块砖")
    print("=" * 62)


if __name__ == "__main__":
    main()
