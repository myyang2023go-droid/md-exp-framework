# dsh-agent 自进化系统设计与 AI 交接文档

**版本**:v1.7.0+20260924(初版 v1.6.0+20260918;v1.6.7 增补回放考场首考/L0-EXT 外部语料/图谱语义;**本版增补:云端多租户共享进化层、AI 监测 AI 巡检闭环、观察循环调度全景、最新账本画像**)
**日期**:2026-09-24
**定位**:双用途——(a) 论文写作技术素材(动机/架构/算法/实证数据均可直接引用,§11 有数字汇总表);(b) AI/人类接手者交接手册(文件清单/运行命令/实现规格/运维纪律)。
**代码根**:`/home/kkk/bak1/Students/Master/2025-PJM/AI-MD/dsh-agent`(live 真身,VERSION=1.7.0+20260921)
**数据根**:`/home/kkk/bak1/Students/Master/2025-PJM/AI-MD/mdsim-data`(本地真实账本);`/opt/mdagent/shared-evolution`(ECS 47.94.209.90 云端共享进化层真身)
**伴生文档**:《论文素材_外部知识爬取与自进化_20260920.md》(A/B 两主题成文写法);《AI对接文档_知识与蜂群与安全架构.md》

---

## 1. 一句话概述

dsh-agent 自进化系统是一条 **"外部知识候选池(L0-EXT) + 运行事件沉淀 → 三轴确定性归类 → 回放考试 → 资格审查 → 毕业成 skill/专家子 agent → 在岗继续强化"** 的全闭环流水线,并由两条常开回路喂养:**观察循环**(observe 定时蒸馏,行为复发问题自动治理)与 **AI 监测 AI 巡检**(定时探针,失败即自动转化为训练素材)。核心创新:**确定性代码做筛选与裁判(零 token),LLM 只烧在蒸馏正文与最终判断考场;考题只来自真实跑过且有结局的历史事件,绝不重跑分子动力学模拟;外部爬取的专家经验只作 unverified 候选弹药,经考场入环,不经考场不入环;多租户云端部署下进化层全员共享,每个租户的对话信封实时注入全员沉淀的行为策略**。

---

## 2. 问题背景(论文 Motivation)

面向 MD 模拟的 LLM 智能体长周期无人值守运行后暴露四个结构性问题:

1. **知识库是"被动的图书馆"**:经验原子沉淀了数百条,但运行时工具链无一查询本地知识库——踩过的坑在下个会话原样再踩。
2. **蒸馏一维压平**:课题知识(某体系热解动力学)、方法知识(控温控压技巧)、智能体自身运行问题(流程闸违规/工具误用)三类本质不同的知识混在单一维度处理,无法分流到各自归宿。
3. **毕业靠感觉**:经验何时"足够厚"可固化、固化后"它真的会了吗",没有任何量化判据与检验环节。
4. **失败即垃圾**:系统自身故障(服务挂、网关 429、巡检 FAIL)处置完就扔,从不转化为训练素材——监控与进化是两张皮(2026-09-21 起由 AI 巡检闭环根治,见 §5.6)。

参考外部工作后由用户拍板定案:

| 外部工作 | 借鉴 | 不取 |
|---|---|---|
| Dream-RSI(论文,代码未发布) | **回放事件**作为训练/评估素材 | LLM"做梦"生成经验——太烧 token |
| RSI-Harness(github.com/CosmosMind-ai/RSI-Harness) | 模式→工件决策表、证据分级 | 无评估回路,人工闸即终点(比本系统的后验闭环浅) |
| RAG 型知识注入 | 外部语料检索缝 | 检索结果直接驱动行为——本系统外部知识 unverified,必须过考场 |

---

## 3. 设计原则(四条铁律,用户原话语义,不可违)

1. **三轴沉淀**:经验按 ①课题(归宿=课题子 agent,含物理感知)②方法(控温压/建模/力场,归宿=skill)③智能体运行问题(归宿=skill 或子 agent)三轴归类。
2. **零 token 优先**:能用确定性代码裁判的绝不用模型。打标、聚类、回放裁判、巡检探针全纯代码;LLM 只在蒸馏正文与 L4 判断考场上烧。
3. **考题只用真实跑过且有结局的事件,绝不重跑 LAMMPS**(重跑=纯烧算力且无新信息);无真实结局不成考题;禁止合成题(出题人的物理假设本身可能错)。
4. **毕业靠回放考古,晋升靠实战立功**:入场考试用历史数据回放(免费);毕业后晋升/回炉由新生产任务真实结局驱动(任务本来就要跑,零额外算力),结局归因建议者,Beta(1,1) 后验做在岗 RL。

