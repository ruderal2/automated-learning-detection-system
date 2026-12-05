from __future__ import annotations

import json

import pytest

from studytrace.services.prompts import ParseError, parse_segment_json


def valid_payload():
    return {
        "activity_type": "study",
        "subject": "线性代数",
        "topic": "特征值与特征向量",
        "focus_score": 88,
        "engagement": "active",
        "confidence": 0.91,
        "summary": "观看特征值定义，并抄写 Aα=λα 的推导。",
        "evidence": ["PPT 标题为特征值", "画面中有 Aα=λα"],
        "distractions": [],
        "is_sensitive": False,
        "suggested_subject": "线性代数",
    }


def test_parse_json_with_fence():
    raw = "```json\n" + json.dumps(valid_payload(), ensure_ascii=False) + "\n```"
    result = parse_segment_json(raw, model="deepseek-flash")
    assert result.activity_type == "study"
    assert result.focus_score == 88
    assert result.confidence == 0.91
    assert len(result.evidence) == 2
    assert result.status == "success"


def test_parse_clamps_values_and_alias():
    payload = valid_payload()
    payload["activity_type"] = "learning"
    payload["focus_score"] = 140
    payload["confidence"] = "89%"
    result = parse_segment_json(json.dumps(payload, ensure_ascii=False), model="m")
    assert result.activity_type == "study"
    assert result.focus_score == 100
    assert result.confidence == 0.89


def test_missing_field_is_rejected():
    payload = valid_payload()
    payload.pop("evidence")
    with pytest.raises(ParseError):
        parse_segment_json(json.dumps(payload), model="m")


def test_single_evidence_is_kept_but_low_confidence():
    payload = valid_payload()
    payload["evidence"] = ["只有一条"]
    result = parse_segment_json(json.dumps(payload), model="m")
    assert len(result.evidence) == 1
    assert result.confidence <= 0.52


def test_parse_recap_questions():
    from studytrace.services.prompts import parse_recap_json

    text = json.dumps({"questions": [
        {"question": "今天学了什么？", "answer": "线性代数特征值。"},
        {"q": "第二个问题？", "a": "第二个答案。"},
    ]}, ensure_ascii=False)
    result = parse_recap_json(text)
    assert len(result) == 2
    assert result[0]["question"] == "今天学了什么？"
    with pytest.raises(ParseError):
        parse_recap_json('{"questions": []}')


def test_empty_evidence_is_rejected():
    payload = valid_payload()
    payload["evidence"] = []
    with pytest.raises(ParseError):
        parse_segment_json(json.dumps(payload), model="m")


def test_sensitive_result_clears_content():
    payload = valid_payload()
    payload["is_sensitive"] = True
    payload["summary"] = "身份证 110101199001011234"
    payload["evidence"] = ["敏感", "不要保留"]
    result = parse_segment_json(json.dumps(payload, ensure_ascii=False), model="m")
    assert result.is_sensitive
    assert result.status == "skipped"
    assert result.summary == ""
    assert result.topic == ""
    assert result.evidence == []


def test_invalid_json_raises():
    with pytest.raises(ParseError):
        parse_segment_json("not json at all", model="m")


def test_empty_summary_is_rejected():
    payload = valid_payload()
    payload["summary"] = " "
    with pytest.raises(ParseError):
        parse_segment_json(json.dumps(payload), model="m")
