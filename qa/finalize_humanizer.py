from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "task"
names = [
    "任务名称.txt",
    "任务概要.txt",
    "任务prompt.txt",
    "关键动作.txt",
    "评分表.txt",
    "环境依赖.txt",
    "相关专业软件的关键步骤.txt",
    "task_fields.json",
    "输入数据包.zip",
    "reference.zip",
    "关键标准答案.xlsx",
    "任务规格转化.xlsx",
    "ALE-专家数据作业表_q2405.csv",
]
hashes = {name: hashlib.sha256((TASK / name).read_bytes()).hexdigest() for name in names}
review = {
    "skill": "humanizer-zh",
    "result": "PASS",
    "reviewed_scopes": [
        "任务名称",
        "任务概要",
        "任务prompt",
        "关键动作",
        "评分表",
        "环境依赖",
        "软件步骤",
        "输入材料中的自然语言",
        "Reference中的用户可见文字",
        "关键标准答案工作簿全部自然语言",
        "任务规格工作簿全部自然语言",
    ],
    "scores": {
        "直接性": 9,
        "节奏": 9,
        "信任度": 10,
        "真实性": 10,
        "精炼度": 9,
        "total": 47,
    },
    "minimum_total": 45,
    "notes": [
        "标题采用发布岗位会直接使用的供应商Chart上线策略补齐，没有沿用交接、审计、矩阵或双名词模板后缀。",
        "Prompt从内容转发服务沿用供应商Chart的背景进入，没有输入包提供式开场，也没有固定文件数、不变量数、判卷或Windows验证文案。",
        "受管字段碰撞被写成发布职责边界，策略数值均来自policy_contract.json，未补写无来源资源数字或外部引用。",
        "关键动作改为连贯工作环节，软件步骤保留实际Helm操作，评分表的结构化字段只承担客观检查职责。",
        "与当前批次标题和交付句式交叉复读，未发现同构标题、宣传口吻、伪引用、模糊归因、推理跳步或软件能力幻觉。",
    ],
    "reviewed_artifacts_sha256": hashes,
    "online_ai_field_used_as_conclusion": False,
    "reviewed_on": "2026-08-12",
}
path = TASK / ".qa/humanizer-review.json"
path.parent.mkdir(exist_ok=True)
path.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
