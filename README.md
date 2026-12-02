# MDExpert — A Physics-Constrained Molecular Dynamics Research Agent

**MDExpert**（MD Exp）是一个物理约束的分子动力学研究智能体：确定性骨架（编排器/专科手/审计门）+ 有界自进化（L2 进化层），已在 AWH（大气集水）水凝胶体系上完成端到端演示。

> 对应论文：*MDExpert: A Physics-constrained Molecular Dynamics Research Agent with a Deterministic Skeleton and Bounded Self-evolution, Demonstrated on Atmospheric Water Harvesting Hydrogels*（JCIM, ci-2026-04231d）。

## 目录结构

```
├── mcp/                  # 工具契约层（MCP）：md_mcp.py（唯一写门/审计通道）、model_research.py、pipeline_check.py、localfs_mcp.py、hpc_submit.py、md_config.json
├── dashboard/            # 编排器与监控：web_monitor.py（8080 看板）、gmx_agent.py、registry.py、trace_audit.py、flowmaps/、pages/、static/、tests/
├── mdagent-client/       # 客户端：mdagent_client.py / mdagent_tui.py / mdagent_web.py、README.md
├── docs/                 # 架构与设计文档（进化层 v1.6/v1.7 交接文档、对抗验证、迁移安装指南、失败分类学等）
├── evolution/            # 有界自进化（L2 进化层）：proposal→review→apply 管线
├── experiments/          # 实验与消融脚本
├── dsh-plugins/          # dsh 插件（flow-gate、ops-gate、friction、trace、goal-sync 等）
├── LICENSE / NOTICE / package.json / md-sim-assistant.headless.patch.yml
```

## 快速开始（Ubuntu）

1. 环境与装机：`docs/迁移安装指南_UBUNTU.md`。
2. 编排器/看板：`python3 dashboard/web_monitor.py 8080`。
3. MCP 工具契约：`mcp/md_mcp.py` 与 `mcp/md_config.json.example`。
4. 客户端：`mdagent-client/README.md`。

## 许可

- 本仓库主体按 **PolyForm Noncommercial 1.0.0**（仅限非商业/学术用途；商业使用需书面授权，见 `LICENSE`）。
- 论文声明中的 AGPL-3.0 与仓库许可的对应关系由版权人统一（见论文 Data and Software Availability 声明）。

## 复现说明

论文演示案例（PAM–LiCl AWH 12 体系）的完整输入、分析脚本与结果数据见随论文的 Zenodo 数据包（DOI 见论文声明）。本仓库为**框架源代码**，不含演示数据。

## 联系

Issues/合作：见论文通讯作者联系方式。

---

## JCIM 数据包（837 MB）

完整 PAM–LiCl AWH 分析包（12 体系全部结果/图/分析脚本/决策账/ERRATA 修订总表）作为 Release 资产分发：

**https://github.com/myyang2023go-droid/md-exp-framework/releases/download/jcim-2026-04231d-data/JCIM_submission_package.tar.gz**

解压后按 `data_and_analysis/` 与 `ERRATA_AND_UPDATES.md` 复现。框架源码见本仓库 main 分支。
