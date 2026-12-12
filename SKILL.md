---
name: aspen-plus-automation
description: Use for Aspen Plus on Windows (BKP, APWZ, INP) to build or troubleshoot flowsheets via COM/MCP, audit native property sources, diagnose RadFrac, kinetics and recycles, read saved results, or verify run evidence and cold reruns. No Computer Use, GUI automation or USER property inputs.
---
# Aspen Plus 自动化：任务 → 物性前置轨道 → 流程模拟 → 输出与检查

## 1. 调用架构

同一会话执行，不创建执行/验证子agent。先按 [I01](modules/intake.md) 冻结目标、范围、禁止项和验收要求，再按本次动作选路。独立复算指在新 COM 会话中运行模型副本。

| 本次动作 | 从哪里开始 | 边界 |
|---|---|---|
| 读取、导出、解释已有结果 | [M09](modules/run/M09-execution-interfaces.md) 只读；已有 `run.json` 可[离线复核](modules/run/M09-execution-interfaces.md#offline-recheck) | 不改物性、不运行流程；注明结果所属版本 |
| 已有模型报错或结果异常 | [M15](modules/run/M15-troubleshooting.md) 先读原始输入与同轮日志，定位首个可验证原因 | 需要重算时转正式流程，不能先跑一遍试试 |
| 新建、改造、优化、正式复算 | [P00](modules/properties/index.md) → [P01](modules/properties/check.md) 五项全过仅 `CONTINUE` → [本次模型原生回读](modules/run/M09-execution-interfaces.md#live-property-admission) `PROCESS_READY` → [R00](modules/run/index.md) | 动力学录入或改变立即 [K01](modules/output/kinetics-validation.md)；物性或温压组成包络改变退回 P00，作废受影响结果 |
| 物性缺证或不适用 | [逐项定位差异](modules/properties/index.md#property-blocker-recovery)，先搭未运行骨架；独立工段满足自身 P01 和准入后可先算 | 仅在用户明确授权时按 [P00 原生估算专节](modules/properties/index.md#native-estimate-diagnostic) 作限定试算，不改变物性验收状态 |

P00 按当前相态、工况和分离任务选一套最合适的全局近似方法，用相关文献说明依据和适用范围。核对纯组分、二元及其他必需输入是否完整、适用且已生效。二元参数先启用全部可用源，再逐对查命中、方向、单位、范围、缺项和零值；留用适用原生记录，追溯缺项和未知零值。数据库与文献数值不同本身不阻断建模。

所有路线都经 [O01](modules/output/index.md) → [O02](modules/output/check.md) 按冻结范围验收。物性问题退 P00，工艺或数值问题退 R00，只读缺证据退 M09。必需项全部通过才 `DELIVER`。

需复算并核对证据时，使用[同轮运行取证](modules/run/M09-execution-interfaces.md#run-evidence)把输入、物性准入、流股、设备与日志关联起来。可选的数值检查覆盖[塔器规范](modules/run/M02-distillation.md#tower-numerical-diagnostics)、[循环撕裂](modules/run/M08-numerics.md#tear-numerical-diagnostics)与[动力学单点](modules/output/kinetics-validation.md#kinetic-point-diagnostics)。

复杂回路按[工段实算与接入](modules/run/index.md#section-integration)逐段验收，优先在上游形成真实杂质出口。多级回收、设备冗余、弛放或物料损失问题查[设备贡献与净排出审查](modules/run/diagnostics/kinetics-recycle-and-delivery-reasoning-additional-fixes.md#unit-contribution-and-net-disposal)。

同一项目多轮改进料、物性、采出、位号或交付口径时，按 [I01 输入合同](modules/intake.md) 更新要求，结合[回收工段续改复盘](modules/run/diagnostics/acrylonitrile-recovery-revision-lessons.md)核对已撤回要求、成品回收率、回流比和同版交付。案例参数只用于复盘。

常用配置直接查[各类塔的设计规范](modules/run/M02-distillation.md#tower-design-specs)、[吸收塔与相分离配置](modules/run/M11-mass-transfer.md#absorber-and-phase-separation)、[闪蒸与澄清器操作](modules/run/M11-mass-transfer.md#flash-setup)、[组分沸点排序及二元参数](modules/properties/index.md#component-order-and-bip)和[设备模块位号与中文作业说明](modules/run/M09-execution-interfaces.md#block-identifiers-and-labels)。完成后按 [O02](modules/output/check.md) 回读验证。

## 2. 运行子模块：同级、互通、原理加案例

| 模块 | 内容 |
|---|---|
| [M01](modules/run/M01-properties-and-boundaries.md) | 需求、物性与流程边界 |
| [M02](modules/run/M02-distillation.md) | 精馏塔与特殊精馏 |
| [M03](modules/run/M03-reactors.md) | 反应器、动力学与多相反应 |
| [M04](modules/run/M04-pressure-transport.md) | 压力输送与压力网络 |
| [M05](modules/run/M05-heat-and-energy.md) | 传热、蒸发、热集成与公用工程 |
| [M06](modules/run/M06-thermal-coupling.md) | 热泵、多效与热耦合 |
| [M07](modules/run/M07-hydraulics-rating.md) | 设备水力学与评级 |
| [M08](modules/run/M08-numerics.md) | 循环、Design Spec、收敛与验证 |
| [M09](modules/run/M09-execution-interfaces.md) | COM、MCP、输入文件与PFD机制 |
| [M10](modules/run/M10-solids.md) | 颗粒分离、固体床与流态化 |
| [M11](modules/run/M11-mass-transfer.md) | 吸收、萃取、干燥、结晶与膜 |
| [M12](modules/run/M12-special-materials.md) | 石油、非常规固体与聚合物 |
| [M13](modules/run/M13-dynamics-batch.md) | 动态、控制、开车与批次 |
| [M14](modules/run/M14-optimization-custom.md) | 经济优化、自定义、ROM与批量 |
| [M15](modules/run/M15-troubleshooting.md) | 报错诊断与修复 |

M01–M15 同级互通，按需选读，不逐个串行加载。P00 可调用 M01/M09/M15。先读相关教材 K 条目，独立判断方案或根因，再查[原理—案例双向表](references/principle-case-map.md)借鉴机制。无案例不阻止有据建模，不为套案例改题目。

按任务选读[孙兰义教材与源模型的工程判断](references/sun-lanyi-case-derived-reasoning.md)。从物料与能量边界、有效自由度和可独立核验的量出发，选用相应模块；将教材模型作为可追溯的机制证据。

RPlug 参数优化或仅限原生 Sensitivity 的复做，按需读 [专项方法](references/rplug-native-sensitivity-method.md)，并通过 M03/M14 与 M09/M15 联调；此专项不替代其他任务的工具与目标选择。

萃取精馏任务按需读[研究与模拟路径](references/extractive-distillation-workflow.md)，经P00/M01物性、M02两塔/溶剂回收、M08循环及M09原生来源贯通；报错转[M15专项](modules/run/diagnostics/extractive-distillation-fixes.md)。案例C23只继承机制，不继承本次未通过的物性、参数、最优点或工程结论。

共享教材/案例保留单一正文，各模块引用；专门排错文档和混合文档中的修复章节归入M15，原位置只保留跳转。全部资料的主要归属及共享用途见[内容归属表](references/content-ownership.md)。

## 3. 全流程不变量

- 用户目标、禁止项、验收阈值、交付内容和最新PFD优先；用户给定目标不是物理可行证据。新建用原生默认排布，修复保留用户现有排布与真实端口/连线。
- **物性输入禁止USER。** 纯组分、二元交互、Henry、电解质等物性参数不得手工覆盖、自行回归后写入或经INP重导入变成USER；文献用于核验与择源，不作为转USER的许可。不能靠改标签或把自填数据包装成数据库绕过；已有USER只可读取诊断，必须恢复适用原生来源后重验，来源不明同样不放行。
- 原理、公式、物性、动力学、单位和参数必须可溯源；文献事实、推导、假设、拟合及未核验外推分别记录。[共享约束](modules/shared/modeling-contract.md)、[教材来源](references/textbook-source-coverage.md)。
- 不得放宽求解或验收容差，必须核实际生效值；Custom/OTHERS仅在当前允许范围内、有数值诊断和复算支持时使用。不得用SEP人为组分分配、自定义模块或写入结果凑分离指标。[诚信边界](references/convergence-separation-and-energy-integrity.md)。
- 精馏计算前先物性核验与[相图分析](references/phase-diagram-before-distillation.md)。物性受阻时可先建立未运行的塔器与连线。关键物性、压力或溶剂改变后重核相关判断。换库、改变来源或适用包络时退回P00，经M01/M15修复并重验后再执行受影响计算。
- 新建或重做 RadFrac 严格精馏塔时，任务允许且简捷法适用的，默认先用 DSTWU 取初值，再按 [M02](modules/run/M02-distillation.md) 搭建和校核严格塔。
- **新建或重做塔必须考虑节能。** 建立满足分离要求的基准工况，按允许调整的参数评估节能机会，记录同基准下的负荷对照与选型依据。详见 [M02 塔设备能耗评估](modules/run/M02-distillation.md#tower-energy-review)。
- **塔器设计规定应有必有。** 新建或重做塔时，凡分离任务需要由 Aspen 求解的产品或排放目标，须逐塔设置并启用对应的 Design Spec 和独立 Vary，最终模型保留并复算验收。正式规格按分离任务选用塔顶或塔底关键组分回收率、质量纯度和回流比。关键组分回收率优先以99%以上为目标。Design Spec 目标按工程精度录入，通常最多四位有效数字。Vary 上下限按可操作范围取整或用简洁小数。再沸器和冷凝器负荷作为计算结果验核。[M02塔设备设计规范](modules/run/M02-distillation.md#tower-design-specs)
- 编辑和验证在副本中进行，不在交付目录初始化；保留原件和交付字节。只关闭本次拥有的COM会话，不影响用户/未知实例。接口、版本、许可和专用模块能力按本机核验。
- **Aspen Plus 任务全流程禁止使用 Computer Use（`computer-use:computer-use`）及其他 GUI 自动化。** 只通过已授权的 COM、MCP 或 Aspen 原生文件操作。接口受限时继续使用可用的已授权通道，或记录受阻步骤。
- COM与MCP共用同一原理和验收；常用操作可用已核验MCP，复杂审计/批量/冷重开可用COM，接口成功不等于模型有效。细节由M09管理，不擅自重配环境。
- 数值收敛、物性有效、独立复现、水力/设备评级、图形可见和包完整分开验收。日志/Control Panel仍需零Severe/Error/Warning；缺证据不能通过。
- 保密项目只沉淀通用判断与边界，不加入原始参数、具体拓扑、模型、数据、路径、日志或其编码副本。

## 4. 执行与交付记录

I01冻结用户要求和必需检查；P00记录来源启用、逐对查零、候选适用性、原生保存重开、P01及当前快照准入；R00每轮记录实际调用模块、原理/案例、输入/设置、run_id和结果证据；O01形成当前候选；O02检查并输出DELIVER或返回RUN的问题清单。修复导致输入/接口变化时使关联旧证据失效，重新取证。

遇到同一原因不要无依据反复运行，先更新诊断。确实缺少外部数据/许可/权限或目标物理不可行时，完成可独立推进部分并报告未通过要求和证据，不能删要求或改门槛；这是明确的未完成边界，不是默认验收通过。

维护时保留 K/C 编号、来源覆盖与案例证据等级。核对 [registry.json](modules/registry.json)，在技能根目录执行 `python -B scripts/validate_modular_skill.py` 和 `python -B -m unittest discover -s scripts/tests`。离线通过不代表 Aspen 实算通过。
