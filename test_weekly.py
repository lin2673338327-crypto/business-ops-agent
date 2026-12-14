"""不启用调度、不使用外部模型，隔离测试归档。"""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from openpyxl import Workbook
from backend.main import app
from backend import report_pipeline as flow
from backend.reporting import report_archive as archive
from backend.services.sheet_import import convert, suggest, read_sheet
from backend.services.report_validation import validate_report
from backend.business_data.weekly_data_source import build_weekly_data
from datetime import date

START, END = "2026-11-23", "2026-11-29"
SAMPLE = Path("frontend/sample.csv")
client = TestClient(app)


def weekly_fixture(facts):
    market = facts["summary"]["market"]
    change = market["gmv_change_wow"]
    rate = f"{change:+.1%}" if change is not None else "—"
    top,bottom = (" ".join(r["sku"] for r in facts[key]) for key in ("top3","bottom2"))
    return f"""# 周度运营周报 · 2026-W48
## 一、本周核心经营结论
大盘 GMV ¥{market['gmv']:,.0f}，环比 {rate}。【需人工兜底核查】缺失指标需复核。
## 二、核心指标大盘与健康线对比表
| 指标 | 本周 | 上周 | 环比/变化 |
|---|---|---|---|
| GMV（元） | {market['gmv']:,.0f} | {market['gmv_prev']:,.0f} | {rate} / {market['gmv_delta']:+,.0f} |
## 三、Top 3 爆款拆解
{top}
## 四、Bottom 2 问题诊断
{bottom}
## 五、下周优化建议与拍板清单
优先检查退货数据，核对商品库存及活动排期。"""


class WeeklyTests(unittest.TestCase):
    def test_formats(self):
        book=Workbook()
        book.active.append(["货号","本周销售额","上周销售额","本周退货率"])
        book.active.append(["P1",3000,0,0.12])
        out=io.BytesIO()
        book.save(out)
        for data,name in [(out.getvalue(),"a.xlsx"),("货号,本周销售额,上周销售额,本周退货率\nP1,3000,0,12%".encode("gb18030"),"a.csv")]:
            h,rows=read_sheet(data,name)
            raw=convert(h,rows,suggest(h),START,END)
            self.assertEqual(raw["records"][0]["current_week"]["return_rate"],0.12)

    def test_bad_sheet(self):
        h=["sku","gmv","gmv_prev"]
        for rows in [[["A","abc","1"]],[["A","1","2"]]*2,[["","2","3"]]]:
            with self.assertRaises(ValueError):
                convert(h,rows,suggest(h),START,END)
        with self.assertRaises(ValueError):
            read_sheet(b"A,B\n1,=SUM(A2)","x.csv")

    def test_sample_and_tampering(self):
        raw=json.loads(Path("skills/weekly-ops-report/examples/demo_weekly_mock.json").read_text(encoding="utf8"))
        facts=json.loads(Path("examples/sample_facts.json").read_text(encoding="utf8"))
        md=Path("frontend/example.md").read_text(encoding="utf8")
        self.assertEqual(validate_report(md,facts,raw),[])
        self.assertTrue(validate_report(md.replace("32,800","999,999"),facts,raw))
        self.assertTrue(validate_report(md.replace("【需人工兜底核查】",""),facts,raw))

    def test_pipeline(self):
        request=dict(start=START,end=END)
        files={"file":("a.csv",SAMPLE.read_bytes())}
        info=client.post("/api/import/preview",data=request,files=files).json()
        request["mapping"]=json.dumps(info["mapping"])
        info=client.post("/api/import/preview",data=request,files=files).json()
        self.assertEqual(info["current"],32800)
        payload=dict(start_date=START,end_date=END,import_id=info["import_id"])
        async def source(*args):
            return build_weekly_data(date.fromisoformat(START),date.fromisoformat(END))
        with tempfile.TemporaryDirectory() as t:
            tmp=Path(t)
            reports=tmp/"reports"
            reports.mkdir()
            async def agent(prompt,cwd,job_id,read_only):
                run=tmp/"workspace"/"2026-W48"/job_id
                self.assertEqual(read_only, cwd==run)
                facts=run/"weekly_facts.json"
                self.assertNotIn(str(cwd),prompt)
                self.assertIn(facts.relative_to(cwd).as_posix(),prompt)
                self.assertIn(next(run.glob("*raw.json")).relative_to(cwd).as_posix(),prompt)
                text=weekly_fixture(json.loads(facts.read_text(encoding="utf8")))
                if corrupt:
                    text=text.replace("环比 +","环比 +99")
                yield {"type":"done","markdown":text}
            with patch.multiple(flow, WORKSPACE_DIR=tmp/"workspace", PROJECT_DIR=tmp,
                                REPORTS_DIR=reports,run_pi_agent_session=agent,_fetch_weekly_data=source), \
                    patch.multiple(archive,REPORTS_METADATA_FILE=reports/"metadata.json",REPORTS_DIR=reports):
                def generate(data):
                    return client.post("/api/reports/generate",json=data).text
                corrupt=False
                self.assertIn("event: completed",generate(payload))
                self.assertIn("event: completed",generate(dict(start_date=START,end_date=END,trigger_mode="cron_simulated")))
                self.assertIn("event: completed",generate(dict(start_date=START,end_date=END)))
                self.assertIn("统计周期已修改",generate(dict(payload,start_date="2026-11-24",end_date="2026-11-30")))
                corrupt=True
                self.assertIn("未归档",generate(payload))
                self.assertEqual(len(list(reports.glob("*.md"))),3)
                self.assertEqual(len(list(reports.glob("*.html"))),3)
                self.assertEqual(len(archive.list_reports()),3)
                self.assertEqual(len(list(tmp.rglob("validation.json"))),4)


if __name__=="__main__":
    unittest.main()

