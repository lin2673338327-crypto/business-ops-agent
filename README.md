# 企业运营周报 Agent

把 Excel、CSV 或模拟业务接口中的销售数据整理成周报。**Python 计算指标，模型负责撰写，程序在归档前复核关键数字。**

比赛原型 · 合成数据 · Python / FastAPI / Pi

[查看示例周报](frontend/example.md) · [核对计算结果](examples/sample_facts.json) · [阅读异常案例](docs/case-study.md)

![运营周报工作台](screenshots/weekly.png)

## 从一笔销售额看完整流程

运营人员需要知道本周卖了多少、哪些商品贡献了增量，以及哪些异常值得调查。以 2026 年 11 月 23 日至 29 日的箱包样例为例，**本周 GMV 为 ¥32,800，环比增长 11.19%**。旅行箱 A01 贡献了 ¥2,000 增量。至于登机箱 D04 的销售额为什么下降，还需要人工核查售后记录。

[样例表](frontend/sample.csv)可用于核对导入结果。[示例周报](frontend/example.md)根据脚本计算结果人工撰写，展示目标格式，未调用在线模型。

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

## 离线验证

在仓库根目录使用独立 Python 环境。以下测试使用模拟模型，不启动定时任务。

```sh
python -m pip install -r requirements.txt
python -m unittest -v test_weekly
```

预期 4 项测试通过。重点看 `test_sample_and_tampering`，它把报告中的 32,800 改成 999,999，检查校验器能否发现错误。[查看测试如何验证归档行为](docs/case-study.md)。

## 本地工作台

**启动服务会注册北京时间每周五 17:00 的调度任务。** 手动生成、模拟触发和定时运行都可能调用外部模型并计费。只使用脱敏数据，体验结束后关闭服务。只想核对样例时，可直接阅读上面的文件或运行离线测试。

```sh
python start.py
```

打开[本机工作台](http://127.0.0.1:8000/)。没有历史归档时会展示示例报告。选择上述日期并导入样例 CSV，预览字段映射和本周金额，无需调用模型。

完整生成另需 Node.js、已配置的本机 Pi 模型，以及在根目录执行 `npm install --prefix pi-runtime`。上传快照、生成报告和校验结果仅供本机使用。

## 代码导航

| 想了解的问题 | 入口 |
|---|---|
| 如何把表格列映射到业务字段？ | [表格导入](backend/services/sheet_import.py) |
| 销售额和榜单在哪里计算？ | [指标脚本](skills/weekly-ops-report/scripts/slice_metrics.py) |
| 如何隔离每次生成并安排校验？ | [报告工作流](backend/report_pipeline.py) |
| 哪些错误会阻止归档？ | [校验规则](backend/services/report_validation.py) · [测试](test_weekly.py) |

关键数字一致仍不能证明经营归因正确。报告展示使用 [Marked](frontend/js/marked.LICENSE)。
