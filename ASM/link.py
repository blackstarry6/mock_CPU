"""迷你链接器：多个 .om 目标模块 → 一个可执行映像（1960s 链接器线）。

编年史定位：OS/360 linkage editor（1964）的项目重演——绑定时机四谱系
补上"构建时"（编写时化石→翻译时 ASM→**构建时 link**→运行时 PIC）。

三步（与一切真实链接器同骨架）：
  ① 布局 layout   按给定顺序首尾相接定基址——驱动在前（入口 = 首模块
                  = 地址 0，"驱动在前、库在后"的房子规则升格为入口语义）；
                  不补齐不垫字节——机器不要求对齐，金标准差分（与源码
                  拼接版逐字节相同）也不允许垫
  ② 解析 resolve 合并导出符号表：符号 → 基址+模块内偏移；重名指名
                  两个模块；引用查无此人带引用方模块名+偏移——行号在
                  汇编期完成那一刻就消失了，真实 ld 的 "undefined
                  reference" 同样没有行号（错误分层是史实分工）
  ③ 回填 patch    两种修复同一种数学：字节 = (字节 + 位置地址) & 0xFF。
                  refs 字节装占位 0，加解析地址即覆盖；relocs 字节装
                  模块内偏移，加基址即重定位——"加法不覆盖"，与机器
                  8 位加法器共享回绕语义。相对指令（JR/CALLR/LDR/ADR）
                  不在任何表里：链接器一个字节都不碰——PIC 的构建时
                  活证据（fourteenth 运行时证明过的事，这里用账本复验）

总长超 256 字节 → LinkError（地图纪律先行：程序必须整装进 8 位内存）。
CLI：python -m ASM.link 驱动.om 库.om [库2.om …] [--run]
     默认打印链接映像清单（镜像 asm.py），--run 直接上机执行（带跟踪）。
"""
import sys


class LinkError(Exception):
    """链接错误（消息含模块名+偏移——行号信息已随汇编结束消失）。"""


def link(*modules):
    """目标模块序列 → 可执行映像字节列表。首模块必须是驱动（入口=0）。"""
    if not modules:
        raise LinkError("没有可链接的模块")
    # ① 布局：首尾相接，不垫字节
    bases, total = [], 0
    for m in modules:
        if total + len(m.code) > 256:
            raise LinkError(f"装入 {m.name} 后总长 {total + len(m.code)} 字节，"
                            f"超 8 位内存上限 256")
        bases.append(total)
        total += len(m.code)
    # ② 解析：合并符号表（同名导出 = 两个模块抢一个名字）
    resolved, owner = {}, {}
    for m, base in zip(modules, bases):
        for sym, off in m.symbols.items():
            if sym in resolved:
                raise LinkError(f"符号 {sym!r} 重复定义：{owner[sym]} 与 {m.name}")
            resolved[sym] = (base + off) & 0xFF
            owner[sym] = m.name
    for m in modules:
        for r in m.refs:
            if r.sym not in resolved:
                raise LinkError(f"模块 {m.name} 偏移 {r.at:#04x} 引用的符号 "
                                f"{r.sym!r} 无处定义（typo？漏链库？）")
    # ③ 回填：加法不覆盖——refs 加解析地址、relocs 加本模块基址
    image = []
    for m, base in zip(modules, bases):
        seg = list(m.code)
        for r in m.refs:
            seg[r.at] = (seg[r.at] + resolved[r.sym]) & 0xFF
        for at in m.relocs:
            seg[at] = (seg[at] + base) & 0xFF
        image.extend(seg)
    return image


if __name__ == "__main__":
    # CLI：python -m ASM.link 驱动.om 库.om [--run] —— ld 的项目同构
    from CPU.isa import disasm

    from .objfmt import load

    run = "--run" in sys.argv
    files = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(files) < 2:
        print("用法：python -m ASM.link 驱动.om 库.om [库2.om …] [--run]")
        sys.exit(2)

    try:
        image = link(*(load(p) for p in files))
    except LinkError as e:         # 链接错误：打一行就退，不吐 traceback
        sys.exit(f"链接错误：{e}")

    if run:
        from CPU.cpu import CPU

        cpu = CPU(image)
        n, halted = cpu.run(trace=True)
        print(f"\n执行 {n} 条指令，停机={halted}")
        print(f"寄存器：{[cpu.rf.read(i) for i in range(8)]}")
        print(f"标志：  {cpu.flags()}")
        sys.exit(0)

    print(" 地址   机器码     反汇编")
    for i in range(0, len(image) - 1, 2):
        op, arg = image[i], image[i + 1]
        try:
            text = disasm(op, arg)
        except ValueError:
            text = "（数据/非法）"
        print(f"{i:#06x}:  {op:02X} {arg:02X}     {text}")
