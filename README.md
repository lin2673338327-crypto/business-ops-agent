# 企业运营周报 Agent

![周报操作台](screenshots/weekly.png)

模拟业务接口和 Excel / CSV 导入共用指标脚本。每次生成使用独立目录，先计算结构化事实，再让模型撰写周报。归档前校验大盘金额、环比、榜单商品和人工复核标记。校验不能判定所有业务归因是否正确。

## 本地体验

在独立的 Python 环境中执行：

~~~sh
python -m pip install -r requirements.txt
python -m unittest test_weekly
python start.py
~~~

打开 [本机工作台](http://127.0.0.1:8000/)。没有归档时展示由合成数据生成的[示例报告](frontend/example.md)。可用[样例表](frontend/sample.csv)预览字段映射，无需模型。对照[计算结果](examples/sample_facts.json)可复查金额。

完整生成还需 Node.js，在项目根目录运行 `npm install --prefix pi-runtime`，使用本机 Pi 模型配置。启动服务会注册北京时间周五 17:00 的调度任务。手动生成、模拟触发与定时运行都可能调用外部模型并计费。请只使用脱敏数据，体验结束后关闭服务。

运行时报告、上传数据快照与校验结果仅供本机使用。报告展示使用随附的 [Marked 许可](frontend/js/marked.LICENSE)。
