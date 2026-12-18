[TOC]

# 概述

```
ASM/
├── __init__.py
├── asm.py          # 汇编器本体：行解析 + 指令签名表 + 两遍扫描 + 伪指令
└── test_asm.py     # 四重验证：与 isa.I_* 差分 / 标号与伪指令 / 错误用例 / 端到端上机对账
```

汇编器的定位：**一个“文本 → 机器码”的翻译器，纯外挂工具，零改动现有机器**——这也决定了它的文件布局和算法结构。



## 语法设计

| 语法元素    | 形式           | 说明                                                         |
| ----------- | -------------- | ------------------------------------------------------------ |
| 标号        | name: 行首     | 供跳转引用，值 = 该处地址                                    |
| 注释        | ; 到行尾       |                                                              |
| 寄存器      | R0~R7          |                                                              |
| 立即数      | #5、#0x1F      | # 前缀，支持十进制/十六进制                                  |
| 内存地址    | [0x80]         | LD/ST 专用，方括号                                           |
| 跳转目标    | 标号名或裸数字 | 标号是重点，裸数字兜底                                       |
| 伪指令 .org | .org 0x00      | 设置后续代码的装载地址                                       |
| 伪指令 .db  | .db 1,2,"AB"   | 直接放数据/字符串（ASCII 展开），hello 类程序的数据区不用再手拼 |

指令的**操作数形态表**（每种助记符该接什么操作数）内建在汇编器里——这又是一张“文档即代码”的表，和 control.py 的微码表呼应。



## 核心算法：两遍扫描

**为什么必须两遍**：跳转可以引用**后面才定义**的标号（前向引用）——

```
    JNZ loop      ← 扫到这行时 loop 还不存在！
    ...
loop: DEC R0      ← loop 的地址此刻才确定
```

一遍扫描无法解决这种“先用后定义”。经典解法：

- **第一遍（定位）**：逐行解析出（标号、助记符、操作数），只算地址不生成代码——每条指令 +2 字节（统一双字节格式让这一步退化成数数，这是当初格式决策的又一红利），`.db` 按实际字节数推进。产出**符号表**：标号 → 地址。
- **第二遍（生成）**：重新扫一遍，这次所有标号引用查表得地址，调用 `isa.I_*` 生成两字节，拼成完整程序。

**刻意复用 isa.I_\* 做编码器**：编码规则只存在于 isa.py 一处（单一事实源）——将来 ISA 加指令（比如 ADC），汇编器只需在签名表加一行，编码逻辑零重复。

**错误处理沿用项目“炸得响”哲学**：未定义标号、重复标号、寄存器越界、未知助记符、操作数形态不符——全部带行号抛异常，在**汇编期**（上机之前）就拦截，而不是让错误程序上机后表现成诡异结果。



## loop的定位





# ASM目录下的具体工作

## `asm.py`

```
asm.py
├── 文件头（语法规范文档）
├── AsmError          自定义异常
├── _Stmt             语句容器
├── _SIGS             指令签名表（灵魂）
├── 两个正则
├── _parse            文本 → 语句列表
├── _num/_reg/_db_bytes   三个解析原语
├── _pass1            第一遍：定位、建符号表     ← .org/.db 在此
├── _operand          操作数翻译
├── _pass2            第二遍：生成字节           ← .org/.db 也在此
├── assemble/assemble_file  对外 API
└── __main__          CLI（--run）
```

`_parse` 剥注释/提标号/拆操作数 → **签名表** `_SIGS`（每种助记符该接什么形态的操作数、用哪个 `isa.I_*` 编码——编码单一事实源仍在 isa，本模块零重复）→ `_pass1` 用位置计数器建符号表（校验重复标号、.org 只许前进）→ `_pass2` 查表生成字节（跳转目标/`[标号]` 地址都在此解析，未定义标号带行号报错）。

- `lambda r, s, _n=name: ...` 里的 `_n=name` 是**闭包陷阱的解药**：lambda 捕获的是变量而非值，循环里不固定住 `name`，所有 lambda 最后都会指向最后一个名字
- 编码器直接用 `isa.I_LDI` 等——**编码规则只活在 isa.py 一处**，汇编器零重复实现



