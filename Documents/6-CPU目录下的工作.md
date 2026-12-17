[TOC]

# 概述

```python
mock_CPU/
├── ALU/ COMB/ SEQ/ MEM/     # 四个部件包保持只读复用，本阶段零改动
├── CPU/                     # 新目录：集成与控制
│   ├── __init__.py
│   ├── isa.py               # 指令集定义：编码格式、操作码表、助记符
│   ├── control.py           # 控制器：操作码 → 控制信号；CMP/INC/DEC 在这里
│   ├── cpu.py               # 整机：部件接线 + step()/run()（一拍一条指令）
│   └── test_cpu.py          # 差分测试：程序执行结果对照 Python 计算
```

**规格和实现是两样东西**。isa.py 是“指令集手册”（纯数据：编码表、助记符），control.py 是“微架构”（怎么执行）。真实世界正是这样分的：x86 指令集手册由 Intel 出版，但同一套 ISA 被 Intel 和 AMD 用完全不同的微架构实现过。

- isa.py 无依赖、可独立穷举测试（每个操作码编解码往返）
- 阶段四的汇编器只需 import isa.py，不用拖上整个控制器
- 将来想换实现（比如做多周期版 CPU），isa.py 可以一字不动







## isa.py —— 定“语言”

- **指令格式：统一双字节**——每条指令 = 操作码字节 + 操作数字节。取指固定读两字节、PC 固定 +2，控制器逻辑最简。代价是个别指令浪费一个字节（如 INC），但清晰度最佳；变长编码留作后续工作。
- 操作码分配：

```
0x00-0x07  LDI Ri, imm     立即数装载
0x08-0x0F  MOV Rd, Rs      寄存器间传送
0x10-0x17  LD  Rd, [addr]  从内存读
0x18-0x1F  ST  Rs, [addr]  往内存写

0x20-0x57  ADD/SUB/AND/OR/XOR/MUL/CMP Rd,Rs（7 种运算 × 8 目标寄存器）
0x58-0x77  INC/DEC/SHL/SHR Ri（4 种单目 × 8 寄存器）
0x78-0x7F  JMP/JZ/JNZ/JC/JNC/JN/JNN/JV [target]（8 条绝对跳转）

0xF0       HALT（停机）
0xF8       预留：DIV（对齐史实——6502/Z80 均无硬件除法，将来扩展）
```

> **区段连续，译码即范围判断**：操作码空间按功能聚成连续区段，decode()依次比较区间即可分流；真实 CPU 的操作码空间同样按功能聚类（x86 的算术变体挤在固定区段）。
>
> 0x80-0xEF 整片留白——后来的新指令族全部落进这道缝
>
> （PUSH/POP 0x80、LDX/STX 0x90、ADC/SBB 0xA0、NOT/ROL/ROR 0xB0、JR 0xC8、CALL/RET 0xE0），首地图一次未动。

- 附助记符常量和“助记符 → 机器码字节”的编码辅助函数，让测试程序可读（迷你汇编器的雏形，正式版在后续完成）。



## control.py —— 定“指挥”

- 核心是一张**操作码 → 控制信号表**：这条指令 ALU 做什么、结果写不写回 RF、要不要写 RAM、PC 下一拍来自 +2 还是跳转目标、要不要更新标志
- **行为级实现（查找表），刻意不走门级**——理由与 DFF、RAM 相同：真实 CPU 的控制器本来就是微程序 ROM 或 PLA，查找表就是“微程序 ROM”的软件镜像；门级译码已经在 RF 寻址里体现过了，这里再搭一层属于错位
- CMP/INC/DEC 的派生逻辑在此：CMP 调 `alu("SUB")` 取标志丢结果；INC/DEC 调 `alu("ADD"/"SUB", a, 1)`



## cpu.py —— 定“整机”

- 实例化五件套（Clock、PC、RF、RAM、标志位持有者），全部挂在同一 Clock下
- `step()` 严格走时序纪律：① 取指（RAM 组合读两个字节）→ ② 译码（查控制表）→ ③ 执行（RF 组合读操作数 → ALU → `d()`/`write()` 声明写）→ ④ PC 声明下一拍（+2 或 load 目标）→ ⑤ `clk.tick()` 统一提交
- 建模说明会写进 docstring：**“一拍一条指令”是对机器周期的抽象**——真机取指要多拍，我们的行为级 RAM 允许一拍内组合读两字节
- `run()` 循环执行到 HALT 或指令数上限





## test_cpu.py —— 定“证明”

- 数据通路往返：LDI → MOV → ST → LD 的存取正确性
- 每类指令的基本行为 + CMP/INC/DEC + 各种条件跳转的真假分支各走一遍
- **循环程序差分**（重头戏）：累加 1..n、循环加法模拟乘法（随机操作数）、斐波那契——机器跑出的结果与 Python 直接算的对账
- 边界：HALT、PC 回绕、同拍读写旧值语义在整机下依然成立





# CPU目录下的具体工作

## `__init__.py`

CPU：集成与控制包（ISA → 控制器 → 整机）。



## `isa.py`

- 操作码按功能分段：0x0x 传送 / 0x2x 算逻 / 0x58 单目 / 0x78 跳转 / 0xF0 停机 / 0xF8 预留 DIV；24 种助记符
- 八个 `I_*` 汇编辅助函数（助记符 → 两字节机器码）+ `decode`（译码回结构化字段）+ `disasm`（反汇编，供跟踪输出）

| 区段                         | 公式                                | 例子                       |
| ---------------------------- | ----------------------------------- | -------------------------- |
| 0x00–0x07 LDI Ri, imm        | 0x00 \| rd，操作数字节=立即数       | LDI R3, #90 → [0x03, 0x5A] |
| 0x08–0x0F MOV Rd, Rs         | 0x08 \| rd，操作数字节=Rs           | MOV R5, R0 → [0x0D, 0x00]  |
| 0x10–0x17 LD Rd,[addr]       | 0x10 \| rd，操作数字节=地址         |                            |
| 0x18–0x1F ST Rs,[addr]       | 0x18 \| rs，操作数字节=地址         |                            |
| 0x20–0x57 算逻 7 种×8 寄存器 | 0x20 + (idx<<3) + rd，操作数字节=Rs | CMP R0,R1 → [0x50, 0x01]   |
| 0x58–0x77 单目 4 种×8 寄存器 | 0x58 + (idx<<3) + r，操作数字节弃用 |                            |
| 0x78–0x7F 跳转 8 种          | 0x78 \| cond，操作数字节=目标地址   |                            |
| 0xF0 HALT / 0xF8 预留 DIV    |                                     |                            |

注意算逻/单目区段用了**算术加法**而不是按位或。CMP 的 idx=6，`6<<3=48=0x30` 本身已含 0x20 那一位，再和基址 0x20 做“或”不会进位，编码就坍缩撞车（CMP 变 AND）。**根本原因是 decode 用减法还原（(op-0x20)>>3），所以 encode 必须用加法构造——编码与译码必须互为逆运算**。

八个 `I_*` 函数各返回**恰好两个元素的列表**——这个约定让测试程序可以用 `+` 直接拼接：`isa.I_LDI(0,5) + isa.I_ALU("ADD",1,0) + isa.I_HALT()` 就是完整程序。所有寄存器参数都 `& 7` 截断，防止手滑把 LDI R9 编码成 MOV。`MNEMONICS` 元组是 24 个助记符的唯一权威清单，后面拿它和控制表对账。

对于`decode`，它按区段顺序做范围判断，返回三元组 `(助记符, 寄存器, 其他字段)`。精髓在于**第三个字段是“多义的”**——含义随类别变化：LDI 是立即数、MOV/ALU 是源寄存器、LD/ST 是地址、跳转是目标、单目是 None。这样一层译码就覆盖全部 24 种指令，不用为每类写单独的解析器。区段之外的编码（含预留的 0xF8）**抛 ValueError 而不是静默跳过**——写错了程序要炸得响，这是调试友好的选择。

对于`disasm`，它把两字节翻译回人类可读的一行（`LDI R3, #90`、`JNZ 0x42`），格式约定 `#`=立即数、`[]`=地址。它不参与执行，是 `cpu.run(trace=True)` 跟踪输出的原料。

