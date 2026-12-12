# M09 COM、MCP、输入文件与PFD机制

## 模块输入与调用范围

接收 [P00物性前置轨道](../properties/index.md)、[流程运行模块](index.md)或I01纯读取辅助动作的任务记录：用户目标、当前文件/运行身份、允许修改范围、已知输入与接口、来源和待解决问题。主模块与相关模块可以多次互相调用，不是互斥入口。

工程判断先读下列原理层；形成独立判断后才读案例。共享原理/案例仍通过 [多对多对应表](../../references/principle-case-map.md) 复用，不复制为各模块专属参数库。

## 原理、案例与工艺接口

**适用任务**：Apwn.Document、树路径/单位、许可、导入导出、输入完整、文件交付与复现。

**原理层（先读）**：[textbook-numerics-economics-and-custom-models.md](../../references/textbook-numerics-economics-and-custom-models.md) 的 M09-K01。落地细节按需查 `general-modeling-mechanics.md、variables-and-troubleshooting.md、com-attach-and-license-env.md`。

**教材消化判断**：[R33–R34：激活状态、单位和计算分支](../../references/sun-lanyi-case-derived-reasoning.md#m09)。

**专项判断**：编辑图表、数值表、冷启动证据和交付包的一致性见[保密项目通用经验](../../references/kinetics-recycle-and-delivery-reasoning.md#m09)。

**修复核验**：用户另存文件的范围、来源绑定与新运行证据见[物性与流程修复关口](../../references/property-provenance-and-repair-gates.md#m09)。

**原生 Sensitivity 实现**：[RPlug 专项](../../references/rplug-native-sensitivity-method.md#6-结果到交付的检查)说明基准插入、真实表头、冻结文件冷重开及保留分析；跨版本、旧分析残留和日志落盘问题回 [M15专项](diagnostics/rplug-native-sensitivity-fixes.md)。

**案例层（后读）**：[对应表](../../references/principle-case-map.md) 中 C12/C19/C22/C23及scripts/aspen_plus_bridge.py。

**输出与接口**：接口/版本证据、可复现文件、冷启动及用户要求的PFD；新建无指定排布时采用Aspen默认，修复保留用户最新布局。接口层不决定工艺数值，只实现已经完成相应工程判断的输入；只读/导出不自动扩展为重建。

<a id="block-identifiers-and-labels"></a>

## 设备模块位号、中文作业说明和流股编号

- **先按项目约定，按设备职责选位号。** Aspen Block ID 用设备类别和唯一序号，例如塔 T-101、泵 P-101、压缩机或风机 C-101、换热器 E-101、反应器 R-101、容器 V-101。RadFrac 可分别承担吸收或精馏，但同为塔。Flash2、Flash3 或 Decanter 承担分离罐职责时用容器位号。其余类别可见 F 过滤器或工业炉、D 干燥器、L 起重运输设备、M 其他机械或搅拌器、W 计量设备、S 火炬或烟囱、X 其他。类别字母存在项目差异，按已批准的位号表执行。系列号、后缀和合法字符按项目与当前 Aspen 版本核对。修订已有模型时保持已批准位号，用户要求重编时记录对应关系。
- **设备旁另设简短中文作业说明。** 用“回收哪种物料”或“完成什么操作”写标签，例如“原料气水洗吸收塔”“轻端脱除塔”“溶剂再生塔”“冷凝液分相罐”“贫溶剂循环泵”。同型设备按作用区分。中文说明放在原生 PFD 的独立可编辑文字对象，设备位号保持可检索。按当前布局检查设备对应关系、连线、端口与文字是否遮挡。原生文件回读可验证对象和关联，用户可见排版另按授权的可视证据确认。
- **流股独立编号并同步交付。** 用户采用工段加顺序的编码时，S0101 表示第 01 工段第 01 股。区分物料流、能量流与设备位号。改名后逐项核对 Aspen 原生连接、Design Spec、Vary、循环撕裂流、分析及计算表达式。Word 在范围内时同步更新工艺说明、表格、设备位号和流股编号，中文作业说明与 Aspen 对应。中文 PFD 注释与正式工程制图分别按用户授权验收。

## 与其他模块贯通

可直接联调：[M01](M01-properties-and-boundaries.md)、[M08](M08-numerics.md)、[M14](M14-optimization-custom.md)、[M15](M15-troubleshooting.md)。把跨模块流股的组成、流量、相态、T/P、焓/热量、单位基准、变量所有权及未验证项一起传递；接口改变后通知所有受影响模块复算。

本模块发现报错、异常结果、物理不合理或输入完整性问题时进入 [M15](M15-troubleshooting.md)，M15诊断后仍可返回本模块。建模过程中无需等到输出阶段才允许排错。

## 返回与输出接口

返回 [运行模块](index.md) 的是当前输入、实际执行/回读证据、模型决定、原理与案例引用、接口变更和残留问题；候选结果统一进入 [输出模块](../output/index.md)。不得在本模块单独跳过检查交付。检查退回时按问题清单修复并刷新受影响证据。

## 流程执行前的硬性调用顺序

按[P00](../properties/index.md)保存并独立重开原生物性来源。正式流程计算用[本次模型回读](#live-property-admission)确认PROCESS_READY，准入比较应发生在实际运行会话。用户明确允许的[原生估算搭建与数值联算](../properties/index.md#native-estimate-diagnostic)按专节核对输入状态，在隔离副本用获准的接口执行。科学适用性另按P01审查。

通用aspen_plus_bridge.run及build_from_input入口要求property_gate_request；历史专用案例脚本调用前同样先过此准入。按 SKILL.md 的全流程禁令，只使用已授权的 COM、MCP 或 Aspen 原生文件操作。来源回读或接口受限时，记录受阻步骤，禁止改用 Computer Use 或其他 GUI 自动化。

萃取精馏的NRTL数据库枚举节点、BDBANK与CID/VAL原生记录、展开INP及保存重开路径见[C23专项第4节](../../references/extractive-distillation-workflow.md#4-com与原生文件路径)；本机V14机制不自动适用于其他方法/版本，不把字段写入成功当有效来源绑定。

原生物性来源回读必须覆盖全部纯组分/二元/Henry/电解质等输入及覆盖；来源为USER、原生用户值标记或未知时不得执行依赖流程。INP导入导致来源退为USER也按失败处理，不以数值相同或setter成功豁免。

<a id="binary-source-readback"></a>
## 二元来源回读

先读每张相关表的源选项及搜索顺序。原生刷新后在工作副本导出 BKP，再从独立 COM 会话重开实际准备使用的原生文件并另导出 BKP。用 [二元来源读取脚本](../../scripts/read_binary_bindings.py) 按表和原生组分方向提取字段标记。可同时比较两份导出。

~~~powershell
python "<skill>/scripts/read_binary_bindings.py" "work/saved.bkp" --reopened-bkp "work/reopened.bkp" > "work/binary-bindings.json"
~~~

脚本读取 Aspen V14 文本 BKP 的二元表，列出原生 BDBANK 顺序、CID1/CID2 和 VALUE/VAL 字段标记。根据表内来源清单识别库标签，另列空白、USER 标记及无法识别的值。复核未识别项时回到对应表和 COM 节点。原生记录边界确定后，再用确认过维度及坐标的 COM 集合回读实际系数、单位和范围。一张表没有显式记录时，结合当前方法判断是未使用、待刷新、缺值或无法取证。脚本输出属于来源证据，完整性、适用性与准入由 [P01](../properties/check.md) 核验。

<a id="live-property-admission"></a>
## 用本次打开的模型提交运行准入

在模型工作副本上完成待运行输入并保存。对已保存文件用新 COM 会话采集回读，把输出 JSON 对象作为属性快照的 native_readback 字段，和 P01 其他证据一起冻结。输入身份取已打开文件的 SHA-256。

~~~powershell
python "<skill>/scripts/aspen_plus_bridge.py" --open "work/reviewed.apwz" --capture-property-readback "work/native-readback.json"
python "<skill>/scripts/aspen_plus_bridge.py" --open "work/reviewed.apwz" --run --property-gate-request "work/process-gate-request.json"
~~~

通用 COM 桥和 build_from_input 使用同一个检查入口。Run2 前在当前 COM 会话另导出 BKP 和展开 INP，比较原生来源、带方向的参数、单位、组分、方法和其他已导出的流程输入。NRTL-1 的八字段行单列 TLOW/THIGH，其余字段保留原生顺序。只用展开 INP 核对数值。实际覆盖以 V14 导出内容为准；隐藏的默认参数、字段含义、工段物性依赖和温压组成包络仍用 COM 与工程证据核对。

返回差异包含路径和新旧值。改变正式输入后先保存、重开并采集当前模型，重新绑定受影响的证据。原有适用性证据在覆盖范围仍有效时可作为新候选的依据。旧格式的评审包可作离线校验；正式入口要求补采 native_readback。流程骨架可以用原生输入或编辑后保存，不发起 Run2。

<a id="run-evidence"></a>
## 同轮运行取证

对已评审、自包含的 APWZ、BKP 或 INP 工作副本，用 [运行取证脚本](../../scripts/capture_run_evidence.py) 在隔离目录、新 COM 会话中实算。外部文件路径及依赖先按项目实际布局在隔离工作目录验证。两次运行使用独立的证据输出目录。

先检查计划。脚本拒绝 JSON 重名键；打开副本后、Reinit/Run2 前，按流股和设备清单检查诊断名、信号引用、容差及部分同源误配。未声明的信号应先改计划，不能靠重跑解决。预检只核名称和映射，不证明节点可读、单位正确或物性准入通过。计划顶层使用 `components`、`radfrac`、`radfrac_specs`、`signals`、下述四类检查和可选 `metadata`。

~~~powershell
python "<skill>/scripts/capture_run_evidence.py" --open "work/reviewed.apwz" --property-gate-request "work/gate.json" --plan "work/diagnostics.json" --output-dir "work/first"
python "<skill>/scripts/capture_run_evidence.py" --open "work/reviewed.apwz" --property-gate-request "work/gate.json" --plan "work/diagnostics.json" --output-dir "work/cold" --cold-reopen
python "<skill>/scripts/run_diagnostics.py" "work/first/run.json" "work/cold/run.json" --mode cold --plan "work/compare-signals.json"
~~~

脚本写出输入 SHA-256、物性准入、运行 ID、起止时间、流股标量、块状态、实际值和原生单位，并归档同轮 REP、Control Panel 导出和新建或变化的 HIS。对追加型日志只归档此次追加部分。RUN_RETURNED 表示求解调用返回；只有有证据的检查可通过。仅含执行轨迹、缺少明确错误汇总的 HIS 保留 UNVERIFIED，结合当前报告及 Control Panel 核边界。不同目录、新会话和重新初始化可验证保存模型的复现能力。保存文件携带的初始化数据仍按实情说明。

诊断计划可用 components 指定读取组分摩尔流量，用 radfrac 列出需读负荷和回流比的塔，用 signals 把项目专用字段名映射到验证过的 COM 路径。默认信号名形如 stream.FEED.mass_flow、stream.TOP.mole_flow.BENZENE、block.T1.status。HMX_FLOW 的默认别名 enthalpy_flow_mixed 只对应 MIXED 子流股，涉及其他子流股时需独立配置。

balances 中每个检查写明 boundary、unit、terms 和 tolerance。terms 把同一单位的信号映射到有符号的系数，可纳入反应生成、功和热流。以塔能量衡算为例，把进料焓流和进塔热负荷加上，扣除产品焓流，保留冷凝器负荷的原生负号。tolerance 用 absolute 和 relative，允许差额为绝对容差加上相对容差乘以两侧量的较大绝对值。冷重开比对计划直接把信号名映射到相应容差。缺节点、单位不匹配和未知日志保留为待核，不能以零代替。

冷复算要求输入字节相同、运行 ID 不同、第二次确实重新初始化。比较同一信号时，两轮原生路径、单位必须一致；路径缺失或变更按 `UNVERIFIED` 处理，先查流股、相态、子流股或塔行号是否变化。数值相同不说明日志无误。

<a id="offline-recheck"></a>
## 已有运行记录的离线复核

模型输入、工况和验收口径未变，且 `run.json` 已含所需原生读数时，可只重算诊断，不打开 Aspen，不改原记录。先核输入哈希、运行 ID 与目标版本。只接受 `balances`、`tower_specs`、`recycles`、`kinetics`，不允许重新映射信号。示例为单进双出的总质量衡算，名称、单位及容差仅演示格式，须按实际边界和已冻结要求填写。

~~~json
{
  "balances": {
    "total_mass": {
      "boundary": "FEED -> TOP + BOT",
      "unit": "kg/hr",
      "terms": {"stream.FEED.mass_flow": 1, "stream.TOP.mass_flow": -1, "stream.BOT.mass_flow": -1},
      "tolerance": {"absolute": 0, "relative": 0}
    }
  }
}
~~~

~~~powershell
python "<skill>/scripts/run_diagnostics.py" "work/first/run.json" --mode recheck --plan "work/checks.json"
~~~

`recheck` 和 `cold` 分列 `numerical_status`（计划内数值检查）、`evidence`（同轮 HIS 和已记录的实际模型准入）及综合 `status`。明确失败优先于缺证据。`run_diagnostics.py` 退出码：`0` 本次诊断通过、`1` 失败或待核（读 JSON 区分）、`2` 参数或输入不可用。`capture_run_evidence.py` 的 `0` 仍仅代表调用返回。

离线脚本不验证归档文件真伪，不重新执行物性准入，不替代 Control Panel、完整 O02 或独立冷复算。缺原生读数时列出缺项；只有获准实算且完成准入，才补采新一轮证据，不能把不同轮的读数拼到一起。
