# mock_CPU

用软件自底向上模拟 8 位 CPU：感知机逻辑门 → 加法器 → ALU → 时序部件 → 存储部件 → 指令集与整机（已跑通），附迷你汇编器。

## 结构

- `ALU/` — 组合算术部件
  - `gate.py` 基本逻辑门（纯 Python 算术，~0.2µs/门；原 numpy 感知机版见 git 历史，26× 提速，197 万项穷举验证数学等价）
  - `full_adder.py` 半加器 → 全加器 → 8 位行波进位加减法器（补码减法，带 cin 端口）
  - `alu.py` 11 种运算 + Z/N/C/V 标志位（ADC/SBB 复用加减法器，只换进位来源）
  - `test_alu.py` 穷举测试（197 万项断言）
- `COMB/` — 通用组合部件
  - `mux.py` 门级 2 选 1 / one-hot AND-OR 阵列 / 字级多路选择器
  - `decoder.py` n → 2^n one-hot 译码器（带使能端）
  - `test_comb.py`
- `SEQ/` — 时序部件
  - `dff.py` D 触发器 + 时钟（行为级：显式状态 + 边沿统一提交）
  - `register.py` 8 位寄存器（8 个 DFF 共享时钟组成）
  - `register_file.py` 8×8 位寄存器堆（双读端口 MUX + 单写端口译码器）
  - `pc.py` 程序计数器（incr 经加法器自增 / load 跳转装载）
  - `test_seq.py` / `test_register_file.py` / `test_pc.py`
- `MEM/` — 存储部件
  - `ram.py` 256 字节同步 RAM（读组合、写打拍、load_program 烧写）
  - `test_ram.py`
- `CPU/` — 指令集与整机（阶段三）
  - `isa.py` 统一双字节指令编码、46 种助记符、汇编辅助与反汇编
  - `control.py` 控制器（"微程序 ROM"查找表 + 跳转条件判断；CMP/INC/DEC 派生；
    c_from 字段选择加法器进位来源 0/1/C——ADC/SBB 与 ADD/SUB 只差这一格）
  - `cpu.py` 整机接线 + step()/run()（一拍一条指令，统一提交）
  - `test_cpu.py` 单指令 → 条件分支 → 循环程序差分（476 项断言）
- `ASM/` — 迷你汇编器 + 链接器（工具层，零机器改动）
  - `asm.py` 两遍扫描：标号自动解析、`.org`/`.db` 伪指令、CLI（`--run` 上机、
    `--om` 出目标模块）；`assemble_module()` 模块态——外部标号记 refs、
    本模块绝对引用记 relocs、相对指令永不记账
  - `objfmt.py` 目标模块格式 .om（code/symbols/refs/relocs 四件——
    COFF 三件套教学缩影；JSON 文本打开即读，不冒充二进制 .o）
  - `link.py` 迷你链接器：布局/解析/回填三步（驱动在前 = 入口 0；
    "加法不覆盖"，相对字节零修补）
  - `test_asm.py` 311 项（编码差分/标号/错误/端到端）+ `test_link.py` 52 项
    （金标准差分：链接版与源码拼接版逐字节相同）；`example.asm`、
    `sub_demo.asm`（递归求和）、`pushpop_demo.asm`（PUSH/POP 阶乘）示例
  - `dec_io.asm` 十进制 I/O 程序库（div10 / print_dec / parse_dec / lfsr——
    项目第一个库文件：源码拼接与 .om 目标码分发双轨）
- `programs/first_program.py` — 入门示例：带指令跟踪的阶乘循环程序（见「第一个程序」）
- `programs/second_hello.py` — 第二个示例：内存映射 I/O + 自修改代码打印字符串（见「第二个程序」）
- `programs/third_screen.py` — 第三个示例：帧缓冲"屏幕" + 字符流/回车端口（见「第三个程序」）
- `programs/fourth_multibyte.py` — 第四个示例：16 位多字节加减法，手工传递进位（见「第四个程序」）
- `programs/fourth_multibyte_v2.py` — 第四示例的 ADC/SBB 版：16 位 76→25 条、32 位展开链、
  指针循环翻车现场（INC/DEC 重写 C，该缺陷已修复——程序原地算对）三幕
  （见「第四个程序」v2 小节）
