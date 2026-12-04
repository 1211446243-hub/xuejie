import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("XUEJIE_SECRET_KEY", "unit-test-secret-key-0123456789")

from fastapi.testclient import TestClient

from tests.test_flow import make_settings
from xuejie.main import create_app
from xuejie.model_proxy import client as model_client
from xuejie.papers.service import score_multiple


def question_for(spec: dict) -> dict:
    qtype = spec["type"]
    options = [{"key": key, "text": f"选项{key}"} for key in "ABCD"] if qtype in {"single_choice", "multiple_choice", "cloze_choice"} else []
    bank = [{"key": key, "text": f"句子{key}"} for key in "ABCDEFG"] if qtype == "banked_cloze" else []
    if qtype == "multiple_choice":
        answer = "AB"
    elif qtype in {"single_choice", "cloze_choice", "banked_cloze"}:
        answer = "B"
    elif qtype == "true_false":
        answer = "T"
    else:
        answer = "参考答案"
    return {
        "id": spec["id"],
        "type": qtype,
        "difficulty": "中",
        "knowledge_point": "同一考点",
        "material_id": "m1" if spec.get("shared") else "",
        "stem": f"第{spec['id']}题的题干",
        "options": options,
        "option_bank": bank,
        "answer": answer,
        "accepted_answers": [],
        "parts": [],
        "max_score": spec["max_score"],
        "explanation": "解析说明",
        "rubric": "按要点给分" if qtype in {"short_answer", "problem_solving", "writing"} else "",
        "source": "general_curriculum",
    }


class PaperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = make_settings(self.tmp.name, platform=True)
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.fail_next = False

        async def fake_completion(base_url, api_key, model, messages, **kwargs):
            if kwargs["purpose"] == "exam-types":
                return json.dumps({"ok": True, "notes": ["建议仅供核对"], "suggestions": [{"name": "周练", "reason": "一周内的小范围练习。"}]}, ensure_ascii=False)
            if kwargs["purpose"] == "replace":
                text = messages[0]["content"]
                qtype = "single_choice"
                if "multiple_choice" in text:
                    qtype = "multiple_choice"
                alternatives = []
                for index in range(1, 6):
                    alternatives.append(
                        {
                            "candidate_id": index,
                            "point_summary": "同一考点：会辨认基本关系。",
                            "question": question_for({"id": 1, "type": qtype, "max_score": 5, "shared": False}),
                        }
                    )
                return json.dumps({"ok": True, "alternatives": alternatives}, ensure_ascii=False)
            if self.fail_next:
                self.fail_next = False
                return json.dumps({"ok": False, "error": "这一批题量不合适", "need": ["batch_spec"]}, ensure_ascii=False)
            specs = []
            shared = "共享材料：是" in messages[0]["content"]
            for line in messages[0]["content"].splitlines():
                if not line.startswith("第 ") or "题型" not in line:
                    continue
                left, rest = line.split("题，题型 ", 1)
                qtype, score = rest.split("，满分 ", 1)
                specs.append({"id": int(left.replace("第 ", "").strip()), "type": qtype.strip(), "max_score": float(score.split("，")[0]), "shared": shared})
            return json.dumps(
                {
                    "ok": True,
                    "meta": {"knowledge_points": ["测试知识点"], "assumptions": ["模拟卷"]},
                    "materials": [{"id": "m1", "title": "", "text": "共享材料"}] if shared else [],
                    "questions": [question_for(spec) for spec in specs],
                },
                ensure_ascii=False,
            )

        self.original = model_client.request_completion
        model_client.request_completion = fake_completion
        self.client.post("/api/auth/register", json={"email": "a@example.com", "password": "Secret123", "password_confirm": "Secret123"})
        self.client.post("/api/auth/login", json={"email": "a@example.com", "password": "Secret123"})
        self.client.post("/api/store/simulate", json={"plan_id": "starter"})
        self.client.put("/api/auth/role", json={"role": "author"})

    def tearDown(self):
        model_client.request_completion = self.original
        self.app.state.engine.dispose()
        self.tmp.cleanup()

    def test_presets_match_the_written_structures(self):
        math = self.client.get("/api/paper-presets", params={"stage": "高中", "subject": "数学", "variant": "全国二卷", "exam_type": "高考"})
        paper = math.json()["paper"]
        counts = {}
        for section in paper["sections"]:
            counts[section["items"][0]["type"]] = counts.get(section["items"][0]["type"], 0) + len(section["items"])
        self.assertEqual(counts["single_choice"], 8)
        self.assertEqual(counts["multiple_choice"], 3)
        self.assertEqual(counts["fill_blank"], 3)
        self.assertEqual(counts["problem_solving"], 5)
        self.assertEqual(paper["total_score"], 150)
        listed = self.client.get("/api/exam-types", params={"stage": "高中"}).json()["types"]
        high_school = [item["name"] for item in listed]
        self.assertEqual(high_school, ["月考", "期中", "期末", "高考模拟"])
        scopes = {item["name"]: item["scope"] for item in listed}
        self.assertEqual(scopes["月考"], "topic")
        self.assertEqual(scopes["期中"], "topic")
        self.assertEqual(scopes["期末"], "term")
        self.assertEqual(scopes["高考模拟"], "official")
        mock = self.client.get("/api/paper-presets", params={"stage": "高中", "subject": "数学", "variant": "全国二卷", "exam_type": "高考模拟"}).json()["paper"]
        self.assertEqual(mock["total_score"], 150)
        self.assertFalse(mock.get("framework_note"))
        self.assertGreater(paper["batch_count"], 1)
        english = self.client.get("/api/paper-presets", params={"stage": "高中", "subject": "英语", "exam_type": "高考"}).json()["paper"]
        self.assertEqual(english["total_score"], 120)
        self.assertTrue(any(section.get("excluded") and "听力" in section["name"] for section in english["sections"]))
        chongqing = self.client.get("/api/paper-presets", params={"stage": "高中", "subject": "物理", "variant": "重庆卷", "exam_type": "高考"}).json()["paper"]
        shaanxi = self.client.get("/api/paper-presets", params={"stage": "高中", "subject": "物理", "variant": "陕西卷", "exam_type": "高考"}).json()["paper"]
        cq_scores = [item["max_score"] for section in chongqing["sections"] if "多项" in section["name"] for item in section["items"]]
        sn_scores = [item["max_score"] for section in shaanxi["sections"] if "多项" in section["name"] for item in section["items"]]
        self.assertEqual(cq_scores, [5, 5, 5])
        self.assertEqual(sn_scores, [6, 6, 6])
        monthly = self.client.get("/api/paper-presets", params={"stage": "高中", "subject": "数学", "exam_type": "月考"}).json()["paper"]
        self.assertIn("非官方", monthly["framework_note"])
        self.assertIsNone(monthly["duration_minutes"])
        self.assertEqual(mock["duration_minutes"], 120)
        self.assertLess(monthly["total_score"], 150)
        primary = self.client.get("/api/paper-presets", params={"stage": "小学", "subject": "语文", "exam_type": "期末考试"}).json()["paper"]
        self.assertEqual(primary["completeness"], "example")
        self.assertNotIn("正式大纲卷", primary["source_note"])
        custom = self.client.get("/api/paper-presets", params={"stage": "初中", "subject": "数学", "variant": "自定义结构", "exam_type": "中考"}).json()["paper"]
        self.assertEqual(custom["completeness"], "custom_only")
        blocked = self.client.post(
            "/api/practice",
            json={"stage": "高中", "subject": "数学", "exam_type": "高考模拟", "count": 5, "difficulty": "中"},
        )
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("出一套", blocked.json()["detail"])

    def test_multiple_choice_rules(self):
        self.assertEqual(score_multiple("AB", "AB", 6, "proportional"), 6)
        self.assertEqual(score_multiple("A", "AB", 6, "proportional"), 3)
        self.assertEqual(score_multiple("AC", "AB", 6, "proportional"), 0)
        self.assertEqual(score_multiple("A", "AB", 5, "cq_partial", 3), 3)
        self.assertEqual(score_multiple("AB", "AB", 5, "cq_partial", 3), 5)
        self.assertEqual(score_multiple("AC", "AB", 5, "cq_partial", 3), 0)
        self.assertEqual(score_multiple("A", "AB", 2, "exact"), 0)
        self.assertEqual(score_multiple("AB", "AB", 2, "exact"), 2)

    def test_batches_charge_only_successes_and_keep_score(self):
        created = self.client.post(
            "/api/papers",
            json={
                "stage": "高中",
                "subject": "数学",
                "variant": "全国二卷",
                "exam_type": "月考",
                "topic": "数列",
                "sections": [
                    {"name": "单项选择题", "items": [{"type": "single_choice", "max_score": 5}]},
                    {"name": "多项选择题", "items": [{"type": "multiple_choice", "max_score": 6}]},
                ],
            },
        )
        self.assertEqual(created.status_code, 200, created.text)
        paper_id = created.json()["id"]
        self.assertEqual(created.json()["batch_count"], 2)
        self.fail_next = True
        failed = self.client.post(f"/api/papers/{paper_id}/next")
        self.assertEqual(failed.status_code, 422, failed.text)
        self.assertEqual(self.client.get("/api/auth/me").json()["quota_remaining"], 10)
        first = self.client.post(f"/api/papers/{paper_id}/retry")
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["question_count"], 1)
        self.assertEqual(self.client.get("/api/auth/me").json()["quota_remaining"], 9)
        second = self.client.post(f"/api/papers/{paper_id}/next")
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["status"], "ready")
        self.assertEqual(second.json()["total_score"], 11)
        body = self.client.get(f"/api/papers/{paper_id}").json()
        self.assertNotIn("参考答案", json.dumps(body["questions"], ensure_ascii=False))
        submitted = self.client.post(
            f"/api/papers/{paper_id}/submit",
            json={"answers": [{"id": 1, "value": "B"}, {"id": 2, "value": "A"}]},
        )
        self.assertEqual(submitted.status_code, 200, submitted.text)
        self.assertEqual(submitted.json()["total"], 11)
        self.assertEqual(submitted.json()["score"], 8)
        record = self.client.get("/api/records").json()["records"][0]
        self.assertEqual(record["kind"], "paper")
        self.assertEqual(record["exam_type"], "月考")
        missing = self.client.post(
            "/api/papers",
            json={"stage": "高中", "subject": "数学", "exam_type": "月考", "sections": [{"name": "单选", "items": [{"type": "single_choice", "max_score": 5}]}]},
        )
        self.assertEqual(missing.status_code, 400)
        self.assertIn("知识点范围", missing.json()["detail"])

    def test_swap_publish_and_examinee(self):
        created = self.client.post(
            "/api/papers",
            json={
                "stage": "高中",
                "subject": "数学",
                "exam_type": "高考",
                "sections": [{"name": "单项选择题", "items": [{"type": "single_choice", "max_score": 5}]}],
            },
        )
        paper_id = created.json()["id"]
        done = self.client.post(f"/api/papers/{paper_id}/next")
        self.assertEqual(done.status_code, 200, done.text)
        before = self.client.get("/api/auth/me").json()["quota_remaining"]
        alts = self.client.post(f"/api/papers/{paper_id}/questions/1/alternatives")
        self.assertEqual(alts.status_code, 200, alts.text)
        self.assertEqual(len(alts.json()["candidates"]), 5)
        self.assertNotIn("answer", alts.json()["candidates"][0]["question"])
        self.assertLessEqual(len(alts.json()["candidates"][0]["point_summary"]), 40)
        self.assertEqual(self.client.get("/api/auth/me").json()["quota_remaining"], before - 1)
        replaced = self.client.post(f"/api/papers/{paper_id}/questions/1/replace", json={"candidate_id": 1})
        self.assertEqual(replaced.status_code, 200, replaced.text)
        self.assertIn("同一考点", replaced.json()["question"]["knowledge_point"])
        undone = self.client.post(f"/api/papers/{paper_id}/questions/1/undo-replace")
        self.assertEqual(undone.status_code, 200, undone.text)
        self.assertEqual(undone.json()["question"]["stem"], "第1题的题干")
        published = self.client.post(f"/api/papers/{paper_id}/publish")
        self.assertEqual(published.json()["share_status"], "private")
        self.client.put("/api/auth/role", json={"role": "examinee"})
        blocked = self.client.post("/api/papers", json={"stage": "高中", "subject": "数学", "exam_type": "高考", "sections": [{"name": "单选", "items": [{"type": "single_choice", "max_score": 5}]}]})
        self.assertEqual(blocked.status_code, 403)
        self.assertIn("做题人", blocked.json()["detail"])
        blocked_submit = self.client.post(f"/api/papers/{paper_id}/submit", json={"answers": [{"id": 1, "value": "A"}]})
        self.assertEqual(blocked_submit.status_code, 400)
        self.assertIn("开始", blocked_submit.json()["detail"])
        started = self.client.post(f"/api/papers/{paper_id}/start")
        self.assertEqual(started.status_code, 200, started.text)
        attempt = self.client.get(f"/api/papers/{started.json()['id']}")
        self.assertFalse(attempt.json()["can_edit"])
        suggested = self.client.post("/api/exam-types/suggest", json={"stage": "高中", "grade": "高一", "subject": "数学"})
        self.assertEqual(suggested.status_code, 403)


if __name__ == "__main__":
    unittest.main()
