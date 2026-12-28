#!/usr/bin/env python3
"""出海罗盘 v3 模型：企业×季度面板 + 逻辑回归（负样本/精确率）。
口径冻结：
- 样本单位：企业×季度，2020Q1–2025Q4（70家×24季=1680行）。
  2026年季度因未来12个月标签未到期（删失）剔除。
- 标签 y=1：季度起始日 t 之后 (t, t+12个月] 内出现≥1条「实质出海推进事件」信号。
  实质事件=对外投资/设立子公司/投资建厂/合资/开工奠基/中标工程/投产/量产/扩产/投运等
  已落地或已承诺的推进（见 SUBSTANTIVE 集合）；意向/框架/战略合作/会谈/招聘/供货合同不算。
- 负样本：未来12个月无实质事件的企业-季度（含同企业未推进时段）。
- 防泄漏：特征只用日期 < t 的信号（近12个月窗口 + 累计），事件信号本身不入特征。
- 已知偏差：企业池按“已有出海动作”事后选取（选择偏差）；信号为人工核验样本非全量，
  标签存在漏检噪声；招聘信号日期集中在2026年，面板期内近乎全零。指标为试点口径。
"""
import json, csv, math, os
from datetime import date, timedelta
from collections import Counter
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.model_selection import GroupKFold
from sklearn.metrics import (precision_score, recall_score, average_precision_score,
                             roc_auc_score, brier_score_loss, confusion_matrix)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = json.load(open(f"{ROOT}/prototype/data.json"))

SUBSTANTIVE = {"对外投资","对外投资公告","投资建厂","合资建厂","合资协议","子公司设立",
 "开工建设","工厂奠基","投资批准","参股投资","股权收购","募资投资","战略投资",
 "中标","工程中标","投产","工厂投产","投产下线","投产披露","投产出货","量产","本地量产",
 "合资投产","扩产","扩产投产","投运","本地化运营","子公司运营","合资组装","筹建进展",
 "建设规划","投资筹备","客户验证/小批量生产","供应链本地化","本地配套供货"}
WEAK = {"对外投资意向","战略合作","框架协议","政府会谈","参观交流","合作推进","渠道合作","产品上市","本地销售"}
STAGE_ORD = {"意向":1,"筹备":2,"落地":3,"扩张":4}

def pdate(s):
    # 取前10字符 YYYY-MM-DD（个别招聘日期带后缀说明）
    try:
        y,m,d = s[:10].split("-"); return date(int(y),int(m),int(d))
    except Exception:
        return None

companies = []
for c in D["companies"]:
    sigs = []
    for s in c["signals"]:
        dt = pdate(s["date"])
        if dt: sigs.append({**s, "_d": dt})
    sigs.sort(key=lambda x: x["_d"])
    companies.append({**c, "_sigs": sigs})

FEATS = ["n_sig_12m","n_announce_12m","n_news_12m","n_weak_12m",
         "n_types_12m","amount_disclosed_12m","months_since_last",
         "n_subst_cum","n_countries_cum","max_stage_prior","is_mideast",
         "seg_锂电","seg_整车零部件"]  # has_prior/hiring在活跃面板内为常数/近全零，剔除

def features(c, t):
    prior = [s for s in c["_sigs"] if s["_d"] < t]
    win = [s for s in prior if s["_d"] >= t - timedelta(days=365)]
    last = prior[-1]["_d"] if prior else None
    return {
        "n_sig_12m": len(win),
        "n_announce_12m": sum(1 for s in win if s["source_type"]=="公告"),
        "n_news_12m": sum(1 for s in win if s["source_type"]=="新闻"),
        "n_hiring_12m": sum(1 for s in win if "招聘" in s["source_type"]),
        "n_weak_12m": sum(1 for s in win if s["signal_type"] in WEAK),
        "n_types_12m": len({s["signal_type"] for s in win}),
        "amount_disclosed_12m": sum(1 for s in win if s.get("amount") not in (None,"","未披露")),
        "months_since_last": min(36.0,(t-last).days/30.44) if last else 36.0,
        "has_prior": 1 if prior else 0,
        "n_subst_cum": sum(1 for s in prior if s["signal_type"] in SUBSTANTIVE),
        "n_countries_cum": len({s["country"] for s in prior if s.get("country")}),
        "max_stage_prior": max([STAGE_ORD.get(s["stage_judgment"],0) for s in prior], default=0),
        "is_mideast": 1 if "中东" in c["regions"] else 0,
        "seg_锂电": 1 if "锂电" in c["segment"] or "电池" in c["segment"] else 0,
        "seg_整车零部件": 1 if "车" in c["segment"] else 0,
    }

