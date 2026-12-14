"""示例箱包周报 Agent 后端包。

分层：
  config           路径 / 时区 / 环境变量
  business_data    内置业务数据源（模拟各平台周明细）
  services         Pi SDK 进程桥接、提示词组装、定时任务 cron 计算
  reporting        Markdown → HTML 渲染、metadata 读写、周报检索
  scheduler        周五 17:00 定时任务
  pipeline         拉数 → 切片 → Pi Agent → 落盘 主流程
  main             FastAPI 应用与路由
"""