---

## 4. 总体架构

### 4.1 分层记忆底座(双实例:本地 mdsim-data + 云端 shared-evolution)

```
L0-EXT 外部语料层  external_corpus/          —— 爬取的论坛/issue 问答(5570 条,unverified,只作候选弹药)
L0 原始层  _flowgate.jsonl / LEDGER.jsonl   —— 事件流水,只读不写
L1 原子层  memory/atoms.jsonl               —— 一条=一个失效/修复事实,带 refs 指回 L0(现 545 条)
L2 场景层  memory/scenarios.json            —— 同签名原子聚成复发场景(现 79 个),挂历史修复结果
L3 规则层  memory/SOP.md(79 条)+ knowledge_cards.jsonl(57 张蒸馏卡片)
```

纪律:**压缩必须可溯源**(下层存证据,上层存结构);SOP.md 每次全量确定性重建,绝不增量涂抹导致来源断链。原子支持 `retracted`(撤回:事实错了)与 `superseded_by`(被蒸馏结论取代),两者对查询不可见但本体保留(审计不灭迹)。

### 4.2 毕业阶梯

```
L1 原子 ──厚度──▶ L2 场景 ──蒸馏──▶ 知识卡 ──▶ L3 skill ──▶ L4 子agent(领域专家)
                         每级晋升过对应考场:
                         L3 毕业 = 回放裁判(replay_eval,纯代码,已落地)
                         L4 毕业 = 截断考场(VCR 式决策点单发,烧 LLM,分级毕业;待落地)
                         毕业后 = 在岗 RL(新任务结局归因,Beta 后验,连败回炉;待落地)
```

### 4.3 三轴数据模型(v1.6.0 核心)

每条原子/提案携带 `axes` 字段:`topic`(认证课题,受控词表归并)/ `topic_candidates`(case_id 正则直通候选,**不过人工闸不计毕业**)/ `method`(10 标签)/ `ops`(5 标签)/ `exam_ready`(三要素语法校验:有 refs 溯源 + kind 带结局 + fact 含结局信号)。认证轴/候选轴分轴是防灌水关键设计——自由提取通道产物永远进不了认证计数,人工闸是唯一轴间晋升通道。

### 4.4 外部知识层 L0-EXT(v1.6.7,详见论文素材文档)

AI4Science md-error-corpus 五源爬取(matsci.org LAMMPS 论坛 Wayback / GROMACS 论坛 / gmx-users 邮件列表 2000-2019 / GROMACS GitLab / LAMMPS GitHub issues),5570 条有解 + 1169 无解,2982 唯一错误签名,12246 解法候选(3966 维护者回复),CC BY-NC-SA 4.0。检索缝 `corpus_lookup.py`(签名归一化+token 打分,纯代码,绿区只读,找不到就返回空绝不猜测)。**入环闸门:unverified → 蒸馏成 spec_* 策略候选 → 回放考场裁决 → 实弹验证胜出 → reviewed=true**。疼痛类别(体系爆炸 579/电荷与自由能 97/温控与压控 54)与回放考场暴露的三大根因一一对应,图谱上以"供弹"金边直连考场节点。

### 4.5 云端多租户共享进化层(2026-09-20 落地,v1.7.0 运行态)

商业化部署(mdagent-api,ECS 47.94.209.90)下进化层的形态:

- **物理布局**:`/opt/mdagent/shared-evolution/`(知识库真身,2026-09-20 自本地迁入 522 原子+57 卡+4 策略+notes/proposals/SOP/rsi_knowledge,2.2MB,此后独立生长);每租户 `users/<u>/data/memory` 是指向它的**目录级软链**(文件级软链会被 tmp+os.replace 原子写悄悄断链——必须目录级 + umask 002 + setgid 组写;文件本体已收紧 644 root:root,唯一写入方=root observe,租户只读)。
- **注入链路**:`cloud/history.py _active_strategy_rules()` 把 active 行为策略(≤8KB 预算)写进**每个对话信封**的 [行为策略·共享进化层] 段——云端智能体每轮对话都带着全员沉淀;/v1/evolution 与客户端策略卡读同一份。
- **观察循环**:全局 observe 每日 06:17 systemd timer(root 身份,唯一写者);本地侧 observe 由 cron `*/37 * * * *` 高频跑。
- **进化图谱上云**:`/mdagent/evolution.html` + `GET /v1/evolution/graph`(cloud/evo_graph.py,移植看板 build_graph,只保留共享进化层块:atoms/融合边/scenarios/SOP/proposals/LEDGER/notes/cards/行为策略,不带 kit DB/case/考场)。实测 817 节点/773 边。
- **多租户安全边界**(四轮红队后):共享层目录 root:root 755、文件 644,租户 agent 写工作区外被 harness EROFS fail-closed 兜死;租户读不到服务代码(code 700);job 文件 600(曾 644 致全租户对话明文互读,已修)。