```python
"""
统一双字节指令：[操作码][操作数字节]。
操作码按功能分段，寄存器编码进操作码低位（3 位，R0~R7）。
编码约定：imm/addr/target 占满操作数字节；Rs 编码在操作数字节低 3 位。
"""


OP_HALT = 0xF0
OP_DIV_RESERVED = 0xF8 # 预留：将来扩展除法
#各类型指令的开始地址
_LDI_BASE, _MOV_BASE, _LD_BASE, _ST_BASE = 0x00, 0x08, 0x10, 0x18
_ALU_BASE, _UN_BASE, _JMP_BASE = 0x20, 0x58, 0x78

ALU_OPS = ("ADD", "SUB", "AND", "OR", "XOR", "MUL", "CMP")
UN_OPS = ("INC", "DEC", "SHL", "SHR")
JUMPS = ("JMP", "JZ", "JNZ", "JC", "JNC", "JN", "JNN", "JV")
MNEMONICS = ("LDI", "MOV", "LD", "ST") + ALU_OPS + UN_OPS + JUMPS + ("HALT",)


# ---------- 汇编辅助：助记符 → 机器码（每条两字节） -----
def I_LDI(rd, imm):
    return [_LDI_BASE | (rd & 7), imm & 0xFF]
 
def I_MOV(rd, rs):
    return [_MOV_BASE | (rd & 7), rs & 7]
 
def I_LD(rd, addr):
    return [_LD_BASE | (rd & 7), addr & 0xFF]
 
def I_ST(rs, addr):
    return [_ST_BASE | (rs & 7), addr & 0xFF]
 
def I_ALU(name, rd, rs):
    # return [_ALU_BASE | (ALU_OPS.index(name) << 3) | (rd & 7), rs & 7]
    # 用加法而非按位或拼接：idx<<3 的高位可能与基址位重叠，或运算会踩踏
	return [_ALU_BASE + (ALU_OPS.index(name) << 3) + (rd & 7), rs & 7]
 
def I_UN(name, r):
    # return [_UN_BASE | (UN_OPS.index(name) << 3) | (r & 7), 0]
     return [_UN_BASE + (UN_OPS.index(name) << 3) + (r & 7), 0]
 
def I_JMP(name, target):
    return [_JMP_BASE | JUMPS.index(name), target & 0xFF]
 
def I_HALT():
    return [OP_HALT, 0]



# ---------- 译码：机器码 → 结构化字段 ----------
def decode(op, arg):
    """(操作码, 操作数字节) → (助记符, 寄存器, 其他字段)。
 
    其他字段的含义随类别变化：LDI=立即数，MOV=源寄存器，LD/ST=地址，
    ALU=源寄存器，单目=None，跳转=目标地址，HALT=None。
    非法操作码抛 ValueError。
    """
    if 0x00 <= op <= 0x07:
        return "LDI", op & 7, arg & 0xFF
    if 0x08 <= op <= 0x0F:
        return "MOV", op & 7, arg & 7
    if 0x10 <= op <= 0x17:
        return "LD", op & 7, arg & 0xFF
    if 0x18 <= op <= 0x1F:
        return "ST", op & 7, arg & 0xFF
    if _ALU_BASE <= op <= _ALU_BASE + len(ALU_OPS) * 8 - 1:
        return ALU_OPS[(op - _ALU_BASE) >> 3], op & 7, arg & 7
    if _UN_BASE <= op <= _UN_BASE + len(UN_OPS) * 8 - 1:
        return UN_OPS[(op - _UN_BASE) >> 3], op & 7, None
    if _JMP_BASE <= op <= 0x7F:
        return JUMPS[op - _JMP_BASE], None, arg & 0xFF
    if op == OP_HALT:
        return "HALT", None, None
    raise ValueError(f"非法操作码 0x{op:02X}")
 
 
def disasm(op, arg):
    """反汇编一行（调试/跟踪用）。"""
    name, reg, other = decode(op, arg)
    if name == "LDI":
        return f"LDI R{reg}, #{other}"
    if name == "MOV":
        return f"MOV R{reg}, R{other}"
    if name == "LD":
        return f"LD  R{reg}, [{other:#04x}]"
    if name == "ST":
        return f"ST  R{reg}, [{other:#04x}]"
    if name in ALU_OPS:
        return f"{name} R{reg}, R{other}"
    if name in UN_OPS:
        return f"{name} R{reg}"
    if name in JUMPS:
        return f"{name} {other:#04x}"
    return "HALT"
```

若当初真用按位或，踩踏的远不止 CMP。两个家族的完整灾情：

```
ALU 家族：基址 0x20 = 0b0010_0000（只有 bit5）
  ADD idx=0 → 0x00 不碰 bit5 → 安全（| 与 + 等价）
  SUB idx=1 → 0x08 不碰 bit5 → 安全
  AND idx=2 → 0x10 不碰 bit5 → 安全
  OR  idx=3 → 0x18 不碰 bit5 → 安全
  XOR idx=4 → 0x20 正是 bit5 → 0x20|0x20=0x20 → 塌进 ADD 的地盘
  MUL idx=5 → 0x28 含 bit5  → 0x20|0x28=0x28 → 塌进 SUB 的地盘
  CMP idx=6 → 0x30 含 bit5  → 0x20|0x30=0x30 → 塌进 AND 的地盘
```

```
UN 家族：基址 0x58 = 0b0101_1000（bit6、bit4、bit3 已置位）——重灾区
  INC idx=0 → 0x00 无位可碰 → 0x58+r ✓
  DEC idx=1 → 0x08 就是 bit3   → 0x58|0x08 = 0x58 → 塌回 INC
  SHL idx=2 → 0x10 就是 bit4   → 0x58|0x10 = 0x58 → 塌回 INC
  SHR idx=3 → 0x18 就是 bit4+3 → 0x58|0x18 = 0x58 → 塌回 INC

  四条指令若用 |，机器码全部相同——不是踩别人，是自家兄弟叠成一摞
```

定律：`|` 只置位、不进位——想置的位若已被基址占着，等于白置；`+` 会进位，位满了向上冲出新高地。字段区互不重叠时两者等价（LDI/MOV/JMP 至今安全地用 `|`），重叠时只有 `+` 是对的。这类缺陷的阴险处正在于此：对幸运的
指令全对，只在位型重叠处精确爆炸——逐条手测容易漏网，全量编解码往返
才是照妖镜。





## `control.py`

- 24 行“微程序表”：每条指令一行 namedtuple 控制信号（a_from / alu_op / b_from / dest / flags / jump），指令语义全部浓缩在这一张表里
- 派生指令如约落地：**CMP = SUB 但 dest=None**（算完即丢、只留标志），**INC/DEC = B 端接常数 1 的 ADD/SUB**
- `condition_met()` 组合判断 8 种跳转条件；验证了 `isa.MNEMONICS` 与 `control.MICROCODE` 两张表严格对齐（每个助记符都有控制信号）

| 信号   | 回答的问题           | 取值                           |
| ------ | -------------------- | ------------------------------ |
| a_from | A 操作数从哪来       | IMM / MEM / RF_SELF / RF_OTHER |
| alu_op | 要不要过 ALU、做哪种 | None=直通 / ADD/SUB/...        |
| b_from | B 操作数从哪来       | ONE / RF_OTHER / None          |
| dest   | 结果送到哪           | RF / MEM / None=丢弃           |
| flags  | 更新标志位吗         | bool                           |
| jump   | PC 下一拍怎么定      | None=+2 / 条件名 / "HALT"      |

清楚这六个字段，就能用**同一套动作**执行任何指令。

```python
"""
控制器：助记符 → 控制信号（"微程序 ROM"的软件镜像）。

真实 CPU 的控制器是微程序 ROM 或 PLA 查表；本模块用一张查找表把每条指令翻译成统一的一组控制信号，cpu.step() 作为通用执行引擎消费它们——指令的全部"语义"浓缩在下表，一行就是一条指令。

控制信号的含义：
  a_from  A 操作数来源：IMM=操作数字节 / MEM=内存[操作数字节] 
  /RF_SELF=操作码低 3 位指定的寄存器（读-改-写目的；ST 时为源寄存器）
  /RF_OTHER=操作数字节指定的寄存器，占第二字节的后3位
  alu_op  要做的 ALU 运算；None=数据直通（不经 ALU）
  b_from  B 操作数来源：ONE=常数 1 / RF_OTHER=寄存器 / None=不用
  dest    结果去向：RF=写回寄存器 / MEM=写内存 / None=丢弃（如 CMP）
  flags   是否更新标志位
  jump    跳转条件名；None=顺序执行（PC+2）；"HALT"=停机

"""
from collections import namedtuple
 
Signals = namedtuple("Signals", "a_from alu_op b_from dest flags jump")
 
MICROCODE = {
    # ---- 数据传送：直通，不动标志 ----
    "LDI": Signals("IMM",       None, None,      "RF",  False, None),
    "MOV": Signals("RF_OTHER",  None, None,      "RF",  False, None),
    "LD":  Signals("MEM",       None, None,      "RF",  False, None),
    "ST":  Signals("RF_SELF",  None, None,      "MEM", False, None),
    # ---- 算术逻辑：经 ALU，更新标志 ----
    "ADD": Signals("RF_SELF", "ADD", "RF_OTHER", "RF", True, None),
    "SUB": Signals("RF_SELF", "SUB", "RF_OTHER", "RF", True, None),
    "AND": Signals("RF_SELF", "AND", "RF_OTHER", "RF", True, None),
    "OR":  Signals("RF_SELF", "OR",  "RF_OTHER", "RF", True, None),
    "XOR": Signals("RF_SELF", "XOR", "RF_OTHER", "RF", True, None),
    "MUL": Signals("RF_SELF", "MUL", "RF_OTHER", "RF", True, None),
    "CMP": Signals("RF_SELF", "SUB", "RF_OTHER", None, True, None),  # 减法不写回
    # ---- 单目：派生指令（复用 ALU；INC/DEC 把常数 1 接到 B 端）----
    "INC": Signals("RF_SELF", "ADD", "ONE", "RF", True, None),
    "DEC": Signals("RF_SELF", "SUB", "ONE", "RF", True, None),
    "SHL": Signals("RF_SELF", "SHL", None, "RF", True, None),
    "SHR": Signals("RF_SELF", "SHR", None, "RF", True, None),
    # ---- 跳转：无运算无写回，读当前标志定去留 ----
    "JMP": Signals(None, None, None, None, False, "JMP"),
    "JZ":  Signals(None, None, None, None, False, "JZ"),
    "JNZ": Signals(None, None, None, None, False, "JNZ"),
    "JC":  Signals(None, None, None, None, False, "JC"),
    "JNC": Signals(None, None, None, None, False, "JNC"),
    "JN":  Signals(None, None, None, None, False, "JN"),
    "JNN": Signals(None, None, None, None, False, "JNN"),
    "JV":  Signals(None, None, None, None, False, "JV"),
    # ---- 停机：把时钟关掉 ----
    "HALT": Signals(None, None, None, None, False, "HALT"),
}
 
 
def signals(name):
    """查"微程序表"。未知指令抛 ValueError。"""
    try:
        return MICROCODE[name]
    except KeyError:
        raise ValueError(f"未知指令 {name}") from None
 
 
def condition_met(cond, flags):
    """跳转条件判断（组合逻辑）：flags 为当前标志位字典。"""
    Z, N, C, V = flags["Z"], flags["N"], flags["C"], flags["V"]
    return {
        "JMP": True,
        "JZ": Z == 1, "JNZ": Z == 0,
        "JC": C == 1, "JNC": C == 0,
        "JN": N == 1, "JNN": N == 0,
        "JV": V == 1,
    }[cond]
 
```



## `cpu.py`

- 整机 = 五件套接线：Clock 挂 PC、寄存器堆、RAM 和**四颗 DFlipFlop 存标志位**（Z/N/C/V 也走时序纪律——只有标志类指令才 `d()` 它们）
- `step()` 五步走：取指（组合读两字节）→ 译码 → 执行（`_pick_a`/`_pick_b` 按控制信号选操作数，ALU 或直通，`write()` 声明）→ PC 声明（顺序 +2 经 add8、跳转 load、HALT 停时钟）→ `clk.tick()` 统一提交
- cpu.py 只用了各部件的公开接口