```python
import re
 
from CPU import isa
 
#自定义异常
class AsmError(Exception):
    """汇编错误（消息含行号，在汇编期拦截，不等到上机）。"""
 
 
#解析结果的容器
class _Stmt:
    """一条解析后的语句：行号（报错有） + 标号（可无） + 助记符 + 操作数字符串列表。"""
    __slots__ = ("no", "label", "mnemonic", "ops")
 
    def __init__(self, no, label, mnemonic, ops):
        self.no, self.label, self.mnemonic, self.ops = no, label, mnemonic, ops
 
 
# ---------- 指令签名表：助记符 → (各操作数形态, 编码器) ----------
 
# 形态表 + 编码器，成对出现
_SIGS = {
    "LDI": (("reg", "imm"), isa.I_LDI),
    "MOV": (("reg", "reg"), isa.I_MOV),
    "LD":  (("reg", "addr"), isa.I_LD),
    "ST":  (("reg", "addr"), isa.I_ST),
}

# 7 条算逻指令一行生成
_SIGS.update({name: (("reg", "reg"), lambda r, s, _n=name: isa.I_ALU(_n, r, s))
              for name in isa.ALU_OPS})

_SIGS["ADC"] = (("reg", "reg"), isa.I_ADC)   # 带进位加减：独立编码段 0xA0/0xA8
_SIGS["SBB"] = (("reg", "reg"), isa.I_SBB)

# 4 条单目指令一行生成
_SIGS.update({name: (("reg",), lambda r, _n=name: isa.I_UN(_n, r))
              for name in isa.UN_OPS})
#NOT/ROL/ROR
_SIGS.update({name: (("reg",), lambda r, _n=name: isa.I_UN2(_n, r))
              for name in isa.UN2_OPS})

#8 条相对跳转指令一行生成
_SIGS.update({name: (("rtarget",), lambda off, _n=name: isa.I_JR(_n, off))
              for name in isa.JR_OPS})


# 8 条跳转指令一行生成
_SIGS.update({name: (("target",), lambda t, _n=name: isa.I_JMP(_n, t))
              for name in isa.JUMPS})


#新增的CALL/RET+CALLR
_SIGS["CALL"] = (("target",), isa.I_CALL)
_SIGS["CALLR"] = (("rtarget",), isa.I_CALLR)   # 相对调用：写目标标号，偏移由汇编器算（同 JR）
_SIGS["RET"] = ((), isa.I_RET)

#新增PUSH/POP
_SIGS["PUSH"] = (("reg",), isa.I_PUSH)
_SIGS["POP"] = (("reg",), isa.I_POP)

#新增LDX/STX
_SIGS["LDX"] = (("reg", "reg"), isa.I_LDX)
_SIGS["STX"] = (("reg", "reg"), isa.I_STX)

_SIGS["HALT"] = ((), isa.I_HALT)
 
_LABEL_RE = re.compile(r"^([A-Za-z_]\w*)\s*:\s*(.*)$")
_IDENT_RE = re.compile(r"[A-Za-z_]\w*")
 
 
# ---------- 解析 ----------
 
def _parse(source):
    """源文本 → 语句列表（剥注释、提标号、拆助记符与操作数）。"""
    stmts = []
    for no, raw in enumerate(source.splitlines(), 1):  # 行号从 1 数
        text = raw.split(";", 1)[0].strip()  # ① 剥注释
        if not text:     #    空行跳过
            continue
        label = None
        m = _LABEL_RE.match(text)    # ② 提标号（name: 前缀）
        if m:
            label, text = m.group(1), m.group(2).strip()
        if not text:
            stmts.append(_Stmt(no, label, None, []))
            continue
        parts = text.split(None, 1)   # ③ 拆助记符 + 操作数串
        mnemonic = parts[0].upper()   #    小写 ldi → LDI
        ops = [o.strip() for o in parts[1].split(",")] if len(parts) > 1 else []  #    逗号分操作数
        stmts.append(_Stmt(no, label, mnemonic, ops))
    return stmts
 
 #int(tok, 0) ——基数传 0 让 Python 自动识别 0x/0b/十进制，一行支持三种进制
def _num(no, tok):
    try:
        return int(tok, 0)                     # 自动识别 0x / 0b / 十进制
    except ValueError:
        raise AsmError(f"第 {no} 行：非法数字 {tok!r}") from None
 
#正则 [Rr]([0-7]) 限定 R0~R7，R8 当场报"非法寄存器"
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
 
def _pass1(stmts):
    symbols = {}
    lc = 0          # ★ 位置计数器（离线版 PC）
    for st in stmts:
        if st.label is not None:
            if st.label in symbols:       #    重复标号 → 拒绝
                raise AsmError(f"第 {st.no} 行：标号 {st.label!r} 重复定义")
            symbols[st.label] = lc             # 标号 = 此刻的 LC，本身占 0 字节
        if st.mnemonic is None:
            continue
        if st.mnemonic == ".ORG":
            if len(st.ops) != 1:
                raise AsmError(f"第 {st.no} 行：.org 恰需一个地址")
            addr = _num(st.no, st.ops[0])
            if addr < lc:        #    只许前进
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

#第二遍的操作数翻译
#四种形态各自的语法约束在这里强制：立即数缺 #、地址缺方括号都报错并给出建议写法——语法前缀（#、[]）的本质就是让解析器不用猜操作数类型。
#def _operand(no, kind, tok, symbols):
def _operand(no, kind, tok, symbols, here=0):
    if kind == "reg":
        return _reg(no, tok)
    if kind == "imm":  
        if not tok.startswith("#"):
            raise AsmError(f"第 {no} 行：立即数需要 # 前缀（如 #5），得到 {tok!r}")
        #return _num(no, tok[1:])
        inner = tok[1:].strip()
        if _IDENT_RE.fullmatch(inner):         # #标号：取标号地址作立即数
            if inner not in symbols:
                raise AsmError(f"第 {no} 行：未定义标号 {inner!r}")
            return symbols[inner]
        return _num(no, inner)
    
    if kind == "addr":
        if not (tok.startswith("[") and tok.endswith("]")):
            raise AsmError(f"第 {no} 行：地址需要方括号（如 [0x80]），得到 {tok!r}")
        inner = tok[1:-1].strip()
        if _IDENT_RE.fullmatch(inner):         # [标号] 也允许
            if inner not in symbols:
                raise AsmError(f"第 {no} 行：未定义标号 {inner!r}")
            return symbols[inner]
        return _num(no, inner)
    
    if kind == "rtarget":                      # JR 族：写目标，偏移由汇编器算
        target = _operand(no, "target", tok, symbols)
        off = target - (here + 2)              # 从下一条指令量起（6502 同款）
        if not -128 <= off <= 127:
            raise AsmError(f"第 {no} 行：相对跳转偏移 {off:+d} 超出 ±127"
                           f"（目标 {target:#04x}）——远跳请用绝对 JMP")
        return off
    
    # kind == "target"
    if _IDENT_RE.fullmatch(tok):
        if tok not in symbols:
            raise AsmError(f"第 {no} 行：未定义标号 {tok!r}")
        return symbols[tok]
    return _num(no, tok)
 
    
#第二遍：生成
def _pass2(stmts, symbols):
    out = []
    for st in stmts:
        if st.mnemonic is None:
            continue
        if st.mnemonic == ".ORG":
            addr = _num(st.no, st.ops[0])
            out.extend([0] * (addr - len(out)))     # 前进补零
            continue
        if st.mnemonic == ".DB":
            for item in st.ops:
                out.extend(_db_bytes(st.no, item))
            continue
        kinds, enc = _SIGS[st.mnemonic]
        #args = [_operand(st.no, k, t, symbols) for k, t in zip(kinds, st.ops)]  # 按形态表逐个翻译
        args = [_operand(st.no, k, t, symbols, len(out)) for k, t in zip(kinds, st.ops)] # len(out) 即当前地址
        
        out.extend(enc(*args)) #   经 isa.I_* 编码
    return out
 
 
def assemble(source):
    """汇编源文本 → 机器码字节列表（映像从地址 0 起）。"""
    stmts = _parse(source)
    return _pass2(stmts, _pass1(stmts))
 
 
def assemble_file(path):
    with open(path, encoding="utf-8") as f:
        return assemble(f.read())
    
if __name__ == "__main__":        # 直接运行（python -m ASM.asm）才进；被 import 时不进
    import sys
    from CPU.isa import disasm    # 反汇编：翻译的逆过程，用来打印对照表

    run = "--run" in sys.argv     # 选项检测：'--run' 出现在参数列表任意位置即为真
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    #       └── 列表推导式：丢掉 argv[0]（程序路径），滤掉 -- 开头的选项，剩下位置参数
    if len(args) != 1:
        print("用法：python -m ASM.asm 源文件.asm [--run]")
        sys.exit(2)               # 约定俗成：2 = 用法错误（区别于 1 = 运行失败）

    code = assemble_file(args[0])          # args[0] = 那个 asm 文件（选项放哪都不影响）

    if run:                                 # ---- 上机模式 ----
        from CPU.cpu import CPU
        cpu = CPU(code)                     # 字节装载进机器
        n, halted = cpu.run(trace=True)     # 带指令跟踪执行到 HALT
        print(f"\n执行 {n} 条指令，停机={halted}")
        print(f"寄存器：{[cpu.rf.read(i) for i in range(8)]}")   # 列表推导式读 8 个寄存器
        print(f"标志：  {cpu.flags()}")
        sys.exit(0)

    print(" 地址   机器码     反汇编")        # ---- 译文模式 ----
    for i in range(0, len(code) - 1, 2):    # 步长 2：一次取一条指令（两个字节的"一对"）
        op, arg = code[i], code[i + 1]      #     上限 len-1 保证 i+1 不越界
        try:
            text = disasm(op, arg)          # 数据字节译不出指令 → ValueError
        except ValueError:
            text = "（数据/非法）"           # 捕获后降级显示，不中断整个清单
        print(f"{i:#06x}:  {op:02X} {arg:02X}     {text}")
        #            └地址十六进制6宽┘└两位大写十六进制┘
```