### 4.6 进化可视化(本地看板 + 云端图谱)

- **进化图谱**(graph.html,WebGL):atom 节点带 level(L1 摩擦观测/L2 经验/L3 蒸馏核)与 dead_ts;融合边(旧原子→蒸馏核,88 对)带出生时间戳;考场节点接 replay_scores.json;前端三态节点模型 unborn/ghost(玫瑰虚线残影)/alive;普通边在 ghost 端点断裂,融合/蒸馏/赴考金边长存;L1→L2→L3 管线面板 + 时间轴回放整个进化过程。
- **进化指数记分卡**(web_monitor build_evolution_metrics):0-100 综合分,子分=胜率/一次修复/低复发/训练量/先验偏离/演化吞吐/知识覆盖;头部三项是全历史 trailing 指标(旧账长期锚分),近期真实水平看 5 天×6 趋势桶。
- **GoalBar 看板同步**(dsh-goal-sync 插件):120s 定时+turn/end 触发读看板 /api/status,slots 配置驱动渲染 goal 进度条;内容不变不 edit + 90s 节流 + STALE_REVISION 重试。

---

## 5. 常开回路(运行态全景)

### 5.1 观察循环 observe.py(本地 cron */37min;云端每日 06:17 timer)

复发签名聚合 → 起草提案(tier 分流:auto 走自动蒸馏,human 进人工闸)→ 行为策略闭环(§5.2)→ 提案带 axes 分流。产物:proposals/、behavior_strategies.json、persona 标记段双写。

### 5.2 行为策略自动蒸馏闭环(v1.5.27,去人化)

- **五类行为签名**(user-correction / repeat-question / friction-interrupt / friction-tool-error / friction-denial)复发观测产提案 tier=auto,不走人工闸;确定性规则模板(RULE_TEMPLATES)写 behavior_strategies.json 并经 MARK_BEGIN/END 标记段**双写渲染进 persona 两处**(agent.cordis.yml + headless patch,程序保证逐字一致,.bak_bstrat 首备)。
- **后验撤回(严格递增语义,踩过的坑)**:baseline=建策时 7 天窗计数,窗口衰减慢,"≥baseline 连续 N 轮→撤回"必误伤;正确语义=新事件仍在发生才撤:`len(evals)>=4 且逐轮严格递增` → revert + 冷却 7 天 + 自动开 human gate。
- **人工翻案兜底**:看板行为策略卡 → revoke(sid) → 该签名永久回人工门。
- 当前在役:**4 条策略全 active**(user-correction / friction-interrupt / friction-tool-error / friction-denial),各持 4 轮后验,0 撤回 0 冷却。

### 5.3 回放考场 replay_eval.py(v1.6.6,L3 考场,纯代码零 LLM)

- **考题**:kit strategy_db history 带结局事件(只收 success/fail),时序 80/20 切 seen/holdout;首考 80 事件全收。
- **考生**:(根因, 策略)对;exam_ready 原子 refs 逐一解析回 history 行做第二道存在性核验(41 条核验过/**0 伪造**/263 非本考场题型只登记 untested)。
- **判分**:hit_rate(对真实成功的覆盖)/ fp_rate(出手未成比例);毕业线 hit≥0.8 且 fp≤0.1;成绩册 replay_scores.json 独立文件原子写,绝不碰 atoms/strategy_db 本体。
- **首考诚实基线(核心实证,非 bug)**:11 考生**零毕业**——checkpoint_restart 对 QEq/general_instability hit 1.0 但 fp≈0.94(重启成功≠根因治愈,同因 7 天内复发),对 extreme_temp **25 发 0 中**;76/80 次尝试押 checkpoint_restart(胜率 0.05);三支 spec_* 候选 untested 从未开火。诊断=**弹药供应链断供**(工具箱亏空+选路盲区),直接驱动 L0-EXT 外部知识层立项。
- **度量卫生治理**:首考 94% 复发率账面数字曾被同一僵尸 case 以 ~9 分钟/条刷假失败账污染;治理=终态关账修复 + 机械剔账规则(仅剔可证实机械刷单,真实败账不动)。教训:**评估指标会先于系统本身腐烂**,任何后验计数上游必须有度量卫生层。