- `programs/fourth_multibyte_v3.py` — 第四示例的指针循环版：翻车程序复活差分验收、
  立此存照、任意位宽（实测 256 位）与空间/时间账本（见「第四个程序」v3 小节）
- `programs/fifth_division.py` — 第五个示例：软件除法（移位相减恢复余数法，121 组矩阵差分）（见「第五个程序」）
- `programs/sixth_munch.py` — 第六个示例：XOR 花纹（Munching Squares，1962 PDP-1 demo 祖师爷）（见「第六个程序」）
- `programs/sixth_munch_v2.py` — 第六示例的寄存器间接版：同一张表新旧两机制逐字节差分（547→483 条）
- `programs/seventh_corewar.py` — 第七个示例：Core War 核心大战——蠕虫 vs 轰炸机共享内存决斗（见「第七个程序」）
- `programs/eighth_echo.py` — 第八个示例：输入端口 0xFC 开通——回声机与按键分支（见「第八个程序」）
- `programs/ninth_snake.py` — 第九个示例：贪吃蛇（复古模式 ~1 FPS）——键盘 + 帧缓冲首次合体，差分自校验（见「第九个程序」）
- `programs/ninth_snake_v1_1.py` — 第九示例修复版：防掉头双变量防线 + 死亡拍单帧渲染 + 方向仪表盘，三幕验收（回归/立此存照/修复证明）（见「第九个程序」v1.1 小节）
- `programs/ninth_snake_v1_2.py` — 第九示例 v1.2：★ 修复——循环重排为 tick→sample→render，转向等待窗口可视化
- `programs/ninth_snake_v1_3.py` — 第九示例 v1.3：固定步长累加器（方案③）——游戏速度与机器速度解耦，默认 3 拍/秒
- `programs/tenth_acceptance.py` — 第十个示例：验收程序——冒泡排序 + 十进制打印，源码主体为
  .asm 文本、微型调用约定、栈的两种真实用法（见「第十个程序」）
- `programs/eleventh_guess.py` — 第十一个示例：猜数字——人猜机 / 机猜人两幕对话机，
  parse_dec 对偶 print_dec、二分 7 问 + 说谎检测（见「第十一个程序」）
- `programs/twelfth_jr.py` — 第十二个示例：相对跳转 JR——位置无关的两个实验、块状 imp
  零补丁迁徙、取 PC 魔术半成功（见「第十二个程序」）
- `programs/thirteenth_callr.py` — 第十三个示例：相对调用 CALLR——半成功复现与翻案
  （同一字节搬迁后绝对版死、相对版活，取 PC 值自动是新家地址）、PIC 块
  LFSR 三基址闭环（见「第十三个程序」）
- `programs/fourteenth_reladdr.py` — 第十四个示例：相对数据寻址 LDR/ADR——读的
  翻案（绝对版取空格子/LDR 版取新家字符串）、写的翻案（ADR+STX 落新家
  老家无损）、自搬家闭环（零绝对字节块复制→副本复活→自报新家地址）
  （见「第十四个程序」）
- `programs/fifteenth_linker.py` — 第十五个示例：多模块链接——拼接时代回放、
  dec_io 落盘 .om 分发 + link 三步装配（与拼接版逐字节差分）、搬家
  字节立此存照（驱动欠账回填 / 库重定位 +基址 / 纯 PIC 块零补丁）
  （见「第十五个程序」）

## 架构与数据通路

分层依赖（自底向上搭建，箭头方向即 import 方向，永不反向）：

```
第 5 层 集成        CPU/cpu.py                          ← 唯一 import 四个部件包的文件（塔尖）
第 4 层 规格与语义   CPU/isa.py · CPU/control.py          ← 零依赖的纯定义（指令编码 / 微程序表）
第 3 层 系统部件     SEQ/register_file.py · SEQ/pc.py · MEM/ram.py
第 2 层 功能部件     SEQ/register.py · COMB/mux.py+decoder.py · ALU/full_adder.py · ALU/alu.py
第 1 层 原语        SEQ/dff.py（记忆之根）· ALU/gate.py（组合之根）
```

