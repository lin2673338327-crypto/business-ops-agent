"""校验固定模板的大盘核心数字与榜单，文字归因需人工复核。"""
import re

NUM = r"[+-]?\d+(?:,\d{3})*(?:\.\d+)?"
MONEY = re.compile(rf"[¥￥]?\s*({NUM})\s*(万元|万|元)?")
RATE = re.compile(rf"({NUM})\s*%")


def amount(text, expected):
    match = MONEY.fullmatch(text.strip())
    if not match or expected is None:
        return False
    if match[2] in ("万","万元"):
        expected /= 10000
    decimals = len(match[1].partition(".")[2])
    return abs(float(match[1].replace(",",""))-expected) <= 0.500001*10**-decimals


def validate_report(markdown, facts, raw):
    text = markdown.replace("**","").replace(chr(96),"").replace("％","%").replace("−","-")
    errors = []
    sections = re.split(r"(?m)^##\s+",text)
    if len(sections)!=6 or any(not s.startswith(n) for s,n in zip(sections[1:],"一二三四五")):
        return ["需按模板提供一至五节"]
    first,second = sections[1:3]
    market = facts["summary"]["market"]
    if facts.get("manual_review_required") and "【需人工兜底核查】" not in first:
        errors.append("第一节缺少人工核查标记")
    if raw["meta"]["report_week"] not in sections[0]:
        errors.append("标题周次与数据不符")
    known = {r["sku"] for r in raw["records"]}
    if any(sku not in known for sku in re.findall(r"\bDM-[A-Z0-9-]+\b",text)):
        errors.append("出现未知 XF 商品编号")
    summary = re.search(rf"(?i)GMV\s*(?:为|达|约|是|[:：])?\s*([¥￥]?\s*{NUM}\s*(?:万元|万|元)?)",first)
    rate_only = re.search(r"(?i)GMV\s*[+-]?\d+(?:\.\d+)?%",first)
    if not rate_only and (not summary or not amount(summary[1],market["gmv"])):
        errors.append("第一节大盘 GMV 缺失或与事实不符")

    def verify_rate(label,cell):
        expected = market["gmv_change_wow"]
        match = RATE.search(cell)
        if expected is None:
            if match or not re.search(r"—|不可比|无法比较|无基期",cell):
                errors.append(label+"上周为零，环比应为 —")
        elif not match:
            errors.append(label+"缺少 GMV 环比")
        else:
            actual = float(match[1].replace(",",""))
            if re.search(r"下降|下滑|降低|减少",cell[:match.start()]):
                actual = -abs(actual)
            digits = len(match[1].partition(".")[2])
            if abs(actual-expected*100)>0.5*10**-digits+0.005001:
                errors.append(label+"GMV 环比不符")
    if rate_only:
        verify_rate("第一节",rate_only[0])
    elif summary:
        verify_rate("第一节",first[summary.end():].partition("\n")[0][:30])
    rows = [[v.strip() for v in row.strip().strip("|").split("|")] for row in second.splitlines() if row.strip().startswith("|")]
    gmv = next((row for row in rows if row[0].upper().startswith("GMV")),[])
    if len(gmv)<4:
        errors.append("第二节缺少大盘 GMV 行")
    else:
        for label,value,key in (("本周",gmv[1],"gmv"),("上周",gmv[2],"gmv_prev")):
            if not amount(value,market[key]):
                errors.append(label+"大盘 GMV 与事实不符")
        verify_rate("第二节",gmv[3].split("/")[0])
        if "/" in gmv[3] and not amount(gmv[3].split("/",1)[1],market["gmv_delta"]):
            errors.append("GMV 增量与事实不符")
    labels = {"曝光":"impressions", "曝光量":"impressions", "CTR":"ctr", "CVR":"cvr",
              "退货率":"return_rate", "毛利率":"gross_margin", "ROI":"roi",
              "互动率":"engagement_rate", "收藏率":"fav_rate"}
    checked = set()
    for row in rows:
        key = labels.get(row[0])
        if not key or key in checked or len(row)<3:
            continue
        checked.add(key)
        for period,cell,suffix in (("本周",row[1],""),("上周",row[2],"_prev")):
            expected = market.get(key+suffix)
            if expected is None:
                ok = not re.search(r"[0-9]", cell)
            elif key in ("impressions","roi"):
                ok = amount(cell, expected)
            else:
                ok = cell.endswith("%") and amount(cell[:-1], expected*100)
            if not ok:
                errors.append(period+row[0]+"与事实不符")
    for group,index in (("top3",3),("bottom2",4)):
        for record in facts[group]:
            if record["sku"] not in sections[index]:
                errors.append(f"第 {index} 节缺少应列商品编号")
                break
    return errors