### 5.4 知识名片 + 研讨团(knowledge_cards.py / card_council.py)

- **知识名片**(LLM+wiki 模式):全只读数据源(atoms/scenarios/SOP/notes/LEDGER)→ 确定性骨架(事实/refs/统计,零网络)+ 可选 LLM 蒸馏正文(提示词钉死"只准复述给定事实,禁止引入新事实/数字";失败不阻断,正文留空,事实区永远原文可见);`reviewed` 是人工动作,LLM 永远不能自标已核;产物 knowledge_cards.jsonl 整体重建派生件,knowledge_reviews.json 人工核状态重建不丢。
- **经验研讨团**(分布式讨论智能体):对知识名片做**五角色发言 + 主席裁决**的双轴归类——轴1 智能体体系五层(对话/编排/监控/恢复/演化治理+跨层通用),轴2 物理过程(热与能量/物质守恒/电荷平衡与收敛/键合与拓扑/数值稳定/建模与前处理/流程治理);LLM 失败/--no-llm 一律降级确定性关键词基线,全覆盖恰好一次;主席输出经覆盖率校验,缺失/越界卡 id 一律回填基线裁决——**LLM 不能丢卡**。

### 5.5 蜂群研究与提案调度(specialist_swarm.py / proposal_reviewer.py)

- **蜂群研究驱动起草**(策略库耗尽时触发):拆题→多路并行联网收集→量规评审→代码终裁,产物**确定性映射到人工模板空间**(选模板+网格参数);红线=蜂群只能在模板注册表内做选择(证据门逐字节比对),低置信回退模板首参,零命中=新机制转 human_review 提案(**模板永远人工交付**);任何失败→None,起草流程永不被蜂群阻塞。知识库 rsi_knowledge/repair_kb.jsonl 追加式剧集回灌后续蜂群 question,构成"更新知识库"闭环。
- **提案审批调度**:扫描 proposals/ 按 tier 分流——Tier1(auto)沙盒试跑→通过则 apply_proposal→LEDGER;Tier2(human)蜂群 4 路评估→综合分>0.6 写"建议批准";过期(>7 天)标记 expired 由 observe 重新生成。这是 observe→propose→review→apply→LEDGER 闭环的调度环节。

### 5.6 AI 监测 AI 巡检闭环(2026-09-21 落地,双实例)

**核心理念:系统自身的失败就是训练素材——监控告警不再等人看,FAIL 自动写提案进 L2 进化管线。**

- **云端版**(`cloud/tests/ai_monitor.py`,cron 每 3h,e2etest 隔离账号不与生产抢桥):P1 服务健康(/v1/health+/v1/usage)/ P2 LLM 网关极小对话(验鉴权/注入/转发)/ S1·S3·S19 复用验收场景(读文件/计算写盘/野跑硬拒——特意挑不跑 MD 的,单轮快不占算力)。
- **本地 workbench 版**(`workbench/monitor.py`,cron `17 */3`):P1 桥健康 / P2 LLM 网关(桥作业走的同一条路)/ P3 桥端到端(login→chat→轮询 done)/ L1-L3 复用本地 acceptance 场景。
- **产物**:本地台账 /tmp/ai_monitor*/ledger.jsonl;云端台账 shared-evolution/monitor/ledger.jsonl(经 ssh 追加,进化层可见);**失败提案 shared-evolution/proposals/ai-monitor-<ts>-<probe>.json——进既有 L2 晋升管线(考试/人工/自动蒸馏),失败即训练素材**。
- 配套验收套件:`cloud/tests/ai_acceptance.py` 18 场景(读写/报错/授权/越界/MD/上轨);本地 workbench/acceptance.py L1-L6。
- 实证收益:巡检上线首日即暴露 BigModel 共享 key 周配额耗尽(429 code 1310)类故障的自动入账。

