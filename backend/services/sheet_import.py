"""本地周汇总导入。首行是表头，每个商品一行，不把原始文件交给模型。"""
import csv
import io
import json
import math
import re
import secrets
import time
import zipfile
from datetime import timedelta
from fastapi import APIRouter, Form, HTTPException, UploadFile
from openpyxl import load_workbook
from backend.business_data.weekly_data_source import HEALTH_LINES
from backend.services.week_calendar import validate_seven_days
from backend.services.report_prompt import iso_week

router = APIRouter()
FIELDS = dict(sku="SKU", name="商品名称", channel="渠道", platform="平台", store="店铺", category="品类")
METRICS = dict(gmv="GMV", impressions="曝光量", ctr="点击率", cvr="转化率", roi="ROI",
               return_rate="退货率", gross_margin="毛利率", engagement_rate="互动率", fav_rate="收藏率")
for prefix, label in (("current", "本周"), ("previous", "上周")):
    FIELDS.update({prefix+"_"+k: label+v for k,v in METRICS.items()})
REQUIRED = ("sku", "current_gmv", "previous_gmv")
CACHE = {}
LIMIT = 2 * 1024 * 1024


def read_sheet(content, filename):
    if len(content) > LIMIT:
        raise ValueError("文件不能超过 2 MB")
    if filename.lower().endswith(".csv"):
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("gb18030")
        return read_rows(csv.reader(io.StringIO(text), strict=True))
    if not filename.lower().endswith(".xlsx"):
        raise ValueError("仅支持 .csv 或 .xlsx")
    stream = io.BytesIO(content)
    with zipfile.ZipFile(stream) as archive:
        if sum(x.file_size for x in archive.infolist()) > 16 * 1024 * 1024:
            raise ValueError("表格解压后超过 16 MB")
    book = load_workbook(stream, read_only=True, data_only=False, keep_links=False)
    try:
        sheet = book.worksheets[0]
        if (sheet.max_column or 0) > 80:
            raise ValueError("最多 80 列")
        return read_rows(sheet.values)
    finally:
        book.close()


def read_rows(rows):
    result = []
    for n,row in enumerate(rows,1):
        if n > 1001 or len(row) > 80:
            raise ValueError("最多 1000 行数据、80 列")
        vals = ["" if x is None else str(x).strip() for x in row]
        if not any(vals):
            continue
        if any(v.startswith("=") for v in vals):
            raise ValueError(f"第 {n} 行包含公式，请先粘贴为值")
        if not result:
            if "" in vals or len(set(vals)) != len(vals):
                raise ValueError("表头不能重复或留空")
            headers = vals
        elif len(vals) != len(headers):
            raise ValueError(f"第 {n} 行列数与表头不符")
        result.append(vals)
    if len(result)<2:
        raise ValueError("需要表头和至少一行数据")
    return result[0],result[1:]


def suggest(headers):
    aliases = {"商品编码":"sku","货号":"sku","商品名":"name","本周销售额":"current_gmv",
               "上周销售额":"previous_gmv","gmv":"current_gmv","gmv_prev":"previous_gmv"}
    for k,v in FIELDS.items():
        aliases[k]=k
        aliases[v.lower()]=k
    return {aliases[h.lower()]:h for h in headers if h.lower() in aliases}


def number(value,key):
    if value in ("","—","-","NA","N/A") and key!="gmv":
        return None
    rate = key not in ("gmv","impressions","roi")
    if not re.fullmatch(r"-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?",value):
        raise ValueError
    percent = value.endswith("%")
    x = float(value.removesuffix("%").replace(",","")) / (100 if percent else 1)
    if not math.isfinite(x) or (x<0 and key!="gross_margin") or abs(x)>1e14:
        raise ValueError
    if (percent and not rate) or (rate and x>1) or (key=="impressions" and not x.is_integer()):
        raise ValueError
    return x


def convert(headers,rows,mapping,start,end):
    d,e = validate_seven_days(start,end)
    if not isinstance(mapping,dict) or any(not mapping.get(k) for k in REQUIRED):
        raise ValueError("请映射 SKU、本周 GMV 和上周 GMV")
    if set(mapping)-FIELDS.keys() or not all(h in headers for h in mapping.values()) or len(set(mapping.values()))!=len(mapping):
        raise ValueError("映射无效，每列只能使用一次")
    records,seen = [],set()
    for n,row in enumerate(rows,2):
        vals={k:row[headers.index(h)] for k,h in mapping.items()}
        sku=vals["sku"]
        if not re.fullmatch(r"[\w./-]{1,64}",sku) or sku in seen:
            raise ValueError(f"第 {n} 行 SKU 缺失、重复或格式不正确")
        seen.add(sku)
        rec={k:vals.get(k,"") for k in ("sku","name","channel","store","category","platform")}
        if any(len(v)>100 or re.search(r"[<>|\r\n]",v) for v in rec.values()):
            raise ValueError(f"第 {n} 行商品或渠道信息过长或含特殊符号")
        rec["name"]=rec["name"] or sku
        rec["channel"]=rec["channel"] or "未分类"
        rec["platform"]=rec["platform"] or "未分类"
        for prefix in ("current","previous"):
            metrics={}
            for key in METRICS:
                col=prefix+"_"+key
                try:
                    metrics[key]=number(vals.get(col,""),key)
                except ValueError:
                    raise ValueError(f"第 {n} 行 {FIELDS[col]} 无效。金额请填数字，比率请用 0.12 或 12%") from None
            rec[prefix+"_week"]=metrics
        records.append(rec)
    return dict(meta=dict(report_week=iso_week(e),week_start=start,week_end=end,
                          prev_week=iso_week(d-timedelta(days=7)),currency="CNY",data_note="手动导入的周汇总"),
                records=records,health_lines=HEALTH_LINES)


def get_import(key,start,end):
    entry=CACHE.get(key)
    if not entry or entry[0]<time.monotonic():
        raise ValueError("导入预览已过期，请重新预览")
    raw=entry[1]
    if (start,end)!=(raw["meta"]["week_start"],raw["meta"]["week_end"]):
        raise ValueError("统计周期已修改，请重新预览")
    return raw


@router.post("/api/import/preview")
async def preview(file:UploadFile, start:str=Form(...), end:str=Form(...), mapping:str=Form("")):
    try:
        headers,rows=read_sheet(await file.read(LIMIT+1),file.filename or "")
        if not mapping:
            return dict(headers=headers,fields=FIELDS,required=REQUIRED,mapping=suggest(headers),count=len(rows))
        raw=convert(headers,rows,json.loads(mapping),start,end)
        now=time.monotonic()
        for old in list(CACHE):
            if CACHE[old][0]<now:
                del CACHE[old]
        if len(CACHE)>=20:
            CACHE.pop(next(iter(CACHE)))
        token=secrets.token_urlsafe(24)
        CACHE[token]=(now+1800,raw)
        records=raw["records"]
        return dict(import_id=token,count=len(records),sample=[r["sku"] for r in records[:3]],
                    current=sum(r["current_week"]["gmv"] for r in records),
                    previous=sum(r["previous_week"]["gmv"] for r in records),
                    gaps=sum(any(r[w][f] is None for w in ("current_week","previous_week") for f in ("return_rate","cvr")) for r in records))
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    except Exception:
        raise HTTPException(422,"无法读取表格，请检查首张工作表或 CSV 编码") from None
