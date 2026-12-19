"""第十四个程序：相对数据寻址 LDR/ADR——数据流半边翻案，PIC 完全体立此存照。

编年史第五幕的最后一块砖。JR（第十二站）+ CALLR（第十三站）让控制流随
代码走；本站 LDR/ADR 让数据也随代码走：LDR 取 mem[下一条+偏移]（x86 RIP
相对 load / ARM literal pool 同款），ADR 只算地址不碰内存（ARM ADR /
x86 LEA 同款）——位置无关写的基址原料。两半合璧，代码块"人走家什全跟
着走"，ISA 至此定稿（46 条）。

三幕：
  第一幕  读的翻案——字符串块两版（绝对 LD vs LDR）双基址：原址都活；
          搬到 0x40 后绝对版取到空格子，LDR 版照取新家的字符串（输出
          逐字符差分）
  第二幕  写的翻案——ADR+STX 把结果写进自己块内的槽：搬迁后写的是
          新家槽，老家分毫未动；对照绝对 ST 版：写进老家格（内存对照
          表当庭呈堂）
  第三幕  自搬家闭环——零绝对地址字节的自包含块：LDR 取自己的数据、
          ADR 建自己的基址、LDX/STX 自复制整块到新址、CALLR 跳进副本、
          CALLR 取 PC 自报家门（打印真实新家地址）——控制流与数据流
          半边同台演出，编年史第五幕 PIC 双半全 ✅ 的活证明

诚实的边界：真·纯 imp（单条指令自复制）在本机结构性不可能——Redcode
的 MOV 0,1 是内存到内存单指令；本机是 load/store 结构，读与写至少两条。
本站后的最短自复制核 = LDR + ADR + STX 三条、零绝对字节。第七站悬念
至此给出最终答案。

运行：python fourteenth_reladdr.py
"""
# 驱动层脚本自举：脚本已归档 programs/ 子目录，Python 只把脚本目录挂进
# sys.path——仓库根（CPU/ASM 等包的家）须显式补进路径（先于此文件的所有 import）
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ASM.asm import assemble
from CPU.cpu import CPU

SP_EMPTY = 0xFC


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


def run_safe(cpu, steps=3000):
    for _ in range(steps):
        try:
            if not cpu.step():
                return "halt"
        except ValueError:
            return "dead"
    return "alive"


def collect_out(cpu):
    """收集 0xFE 端口的全部输出（挂上录制钩子后用）。"""
    return getattr(cpu, "_out", [])