```python
"""
8 位 CPU 整机：部件接线 + 一拍一条指令的执行引擎。
"一拍"是对机器周期的抽象：取指、译码、执行、PC 更新在一拍内完成（行为级 RAM 允许一拍内组合读两个字节；真机每拍只能访存一次）。
一拍内严格走时序纪律：读旧值 → 组合计算 → d()/write() 声明 →
clk.tick() 统一提交——同拍一致性由结构保证。

HALT 的语义是"停时钟"：仿真层布尔标志，不经时钟纪律。
"""

from ALU.alu import alu
from ALU.full_adder import add8
from SEQ.dff import DFlipFlop, Clock
from SEQ.pc import ProgramCounter
from SEQ.register_file import RegisterFile
from MEM.ram import RAM
from . import isa, control



class CPU:
    def __init__(self, program=None, base=0):
        self.clk = Clock()
        self.pc = ProgramCounter()
        self.rf = RegisterFile()
        self.ram = RAM()
        self.flag_z, self.flag_n = DFlipFlop(), DFlipFlop()
        self.flag_c, self.flag_v = DFlipFlop(), DFlipFlop()
        self.halted = False
        self.instr_count = 0
        if program:
            self.ram.load_program(program, base)
        self.clk.attach(self.pc, self.rf, self.ram,
                        self.flag_z, self.flag_n, self.flag_c, self.flag_v)
 
    # ---- 状态观察（组合读） ----
 
    def flags(self):
        return {"Z": self.flag_z.q, "N": self.flag_n.q,
                "C": self.flag_c.q, "V": self.flag_v.q}
 
    def state(self):
        """整机状态快照（调试/测试用）。"""
        return {
            "pc": self.pc.value,
            "regs": [self.rf.read(i) for i in range(8)],
            "flags": self.flags(),
            "halted": self.halted,
            "instrs": self.instr_count,
        }
 
    # ---- 执行 ----
 
    def step(self):
        """执行一条指令（取指→译码→执行→PC→统一提交）。已停机返回 False。"""
        if self.halted:
            return False
        # ① 取指：组合读两个字节（统一双字节格式）
        op = self.ram.read(self.pc.value)
        arg = self.ram.read(self.pc.value + 1)
        # ② 译码：ISA 字段 + 控制信号
        name, reg, other = isa.decode(op, arg)
        sig = control.signals(name)
        # ③ 执行：取操作数 → ALU/直通 → 声明写
        result, fl = self._pick_a(sig, reg, other), None
        if sig.alu_op is not None:
            b = self._pick_b(sig, other)
            result, fl = alu(sig.alu_op, result, b)
            if sig.flags:
                self._stage_flags(fl)
        if sig.dest == "RF":
            self.rf.write(reg, result)
        elif sig.dest == "MEM":
            self.ram.write(other, result)
        # ④ PC 下一拍：停机 / 跳转 / 顺序 +2（经加法器，255 回绕）
        if sig.jump == "HALT":
            self.halted = True
            return False
        elif sig.jump is not None and control.condition_met(sig.jump, self.flags()):
            self.pc.load(other)
        else:
            nxt, _, _ = add8(self.pc.value, 2)
            self.pc.load(nxt)
        # ⑤ 统一提交
        self.clk.tick()
        self.instr_count += 1
        return True
 
    def run(self, max_instr=10000, trace=False):
        """执行到 HALT 或指令数上限（防死循环）。返回 (执行指令数, 是否正常停机)。"""
        n = 0
        while n < max_instr:
            if trace:
                op = self.ram.read(self.pc.value)
                arg = self.ram.read(self.pc.value + 1)
                print(f"[{self.pc.value:3d}] {isa.disasm(op, arg):<15} "
                      f"regs={[self.rf.read(i) for i in range(8)]} {self.flags()}")
            if not self.step():
                break
            n += 1
        return n, self.halted
 
    # ---- 内部：操作数选择与标志登记 ----
 
    def _pick_a(self, sig, reg, other):
        if sig.a_from == "IMM":
            return other
        if sig.a_from == "MEM":
            return self.ram.read(other)
        if sig.a_from == "RF_SELF":
            return self.rf.read(reg)
        if sig.a_from == "RF_OTHER":
            return self.rf.read(other & 7)
        return None
 
    def _pick_b(self, sig, other):
        if sig.b_from == "ONE":
            return 1
        if sig.b_from == "RF_OTHER":
            return self.rf.read(other & 7)
        return 0
 
    def _stage_flags(self, fl):
        self.flag_z.d(fl["Z"])
        self.flag_n.d(fl["N"])
        self.flag_c.d(fl["C"])
        self.flag_v.d(fl["V"])
 
```





## `test_cpu.py`

CPU 行为测试，运行指令如下（在项目根目录下执行）：

```bash
python -m CPU.test_cpu
```

222项，验证方式：单指令 → 条件分支 → 循环程序差分

- **ISA 层**：129 项全量编解码往返 + 两表对齐 + 非法操作码抛异常
- **单指令层**：LDI/MOV/LD-ST 往返、ADD 回绕（1+255→0，Z=C=1）、SUB 借位、**CMP 不写回且标志跨 LDI 保持**、SHL/INC/DEC 组合、MUL 低字节+C 标志、PC 顺序推进与指令计数
- **分支层**：“毒药指令”法——跳转正确则毒药不执行：JZ/JNZ、JNC/JC、JN、JV、JMP 真假分支全覆盖
- **环差分层**：累加 1..n（n=1..12）、循环乘法（含 200×100 大循环）、斐波那契 k=1..13，全部与 Python 对账通过









# 指令集的扩展

主要分为这些扩展：
| 站          | 表面（+N 条） | 实质（解锁的能力）       | 之前做不到的事                                               |
| ----------- | ------------- | ------------------------ | ------------------------------------------------------------ |
| CALL/RET    | +2            | 子程序与调用栈           | 程序从"一串指令"变成有层次的结构；递归、程序库、微 ABI 全在后面排队 |
| PUSH/POP    | +2            | 栈向用户开放             | 现场保存/恢复——栈从 CALL 的私有机制变成通用工具（也预演了未来的中断现场） |
| LDX/STX     | +2            | 指针/变址成为一等公民    | 数组遍历、间接访问——自修改代码正式退役（sixth_v2 差分送别，IBM 704 时刻） |
| ADC/SBB     | +2            | 任意精度算术             | 进位跨指令接力，8 位墙在数学上被推倒（fourth 的 256 位链）   |
| NOT/ROL/ROR | +3            | 位级数据操作             | 穿 C 旋转让多字节数能整体移位                                |
| JR 族       | +8            | 代码可搬家（控制流半边） | 绑定时机从翻译时推到执行时，PIC 故事开篇                     |
| CALLR       | +1            | 调用随代码走             | JR 已让跳转随代码走，本站让调用也随代码走——PIC 控制流半边合璧 |

这些站没有一站是“看着操作码有空位就补一条”——每一条都是**被程序逼出来的**：

- CALL/RET ← sub_demo 要递归求和；
- PUSH/POP ← fib 的两次递归需要保存寄存器；
- LDX/STX ← munch 填表填到 547 条指令，手疼了；
- ADC/SBB ← 多字节加法展开链 4N+5 条，扛不住了；
- JR ← 块状 imp 想搬家搬不动。
- CALLR ← twelfth 第三幕的需要

| 站             | 新增指令      | 落位段           | 条数 |
| -------------- | ------------- | ---------------- | ---- |
| 整机站（起点） | 24 条基本盘   | 0x00-0x7F + 0xF0 | 24   |
| CALL/RET       | +CALL/RET     | 0xE0/0xE1        | 26   |
| PUSH/POP       | +PUSH/POP     | 0x80/0x88        | 28   |
| LDX/STX        | +LDX/STX      | 0x90/0x98        | 30   |
| ADC/SBB        | +ADC/SBB      | 0xA0/0xA8        | 32   |
| NOT/ROL/ROR    | +NOT/ROL/ROR  | 0xB0/B8/C0       | 35   |
| JR 族          | +8 条相对跳转 | 0xC8-0xCF        | 43   |
| CALLR          | +CALLR        | 0xD0 单格        | 44   |



## CALL/RET的更新

### loop 与CALL

`JNZ loop` 和 `CALL` 表面都像“跳过去”，但解决的是**两个不同的问题**：

|            | 循环（JNZ loop）                                     | 子程序（CALL/RET）                                           |
| ---------- | ---------------------------------------------------- | ------------------------------------------------------------ |
| 场景       | 同一段代码原地转圈，转完继续往下走                   | 同一段代码从程序里多个不同位置被使用                         |
| 关键差异   | 跳转不需要回来——循环是跳回上方、顺流再下来，路径单向 | 跳走后必须回到各自的出发点——A 处调用完回 A 后面，B 处调用完回 B 后面 |
| JMP 的死穴 | 不构成问题                                           | JMP 是单程票，不记得自己从哪来，无法返回                     |



### CALL/RET 的具体实现

需要三样东西：**一颗栈指针寄存器 SP、一段约定为栈的内存区、两条新指令**。栈约定从 0xFF 向下生长。核心是两个对称操作：

```
PUSH（压栈）：SP 先减 1，再把值写进 mem[SP]        ← 后进的放在更上面
POP （弹栈）：从 mem[SP] 读出值，SP 再加 1          ← 后进先出（LIFO）

CALL target 的执行（一拍内）：
  ① 计算返回地址 = PC + 2（CALL 自己的下一条指令地址）
  ② PUSH 返回地址
  ③ 装载 PC = target        ← "去，但先留下回家的路"

RET 的执行：
  ① PC = POP()          ← "沿记下的路回家"
```





### 相关文件的更新

#### `isa.py`

**三处机器扩展**。先 isa.py（操作码、编码、译码、反汇编）

```python
"""
操作码更新：
0xE0       CALL [target]       调用子程序（返回地址压栈）
0xE1       RET                 返回（弹出返回地址装回 PC）
"""
OP_CALL, OP_RET = 0xE0, 0xE1  # 子程序：调用 / 返回

#MNEMONICS = ("LDI", "MOV", "LD", "ST") + ALU_OPS + UN_OPS + JUMPS + ("HALT",)
MNEMONICS = ("LDI", "MOV", "LD", "ST") + ALU_OPS + UN_OPS + JUMPS + ("CALL", "RET", "HALT")

# ---------- 汇编辅助：助记符 → 机器码（每条两字节） -----
def I_CALL(target):
    return [OP_CALL, target & 0xFF]
 
def I_RET():
    return [OP_RET, 0]
 
# ---------- 译码：机器码 → 结构化字段 ----------    
if op == OP_CALL:
    return "CALL", None, arg & 0xFF
if op == OP_RET:
    return "RET", None, None


#在disasm函数内，反汇编
if name == "CALL":
    return f"CALL {other:#04x}"
if name == "RET":
    return "RET"
```