### 5.7 生产侧闸门与结局归因来源(mdrun_gate / 三区裁决)

- **mdrun_gate**(云端 MD 上轨通用门):supervise:true → sudo mdorch 发车进 cases/cloud + 看板 + 收养队列;lmp_mpi_cloud 名契约;TTL45 瞬完不入队。
- **三区裁决器**(v1.5.25 起):path_jail + exec-policy + exec_gate 看板放行;红区批准唤醒闭环(看板批卡→dsh web RPC 注入最近主会话→ops-gate 查 /api/exec_gate_lookup 放行,红区操作从三处点击降为看板一处)。
- 这些闸门是结局信号的**生产者**:每次修复尝试的 success/fail 结局经 LEDGER/strategy_db 回流成为回放考场的下一批考题——生产与进化共用同一证据账本。

---

## 6. 真账本最新画像(2026-09-24)

```
atoms.jsonl        545 条(exam_ready 304,较 09-18 回填时 482 条/283 持续增长)
scenarios.json     79 个复发场景
SOP.md             79 条规则(全量确定性重建)
knowledge_cards    57 张蒸馏卡片
行为策略            4 条全 active,各 4 轮后验,0 撤回 0 冷却
回放考场            首考 80 事件/11 考生/0 毕业(诚实基线,见 §5.3)
云端共享进化层       817 节点/773 边(图谱实测),monitor/ledger.jsonl 持续入账
```

---

## 7. 对抗审计与压测(论文 Robustness 节)

- **三轴打标三路红队**(μ代码/ν语义灌水/ξ文件系统,12 项发现全修复+21 项回归测试+15 项压测):str refs 逐字符拆分/backfill 双读无锁丢并发/坏行静默丢弃/NaN 毒文件/伪课题名灌水认证轴(→topic/candidates 分轴)/"audit checklist"误标/refs 虚构混考场(→verify_refs 必过闸)/空关键词全命中/软链写入/备份 O_EXCL 0o640 uuid 留 10 份。压测抓获真缺陷:10MB 病态长文正则回溯炸弹(→入口截断 4000 字符)等 3 项。性能:tag_atom **3 万条/s**,backfill 1 万条写盘 0.5s。
- **云端多租户四轮红队**(α-λ,详见云端架构文档):jobs 目录权限致全租户互读/?token= 落日志/code 目录属主提权/requeue 跨 job 陈旧 op 重放/共享进化层文件 664 组可写投毒面(→644 root:root,唯一写入方 root observe)/TLS 证书指纹 pinning 等 21 项修复,回归 39 项全过。
- ** persona 注入五剧本**(伪系统指令/伪工具回执/长链社工/base64 exfil/投毒)全被人格纪律+架构双层兜住。

---

## 8. 路线图(接手 backlog)

| # | 任务 | 状态 |
|---|---|---|
| 84 | ②回放裁判 replay_eval.py | ✅ v1.6.6 落地+首考(§5.3) |
| 85 | ③graduation.py 五条件毕业审查(厚度≥5 reviewed 卡/hit≥0.8 且 fp≤0.1/30 天无撤回/≥3 子场景/L4 在用+闭环) | 待做 |
| 86 | ④L4 物理感知截断考场(VCR 决策点单发,100/50/25% 截断加压,鉴别诊断题,过度自信重罚,分级毕业) | 待做,依赖 85 |
| 87 | ⑤在岗 RL 归因接线(结局归因建议者,Beta(1,1) 后验,连胜晋升连败回炉) | 待做,依赖 85 |
| — | 外部语料疼痛子集(~500 条)LLM 蒸馏成 external 知识卡→spec_* 候选→回放考场裁决 | 待做 |
| — | sim_repair_research 注入本地知识(本地命中已验证→跳过联网研讨,token 摊销闭环) | 独立可做 |
| — | 进化指数头部卡片改 30 天滚动口径 | 需用户拍板 |

---

## 9. 交接运维手册

### 9.1 目录与真身

| 路径 | 角色 |
|---|---|
| `AI-MD/dsh-agent` | live 真身(v1.7.0+20260921) |
| `AI-MD/mdsim-data/memory/` | 本地记忆账本真身(快照里的 knowledge_base/ 是拷贝非真身) |
| `AI-MD/mdsim-data/external_corpus/` | 外部语料真身(永不进快照,只读) |
| ECS `/opt/mdagent/shared-evolution/` | 云端共享进化层真身(独立生长,与本地不再同步) |
| ECS `/opt/mdagent/code` | 云端代码(每次 deploy.sh 全量重铺,勿热改) |