三条架构铁律：依赖严格单向（部件包不知道 CPU 的存在）；isa/control
不依赖任何部件（纯规格，换实现不动规格）；跨包 import 仅 8 条
（COMB→ALU、SEQ→ALU/COMB、CPU→ALU/SEQ/MEM、ASM→CPU、CPU→ASM
——前 7 条为机器与工具环既有边，第 8 条 CPU→ASM 是 test_cpu 用
assemble() 生成程序字节的测试侧边（先行小站）；耦合面刻意收窄，
边集由 test_cpu 断言冻结，新增耦合必须显式改表）。

一条指令的旅程（`CPU.step()` 五步，声明与提交分离）：

```
PC ─地址→ RAM.read×2 ─op,arg→ isa.decode → control.signals（微码七信号）
                                             │
RF.read（门级 MUX 译码选择）─A,B→ ALU ─结果+标志┤
      │                             ├→ RF.write / RAM.write（声明）
      │                             └→ 4×DFF 标志位（声明）
      └→ PC 下一拍：add8(pc,2) 顺序 / load(目标) 跳转（声明）
                              ↓
                   clk.tick() ← 全机唯一提交点：PC、寄存器、RAM、标志同时翻转
```

第七个控制信号 `c_from` 选择加法器/旋转器进位来源（0 / 1 / C 标志）：
ADC/SBB 不是新电路，是同一加减法器换一个进位来源——C 标志的旧值经
反馈线回到 ALU 进位口，进位得以跨指令接力（本拍算出的新标志要等 tick
才提交）；ROL/ROR 也走这根线穿 C 旋转，完成多字节移位链。

内存地图（端口/栈分家后正式分区——tenth 的相撞花絮推动此图诞生：
此前各约定逐站累积，从未对过总账）：

```
0xFF │ 预留（未来状态口）
0xFE │ 控制台端口 ─┐
0xFD │ 回车端口    ├ I/O 阁楼（栈不路过）
0xFC │ 键盘端口 ──┘  兼空栈哨兵 SP=0xFC
0xFB ▼ 栈顶：PUSH 向下生长，与数据区相向而行（相遇即溢出，无保护）
     │ 数据 / 帧缓冲（0xC0~ 一带，按程序各自约定）
     │ 程序 0x00~（PC 启动位）
```

测试金字塔：ALU 197 万项穷举打底，向上 COMB 109、SEQ 18+23+9、MEM 11、
CPU 476、工具环 ASM 311+52——底层全绿，上层失败只需查上层。

## 运行（包结构：全部在项目根目录、用 -m 运行）

```bash
python run_all.py           # 全量回归一键入口：9 套测试 + 全部示例程序（约 25 秒）
python audit_counts.py      # 计数对账：文档里的数字 vs 机器实数（发布前必跑，约 15 秒）
# 示例程序已归档 programs/ 子目录：python programs/xxx.py（run_all 内部即此形态）
python -m CPU.cpu           # 整机演示：带指令跟踪的累加循环
python -m CPU.test_cpu      # CPU 测试（含斐波那契等循环程序差分，约 3 秒）
python -m ASM.test_asm      # 汇编器测试（311 项断言，瞬时）
python -m ASM.test_link     # 链接器测试（52 项断言，金标准差分，瞬时）
python -m ASM.asm ASM/example.asm        # 汇编：打印机器码 + 反汇编
python -m ASM.asm ASM/example.asm --run  # 汇编 + 上机执行（带跟踪）
python -m ASM.asm ASM/sub_demo.asm --run # 递归求和演示（CALL/RET 硬件栈）
python -m ASM.asm ASM/pushpop_demo.asm --run # 定义直译版阶乘（PUSH/POP 保存现场）
python -m ALU.test_alu      # ALU 穷举测试（约 12 秒，197 万项断言）
python -m COMB.test_comb    # 组合部件测试（瞬时）
python -m SEQ.test_seq      # 时序行为测试（瞬时）
python -m SEQ.test_register_file
python -m SEQ.test_pc
python -m MEM.test_ram
```