#### `control.py`

control.py 加两行微码（jump 字段的哨兵值方案）

```python
"""
  //jump    跳转条件名；None=顺序执行（PC+2）；"HALT"=停机
  jump    PC 下一拍：None=顺序 +2 / 条件名 / "CALL"=压返回地址并跳 /
          "RET"=弹返回地址 / "HALT"=停机
"""

# ---- 子程序：CALL 压返回地址并跳，RET 弹回（硬件栈，6502 JSR/RTS 同构）----
    "CALL": Signals(None, None, None, None, False, "CALL"),
    "RET":  Signals(None, None, None, None, False, "RET"),
```



#### `cpu.py`

cpu.py 接 SP 栈：

```python
"""
硬件栈（CALL/RET 用）：SP 是普通 8 位寄存器，空栈时 SP=0；PUSH 即"SP 先减 1（经减法器，回绕）、再写 mem[SP]"，POP 即"先读 mem[SP]、SP 再加 1"——栈从 0xFF 向下生长。栈溢出无保护（与真实 8 位机一致）。
 
"""

#from ALU.full_adder import add8
from ALU.full_adder import add8, sub8
from SEQ.register import Register


self.sp = Register("SP", init=0)          # 栈指针：空栈=0，回绕生长到 0xFF
    
    
#self.clk.attach(self.pc, self.rf, self.ram,
self.clk.attach(self.pc, self.rf, self.ram, self.sp,

                
 "sp": self.sp.value,
 
                
    # ④ PC 下一拍：停机 / 子程序 / 跳转 / 顺序 +2（经加法器，255 回绕）
        elif sig.jump == "CALL":
            ret, _, _ = add8(self.pc.value, 2)        # 返回地址 = CALL 的下一条
            sp_new, _, _ = sub8(self.sp.value, 1)     # SP-1（0 回绕到 0xFF）
            self.ram.write(sp_new, ret)               # 声明压栈
            self.sp.d(sp_new)                         # 声明栈指针前移
            self.pc.load(other)                       # 声明跳入子程序
        elif sig.jump == "RET":
            ret = self.ram.read(self.sp.value)        # 组合读当前栈顶（旧值）
            sp_new, _, _ = add8(self.sp.value, 1)     # SP+1
            self.sp.d(sp_new)
            self.pc.load(ret)                         # 沿记下的路回家
```

> 后注：SP 初始值后在“端口/栈分家”一站改为 0xFC（0xFC-0xFF 成为 I/O 阁楼，栈改从 0xFB 向下）；PUSH/POP 在下一站才升格为指令（0x80/0x88）——本章它们还是 CALL/RET 专用的栈机制。



#### `test_cpu.py`

**测试（+14 项断言）**：test_cpu 新增子程序组四层——基本调用（返回点正确性）、**同一子程序两处调用各回各家**、**嵌套 A→B→C 三层返回地址 LIFO 解开**（每层用“内层返回后的存数动作”证明自己活着）、**递归求和**（n=1/5/10/50，最深 50 层栈，SP 全程归零验证）。**总断言达到236项**。







## PUSH/POP的更新

### PUSH/POP 和 CALL/RET 的分工

**它们操作的是同一个栈，存的却是两种东西**：

|              | CALL / RET                    | PUSH / POP                         |
| ------------ | ----------------------------- | ---------------------------------- |
| 栈里存什么   | 返回地址（硬件自动算的 PC+2） | 数据（你指定的某个寄存器的值）     |
| 谁决定存什么 | 硬件自动，程序员无感          | 程序员手动指定                     |
| 回答的问题   | “回哪儿”（控制流）            | “走开期间别弄丢我的东西”（数据流） |
| 类比         | 出门前往口袋塞一张“家庭住址”  | 出门前往寄存处存行李               |

为什么单有CALL/RET 不够，这是因为寄存器是全体递归层共享的。这台机器只有 8 个寄存器，**所有递归层共用同一套**。CALL 自动保存的只有返回地址——它**不会**替你保存寄存器里的数据。

以阶乘 `n! = n × (n−1)!` 现场演示为例。阶乘的乘法必须发生在递归返回**之后**，所以本层的 `n` 必须“活过”那次 CALL：

```
fact(3)：R0=3，打算返回后乘 3……
  CALL fact → fact(2)：R0=2（★ 3 没了！被覆盖）
    CALL fact → fact(1)：R0=1（★ 2 没了）
      CALL fact → fact(0)：返回 1
    fact(1) 恢复，想乘 1——可 R0 现在是 0，它的 1 早被深层毁了
  fact(2) 恢复，想乘 2——R0 早就不是 2 了
```

**每一层都在用同一口锅，inner 一动 outer 的菜就没了。** CALL/RET 对此无能为力——它只管路牌，不管行李。

PUSH/POP 的救法：

```asm
fact:                       ; 约定：进 R0=n，出 R1=结果
    CMP  R0, R5             ; R5=常数0：n==0？
    JZ   base
    PUSH R0                 ; ★ 存行李：本层的 n 进栈（递归会毁掉它）
    DEC  R0
    CALL fact               ;   算 fact(n−1)，深层随便折腾 R0
    POP  R0                 ; ★ 取行李：本层的 n 完璧归赵
    MUL  R1, R0             ;   R1 = fact(n−1) × n
    RET
base:
    LDI  R1, #1             ; 0! = 1
    RET
```

栈在 fact(3) 期间的纵切面：一路压 `[3, 2, 1]`（数据）夹着返回地址，触底后逐层弹回——**每层拿回的正好是自己那份 n**，因为 LIFO 顺序和调用展开顺序天然互逆。这套“入口 PUSH、出口 POP”的包裹，就是真实编译器所谓**函数序言/尾声**（prologue/epilogue）的雏形——x86 的栈帧保存被调用者寄存器干的就是这件事。



### PUSH/POP的具体实现

| 文件       | 改动                                                         |
| ---------- | ------------------------------------------------------------ |
| isa.py     | 操作码：PUSH = 0x80+rd、POP = 0x88+rd（各 8 个，寄存器编码进低 3 位，延续全机字段惯例；0x80-0x8F 区段空闲）+ I_PUSH/I_POP 编码、decode/disasm/MNEMONICS |
| control.py | 两行微码：PUSH 用 dest="PUSH" 哨兵（值经 RF_SELF 取到后不写内存地址、改压栈）；POP 用 a_from="POP" 哨兵（取操作数这一步本身就是弹栈）——复用现有“取数→送结果”流水线，只换数据源和去向 |
| cpu.py     | 两个小分支，复用 CALL/RET 已写好的栈原语（sub8(sp,1) + ram.write + sp.d / 反向），约 10 行 |
| asm.py     | 签名表两行："PUSH": (("reg",), isa.I_PUSH) 等                |
| 测试       | PUSH/POP 往返与 LIFO 顺序；“内层毁 R0、外层找回”的保存-恢复场景；阶乘递归差分（n=0~7 对照 Python，这是验收重头戏）；test_asm 端到端用汇编文本写阶乘 |





### 相关文件的更新

#### `isa.py`

还是**三处机器扩展**。先 isa.py（操作码、编码、译码、反汇编）

```python
"""
操作码更新：
    0x80-0x87  PUSH Ri                  压栈（SP-1 后写入）
    0x88-0x8F  POP Ri                   弹栈（读出后 SP+1）
"""
_PUSH_BASE, _POP_BASE = 0x80, 0x88

#MNEMONICS = ("LDI", "MOV", "LD", "ST") + ALU_OPS + UN_OPS + JUMPS + ("CALL", "RET", "HALT")
MNEMONICS = ("LDI", "MOV", "LD", "ST") + ALU_OPS + UN_OPS + JUMPS + ("PUSH", "POP", "CALL", "RET", "HALT")

# ---------- 汇编辅助：助记符 → 机器码（每条两字节） -----
def I_PUSH(rd):
    return [_PUSH_BASE | (rd & 7), 0]
 
def I_POP(rd):
    return [_POP_BASE | (rd & 7), 0]
 
# ---------- 译码：机器码 → 结构化字段 ----------    
if _PUSH_BASE <= op <= _PUSH_BASE + 7:
    return "PUSH", op & 7, None
if _POP_BASE <= op <= _POP_BASE + 7:
    return "POP", op & 7, None

#在disasm函数内，反汇编
if name == "PUSH":
    return f"PUSH R{reg}"
if name == "POP":
    return f"POP R{reg}"
```



#### `control.py`

control.py 加两行微码（`a_from="REG_IND"` / `dest="MEM_IND"` 哨兵——入口/出口各重定向一个）。

```python
"""
控制信号的含义：
  a_from  A 操作数来源：IMM=操作数字节 / MEM=内存[操作数字节] /
          RF_SELF=操作码低 3 位指定的寄存器（读-改-写目的；ST 时为源寄存器）/
          RF_OTHER=操作数字节指定的寄存器 / POP=弹栈（取数即弹栈）


  dest    结果去向：RF=写回寄存器 / MEM=写内存 / PUSH=压栈（写即压栈）/
          None=丢弃（如 CMP）
"""

    # ---- 栈数据操作：PUSH/POP（保存/恢复现场，序言尾声的雏形）----
    "PUSH": Signals("RF_SELF", None, None, "PUSH", False, None),
    "POP":  Signals("POP",     None, None, "RF",   False, None),
```



#### `cpu.py`

两个分支：

```python

        elif sig.dest == "PUSH":          # 压栈即写：声明 SP-1 并写新栈顶
            sp_new = sub8(self.sp.value, 1)[0]
            self.ram.write(sp_new, result)
            self.sp.d(sp_new)
 
                
        if sig.a_from == "POP":           # 弹栈即取数：读旧栈顶，声明 SP+1
            value = self.ram.read(self.sp.value)
            self.sp.d(add8(self.sp.value, 1)[0])
            return value
```



#### `test_cpu.py`

**测试（+36 项断言），总断言达到272项**。







## LDX/STX的更新

**寄存器间接寻址**（`mem[R6] ← R3` 这种，中间人是寄存器堆）。

