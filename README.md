# 企业运营周报 Agent

把 Excel、CSV 或模拟业务接口中的销售数据整理成周报。**Python 计算指标，模型负责撰写，程序在归档前复核关键数字。**

Python · FastAPI · Pi

[系统架构与目录](docs/architecture.md) · [测试数据 CSV](frontend/sample.csv) · [指标明细](examples/sample_facts.json) · [示例周报](frontend/example.md) · [校验案例](docs/case-study.md)

## 从五行销售记录到一份周报

打开[测试数据](frontend/sample.csv)，可以看到旅行箱 A01 的销售额从 ¥10,000 增至 ¥12,000，而腰包 E05 的本周退货率为空。对照[周报](frontend/example.md)，前者进入增长分析，后者被标为待核查。

![运营周报工作台](https://cdn.jsdelivr.net/gh/lin2673338327-crypto/business-ops-agent@92911ee5b3230e282c0a75b4a6c1c5043a5718bf/screenshots/weekly.png)

[查看大图](https://cdn.jsdelivr.net/gh/lin2673338327-crypto/business-ops-agent@92911ee5b3230e282c0a75b4a6c1c5043a5718bf/screenshots/weekly.png) · [仓库原图](screenshots/weekly.png)

## 周报示例

以下为箱包店铺的**测试数据**，统计周期为 2026 年 11 月 23 日至 29 日。

| 本周 GMV | 环比增长 | 旅行箱 A01 销售额增量 |
|---:|---:|---:|
| ¥32,800 | 11.19% | +¥2,000 |

## 生成流程

```mermaid
flowchart LR
    A[表格导入] --> B[统一计算指标]
    C[模拟业务接口] --> B
    B --> D[结构化事实]
    D --> E[模型撰写]
    E --> F{校验通过？}
    D --> F
    F -->|是| G[归档并展示]
    F -->|否| H[保留校验结果，不归档]
```

## 快速开始

```sh
python -m pip install -r requirements.txt
python start.py
```

打开[本地工作台](http://127.0.0.1:8000/)，导入[测试数据](frontend/sample.csv)，选择示例周期即可预览字段映射和销售额。

生成周报需要 Node.js 和本机 Pi 模型配置。在项目根目录执行 `npm install --prefix pi-runtime` 安装运行依赖。

服务启动后默认每周五 17:00（北京时间）触发周报任务。手动和定时生成均可能产生模型调用费用。

## 运行测试

```sh
python -m unittest -v test_weekly
```

## 代码导航

| 想了解的问题 | 入口 |
|---|---|
| 如何把表格列映射到业务字段？ | [表格导入](backend/services/sheet_import.py) |
| 销售额和榜单在哪里计算？ | [指标脚本](skills/weekly-ops-report/scripts/slice_metrics.py) |
| 如何隔离每次生成并安排校验？ | [报告工作流](backend/report_pipeline.py) |
| 哪些错误会阻止归档？ | [校验规则](backend/services/report_validation.py) · [测试](test_weekly.py) |

报告展示使用 [Marked](frontend/js/marked.LICENSE)。