## `example.asm`

```asm
; 汇编器示例：累加 1..5，结果存 0x80
; 用法：python -m ASM.asm ASM/example.asm
        LDI R0, #5
        LDI R1, #0
loop:
        ADD R1, R0
        DEC R0
        JNZ loop
        ST  R1, [0x80]
        HALT
 
```

结果如下：

```
地址      机器码     反汇编
0x0000:  00 05     LDI R0, #5
0x0002:  01 00     LDI R1, #0
0x0004:  21 00     ADD R1, R0
0x0006:  60 00     DEC R0
0x0008:  7A 04     JNZ 0x04
0x000a:  19 80     ST  R1, [0x80]
0x000c:  F0 00     HALT
```

`python -m ASM.asm` 是**汇编器**，它只负责翻译（文本 → 机器码）并把译文打印给你核对，**并不执行程序**。R1 从 0 变成 15 是“上机运行”才会发生的事——这正好又是“翻译 vs 执行”的界限：汇编器交出剧本，CPU 才上台演出。

```bash
python -m ASM.asm ASM/example.asm         # 翻译：打印机器码 + 反汇编（校对译文用）
python -m ASM.asm ASM/example.asm --run   # 翻译 + 上机：带跟踪执行，打印最终状态
```





## `sub_demo.asm`