```asm
;（Load indirect，X 表 eXtended/间接）
LDX Rd, Rn    ; 读间接：Rd ← mem[ Rn 的内容 ]
STX Rs, Rn    ; 写间接：mem[ Rn 的内容 ] ← Rs
```

两条指令都要编码**两个寄存器**（数据寄存器 + 指针寄存器），照搬 MOV 的成熟布局——**数据寄存器进操作码低 3 位，指针寄存器进操作数字节**：

```
LDX Rd, Rn  →  [0x90 | rd,  rn]     占 0x90-0x97
STX Rs, Rn  →  [0x98 | rs,  rn]     占 0x98-0x9F
```

不改 `Signals` 结构，只在现有字段加两个值：

```python
"LDX": Signals("REG_IND", None, None, "RF",      False, None),
"STX": Signals("RF_SELF", None, None, "MEM_IND", False, None),
```

对照 PUSH/POP 的先例就明白这是同一招：**PUSH 重定向出口（dest="PUSH"），POP 重定向入口（a_from="POP"）；这次 LDX 重定向入口（数据不从 IMM/MEM/RF 来，从"寄存器指着的内存格"来），STX 重定向出口（写进"寄存器指着的内存格"）**。





### 相关文件的更新

#### `isa.py`

还是**三处机器扩展**。先 isa.py（操作码、编码、译码、反汇编）

```python
"""
操作码更新：
    0x90-0x97  LDX Rd, [Rn]         读间接：Rd ← mem[Rn 的内容]
    0x98-0x9F  STX Rs, [Rn]         写间接：mem[Rn 的内容] ← Rs
"""
_LDX_BASE, _STX_BASE = 0x90, 0x98

#MNEMONICS = ("LDI", "MOV", "LD", "ST") + ALU_OPS + UN_OPS + JUMPS + ("PUSH", "POP", "CALL", "RET", "HALT")
MNEMONICS = ("LDI", "MOV", "LD", "ST", "LDX", "STX") + ALU_OPS + UN_OPS + JUMPS + ("PUSH", "POP", "CALL", "RET", "HALT")


# ---------- 汇编辅助：助记符 → 机器码（每条两字节） -----
def I_LDX(rd, rn):
    return [_LDX_BASE | (rd & 7), rn & 7]
 
def I_STX(rs, rn):
    return [_STX_BASE | (rs & 7), rn & 7]
 
# ---------- 译码：机器码 → 结构化字段 ----------    
if _LDX_BASE <= op <= _LDX_BASE + 7:
    return "LDX", op & 7, arg & 7
if _STX_BASE <= op <= _STX_BASE + 7:
    return "STX", op & 7, arg & 7

#在disasm函数内，反汇编
if name == "LDX":
    return f"LDX R{reg}, [R{other}]"
if name == "STX":
    return f"STX R{reg}, [R{other}]"
```



#### `control.py`

control.py 加两行微码（`a_from="REG_IND"` / `dest="MEM_IND"` 哨兵——入口/出口各重定向一个）。

```python
"""
控制信号的含义：
  a_from  A 操作数来源：IMM=操作数字节 / MEM=内存[操作数字节] /
          RF_SELF=操作码低 3 位指定的寄存器（读-改-写目的；ST 时为源寄存器）/
          RF_OTHER=操作数字节指定的寄存器 / POP=弹栈（取数即弹栈）/
          REG_IND=内存[指针寄存器]（操作数字节指定指针寄存器——寄存器间接读）


  dest    结果去向：RF=写回寄存器 / MEM=写内存 / PUSH=压栈（写即压栈）/
           MEM_IND=写内存[指针寄存器]（寄存器间接写）/ None=丢弃（如 CMP）
"""

    # ---- 寄存器间接寻址：地址来自指针寄存器（自修改代码的硬件替代）----
    "LDX": Signals("REG_IND", None, None, "RF",      False, None),
    "STX": Signals("RF_SELF", None, None, "MEM_IND", False, None),
```



#### `cpu.py`

两个分支：

```python
        elif sig.dest == "MEM_IND":       # 寄存器间接写：读指针寄存器 → 当地址
            self.ram.write(self.rf.read(other & 7), result)
 
                
        if sig.a_from == "REG_IND":       # 寄存器间接读：读指针寄存器 → 当地址
            return self.ram.read(self.rf.read(other & 7))
```



#### `test_cpu.py`

**测试（+40项断言），总断言达到312项**。





## ADC/SBB的更新

### 基本介绍

**ADC（ADd with Carry，带进位加法）**：`Rd = Rd + Rs + C` 。

**SBB（SuBtract with Borrow，带借位减法）**：`Rd = Rd − Rs − 借位`。

它们只为一个存在理由：**进位要跨字节传递，但每条 ADD/SUB 都会覆盖 C 标**。

### 硬件视角

**ADC 根本不是新电路**，回看 `full_adder.py`：

- 减法已经是“带进位输入的加法器”：`sub8 = a + ~b + 1`（`full_adder.py`）——那个 `+1` 就是 cin。
- `add8(a, b, cin=0)` 的进位输入端口**从 Stage 1 就存在**（`full_adder.py`），只是一直没人往里接东西。

所以 ADD / SUB / ADC / SBB 共用**同一个加法器**，区别只是 cin 前面一个 3 选 1 选择器接谁。

一个 mux 就是 ADC/SBB 的全部硬件成本——所以 3510 个晶体管的 6502 都配得起。

史实：**6502 干脆没有 SUB 指令**，只有 SBC，普通减法 = 先 `SEC`（置 C=1）再 SBC——因为“SUB 就是 cin 焊死在 1 的 SBC”。

### 和ADD/SUB的对比

| 指令 | cin 选择    | 实际计算                  |
| ---- | ----------- | ------------------------- |
| ADD  | 接地（0）   | a + b                     |
| SUB  | 接电源（1） | a + ~b + 1 = a − b        |
| ADC  | 接 C 标志   | a + b + C                 |
| SBB  | 接 C 标志   | a + ~b + C = a − b − 借位 |





### 相关文件的更新

#### `full_adder.py`

```python
def sub8(a, b, cin=1):
    """8 位减法：a + ~b + cin = a − b − (1−cin) → (差, C, c6)。
        cin=1 即普通减法（SUB 把进位输入焊死在 1）；cin 传 C 标志则是
    SBB（带借位减）。C 为"借位取反"惯例：C=1 表示够减（无借位），
    C=0 表示发生了借位——因此 SBB 的 cin 恰好等于 C 本身，无需取反
    （x86 的 CF=1 表示借位，其 SBB 要取反：两派惯例的差异在此）。
    """
     b_not = [NOT(x) for x in to_bits(b)]
     sum_bits, carries, co = ripple_add(to_bits(a), b_not, cin)
     return from_bits(sum_bits), co, carries[-2]
    

```





#### `alu.py`

```python
"""
进位输入（cin）：加减法器天生带 cin 端口，控制器选择接 0（ADD）、
接 1（SUB 补码的 +1）还是接 C 标志（ADC/SBB）——带进位指令不是
新电路，是同一加减法器换一个进位来源。

V — 有符号溢出，仅加减法有意义（含 ADC/SBB），其余恒为 0
"""


def alu_add(a, b, cin=0):
    """ADD 与 ADC 共用同一加法器：cin=0 是 ADD，cin=C 标志是 ADC。"""
    s, c, c6 = add8(a, b, cin)
    return s, _mkflags(to_bits(s), c, XOR(c6, c))


def alu_sub(a, b, cin=1):
    """SUB 与 SBB 共用同一减法器：cin=1 是 SUB（补码的 +1），cin=C 是 SBB。"""
    s, c, c6 = sub8(a, b, cin)
    return s, _mkflags(to_bits(s), c, XOR(c6, c))


def alu(op, a, b=0, cin=0):
    """执行运算，返回 (结果, 标志位字典)。MUL 结果 16 位，其余 8 位。
    输入自动截断到 8 位（对齐硬件：超出位宽的输入被忽略）。
    cin 是进位输入端口：数据通路上只有加减法器有这根线（逻辑/移位/乘法没有进位输入），控制器用它区分 ADD/ADC、SUB/SBB。
    不传 cin则用运算自己的默认（ADD=0 / SUB=1，即普通加减法的历史语义）。
    """
    if op in ("ADD", "SUB"):
        if cin is None:
            return OPS[op](a & MASK, b & MASK)
        return OPS[op](a & MASK, b & MASK, cin)
    return OPS[op](a & MASK, b & MASK)

```

> 后注：本章快照定格于 ADC/SBB 站。后来位操作站的 ROL/ROR 也加入了 cin 分发行（穿 C 旋转）；“INC/DEC 保 C”一站把其 flags 改为 "ZN"——两处都是后续演化，非本章笔误。



#### `isa.py`

还是**三处机器扩展**。先 isa.py（操作码、编码、译码、反汇编）

```python
"""
操作码更新：
    0xA0-0xA7  ADC Rd, Rs           带进位加：Rd ← Rd+Rs+C（多字节加法链）
    0xA8-0xAF  SBB Rd, Rs           带借位减：Rd ← Rd−Rs−借位（cin=C）
"""
_ADC_BASE, _SBB_BASE = 0xA0, 0xA8     # 填操作码空洞：不动既有编码

CARRY_OPS = ("ADC", "SBB")    # 带进位加减：独立编码段，数据通路复用 ADD/SUB

#MNEMONICS = ("LDI", "MOV", "LD", "ST", "LDX", "STX") + ALU_OPS + UN_OPS + JUMPS + ("PUSH", "POP", "CALL", "RET", "HALT")
MNEMONICS = (("LDI", "MOV", "LD", "ST", "LDX", "STX") + ALU_OPS + CARRY_OPS
             + UN_OPS + JUMPS + ("PUSH", "POP", "CALL", "RET", "HALT"))

# ---------- 汇编辅助：助记符 → 机器码（每条两字节） -----
def I_ADC(rd, rs):
    return [_ADC_BASE | (rd & 7), rs & 7]
 
 
def I_SBB(rd, rs):
    return [_SBB_BASE | (rd & 7), rs & 7]
 
# ---------- 译码：机器码 → 结构化字段 ----------    
if _ADC_BASE <= op <= _ADC_BASE + 7:
    return "ADC", op & 7, arg & 7
if _SBB_BASE <= op <= _SBB_BASE + 7:
    return "SBB", op & 7, arg & 7

#在disasm函数内，反汇编
#if name in ALU_OPS:
if name in ALU_OPS or name in CARRY_OPS:
```



