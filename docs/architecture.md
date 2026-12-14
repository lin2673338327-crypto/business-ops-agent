# 周报如何从原始表格走到归档

[产品演示](../README.md) · [错误报告拦截案例](case-study.md)

## 两个入口，一套指标口径

运营人员在工作台确认表格映射，定时任务则从业务接口取得数据。两条路径都进入 `generate_report_pipeline`。网页通过服务器发送事件（SSE）显示进度，定时任务把结果写入磁盘。

```mermaid
flowchart TD
    UI[工作台导入] --> S[字段映射与周期检查]
    JOB[定时任务] --> API[模拟业务接口]
    S --> P[生成工作流]
    API --> P
    P --> F[指标脚本生成 weekly_facts.json]
    F --> M[Pi 撰写 Markdown]
    M --> V[校验并记录 validation.json]
    F --> V
    V -->|通过| A[报告文件与归档索引]
    V -->|失败| B[返回错误并结束本次生成]
```

## 对照测试数据核算

五个 SKU 本周合计 ¥32,800，上周合计 ¥29,500。环比为（32,800 − 29,500）÷ 29,500，保留两位小数得到 **11.19%**。A01 增长 ¥2,000，但 D04 减少 ¥1,500，因此不能只看增长榜推断总量。

每次运行单独记录 `run_id`。校验结果包含来源、是否通过和错误列表。工作流先写校验结果，再决定是否写入 Markdown、HTML 和索引。排查未归档的报告时，先用本次运行记录核对输入周期和错误列表。

## 按职责查找代码

| 要改的行为 | 目录与入口 | 核对方式 |
|---|---|---|
| 导入列名或映射 | [前端工作台](../frontend/js/app.js) · [表格导入](../backend/services/sheet_import.py) | 用 [CSV](../frontend/sample.csv) 预览 |
| 指标口径 | [技能中的指标脚本](../skills/weekly-ops-report/scripts/slice_metrics.py) | 对照 [事实样例](../examples/sample_facts.json) |
| 报告措辞 | [提示词](../backend/services/report_prompt.py) · [报告模板](../skills/weekly-ops-report/references/report_template.md) | 对照 [样例正文](../frontend/example.md) |
| 校验及归档 | [工作流](../backend/report_pipeline.py) · [核对规则](../backend/services/report_validation.py) · [归档索引](../backend/reporting/report_archive.py) | [端到端测试](../test_weekly.py) |
| 调度时间 | [周报任务](../backend/scheduler/friday_report_job.py) | 检查触发时间和统计周期 |

从仓库根目录运行 `python -m unittest -v test_weekly`。修改口径时，同时更新事实样例和断言，避免报告与验证规则使用不同定义。