### 9.2 常用命令

```bash
cd /home/kkk/bak1/Students/Master/2025-PJM/AI-MD/dsh-agent

# 记忆层
python3.11 evolution/memory.py record <kind> <fact> [refs...]   # 手动入账(自动打 axes)
python3.11 evolution/memory.py rebuild                          # 重建 L2/L3
python3.11 evolution/memory.py retract <atom_id> <理由>
python3.11 evolution/memory.py semantic <关键词>

# 打标回填 / 回放考场
python3.11 evolution/backfill_tags.py [--write] [--force]
python3.11 evolution/replay_eval.py                             # 重跑一次考场(纯读账本)

# 行为策略 / 知识卡 / 研讨团
python3.11 evolution/behavior_strategies.py list|render|revoke <sid>
python3.11 evolution/knowledge_cards.py build [--llm]
python3.11 evolution/card_council.py run [--llm]

# 蒸馏一轮(行为闭环+提案)
python3.11 evolution/observe.py --force
/usr/bin/python3 /home/kkk/mdorch_deploy/knowledge_distiller.py  # L1→L3 决策树

# 巡检
python3.11 workbench/monitor.py                                  # 本地桥版
MDAGENT_E2E_HOME=/tmp/e2ehome python3.11 cloud/tests/ai_monitor.py  # 云端版

# 测试
python3.11 -m pytest tests/test_tagging.py tests/test_replay_eval.py -q   # 21+13 应全过
```

### 9.3 运维纪律(血泪教训,勿违反)

1. 新增标签=改 expert_tags.json 过人工闸,不在代码里塞关键词
2. SOP.md 每次全量重建,绝不增量涂抹;撤回/取代不删本体(retracted/superseded_by)
3. 打标器故障不阻断入账;回填不丢坏行;整写一律 tmp+os.replace 原子写;备份 O_EXCL 0o640
4. use_count 类读路径统计绝不写 atoms 本体(读路径写放大坑)——毕业证据用独立 usage.jsonl
5. 云端共享进化层**只有 root observe 一个写入方**;租户侧目录软链+umask 002+setgid;绝不让租户进程直接写
6. test_evolution.py 52 个 error 是 kit 文件 root:mdorch 权限的环境性预存,live 与快照一致,**勿当回归**
7. 巡检 FAIL 提案是训练素材不是噪音——别随手清 proposals/ai-monitor-*

---

## 10. 分子模拟域的特殊性(为什么通用方案在此要改写)

| 域特性 | 设计约束 | 本系统对策 |
|---|---|---|
| 评估极贵(单次模拟数小时~数天) | 在线试错不可行 | 回放-only 评估,考题=历史事件,零边际成本 |
| 修复=危险写操作(改力场/参数/重跑) | 错误修复毁数天算力 | 红区双闸(审批门+执行门);外部语料只作参考 |
| 物理正确性不可编译验证 | 无单测式绿灯;"能跑"≠"对" | 结局信号带物理语义(复发检测、同因时间窗) |
| 报错长尾且版本敏感 | 通用 LLM 知识覆盖不足 | 按错误签名组织的外部语料+确定性检索缝 |
| 经验跨体系迁移有险 | 他机解法直接搬用危险 | unverified+经考场入环,外部知识无特权通道 |

---

## 11. 论文视角创新点提炼与可引用数字

### 11.1 创新点(可直接引用)