## 文档地图

程序详情不在本 README——三份门面文档各管一层：

| 文档 | 管什么 |
|------|--------|
| **[programs/示例程序介绍.md](programs/示例程序介绍.md)** | 第一个~第十五个程序逐个小节 + 输出三部曲共性 + 化石版本群——示例程序怎么跑、每幕演什么、翻过什么车 |
| **[汇编指令介绍.md](汇编指令介绍.md)** | 46 条指令逐条详解、标志速查、操作码总表、汇编器/链接器用法 |
| **Documents/**（梳理目录） | 建塔编年史：0-架构四快照与历程、各包目录的工作记录、指令集生长期八章 |

## 指令集（统一双字节：操作码 + 操作数字节）

```
LDI/MOV/LD/ST   数据传送（立即数/寄存器/内存）
LDX/STX         寄存器间接读写（地址 = 指针寄存器内容，Rd←mem[Rn] / mem[Rn]←Rs）
ADD SUB AND OR XOR MUL CMP   R0~R7 寄存器运算，CMP 只更新标志不写回
ADC SBB         带进位加减（进位输入 = C 标志）：多字节运算的进位链
INC DEC SHL SHR 单目运算（INC/DEC 即 B=1 的 ADD/SUB，但只写 Z/N——C/V 保持）
NOT ROL ROR      位操作单目：NOT 取反（只写 Z/N，NEG 惯用法 NOT+INC）；
                 ROL/ROR 穿 C 旋转（cin=C）——多字节移位链原语 SHL lo/ROL hi
JMP JZ JNZ JC JNC JN JNN JV 条件跳转（消费 Z/N/C/V）
JR JRZ … JRV    相对跳转族（目标 = 下一条 + 带符号偏移，±127）：控制流位置无关
CALLR 相对调用（0xD0：压返回地址 + 跳下一条+偏移——CALL 的压栈半 + JR 的
                相对半，调用随代码走，取 PC 魔术全成功）
LDR/ADR 相对取数/取址（0xD8/0xE8：mem[下一条+偏移] / 下一条+偏移 本身——
                x86 RIP 相对与 ARM literal pool/ADR 同款，数据随代码走）
CALL/RET 子程序调用与返回（硬件栈：SP 空栈=0xFC 阁楼下，返回地址压栈，栈从 0xFB 向下生长）
PUSH/POP 压栈/弹栈（保存与恢复现场——递归中"活过下一次调用"的保障，序言/尾声雏形）
HALT 停机；0xF8 预留 DIV
```

## 迷你汇编器（ASM/）

`ASM/asm.py` 用**两遍扫描**把汇编文本翻译成机器码：第一遍用位置计数器（LC）
建符号表（标号 → 地址，标号本身占 0 字节）；第二遍查表生成字节，前向/后向
引用统一解决。编码的单一事实源在 `CPU/isa.py`——全部经 `isa.I_*` 编码，
汇编器零重复实现；十类错误（未定义/重复标号、非法寄存器、缺 `#`/`[]`、JR 偏移越界等）
**带行号**在翻译期拦截。

语法刻意最小化：标号 `name:`（可与指令同行）、注释 `;`、立即数 `#5`/`#0x1F`、
地址 `[0x80]`（也接受 `[标号]`）、跳转目标直接写标号名；伪指令 `.org`（定位，
只许前进、中间补零）与 `.db`（数据/ASCII 字符串）。立即数也接受 `#标号`（取标号
地址）；JR 族与 CALLR 同样写目标标号，偏移由汇编器算。指令与 isa 的 46 条一致，
**助记符大小写不敏感**（`ldi` = `LDI`，解析时统一转大写）；**标号名则大小写敏感**
（`loop` ≠ `Loop`，符号表按原样存取）。标号名只需是合法标识符（字母/下划线开头）——名字是翻译期的
脚手架，查表换成地址后即抹除，机器码里只有数字（有蜕变测试守护此性质）。

从此告别手算跳转地址——三个示例程序曾栽过的坑（地址 +2 事故）由机器数数
根除。

```bash
python -m ASM.test_asm                     # 311 项断言（瞬时）
python -m ASM.asm ASM/example.asm          # 翻译：机器码 + 反汇编对照
python -m ASM.asm ASM/example.asm --run    # 翻译 + 上机执行（带跟踪）
```

测试四层：与 `isa.I_*` 的**编码差分**（46 助记符）、标号与伪指令、
错误用例（含行号专项）、**端到端**（汇编 → 上机 → 与 Python 对账：阶乘 120、
累加 15、CALLR 搬迁照活）。示例源码见 `ASM/example.asm`。

## 多模块链接（ASM/objfmt.py + ASM/link.py）

`assemble_module()` 把单个模块汇编成**目标码**（`.om` = object module，
OS/360 原词；JSON 文本打开即读——真实 .o 是二进制 ELF/COFF 按手册解码，
不冒充 .o 免得扩展名撒谎）。四件：`code`（映像字节，未解析处占位 0）、
`symbols`（标号 → 模块内偏移）、`refs`（外部引用：第 N 字节要填某符号的
最终地址）、`relocs`（本模块绝对引用的修复点）。判据四条：**绝对指令 ×
本模块标号 → relocs（链接时 +基址）；绝对指令 × 外部标号 → refs（占位 0，
链接时 +解析地址）；相对指令（JR/CALLR/LDR/ADR）→ 永不记账（偏移在同模块
内算死，字节原样——PIC 的构建时活证据）；手写数字 → 不记账**（端口号
0xFE 写的人说了算）。**`.org` 在模块态带行号拒绝**——它对绝对地址下令，
而模块没有绝对地址（基址链接时才定），静默按模块内偏移解释会与拼接版
分叉；顺序布局 + 标号可表达同样结构（严格态 `assemble()` 里 .org 照常
合法，帧缓冲烧写等惯用法不受影响）。

`link()` 三步（OS/360 linkage editor 骨架）：① **布局**——按顺序首尾相接
定基址，驱动在前（入口 = 首模块 = 地址 0，房子规则升格为入口语义），不垫
字节；② **解析**——合并符号表，重名指名两个模块、typo 引用在链接期抓
（行号已随汇编结束消失，真实 ld 的 "undefined reference" 同样无行号——
错误分层是史实分工）；③ **回填**——**一种数学**：`字节 = (字节 +
位置地址) & 0xFF`（refs 加解析地址、relocs 加基址——"加法不覆盖"，与机器
8 位加法器共享回绕语义）。总长超 256 → LinkError（地图纪律先行）。

**金标准差分**（test_link 52 项之王的灵魂）：`link(驱动.om, dec_io.om)` 与
`assemble(驱动全文 + dec_io 全文)` **逐字节相同**——拼接版（严格态汇编器）
与模块化装配（模块态 + 链接器）两条零共享代码路径殊途同归。

```bash
python -m ASM.asm ASM/dec_io.asm --om dec_io.om   # 出库（"分发"）
python -m ASM.asm 驱动.asm --om driver.om         # 出驱动
python -m ASM.link driver.om dec_io.om [--run]    # 链接（+ 可直接上机）
python -m ASM.test_link                           # 52 项断言（瞬时）
```

## 关键约定

- 8 位字宽、LSB-first 位列表、超出位宽自动截断
- 新机状态确定性全零（8 寄存器/内存/标志/SP 从 0 出发）——测试中寄存器作
  **计数器**用（断言读增量）可依赖零起点免初始化；作**数据载体**用
  （值本身是断言内容）则必须显式 `LDI` 装值
- 时序纪律：组合阶段"读旧值 + d()/write() 声明"，时钟沿 tick() 统一提交；
  同拍读到的永远是旧值
- 标志位 Z/N/C/V（减法 C 为借位取反，6502/ARM 同派）；ADC/SBB 的进位输入
  = C 标志本身（借位取反惯例下无需取反）；INC/DEC 只写 Z/N、C/V 保持
  （指针步进不踩进位链，x86/6502 同款）；乘法 8x8 → 16 位（存低字节，C=高字节非 0）
- 硬件栈：SP 空栈 = 0xFC（I/O 阁楼 0xFC~0xFF 之下），PUSH 即 SP−1 再写，
  栈从 0xFB 向下生长、与数据区相向而行，无溢出保护
- I/O 端口约定（设备冒充内存，CPU 零知情，示例脚本内定义）：读 0xFC 取键
  （空 = 0 哨兵）；写 0xFE 打字符 / 0xFD 回车；0xFC~0xFF 是"I/O 阁楼"、
  在栈路径之外（端口/栈已分家，见架构节内存地图）；帧缓冲区按程序各自约定
- 依赖方向自底向上：gate → full_adder → alu；dff → register → register_file/pc；
  部件包不知道 CPU 的存在

## 编年史：地址决定权在本机的五幕

一条指令里的地址**什么时候被定死**（学名 binding time / 绑定时机）——这个
变量同时讲得清 a.out→COFF/ELF 的格式演化史与本机的开发顺序：

| 幕 | 绑定时机 | 真实史 | 本机证据 |
|---|---|---|---|
| ① 手编绝对地址 | 编写时 | 1948-55 手编汇编；a.out 的精神 | first~sixth 注释手标地址、手算跳转；fifth 的 **+2 事故** |
| ② 符号表与标号 | 翻译时（仍绝对） | 1970s a.out：符号有、重定位无 | ASM/（蜕变测试：名字不进机器码） |
| ③ 绝望的运行时绑定 | 运行时（地址嵌在指令里） | 前变址寄存器时代的自修改代码 | second/third/sixth 的地址字节补丁 |
| ④ 正规运行时绑定 | 运行时（地址是数据） | 1954-58 **变址寄存器**发明 | LDX/STX（sixth_v2 547→483 差分送别）；栈 = 半版（返回地址运行时产生，但专营不可通用） |
| ⑤ 未至之境（开工中） | 装载时 / 运行时按需 | COFF/ELF：段+重定位+符号表；GOT/PLT 懒绑定 | **PIC 双半全合璧**：控制流（JR 跳转/RET 返回/CALLR 调用——第十二、十三站）+ 数据（LDR/ADR 相对寻址——第十四站，自搬家闭环立此存照）；**构建时已补齐：link.py 多模块**（第十五站，.om 目标码——COFF 教学缩影，绑定时机四谱系集齐）；待建仅剩 GOT 演示（前置 JMP Rn 在远期） |

路线图因此有了历史因果线：**PIC 控制流三件套（JR 跳转 / RET 返回 / CALLR
调用）已齐；base+offset 相对数据寻址 = PIC 完全体收官；link.py 多模块 =
1960s 链接器线已跨——构建时绑定补齐，四谱系（编写时→翻译时→构建时→
运行时）集齐**——待办清单不再只是功能列表，是计算史的重演进度表。

## 路线图

- [x] 逻辑门
- [x] 8 位加减法器
- [x] ALU（算术/逻辑/移位/乘法/标志位）
- [x] 时序骨架：DFlipFlop → Register → Clock
- [x] 存储部件：寄存器堆 / PC / RAM（MUX 与译码器首次登场）
- [x] 指令集与控制器：ISA / 微程序表 / 整机跑通循环程序
- [x] 迷你汇编器 ASM/：两遍扫描、标号自动解析、`.org`/`.db`、CLI `--run`
- [x] CALL/RET 与硬件栈：子程序、嵌套调用、递归（236+161 项断言护体）
- [x] PUSH/POP：栈上保存/恢复现场；定义直译版阶乘与两次递归的 fib 验收（272+180 项断言）
- [x] 寄存器间接寻址 LDX/STX：指针成为寄存器里的普通数据，自修改代码正式退役
  （新旧机制 64 格逐字节差分一致，测试增至 312+214 项）
- [x] ADC/SBB 带进位加减：微码 c_from 字段三选一（0/1/C），C 标志反馈线接入
  ALU；16 位加减 76→25 条、32 位链 21 条（测试增至 366+236 项）
- [x] INC/DEC 的"C 保持"：微码 flags 字段升级为 True/False/"ZN"，INC/DEC 只写
  Z/N、C/V 保持——指针步进不再踩进位链（v2 第二幕翻车程序原地算对，活证据；
  测试 376 项全绿，14 程序回归结果零变化；v3 复活差分验收 + 任意位宽推广
  （实测 256 位）与空间/时间账本）
- [x] 端口/栈分家：SP 初始 0→0xFC，0xFC~0xFF 成 I/O 阁楼、栈从 0xFB 向下与
  数据区相向而行（tenth 相撞花絮推动的内存地图正式化）；端口/帧缓冲/全部
  冻结程序零改动；tenth 回归惯例端口 0xFE 全绿 = 修复验收现场（测试 377 项）
- [x] NOT/ROL/ROR 指令化（0xB0/0xB8/0xC0 段，32→35 条）：ROL/ROR 为穿 C 的
  链式旋转（cin 接 C——c_from 的第三、四位 FLAG 客户），**多字节数从此能
  移位**（SHL lo/ROL hi）；NOT 只写 Z/N 保链（NEG 惯用法 NOT+INC）；ALU 的
  旧自转版旋转同步升级为链式并双 cin 穷举（197.3 万项）；测试 430+266 项
- [x] JR 相对跳转族（0xC8 段，35→43 条）：PIC 雏形——同一段字节两基址逐字节
  相同、原样搬家照跑；块状 imp 零补丁迁徙（第七站 STX 补丁退役），取 PC 魔术
  揭示剩余两块砖（相对 CALL / 相对数据寻址）；汇编器 rtarget + #标号（测试 449+281 项）
- [x] 相对调用 CALLR（0xD0，43→44 条）：PIC 控制流半边收尾——CALL 的压栈半 +
  JR 的相对半（微码 RCALL 哨兵，压栈逻辑与 CALL 合并复用）；twelfth 半成功
  翻案：同一字节搬迁后绝对版死、相对版活，取 PC 值自动是新家地址；PIC 块
  （CALLR 递归 + JRZ 分支 + 取 PC）LFSR 三基址行为逐字节一致；汇编器 rtarget
  零新逻辑直接复用（测试 462+287 项）
- [x] 相对数据寻址 LDR/ADR（0xD8/0xE8，44→46 条）：PIC 数据半边收尾——
  LDR 取 mem[下一条+偏移]（x86 RIP 相对 load 同款）、ADR 只算地址不碰
  内存（ARM ADR / x86 LEA 同款）；读写双翻案（绝对版取空格子/写老家格，
  LDR/ADR+STX 版取新家/写新家槽老家无损）；自搬家闭环：零绝对字节块
  自复制、副本新家复活、自报新家地址——**PIC 完全体双半合璧，ISA 定稿
  46 条**（最后两个 8 对齐族用完）；汇编器 raddr/atarget 新形态（测试
  476+311 项）
- [x] link.py 多模块链接（v1.0 ③收官）：可重定位目标码 .om（objfmt.py：
  code/symbols/refs/relocs 四件，JSON 文本）+ 链接器三步（布局/解析/回填
  ——"加法不覆盖"，相对指令零修补）+ asm 增量 assemble_module（严格态
  零变化）；**金标准差分 = 与源码拼接版逐字节相同**；dec_io 升格字节库
  （.om 分发）；先行小站 test_cpu 四族手拼改 assemble() 生成（偏移不再
  人算，跨包边 7→8 显式上账）；run_all 顶层回归入口（评审建议③）；
  测试 476+311+52 项全绿、21 程序回归零变化——**绑定时机四谱系集齐
  （编写时→翻译时→构建时→运行时），跨过 1960s 链接器线**
- [ ] 阶段四余项：变长指令、多周期状态机、控制器完全微码化（sp_from——
  PUSH/POP/CALL/RET/RJ 手写特例塌缩进微码表）、硬件除法、Breakout/
  迷你 Eliza 等交互程序