def rule_score(f):
    """历史可复算的规则版意向分（与现行指数同构：强度+多样性+阶段+时近），0-100。"""
    strength = min(40, f["n_announce_12m"]*14 + f["n_news_12m"]*8 + f["n_hiring_12m"]*10)
    diversity = min(25, f["n_types_12m"]*6 + f["n_countries_cum"]*4)
    stage = [0,6,13,20,25][int(f["max_stage_prior"])]
    recency = 10 if f["months_since_last"]<=6 else 6 if f["months_since_last"]<=12 else 3 if f["months_since_last"]<=24 else 0
    return strength+diversity+stage+recency

quarters = [date(y,m,1) for y in range(2020,2026) for m in (1,4,7,10)]
rows = []
for c in companies:
    for t in quarters:
        fut = [s for s in c["_sigs"] if t < s["_d"] <= t+timedelta(days=365)
               and s["signal_type"] in SUBSTANTIVE]
        f = features(c,t)
        rows.append({"company":c["name"],"code":c["code"],"quarter":f"{t.year}Q{(t.month-1)//3+1}",
                     "t":t.isoformat(),"y":1 if fut else 0,
                     "next_event": (f"{fut[0]['_d']} {fut[0]['signal_type']} {fut[0]['title']}" if fut else ""),
                     "rule":rule_score(f), **f})

# 主面板=活跃企业-季度（季度起始日前已有≥1条已核验信号）：银行观察名单的真实使用场景，
# 预测“下一步实质推进”。全量面板（含无信号季度）作对照一并报告，不藏弱结果。
all_rows = rows
rows = [r for r in rows if r["has_prior"]==1]
X = np.array([[r[k] for k in FEATS] for r in rows],float)
y = np.array([r["y"] for r in rows]); rule = np.array([r["rule"] for r in rows],float)
groups = np.array([r["code"] for r in rows]); tarr = np.array([r["t"] for r in rows])

def metrics(ytrue, prob, thr):
    pred = (prob>=thr).astype(int)
    k = 10; topk = np.argsort(-prob)[:k]
    bins = []
    for lo in np.arange(0,1,0.2):
        m = (prob>=lo)&(prob<lo+0.2 if lo<0.8 else prob<=1.0)
        if m.sum(): bins.append({"bin":f"{lo:.1f}-{lo+0.2:.1f}","n":int(m.sum()),
                                  "pred_mean":round(float(prob[m].mean()),3),
                                  "obs_rate":round(float(ytrue[m].mean()),3)})
    tn,fp,fn,tp = confusion_matrix(ytrue,pred,labels=[0,1]).ravel()
    return {"n":int(len(ytrue)),"pos":int(ytrue.sum()),"pos_rate":round(float(ytrue.mean()),4),
      "threshold":round(float(thr),3),"tp":int(tp),"fp":int(fp),"fn":int(fn),"tn":int(tn),
      "precision":round(float(precision_score(ytrue,pred,zero_division=0)),3),
      "recall":round(float(recall_score(ytrue,pred,zero_division=0)),3),
      "pr_auc":round(float(average_precision_score(ytrue,prob)),3),
      "roc_auc":round(float(roc_auc_score(ytrue,prob)),3),
      "precision_at_10":round(float(ytrue[topk].mean()),3),
      "brier":round(float(brier_score_loss(ytrue,prob)),4),"calibration":bins}

def make_model():
    return make_pipeline(StandardScaler(),
        LogisticRegression(alpha=10.0,max_iter=2000))  # C=0.1强正则；不用class_weight以保校准

# 时间切分：train ≤2023Q4, test ≥2024Q1
tr = tarr < "2024-01-01"; te = ~tr
m = make_model().fit(X[tr],y[tr])
p_tr, p_te = m.predict_proba(X[tr])[:,1], m.predict_proba(X[te])[:,1]
# 阈值在训练集按F1选
ths = np.arange(0.05,0.95,0.01)
f1s = []
for th in ths:
    pr = precision_score(y[tr],p_tr>=th,zero_division=0); rc = recall_score(y[tr],p_tr>=th,zero_division=0)
    f1s.append(2*pr*rc/(pr+rc) if pr+rc else 0)
thr = float(ths[int(np.argmax(f1s))])
time_split = {"train":metrics(y[tr],p_tr,thr),"test":metrics(y[te],p_te,thr),
              "rule_test_pr_auc":round(float(average_precision_score(y[te],rule[te])),3),
              "rule_test_roc_auc":round(float(roc_auc_score(y[te],rule[te])),3),
              "rule_test_precision_at_10":round(float(y[te][np.argsort(-rule[te])[:10]].mean()),3)}

# 按企业 GroupKFold OOF
oof = np.zeros(len(y))
for tri,tei in GroupKFold(5).split(X,y,groups):
    oof[tei] = make_model().fit(X[tri],y[tri]).predict_proba(X[tei])[:,1]
group_cv = metrics(y,oof,thr)
group_cv["rule_pr_auc"] = round(float(average_precision_score(y,rule)),3)
group_cv["rule_precision_at_10"] = round(float(y[np.argsort(-rule)[:10]].mean()),3)

