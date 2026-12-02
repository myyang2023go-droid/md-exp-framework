# JCIM 投稿交付包（PAM–LiCl AWH + MDExpert 框架）

> 对应稿件：*MDExpert: A Physics-constrained Molecular Dynamics Research Agent with a Deterministic Skeleton and Bounded Self-evolution, Demonstrated on Atmospheric Water Harvesting Hydrogels*（JCIM, ci-2026-04231d）。

## 内容

| 目录/文件 | 内容 |
|---|---|
| `data_and_analysis/` | PAM–LiCl AWH 12 体系全部分析数据（results、results_v2、SI 敏感性、全部图、分析脚本、交接文档、决策账、修订总表） |
| `MDExp_framework_opensource.tar.gz` | MD Exp 框架源代码（mcp 工具契约/编排器/进化层/dashboard/客户端/文档，含 README 与许可） |
| `PAM20261013_完整会话记录.md` | 完整研发会话记录（238 轮，全链可审计） |
| `ERRATA_AND_UPDATES.md` | 权威修订总表（基座版本之后的全部修正与终值） |
| `MANIFEST.sha256` | 全部文件哈希清单 |

## 复现路径

1. **框架**：解压 `MDExp_framework_opensource.tar.gz`，按 README 与 `docs/迁移安装指南_UBUNTU.md` 装机即可运行编排器/工具契约/客户端。
2. **数据与分析**：`data_and_analysis/PAM_main/results/summary/` 是全矩阵数字源；图在 `figures/main/`；分析脚本在 `analysis/`（python3.6+，依赖 numpy/scipy/matplotlib）。
3. **权威修订**：先读 `ERRATA_AND_UPDATES.md`（所有后续修正与终值）。

## 已知缺失（如实说明）

- **原始轨迹（92 GB）未包含**：编辑部明确"不要求轨迹与模拟输出"。轨迹已于 2026-11-30 前随目录删除丢失；恢复的是 2026-10-14 回收站中的 837 MB 分析包（`data_and_analysis/`，含全部结果/图/脚本/文档）。
- 模拟输入文件（LAMMPS input/拓扑 build 目录）未包含；协议与参数全部文档化于 `data_and_analysis/PAM20261013.md` §10–§11 与 `forcefield_notes.md`，分析侧可完全复现。

## Data and Software Availability（稿件声明建议文本）

> All data and software required to reproduce the results of this study are openly available at Zenodo (DOI: 10.5281/zenodo.XXXXXXX): the MD Exp framework source code (architecture, tool contracts, orchestrator, evolution layer, dashboard, and clients) and the PAM–LiCl AWH analysis package (results, figures, analysis scripts, and decision records). A complete revision table (ERRATA_AND_UPDATES.md) and session record are included for auditability. MD trajectories are not included, as they are not required to reproduce the reported results per the journal's data policy. The framework is released under PolyForm Noncommercial 1.0.0 (non-commercial/academic use; see LICENSE).

## 许可

- 框架源代码：PolyForm Noncommercial 1.0.0（非商业/学术用途，见 LICENSE）
- 数据/文档：CC-BY-4.0