在CALL/RET 扩机阶段新增，递归求和 1..10

```asm
; 子程序演示：递归求和 1..n（硬件栈版）
; 运行：python -m ASM.asm ASM/sub_demo.asm --run
        LDI R0, #10         ; n = 10
        LDI R1, #0          ; 结果累加器
        LDI R5, #0          ; 常数 0
        CALL sum            ; R1 = 1+2+...+10 = 55
        ST  R1, [0x80]      ; 结果存入内存
        HALT
 
sum:                        ; sum(n)：下降前先累加，n==0 直达 RET
        CMP R0, R5
        JZ  done
        ADD R1, R0
        DEC R0
        CALL sum            ; 递归：每层返回地址自动压栈
done:
        RET                 ; 逐层弹栈回家
```



## `pushpop_demo.asm`

```asm
; PUSH/POP 演示：定义直译版阶乘（乘法在递归返回之后）
; 对照 fifth/fact 讨论里"算出 0"的失败版——两个 PUSH/POP 正是救命的差异
; 运行：python -m ASM.asm ASM/pushpop_demo.asm --run
        LDI R5, #0          ; 常数 0
        LDI R0, #5          ; n = 5
        LDI R1, #1          ; 累乘器
        CALL fact
        HALT                ; 期望 R1 = 120
 
fact:
        CMP  R0, R5         ; n == 0？
        JZ   done
        PUSH R0             ; ★ 存本层 n（递归会毁掉它）
        DEC  R0
        CALL fact           ; 先算 fact(n-1)
        POP  R0             ; ★ 取回本层 n
        MUL  R1, R0         ; 再乘——此刻 R0 是完璧归赵的本层 n
done:   RET
 
```



## `test_asm.py`

汇编器 行为测试，运行指令如下（在项目根目录下执行）：

```bash
python -m ASM.test_asm 

echo "===CLI 演示===" && python -m ASM.asm ASM/example.asm
```

**152 项断言**，验证方式:

| 层           | 内容                                                    | 断言数 |
| ------------ | ------------------------------------------------------- | ------ |
| 编码差分     | 24 种助记符 × 8 寄存器，assemble 输出逐字节对照 isa.I_* | 131    |
| 标号与伪指令 | 前向/后向标号、.db 字符串、.org 补零、标号指令同行      | 6      |
| 错误用例     | 九类错误全部带行号地炸（含“错误含行号”专项）            | 9      |
| 端到端       | 阶乘汇编→上机→120 ✓；累加+存取数据区+[msg] 标号寻址     | 6      |

增 CALL/RET 编码差分和“汇编文本写递归”的端到端，**+9 ，总断言达到161项**。

增PUSH/POP测试，**+19 ，总断言达到180项**。

增LDX/STX测试， **+34，总断言达到214项。**

增ADC /SBB测试，**+22，总断言达到236项。**

增NOT/ROL/ROR测试，**+30，总断言达到266项。**

增JR族测试，**+15，总断言达到281项。**

增CALLR测试，**+6，总断言达到287项。**

增LDR/ADR测试，**+24，总断言达到311项。**