#### `control.py`

```python
"""
控制信号的含义：
  c_from  加法器进位输入的 3 选 1：ZERO=接地（ADD）/ ONE=接电源（SUB
          补码的 +1）/ FLAG=接 C 标志（ADC/SBB 的反馈线）/ None=不关心
"""

# c_from 带默认值 None：既有微码行无需逐行补写（namedtuple 的默认值
# 只作用于最右侧字段），真正用进位输入的行显式给出


    # ---- 算术逻辑：经 ALU，更新标志 ----
#    "ADD": Signals("RF_SELF", "ADD", "RF_OTHER", "RF", True, None),
#    "SUB": Signals("RF_SELF", "SUB", "RF_OTHER", "RF", True, None),
    # ADC 与 ADD 唯一差别是 c_from（SBB 与 SUB 同理）：带进位指令不是
    # 新电路，是同一加减法器换一个进位来源（0 / 1 / C 标志）
    "ADD": Signals("RF_SELF", "ADD", "RF_OTHER", "RF", True, None, "ZERO"),
    "ADC": Signals("RF_SELF", "ADD", "RF_OTHER", "RF", True, None, "FLAG"),
    "SUB": Signals("RF_SELF", "SUB", "RF_OTHER", "RF", True, None, "ONE"),
    "SBB": Signals("RF_SELF", "SUB", "RF_OTHER", "RF", True, None, "FLAG"),
        
#    "CMP": Signals("RF_SELF", "SUB", "RF_OTHER", None, True, None),  # 减法不写回
    "CMP": Signals("RF_SELF", "SUB", "RF_OTHER", None, True, None, "ONE"),  # 减法不写回
        
        
#    "INC": Signals("RF_SELF", "ADD", "ONE", "RF", True, None),
#    "DEC": Signals("RF_SELF", "SUB", "ONE", "RF", True, None),
    "INC": Signals("RF_SELF", "ADD", "ONE", "RF", True, None, "ZERO"),
    "DEC": Signals("RF_SELF", "SUB", "ONE", "RF", True, None, "ONE"),
```



#### `cpu.py`

```python

              
    def _carry_in(self, sig):
        """加法器进位输入的 3 选 1（微码 c_from 字段）。
 
        ZERO→0 / ONE→1（SUB 补码的 +1）/ FLAG→C 标志：标志寄存器的
        Q 输出回馈到 ALU 进位口，进位得以跨指令接力。读的是 q 旧值
        ——本指令的新标志要等 clk.tick() 提交，所以"ADD 低字节 /
        ADC 高字节"天然取到上一次的进位。
        """
        if sig.c_from == "FLAG":
            return self.flag_c.q
        return 1 if sig.c_from == "ONE" else 0
    
    
#            result, fl = alu(sig.alu_op, result, b)
            result, fl = alu(sig.alu_op, result, b, self._carry_in(sig))
```



#### `test_cpu.py`

**测试（+54项断言），总断言达到366项**。



## 跨包依赖冻结

### 基本介绍

| 边                        | 来源                                                  |
| ------------------------- | ----------------------------------------------------- |
| COMB→ALU                  | mux.py、decoder.py 用 gate                            |
| SEQ→ALU                   | pc.py 用 add8                                         |
| SEQ→COMB                  | register_file.py 用 mux/decode                        |
| CPU→ALU、CPU→SEQ、CPU→MEM | cpu.py 塔尖接线                                       |
| ASM→CPU                   | asm.py 和 test_asm.py 的 from CPU import isa——第 7 条 |

 test_cpu 里加一条断言——实际扫描跨包 import 数恰好等于 7（超出即失败），让“耦合面收窄”从口头承诺变成实际测试。



### 相关文件的修改

#### `test_CPU.py`

**测试（+1项断言），总断言达到367项**。



## INC/DEC的修改

### 基本介绍

**INC/DEC 的微码从“写全部四个标志”改成“只写 Z/N”，C 和 V 保持不动**。

| 标志 | 全称     | 一句话定义                                                   | 典型消费者                             |
| ---- | -------- | ------------------------------------------------------------ | -------------------------------------- |
| Z    | Zero     | 结果恰好为 0？                                               | JZ/JNZ——相等判断、循环计数的主力       |
| N    | Negative | 结果最高位 bit7 为 1？（按补码读即为负数）                   | JN/JNN——符号分支                       |
| C    | Carry    | 无符号世界溢出了吗：加法第 9 位进位；减法“借位取反”（C=1=够减）；移位=移出的那位 | JC/JNC——无符号大小比较；ADC/SBB 进位链 |
| V    | oVerflow | 有符号世界溢出了吗：结果超出了 −128 ~ +127                   | JV——有符号运算出错检查                 |



### 相关文件的更新

#### `control.py`

```python
""""
  flags   更新哪些标志位：True=四位置新 / False=不动 / "ZN"=只写 Z·N
          （INC/DEC 的"C 保持"——进位链中间可安全步进指针，
          对齐 x86 INC 保全 CF / 6502 INX 不碰 C 的设计）
"""

    # ---- 单目：派生指令（复用 ALU；INC/DEC 把常数 1 接到 B 端）----
#    "INC": Signals("RF_SELF", "ADD", "ONE", "RF", True, None, "ZERO"),
#    "DEC": Signals("RF_SELF", "SUB", "ONE", "RF", True, None, "ONE"),
    # INC/DEC 只写 Z/N——C/V 保持是多精度循环的活路（指针步进不踩进位链）
    "INC": Signals("RF_SELF", "ADD", "ONE", "RF", "ZN", None, "ZERO"),
    "DEC": Signals("RF_SELF", "SUB", "ONE", "RF", "ZN", None, "ONE"),
```



#### `cpu.py`

```python
#                self._stage_flags(fl)
                self._stage_flags(fl, sig.flags)
    
    
    def _stage_flags(self, fl, which=True):
        """登记标志：True=四位置新；"ZN"=只写 Z/N（INC/DEC 的"C 保持"）。
 
        不调 d() 就是不声明，tick() 时该 DFF 原样保持——与真机"控制器
        不置位标志位的写使能"同构。C 保持后，进位链中间可以安全地
        步进指针/计数（x86 的 INC 保全 CF、6502 的 INX 不碰 C 同款）。
        """
        self.flag_z.d(fl["Z"])
        self.flag_n.d(fl["N"])
        if which != "ZN":
            self.flag_c.d(fl["C"])
            self.flag_v.d(fl["V"])
```



#### `test_cpu.py`

**测试（+9项断言），总断言达到376项**。





## 端口/栈分家

### 存在的问题

内存里有两个“从两头长”的东西：

```
0xFF ┐
0xFE │ ← 控制台端口（second_hello 起）
0xFD │ ← 回车端口（third_screen 起）      栈：从 0xFF 向下生长
0xFC │ ← 键盘端口（eighth_echo 起）       （PUSH 一次占一格）
     │   帧缓冲 0xC0~0xFF（snake/munch）
     │   数据区 0x80~ / 0xA0~
0x00 ┘ ← 程序（PC 从这里启动）
```

**栈的必经之路穿过端口区**：第 2 层恰好踩 0xFE，第 4 层踩 0xFD，第 5 层踩 0xFC。破坏是双向的：

- **栈 → 端口**：`PUSH` 存现场的字节被设备写钩子当成“打字”捕获（tenth 输出里那些 \x00）；
- **端口 → 栈**：`ST R0,[0xFE]` 打一个字，物理上写的就是栈里存的那个格子——tenth 里被覆盖的是保存的 R2（数据泄漏，已见）；**换个调用嵌套，那个格子里可能是返回地址——B 子程序打一个字就毁掉自己回 A 的路，RET 跳进乱码**。所以这不只是“输出脏了”，是潜伏的崩溃级缺陷。



### 修改方案

**SP 初始值迁移——空栈从 0 改为 0xFC** 一行机器改动：`cpu.py` 里 `Register("SP", init=0)` → `init=0xFC`。栈改从 **0xFB 向下生长**，I/O阁楼（0xFC-0xFF） 从此在栈路径之外：

```
0xFF │ 预留（未来状态口）
0xFE │ 控制台端口 ─ I/O 阁楼（栈不再路过）
0xFD │ 回车端口
0xFC │ 键盘端口 / 空栈哨兵 SP=0xFC
     ▼
0xFB │ 栈顶（第一个 PUSH 落这里）
     │ 栈与数据区"相向而行"——真实机器的常态
     │ 数据 / 帧缓冲（0xC0~ 一带照旧）
     │ 程序 0x00~
```

- **端口、帧缓冲、全部冻结程序的字节，一个都不用改**——这是它压倒方案 1 的地方；
- “栈与数据相向而行、相遇是你的 bug”正是真实 8 位机的编程模型（比原来“从宇宙顶回绕”更写实）；
- 开机定 SP 有 x86 启动的血统（BIOS/loader 设栈是标准动作，只不过把“装载期的选择”固化成了电路默认值）。



### 相关文件的更新

#### `cpu.py`

```python
"""
硬件栈（CALL/RET 用）：SP 是普通 8 位寄存器，空栈时 SP=0xFC；PUSH 即"SP 先减 1（经减法器，回绕）、再写 mem[SP]"，POP 即"先读 mem[SP]、SP 再加 1"——栈从 0xFB 向下生长，与数据区相向而行（相遇即溢出，无保护，与真实 8 位机一致）。
空栈定在 0xFC 是"端口/栈分家"：0xFC~0xFF 是 I/O 阁楼（键盘 0xFC / 回车 0xFD / 控制台 0xFE / 0xFF预留），栈从阁楼下方向下生长、永不路过端口——旧布局空栈=0、栈从0xFF 下来，第 2 层恰好压住 0xFE（tenth_acceptance 的花絮现场）。

"""


#        self.sp = Register("SP", init=0)          # 栈指针：空栈=0，回绕生长到 0xFF
        self.sp = Register("SP", init=0xFC)       # 栈指针：空栈=0xFC（I/O 阁楼下，见模块注释）
    
    
#            sp_new, _, _ = sub8(self.sp.value, 1)     # SP-1（0 回绕到 0xFF）
            sp_new, _, _ = sub8(self.sp.value, 1)     # SP-1（深溢出才回绕，无保护）
```