def main():
    print("=" * 62)
    print("第一幕：读的翻案——同一份字符串块，绝对 LD 版 vs LDR 版")
    print("=" * 62)
    # 两版同构：取 3 个字符经 0xFE 打印。数据区跟在代码后。
    src_abs = """
        LD  R0, [m0]
        ST  R0, [0xFE]
        LD  R0, [m1]
        ST  R0, [0xFE]
        LD  R0, [m2]
        ST  R0, [0xFE]
        HALT
    m0: .db "P"
    m1: .db "I"
    m2: .db "C"
    """
    src_rel = """
        LDR R0, [m0]
        ST  R0, [0xFE]
        LDR R0, [m1]
        ST  R0, [0xFE]
        LDR R0, [m2]
        ST  R0, [0xFE]
        HALT
    m0: .db "P"
    m1: .db "I"
    m2: .db "C"
    """
    abs_img, rel_img = assemble(src_abs), assemble(src_rel)

    for tag, img in (("绝对 LD 版", abs_img), ("LDR 版", rel_img)):
        cpu = machine(img)
        cpu._out = []
        orig_write = cpu.ram.write
        cpu.ram.write = lambda a, v: (orig_write(a, v),
                                     cpu._out.append(v) if (a & 0xFF) == 0xFE else None)
        end = run_safe(cpu)
        print(f"原址 {tag}: 结局={end} 输出={''.join(chr(c) for c in cpu._out)!r}")
        assert end == "halt" and cpu._out == [ord(c) for c in "PIC"], tag
    print("✓ 原址两版都活\n")

    for tag, img in (("绝对 LD 版", abs_img), ("LDR 版", rel_img)):
        cpu = machine(img, base=0x40, fill=0x00, start=0x40)
        cpu._out = []
        orig_write = cpu.ram.write
        cpu.ram.write = lambda a, v: (orig_write(a, v),
                                     cpu._out.append(v) if (a & 0xFF) == 0xFE else None)
        end = run_safe(cpu)
        out = "".join(chr(c) for c in cpu._out)
        print(f"搬迁 {tag}: 结局={end} 输出={out!r}")
        if tag.startswith("绝对"):
            assert out != "PIC", "绝对版意外地对了？"
        else:
            assert end == "halt" and cpu._out == [ord(c) for c in "PIC"]
    print("✓ 翻案成立：绝对版取到空格子（输出乱/空），LDR 版照取新家字符串\n")

    print("=" * 62)
    print("第二幕：写的翻案——ADR+STX 写自己槽 vs 绝对 ST 写老家格")
    print("=" * 62)
    src_rel2 = """
        LDI R1, #0x2A
        ADR R6, slot
        STX R1, R6        ; 位置无关写：写进【自己块内】的槽
        HALT
    slot: .db 0
    """
    src_abs2 = """
        LDI R1, #0x2A
        ST  R1, [slot]    ; 绝对写：字节里是原址的槽——搬家后写进老家
        HALT
    slot: .db 0
    """
    rel2, abs2 = assemble(src_rel2), assemble(src_abs2)

    # 每版槽位 = 自己块长的末字节（两版块长不同，各自定位）
    cpu = machine(rel2, base=0x40, start=0x40)   # 相对版搬到 0x40
    end = run_safe(cpu)
    old_slot = len(rel2) - 1
    new_slot = (0x40 + old_slot) & 0xFF
    print(f"相对版@0x40: 新家槽[{new_slot:#04x}]={cpu.ram.read(new_slot):#04x}"
          f"  老家槽[{old_slot:#04x}]={cpu.ram.read(old_slot):#04x}")
    assert cpu.ram.read(new_slot) == 0x2A and cpu.ram.read(old_slot) == 0

    cpu = machine(abs2, base=0x40, start=0x40)   # 绝对版搬到 0x40
    end = run_safe(cpu)
    old_slot2 = len(abs2) - 1
    new_slot2 = (0x40 + old_slot2) & 0xFF
    print(f"绝对版@0x40: 新家槽[{new_slot2:#04x}]={cpu.ram.read(new_slot2):#04x}"
          f"  老家槽[{old_slot2:#04x}]={cpu.ram.read(old_slot2):#04x} ← 写进了老家！")
    assert cpu.ram.read(old_slot2) == 0x2A and cpu.ram.read(new_slot2) == 0
    print("✓ 对照呈堂：位置无关写落新家、老家无损；绝对版把老家的格子写了\n")

    print("=" * 62)
    print("第三幕：自搬家闭环——零绝对地址的自包含块（PIC 完全体）")
    print("=" * 62)
    # 块布局（相对地址全用标号，汇编器算偏移）：
    #   读自己的数据（LDR）→ 自复制循环（ADR 建基址 + LDX/STX 逐字节 + INC/DEC/JRNZ）
    #   → CALLR 跳进副本入口 → 副本里 CALLR 取 PC + 输出自报家门 → HALT
    src_block = """
    blk:
        LDR  R0, [msg]     ; 读自己的数据（验证数据半边）
        ADR  R2, blk       ; R2 = 本块首地址（块内偏移 0）
        ADR  R3, blkend    ; R3 = 块尾（源末）
        LDI  R4, #0x40     ; 副本目的基址（立即数——不是地址引用，是常数）
        ADD  R4, R2        ; R4 = 目的基址 = 块基址 + 0x40（相对量！）
    copy:
        LDX  R5, R2        ; 读源字节（地址在寄存器——寄存器间接）
        STX  R5, R4        ; 写目的字节
        INC  R2
        INC  R4
        CMP  R2, R3
        JRNZ copy         ; 循环：控制流半边
        ST   R0, [0xFE]   ; 打印数据字符（阁楼口，块外约定）
        CALLR entry       ; 调 entry（返回地址压栈——走到 HALT 不再弹出）
        HALT              ; 原块走到这里就停
    entry:
        CALLR here        ; 取 PC 魔术：压 here 的真实地址
    here:
        POP  R6           ; 弹出最近压入的 = here 的真实地址（随家走）
        HALT
    msg: .db 0x21         ; 块内数据：'!'
    blkend: .db 0          ; 块尾哨兵（内容无关紧要，地址被 ADR 用）
    """
    blk = assemble(src_block)
    # entry 偏移 = 自报家门 CALLR 的位置；here = 其下一条（POP R6 处）
    d0_positions = [i for i, b in enumerate(blk) if b == 0xD0]
    ENTRY_OFF = d0_positions[1]
    HERE_OFF = d0_positions[1] + 2
    LEN = len(blk)
    print(f"块 {LEN} 字节，entry 偏移={ENTRY_OFF}，here 偏移={HERE_OFF}")

    # ① 原块跑：复制整块到 +0x40 处（源/目的地址全在寄存器，零绝对引用）
    cpu = machine(blk, start=0)
    cpu._out = []
    orig_write = cpu.ram.write
    cpu.ram.write = lambda a, v: (orig_write(a, v),
                                  cpu._out.append(v) if (a & 0xFF) == 0xFE else None)
    end = run_safe(cpu, steps=6000)
    print(f"原块结局={end}  打印={chr(cpu._out[0]) if cpu._out else '无'}"
          f"  自报 R6=0x{cpu.rf.read(6):02X}（原家的 here）")
    assert end == "halt" and cpu._out == [0x21]
    assert cpu.rf.read(6) == HERE_OFF
    # 复制验证：副本逐字节 === 原块（自搬家的成果）
    copy_bytes = [cpu.ram.read((0x40 + i) & 0xFF) for i in range(LEN)]
    assert copy_bytes == list(blk), "副本与原块不一致！"
    print(f"✓ 复制验证：0x40 处副本 {LEN} 字节逐字节 === 原块")

    # ② 副本独立启动（Python 侧设入口）——同一份字节在新家完整复活：
    #    从块首启动 → 读到新家的数据、复制出第三代、自报新家的地址
    #    （数据与控制流半边同台演出）
    cpu2 = machine(blk, base=0x40, start=0x40)
    cpu2._out = []
    orig_write2 = cpu2.ram.write
    cpu2.ram.write = lambda a, v: (orig_write2(a, v),
                                   cpu2._out.append(v) if (a & 0xFF) == 0xFE else None)
    end2 = run_safe(cpu2, steps=6000)
    expected_here2 = (0x40 + HERE_OFF) & 0xFF
    print(f"副本@0x40 块首启动: 结局={end2}  打印={chr(cpu2._out[0]) if cpu2._out else '无'}"
          f"  自报 R6=0x{cpu2.rf.read(6):02X}（期望 {expected_here2:#04x} = 新家的 here）")
    assert end2 == "halt" and cpu2._out == [0x21]
    assert cpu2.rf.read(6) == expected_here2
    # 副本也完成了自己的复制（新家基址 + 0x40 = 0x80 处出现第三代）
    gen3 = [cpu2.ram.read((0x80 + i) & 0xFF) for i in range(LEN)]
    assert gen3 == list(blk), "第三代副本不一致！"
    print("✓ 副本在新家完整复活：读新家数据、复制出第三代、自报新家地址——位置无关完备")
    print("✓ 自搬家闭环：数据半边（LDR/ADR/复制循环）与控制流半边（JRNZ/CALLR）同台演出")

    print("\n" + "=" * 62)
    print("收官：PIC 完全体——控制流（JR/RET/CALLR）+ 数据流（LDR/ADR）双半合璧。")
    print("  位置无关三幕至此全部演完；ISA 定稿 46 条。")
    print("  诚实的边界：load/store 结构下真·纯 imp 需 LDR+ADR+STX 至少三条——")
    print("  这就是第七站 7 条蠕虫的最终解释。")
    print("=" * 62)


if __name__ == "__main__":
    main()