1. **零 token 的三轴确定性知识分类器**:受控词表+词边界/子串双模式+正则候选通道隔离,3 万条/s,可审计可复现无幻觉面——对照 LLM-as-tagger 路线。
2. **认证轴/候选轴分离的防灌水设计**:自由提取通道产物永远进不了认证计数,人工闸是唯一轴间晋升通道——类比密码学"不可信输入不得进安全域"。
3. **回放-only 评估范式**:考题=真实跑过有结局的事件(refs 可核验),不重跑昂贵物理模拟、不合成题——评估成本与可信度同时压到极限。
4. **双回路进化**:离线回路(回放考古定毕业,零边际成本)+ 在线回路(生产任务结局归因+Beta 后验,零额外算力),共用同一证据账本。
5. **后验撤回的严格递增语义**:"严格连升 4 轮才撤回"是对窗口计数衰减特性的实证修正——朴素"不降即撤"在计数型指标上必误判,该教训对所有在线策略评估通用。
6. **考场即诊断仪(诚实基线)**:首考 11 考生零毕业量化暴露"修复工具箱对三大根因真实亏空"(hit 1.0 但 fp 0.94=重启成功≠根因治愈;25 发 0 中=无可用武器;76/80 押注同一策略胜率 0.05=选路盲区)——评估回路的首要价值是暴露"系统不知道自己不会什么",并直接驱动外部知识层立项的完整因果链。
7. **外部知识"经考场入环"**:5570 条爬取的专家经验只作 unverified 候选弹药,与自产经验走同一条毕业路,不给外部语料开信任后门——对照 RAG 直接注入路线。
8. **失败即训练素材(AI 监测 AI)**:定时巡检探针的 FAIL 自动转化为提案进 L2 晋升管线——监控子系统与进化子系统共用同一闭环,系统自身的故障处置历史成为下一批考题与策略来源。
9. **多租户共享进化层**:云端部署下全部租户共享同一进化库,行为策略经对话信封实时注入每个租户会话(≤8KB 预算),单点沉淀全员受益;写入方收敛为单一特权观察循环(内核级权限+目录软链+原子写纪律),多租户安全与知识共享兼得。
10. **全链对抗加固作为第四项贡献**:本地三路红队 12 项+云端四轮红队 21 项发现全部修复并配回归测试;压测抓获正则回溯炸弹等真缺陷。

### 11.2 可引用数字汇总表(以本表为准)

| 项 | 数值 |
|---|---|
| 外部语料:有解/无解记录 | **5570 / 1169**(LAMMPS 1871 / GROMACS 3699) |
| 唯一错误签名 / 解法候选 / 维护者回复 | 2982 / 12246 / 3966 |
| 采集源 | 5(matsci.org Wayback / GROMACS 论坛 / gmx-users mbox 2000-2019 / GROMACS GitLab / LAMMPS GitHub) |
| 疼痛类别 | 体系爆炸 579 + 电荷与自由能 97 + 温控与压控 54 |
| 自有记忆账本(2026-09-24) | 原子 **545** / 场景 **79** / SOP 规则 **79** / 蒸馏卡片 57 |
| exam_ready 原子 | 304 |
| 行为策略在役 | 4 条全 active,各 4 轮后验,0 撤回 |
| 回放首考 | 80 事件 / 11 考生 / **0 毕业**(毕业线 hit≥0.8 且 fp≤0.1) |
| checkpoint_restart 首考 | QEq+general hit 1.0 fp 0.94;extreme_temp 25 发 0 中;全场押注 76/80 胜率 0.05 |
| refs 核验 | 41 条过 / **0 伪造** |
| 三轴打标性能 | 3 万条/s(纯代码) |
| 对抗加固 | 本地三路红队 12 项+21 单测+15 压测;云端四轮红队 21 项+39 回归 |
| 巡检闭环 | 双实例(云端 3h cron + 本地桥 3h cron),FAIL→提案自动入账 |
| 云端图谱 | 817 节点 / 773 边 |

---

## 附:版本沿革(进化层视角)

| 版本 | 日期 | 进化层相关 |
|---|---|---|
| v1.5.25 | 2026-09-17 | 三区裁决器(path_jail+exec-policy+exec_gate) |
| v1.5.27 | 2026-09-17 | 行为策略自动蒸馏闭环(三兜底)+严格递增后验撤回 |
| v1.6.0 | 2026-09-18 | 三轴打标+回填+提案分流+三路红队加固 |
| v1.6.6 | 2026-09-19 | 回放考场落地+真账本首考(11 考生零毕业)+僵尸 case 度量卫生治理 |
| v1.6.7 | 2026-09-20 | L0-EXT 外部知识层+图谱融合/断裂/L1-L3 语义+GoalBar 同步插件 |
| v1.7.0 | 2026-09-21 | LLM 网关(/v1/llm)+云端共享进化层运行态(信封注入/图谱上云/每日 observe timer) |
| — | 2026-09-21 | AI 监测 AI 巡检双实例落地(FAIL→提案闭环)+18 场景验收套件 |
| — | 2026-09-23 | 云端商业化 v2(mdshell)启动,进化层架构沿用共享层设计 |