#### `test_CPU.py`

**测试（+1项断言，SP 初始值断言），总断言达到377项**。



## NOT/ROL/ROR的更新

### 基本介绍

**ROL / ROR（带进位循环移位）**——把字节转一圈，转出的位**经过 C 标志**绕回：

```
ROL：C ← b7 ← b6 ← … ← b0 ← C     （C 是移位链的一环！）
ROR：C → b7 → b6 → … → b0 → C
```

注意它和已有 SHL/SHR 的本质区别：SHL 右端补 0、左端顶出进 C——**信息离开字节就停在 C 里了**；ROL 则让信息**穿过 C 继续走**。这一穿就是它的全部价值——**多字节移位的唯一正统原语**：

```
16 位左移一条龙：SHL lo   ; lo 的 b7 → C
               ROL hi   ; C → hi 的 b0，hi 的 b7 → 新 C
```

**NOT（按位取反）**——`~a & 0xFF`。招牌用途是 **NEG 惯用法**：`NOT a` 再 `INC a` 恰好等于 `0 − a`（补码的定义本身：负数 = 取反加一）。史实彩蛋：**6502 根本没有 NOT**——6502 程序员写 `EOR #$FF` 绕；x86 的 NOT 则是少数**完全不碰标志位**的指令之一，Z80 的 CPL 同样。三家三种哲学，轮到我们做一次自己的选择（见第四节）。



### 相关文件的更新

#### `isa.py`

还是**三处机器扩展**。先 isa.py（操作码、编码、译码、反汇编）

```python
"""
操作码更新：
    0xB0-0xB7  NOT Ri               按位取反（NEG 惯用法：NOT + INC = 0−a）
    0xB8-0xBF  ROL Ri               循环左移经 C（多字节移位链：SHL lo / ROL hi）
    0xC0-0xC7  ROR Ri               循环右移经 C（SHR hi / ROR lo）
"""
_UN2_BASE = 0xB0

UN2_OPS = ("NOT", "ROL", "ROR")   # 位操作单目第二段：ALU 早已实现，此处补 ISA 身份

MNEMONICS = (("LDI", "MOV", "LD", "ST", "LDX", "STX") + ALU_OPS + CARRY_OPS
             + UN_OPS + UN2_OPS + JUMPS + ("PUSH", "POP", "CALL", "RET", "HALT"))
             


# ---------- 汇编辅助：助记符 → 机器码（每条两字节） -----
def I_UN2(name, r):
    return [_UN2_BASE + (UN2_OPS.index(name) << 3) + (r & 7), 0]
 
# ---------- 译码：机器码 → 结构化字段 ----------    
if _UN2_BASE <= op <= _UN2_BASE + len(UN2_OPS) * 8 - 1:
    return UN2_OPS[(op - _UN2_BASE) >> 3], op & 7, None

#在disasm函数内，反汇编
#if name in UN_OPS:
if name in UN_OPS or name in UN2_OPS:
```



#### `control.py`

control.py 加三行微码（UN2_OPS 各一行——NOT 保链 "ZN"、ROL/ROR 的 cin 接 FLAG）。

```python
"""
  c_from  加法器/旋转器进位输入的 3 选 1：ZERO=接地（ADD）/ ONE=接电源
          （SUB 补码的 +1）/ FLAG=接 C 标志（ADC/SBB/ROL/ROR 的反馈线）/
          None=不关心
"""

   # ---- 位操作单目（ALU 早已实现，此处补 ISA 身份）----
    # NOT 无"转出的位"、C 对它无话可说——保链（同 INC/DEC，"ZN"）；
    # ROL/ROR 穿 C 旋转：cin 接 C（FLAG）、C 写回转出位——多字节移位链
    "NOT": Signals("RF_SELF", "NOT", None, "RF", "ZN", None),
    "ROL": Signals("RF_SELF", "ROL", None, "RF", True, None, "FLAG"),
    "ROR": Signals("RF_SELF", "ROR", None, "RF", True, None, "FLAG"),
```





#### `alu.py`

```python
# SHL/SHR：左/右移，空位补 0，转出位进 C；
# ROL/ROR：经 C 的循环移位（6502 同款）——C 绕入空位、转出位回 C，
# 多字节移位链的原语（SHL lo / ROL hi）。字节内自转变体（x86 ROL / Z80
# RLCA 那种不经过 C 的）不设：本机只留链式一种，C 是通用的一位总线。


def alu_rol(a, b=0, cin=0):
    bits = to_bits(a)
    out = [cin] + bits[:-1]      # C 绕入 bit0，bit7 转出回 C
    return from_bits(out), _mkflags(out, c=bits[-1])


def alu_ror(a, b=0, cin=0):
    bits = to_bits(a)
    out = bits[1:] + [cin]       # C 绕入 bit7，bit0 转出回 C
    return from_bits(out), _mkflags(out, c=bits[0])


"""
    cin 是进位输入端口：数据通路上只有加减法器和循环移位器有这根线（逻辑/普通移位/乘法没有进位输入），控制器用它区分 ADD/ADC、SUB/SBB，并让 ROL/ROR 穿过 C 标志完成多字节移位链。
    不传 cin 则用运算自己的默认（ADD/ROL/ROR=0 / SUB=1，即各自的历史语义）。
    
    接 1（SUB 补码的 +1）还是接 C 标志（ADC/SBB/ROL/ROR——带进位指令不是新电路，是同一加减法器/旋转器换一个进位来源）。
"""
#    if op in ("ADD", "SUB"):
    if op in ("ADD", "SUB", "ROL", "ROR"):
```





#### `test_cpu.py`

**测试（+53项断言），总断言达到430项**。





## JR 族的更新

### 基本介绍

它是**PIC（位置无关代码）的雏形**。短距相对分支与长距绝对跳转**并存互补**。照 6502 的配方：**在既有八条绝对跳转旁边，添一族短距相对跳转**。

**编码**：0xC8 段空闲正好八格——一族八条，条件顺序与 JUMPS 完全一致：

```
0xC8  JR     (无条件)      0xCC  JRC    (C=1)
0xC9  JRZ    (Z=1)        0xCD  JRNC   (C=0)
0xCA  JRNZ   (Z=0)        0xCE  JRN    (N=1)
0xCB  …按 JUMPS 顺序       0xCF  JRNN   (N=0)
```

**语义**：

```
目标 = JR 的下一条指令地址 + 偏移    
（即 pc+2+off——业界通行的"从分支之后量起"，6502 同款）
```

**范围与共存**：±127 字节 ≈ ±63 条指令——tenth/eleventh 那种 200 字节的大程序 JR 跨不全，**这是特性不是缺陷**：短距交给 JR，长距仍走绝对 JMP（6502 程序员的日常：远处 JMP、近处分支）。手册注明。越界跨 0 地址按 mod 256 回绕（测试覆盖）。

| 对      | 肯定式     | 否定式        | 回答的问题                               | 谁在用                                                       |
| ------- | ---------- | ------------- | ---------------------------------------- | ------------------------------------------------------------ |
| 零/相等 | JRZ（Z=1） | JRNZ（Z=0）   | “算完是 0 吗？/减完相等吗？”             | 循环的主力：DEC 计数 + JRNZ 回跳（每一个循环的标配）；CMP 后 JRZ=相等分支 |
| 进位    | JRC（C=1） | JRNC（C=0）   | “无符号比较：够减吗？”                   | 本机 C=1=够减（借位取反），所以 CMP 后 JRC=目标较大——无符号大小比较的正反两答 |
| 符号    | JRN（N=1） | JRNN（N=0）   | “结果最高位是 1 吗？/按补码读是负数吗？” | 有符号比较的一半、位测试（测 bit7）；补码世界里有符号分支    |
| 溢出    | JRV（V=1） | ——（无 JRNV） | “有符号运算超出 −128~+127 了吗？”        | 有符号算术的安全检查（本族唯一没有否定式的条件——对齐 JUMPS，JUMPS 也只有 JV） |
| 无条件  | JR         | ——            | “别问了，就是跳”                         | 短距的 GOTO——PIC 块内部的结构性跳转                          |

与JUMPS的对比：
|            | JUMPS（绝对）                  | JR 族（相对）                 |
| ---------- | ------------------------------ | ----------------------------- |
| 目标存什么 | 地址（“去 0x42”）              | 偏移（“往前 6 格”）           |
| 代码搬家后 | 断线（字节里的 0x42 还指旧家） | 照跑（“往前 6 格”跟着代码走） |
| 可达范围   | 全 256 空间                    | ±127 邻域                     |
| 汇编器     | 查符号表填绝对值               | 查符号表算差值                |
| 绑定时机   | 翻译时                         | 执行时（PC 现算）             |

第一层：条件顺序与 JUMPS 完全一致（`JR↔JMP、JRZ↔JZ、JRNZ↔JNZ、JRC↔JC、JRNC↔JNC、JRN↔JN、JRNN↔JNN、JRV↔JV`）。但“凑成一样多”本身不是理由，理由是**这张对应表让三样东西白拿**：

1. **条件表免费复用**——control 里 `condition_met` 只需剥掉 R 前缀，同一张条件表服务两族（`"RJZ"→"JZ"→ 查表`），一个条件逻辑都不用重写。这就是“剥前缀复用”的全部意义：**16 条跳转指令，条件判断逻辑只有一份**；
2. **零学习成本**——会写 `JZ` 就会写 `JRZ`，只多记一条“近处加 R”；
3. **操作码整段用满**——0xC8-0xDF 空闲 24 格，族占 0xC8-0xCF 整八格，剩 0xD0-0xDF 十六格连段留给相对数据寻址——**段的边界就是族的边界**，未来扩展不用凑。





### 相关文件的更新

#### `isa.py`

还是**三处机器扩展**。先 isa.py（操作码、编码、译码、反汇编）