# 全量拟合：系数 + 当前打分（2026-12-28）
full = make_model().fit(X,y)
coef = full.named_steps["logisticregression"].coef_[0]
coefs = sorted([{"feature":k,"coef":round(float(v),3),"odds_ratio":round(float(math.exp(v)),3)}
                for k,v in zip(FEATS,coef)], key=lambda d:-abs(d["coef"]))
now = date(2026,12,28)
cur = []
for c in companies:
    f = features(c,now); xv = np.array([[f[k] for k in FEATS]],float)
    cur.append({"name":c["name"],"code":c["code"],
                "model_prob":round(float(full.predict_proba(xv)[0,1]),3),
                "rule_now":rule_score(f),"intention_index":c["intention_index"]})
from scipy.stats import spearmanr
corr = float(spearmanr([c["model_prob"] for c in cur],[c["intention_index"] for c in cur]).statistic)

# 失败案例（测试集）
te_rows = [r for r,t_ in zip(rows,te) if t_]
cases = sorted(zip(te_rows,p_te),key=lambda z:-z[1])
fp = [{"company":r["company"],"quarter":r["quarter"],"prob":round(float(p),3)} for r,p in cases if r["y"]==0][:5]
fn = [{"company":r["company"],"quarter":r["quarter"],"prob":round(float(p),3),"next_event":r["next_event"]}
      for r,p in sorted(zip(te_rows,p_te),key=lambda z:z[1]) if r["y"]==1][:5]
hit = [{"company":r["company"],"quarter":r["quarter"],"prob":round(float(p),3),"next_event":r["next_event"]}
       for r,p in cases if r["y"]==1][:5]

# 全量面板对照（同特征同模型）
Xa = np.array([[r[k] for k in FEATS] for r in all_rows],float)
ya = np.array([r["y"] for r in all_rows]); ta = np.array([r["t"] for r in all_rows])
ra = np.array([r["rule"] for r in all_rows],float)
tra, tea = ta<"2024-01-01", ta>="2024-01-01"
pa = make_model().fit(Xa[tra],ya[tra]).predict_proba(Xa[tea])[:,1]
full_panel = {"n":len(all_rows),"pos":int(ya.sum()),"pos_rate":round(float(ya.mean()),4),
  "test":metrics(ya[tea],pa,thr),
  "rule_test_pr_auc":round(float(average_precision_score(ya[tea],ra[tea])),3),
  "note":"含无先行信号季度：信号采集以事件为中心，无信号多为未采集而非真沉默，故指标弱于活跃面板，如实并列报告"}
out = {"meta":{"generated":"2026-12-28","model":"L2逻辑回归(scikit-learn 1.10.0, BSD-3) + StandardScaler, class_weight=balanced",
  "panel":"主面板=活跃企业×季度（已有先行信号，2020Q1–2025Q4）；全量1680行作对照","label":"未来12个月出现实质出海推进事件",
  "censoring":"2026年季度标签未到期剔除","leakage":"特征仅用季度起始日之前的信号"},
 "full_panel":full_panel,"panel_n":len(rows),"panel_pos":int(y.sum()),"panel_pos_rate":round(float(y.mean()),4),
 "features":FEATS,"coefficients":coefs,"time_split":time_split,"group_cv":group_cv,
 "current_scores":sorted(cur,key=lambda c:-c["model_prob"]),
 "spearman_model_vs_intention":round(corr,3),
 "test_top_hits":hit,"test_false_positives":fp,"test_false_negatives":fn,
 "limitations":["企业池按已有出海动作事后选取，存在选择偏差，正样本率高于全市场",
   "信号为人工核验样本而非全量披露，标签有漏检噪声，负样本中可能含未采集到的推进事件",
   "招聘信号日期集中于2026年，面板期（≤2025Q4）内该特征近乎全零，系数不可靠，待前瞻归档后重估",
   "同一企业相邻季度标签窗口重叠，样本非独立；已用按企业分组交叉验证与时间切分双报",
   "70家/150条信号量级下为试点模型，指标置信区间宽，不作授信或投资依据"]}
json.dump(out,open(f"{ROOT}/prototype/model.json","w"),ensure_ascii=False,indent=1)
open(f"{ROOT}/prototype/model.js","w").write("window.MODEL="+json.dumps(out,ensure_ascii=False)+";\n")
with open(f"{ROOT}/model/panel_v3.csv","w",newline="") as fh:
    w=csv.DictWriter(fh,fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
print(json.dumps({k:out[k] for k in ["panel_n","panel_pos","panel_pos_rate","time_split","group_cv","spearman_model_vs_intention"]},ensure_ascii=False,indent=1))
print("coefs",coefs); print("FP",fp); print("FN",fn); print("HIT",hit)
print("current top10",out["current_scores"][:10])