```python
"""
操作码更新：
    0xC8-0xCF  JR JRZ JRNZ JRC JRNC JRN JRNN JRV [off]
                                    相对跳转：目标 = 下一条地址 + 带符号偏移
                                    （±127，控制流位置无关——PIC 雏形；条件顺序同 JUMPS）
"""
_JR_BASE = 0xC8

JR_OPS = ("JR", "JRZ", "JRNZ", "JRC", "JRNC", "JRN", "JRNN", "JRV")   # 相对跳转族（条件顺序同 JUMPS）

#MNEMONICS = (("LDI", "MOV", "LD", "ST", "LDX", "STX") + ALU_OPS + CARRY_OPS + UN_OPS + UN2_OPS + JUMPS + ("PUSH", "POP", "CALL", "RET", "HALT"))
MNEMONICS = (("LDI", "MOV", "LD", "ST", "LDX", "STX") + ALU_OPS + CARRY_OPS
             + UN_OPS + UN2_OPS + JUMPS + JR_OPS
             + ("PUSH", "POP", "CALL", "RET", "HALT"))


# ---------- 汇编辅助：助记符 → 机器码（每条两字节） -----
def I_JR(name, off):
    return [_JR_BASE + JR_OPS.index(name), off & 0xFF]   # 偏移按补码存（-128..127）
 
# ---------- 译码：机器码 → 结构化字段 ----------    
if _JR_BASE <= op <= _JR_BASE + len(JR_OPS) - 1:
    return JR_OPS[op - _JR_BASE], None, arg & 0xFF   # 偏移字节原样，按补码解读

#在disasm函数内，反汇编
if name in JR_OPS:
    return f"{name} {other - 256 if other > 127 else other:+d}"
```



#### `control.py`

八行微码（R 前缀哨兵）、条件表剥前缀复用。

```python
"""
控制信号的含义：
  jump    PC 下一拍：None=顺序 +2 / 条件名 / "CALL"=压返回地址并跳 /
          "RET"=弹返回地址 / "HALT"=停机 / "R"+条件名（RJMP、RJZ…）=
          相对跳转（目标 = pc+2+带符号偏移——控制流位置无关）
"""

    # ---- 相对跳转（JR 族，0xC8 段）：jump 字段 R 前缀 = "相对"——条件照旧，
    #      目标改为"下一条地址 + 带符号偏移"：控制流位置无关（PIC 雏形，
    #      6502 的分支族同款：短距相对 ±128 与长距绝对 JMP 并存）----
    "JR":   Signals(None, None, None, None, False, "RJMP"),
    "JRZ":  Signals(None, None, None, None, False, "RJZ"),
    "JRNZ": Signals(None, None, None, None, False, "RJNZ"),
    "JRC":  Signals(None, None, None, None, False, "RJC"),
    "JRNC": Signals(None, None, None, None, False, "RJNC"),
    "JRN":  Signals(None, None, None, None, False, "RJN"),
    "JRNN": Signals(None, None, None, None, False, "RJNN"),
    "JRV":  Signals(None, None, None, None, False, "RJV"),
        
        
def condition_met(cond, flags):   
    """
    跳转条件判断（组合逻辑）：flags 为当前标志位字典。
    R 前缀（RJMP/RJZ/…）是相对跳转族：条件与绝对族相同、只是目标算法不同由 cpu 负责）——这里剥掉前缀，复用同一张条件表。
    """
    if cond.startswith("RJ"):
        cond = cond[1:]
```



#### `cpu.py`

```python
#            self.pc.load(other)
            if sig.jump.startswith("RJ"):                 # 相对跳转：目标 = 下一条 + 偏移
                nxt, _, _ = add8(self.pc.value, 2)
                self.pc.load(add8(nxt, other)[0])         # 补码偏移：加法器不必知道正负
            else:
                self.pc.load(other)
```



#### `test_cpu.py`

**测试（+19项断言），总断言达到449项**。





## CALLR的更新

### 基本介绍

```
CALLR @label   →   [0xD0, off]
语义：压返回地址（= CALLR 的下一条，pc+2）；PC ← (pc+2) + off（补码）
```

- **与 CALL 的唯一差别**：目标从“字节里的绝对地址”变成“下一条 + 带符号偏移”——与 JR 完全同一套语义（“从分支之后量起”）；
- 返回地址的压法与 CALL 分毫不差（RET 照用，**RET 无需任何改动**——它只管弹栈，不知道调用是怎么进来的）；
- 范围 ±127，与 JR 相同。**特性不是缺陷**：近处 CALLR、跨大程序仍走绝对 CALL——6502 的 BSR 心智（近分支/远 JMP）。



### 为什么需要

内存里的程序是字节，字节里**没有写着“我住在 0x40”**——代码自己不知道自己的地址。但很多高级玩法需要知道：

- **重定位**：把代码块挪个地方继续跑；
- **查表**：算出“我这块数据在程序尾部哪里”；
- **接口/GOT**（迷你 GOT 站）：入口表 = 本模块地址 + 固定偏移。

x86 有一门经典手艺（今天 Linux 的 PIE 程序还在用）：

```asm
        call  next          ; ① 先把"下一条指令的地址"压进栈
next:   pop   eax          ; ② 立刻弹出来——eax = next 的地址 = 我的地址！
```

**原理**：CALL 的规定动作是“压返回地址再跳”——返回地址 = CALL 的下一条指令的地址。当 CALL 的目标就是它自己的下一条（`call next`，next 就是紧挨着的标号）时，“返回地址”恰好就是**当前这段代码的地址**。POP 把它接住——程序第一次“看见了自己”。

twelfth 第三幕把这个魔术搬到本机：用 CALL+LD 代替 call+pop，机器跑通了，取值正确。**但只成功了一半**：

```
┌──────────────── 程序 A：取 PC 魔术 ────────┐
│  CALL next      ← 【工具】：目的是把"next 的地址"塞进栈   │
│  next:                                    │
│  LD  R0, [SP 所指]  ← 【读栈】：R0 = next 的地址           │
│  ...（用 R0 干活：定位数据表、算偏移...）        │
└────────────────────────────────────────────┘
```

**值取对了吗？——取对了。** CALL 把 next 的地址压栈，LD 读栈，R0 里就是真实的当前地址。机器在**原地跑**时一切正常。这就是“半成功”的那一半。

**这段代码搬到别处还行吗？——不行，死。** 问题出在 CALL 这个**工具本身**：CALL 的操作数字节里装的是**绝对地址**。看血案现场（假设程序原本烧在 0x00，取 PC 成功；现在整体复制到 0x40）：

```
              原址 0x00 处              副本 0x40 处
  0x00: CALL next        0x40: CALL next
  0x02: next: ...        0x42: next: ...

  副本跑起来：
  ① PC=0x40 取指，读到字节 [E0, 02]——"CALL 0x02"
     └── 目标 0x02 是【写死的绝对地址】——指回出生地！！
  ② 控制流跳去 0x02（旧家的 next）
  ③ 但旧家此刻可能已被新数据覆盖/根本没烧东西
     → 跳进乱码，副本死亡
```

CALL 干了**两件事**——①压返回地址（好事，正是魔术要的），②跳目标（坏事，目标是写死的）。魔术只需要①，但 CALL 是捆绑销售，②是搭售的。原地跑时②搭售无害（跳回隔壁就是 next 本身）；搬家后②就出了错——**把控制流拐回原址**。

即：**取 PC 的“值”是对的（栈里的返回地址跟着代码走，因为它在运行时由真实的 PC 算出）；取 PC 的“工具”是错的（CALL 的目标字节是翻译时写死的绝对值，不跟代码走）**。值与工具分裂——这就是“半成功”的全部含义。



另外**JR 修不了这个问题**：

- JR **不压栈**——它没有“返回地址”这个副产品，栈里空空如也，POP/读栈无物可取，魔术的第一步就不成立；
- 魔术要的恰恰是“压栈 + 相对跳”这个**组合**——现有指令集里，压栈的（CALL）不相对，相对的（JR）不压栈。**两半能力各自存在，合在一起的那条指令是空的**——0xD0 段至今空着，就是在等它。





### 相关文件的更新

#### `isa.py`

还是**三处机器扩展**。先 isa.py（操作码、编码、译码、反汇编）

```python
"""
操作码更新：
    0xD0       CALLR [off]         相对调用：返回地址压栈 + 跳下一条+偏移
                                    （取 PC 魔术全成功——调用也随代码走）
"""
OP_CALLR = 0xD0               # 相对调用：压返回地址 + 跳下一条+偏移（PIC 调用）

MNEMONICS = (("LDI", "MOV", "LD", "ST", "LDX", "STX") + ALU_OPS + CARRY_OPS
             + UN_OPS + UN2_OPS + JUMPS + JR_OPS
             + ("PUSH", "POP", "CALLR", "CALL", "RET", "HALT"))


# ---------- 汇编辅助：助记符 → 机器码（每条两字节） -----
def I_CALLR(off):
    return [OP_CALLR, off & 0xFF]   # 偏移按补码存（-128..127），同 JR 族
 
# ---------- 译码：机器码 → 结构化字段 ----------    
if op == OP_CALLR:
    return "CALLR", None, arg & 0xFF                  # 偏移字节原样，按补码解读

#在disasm函数内，反汇编
if name == "CALLR":
    return f"CALLR {other - 256 if other > 127 else other:+d}"
```



#### `control.py`

```python
"""
控制信号的含义：
  jump    PC 下一拍：None=顺序 +2 / 条件名 / "CALL"=压返回地址并跳 /
          "RET"=弹返回地址 / "HALT"=停机 / "R"+条件名（RJMP、RJZ…）=
          相对跳转（目标 = pc+2+带符号偏移——控制流位置无关）/
          "RCALL"=压返回地址 + 相对跳（CALL 的压栈半 + JR 的相对半，
          调用随代码走——取 PC 魔术全成功）
"""

    # CALLR：CALL 的压栈半 + JR 的相对半——返回地址照压（魔术的"值"），
    # 目标改为 pc+2+带符号偏移（魔术的"工具"随代码走）——PIC 调用
    "CALLR": Signals(None, None, None, None, False, "RCALL"),
```



#### `cpu.py`

```python
#        elif sig.jump == "CALL":
#            ret, _, _ = add8(self.pc.value, 2)        # 返回地址 = CALL 的下一条
        elif sig.jump in ("CALL", "RCALL"):
            ret, _, _ = add8(self.pc.value, 2)        # 返回地址 = 调用的下一条
            
            
            
#            self.pc.load(other)                       # 声明跳入子程序
            if sig.jump == "RCALL":                  # 相对调用：目标 = 下一条 + 偏移
                self.pc.load(add8(ret, other)[0])     # 补码偏移：加法器不必知道正负
            else:
                self.pc.load(other)                   # 声明跳入子程序（绝对）  
```



#### `test_cpu.py`

**测试（+13项断言），总断言达到462项**。



