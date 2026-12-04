import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("XUEJIE_SECRET_KEY", "unit-test-secret-key-0123456789")

from fastapi.testclient import TestClient

from xuejie.config import Settings
from xuejie.main import create_app
from xuejie.model_proxy import client as model_client
from xuejie.practice.skill import build_prompt

SECRET = "unit-test-secret-key-0123456789"
USER_KEY = "sk-user-UNIQUE-9f3a"
PLATFORM_KEY = "sk-platform-UNIQUE-71c2"
EXPLANATION = "解析甲乙丙独有句子"
SHORT_ANSWER = "叶绿体基质固碳独有答案"
PAPER = {
    "ok": True,
    "meta": {"knowledge_points": ["光合作用"], "assumptions": ["按高中课内要求"]},
    "questions": [
        {
            "id": 1,
            "type": "single_choice",
            "difficulty": "易",
            "knowledge_point": "光合作用场所",
            "stem": "植物进行光合作用的主要场所是哪一类结构？",
            "options": [
                {"key": "A", "text": "线粒体"},
                {"key": "B", "text": "叶绿体"},
                {"key": "C", "text": "核糖体"},
                {"key": "D", "text": "中心体"},
            ],
            "answer": "B",
            "accepted_answers": [],
            "explanation": EXPLANATION,
            "rubric": "",
            "source": "general_curriculum",
        },
        {
            "id": 2,
            "type": "short_answer",
            "difficulty": "中",
            "knowledge_point": "暗反应",
            "stem": "用一两句话说明暗反应中二氧化碳固定后的去向。",
            "options": [],
            "answer": SHORT_ANSWER,
            "accepted_answers": ["在基质中完成碳固定"],
            "explanation": "简答解析独有句子",
            "rubric": "写到叶绿体基质或碳固定即可得分。",
            "source": "general_curriculum",
        },
    ],
}


def make_settings(directory: str, platform: bool) -> Settings:
    return Settings(
        secret_key=SECRET,
        platform_api_key=PLATFORM_KEY if platform else "",
        platform_base_url="https://api.example.test" if platform else "",
        platform_model="demo-model" if platform else "",
        database_path=Path(directory) / "xuejie.db",
        host="127.0.0.1",
        port=8000,
        skill_path=ROOT / "skills" / "question_gen.md",
        web_dist=ROOT / "web" / "dist",
    )


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = make_settings(self.tmp.name, platform=False)
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.state.engine.dispose()
        self.tmp.cleanup()

    def test_register_login_session_and_guards(self):
        weak = self.client.post(
            "/api/auth/register",
            json={"email": "a@example.com", "password": "password", "password_confirm": "password"},
        )
        self.assertEqual(weak.status_code, 400)
        self.assertIn("字母和数字", weak.json()["detail"])

        mismatch = self.client.post(
            "/api/auth/register",
            json={"email": "a@example.com", "password": "Secret123", "password_confirm": "Secret124"},
        )
        self.assertEqual(mismatch.status_code, 400)
        self.assertIn("不一致", mismatch.json()["detail"])

        created = self.client.post(
            "/api/auth/register",
            json={"email": "A@Example.com", "password": "Secret123", "password_confirm": "Secret123"},
        )
        self.assertEqual(created.status_code, 200)
        again = self.client.post(
            "/api/auth/register",
            json={"email": "a@example.com", "password": "Secret123", "password_confirm": "Secret123"},
        )
        self.assertEqual(again.status_code, 409)
        self.assertIn("已注册", again.json()["detail"])

        bad = self.client.post("/api/auth/login", json={"email": "a@example.com", "password": "Wrong123"})
        self.assertEqual(bad.status_code, 401)
        self.assertIn("不正确", bad.json()["detail"])

        logged = self.client.post("/api/auth/login", json={"email": "a@example.com", "password": "Secret123"})
        self.assertEqual(logged.status_code, 200)
        self.assertIn("httponly", logged.headers["set-cookie"].lower())
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        me = self.client.get("/api/auth/me").json()
        self.assertEqual(me["email"], "a@example.com")
        self.client.post("/api/auth/logout")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.client.post("/api/auth/login", json={"email": "a@example.com", "password": "Secret123"})
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

        blocked = self.client.post(
            "/api/practice",
            json={"stage": "高中", "subject": "生物", "topic": "细胞", "count": 1, "difficulty": "易"},
        )
        self.assertEqual(blocked.status_code, 403)
        self.assertIn("设置", blocked.json()["detail"])

        store = self.client.post("/api/store/simulate", json={"plan_id": "starter"})
        self.assertEqual(store.status_code, 400)
        self.assertIn("尚未配置本机平台接口", store.json()["detail"])
        self.assertIn("不能完成模拟开通", store.json()["detail"])

        saved = self.client.put(
            "/api/settings",
            json={
                "provider": "deepseek",
                "base_url": "https://api.example.test",
                "model": "demo-model",
                "api_key": USER_KEY,
            },
        )
        self.assertEqual(saved.status_code, 200)
        visible = self.client.get("/api/settings").json()
        self.assertTrue(visible["has_key"])
        self.assertNotIn(USER_KEY, json.dumps(visible, ensure_ascii=False))
        self.assertIn("9f3a", visible["key_hint"])

        other = TestClient(self.app)
        other.post(
            "/api/auth/register",
            json={"email": "b@example.com", "password": "Secret123", "password_confirm": "Secret123"},
        )
        other.post("/api/auth/login", json={"email": "b@example.com", "password": "Secret123"})
        other_settings = other.get("/api/settings").json()
        self.assertFalse(other_settings["has_key"])
        self.assertNotIn(USER_KEY, json.dumps(other_settings, ensure_ascii=False))
        self.assertNotIn("9f3a", other_settings["key_hint"])

        raw = self.settings.database_path.read_bytes()
        self.assertNotIn(b"Secret123", raw)
        self.assertIn(b"$argon2", raw)
        self.assertNotIn(USER_KEY.encode(), raw)
        example = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertNotIn("sk-", example)
        skill = (ROOT / "skills" / "question_gen.md").read_text(encoding="utf-8")
        self.assertTrue(skill.startswith("# 出题 Skill 提示词\n"))
        self.assertIn("{{stage}}", skill)
        self.assertIn("刘博宇SolarSystem", skill)


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = make_settings(self.tmp.name, platform=True)
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.mode = "paper"
        self.calls = []

        async def fake_completion(base_url, api_key, model, messages, **kwargs):
            self.calls.append(
                {"api_key": api_key, "purpose": kwargs["purpose"], "messages": messages, "base_url": base_url, "model": model}
            )
            if self.mode == "reject":
                return json.dumps({"ok": False, "error": "题量不合理", "need": ["count"]}, ensure_ascii=False)
            if kwargs["purpose"] == "grade" and self.mode == "grade-fail":
                return "这次不是 JSON"
            if kwargs["purpose"] == "grade":
                return json.dumps(
                    {"items": [{"id": 2, "score": 0.8, "passed": True, "comment": "写到了固定位置"}]},
                    ensure_ascii=False,
                )
            if kwargs["purpose"] == "test":
                return "好"
            return json.dumps(PAPER, ensure_ascii=False)

        self.original = model_client.request_completion
        model_client.request_completion = fake_completion
        self.client.post(
            "/api/auth/register",
            json={"email": "a@example.com", "password": "Secret123", "password_confirm": "Secret123"},
        )
        self.client.post("/api/auth/login", json={"email": "a@example.com", "password": "Secret123"})

    def tearDown(self):
        model_client.request_completion = self.original
        self.app.state.engine.dispose()
        self.tmp.cleanup()

    def generate(self):
        return self.client.post(
            "/api/practice",
            json={
                "stage": "高中",
                "subject": "生物",
                "topic": "光合作用",
                "count": 2,
                "difficulty": "中",
                "types": ["单选题", "简答题"],
            },
        )

    def test_simulated_purchase_and_practice_flow(self):
        missing = self.client.post(
            "/api/practice",
            json={"stage": "高中", "count": 2, "difficulty": "中"},
        )
        self.assertEqual(missing.status_code, 400)
        bought = self.client.post("/api/store/simulate", json={"plan_id": "starter"})
        self.assertEqual(bought.status_code, 200)
        self.assertEqual(bought.json()["remaining"], 10)
        self.assertNotIn(PLATFORM_KEY, bought.text)

        created = self.generate()
        self.assertEqual(created.status_code, 200, created.text)
        body = created.json()
        self.assertEqual(len(body["questions"]), 2)
        self.assertNotIn(EXPLANATION, created.text)
        self.assertNotIn(SHORT_ANSWER, created.text)
        self.assertNotIn(PLATFORM_KEY, created.text)
        for question in body["questions"]:
            self.assertNotIn("answer", question)
            self.assertNotIn("explanation", question)
        skill = self.settings.skill_path.read_text(encoding="utf-8")
        expected = build_prompt(
            skill,
            stage="高中",
            grade="",
            subject="生物",
            topic="光合作用",
            count=2,
            difficulty="中",
            types=["单选题", "简答题"],
            notes="",
            audience="",
        )
        self.assertEqual(self.calls[0]["messages"][0]["role"], "system")
        self.assertEqual(self.calls[0]["messages"][0]["content"], expected)
        self.assertEqual(self.calls[0]["api_key"], PLATFORM_KEY)
        self.assertEqual(self.client.get("/api/auth/me").json()["quota_remaining"], 9)

        hidden = self.client.get(f"/api/practice/{body['id']}")
        self.assertNotIn(EXPLANATION, hidden.text)
        submitted = self.client.post(
            f"/api/practice/{body['id']}/submit",
            json={"answers": [{"id": 1, "value": "B"}, {"id": 2, "value": "学生作答"}]},
        )
        self.assertEqual(submitted.status_code, 200, submitted.text)
        self.assertEqual(self.calls[1]["purpose"], "grade")
        self.assertEqual(self.client.get("/api/auth/me").json()["quota_remaining"], 8)
        detail = self.client.get(f"/api/records/{body['id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(EXPLANATION, detail.text)
        self.assertEqual(detail.json()["result"]["score"], 1.8)
        self.assertNotIn(PLATFORM_KEY, detail.text)
        still_hidden = self.client.get(f"/api/practice/{body['id']}")
        self.assertNotIn(EXPLANATION, still_hidden.text)

        other = TestClient(self.app)
        other.post(
            "/api/auth/register",
            json={"email": "b@example.com", "password": "Secret123", "password_confirm": "Secret123"},
        )
        other.post("/api/auth/login", json={"email": "b@example.com", "password": "Secret123"})
        self.assertEqual(other.get("/api/records").json()["records"], [])
        self.assertEqual(other.get(f"/api/records/{body['id']}").status_code, 404)

        before = self.client.get("/api/auth/me").json()["quota_remaining"]
        self.mode = "reject"
        rejected = self.generate()
        self.assertEqual(rejected.status_code, 422)
        self.assertIn("题量不合理", rejected.json()["detail"])
        self.assertEqual(self.client.get("/api/auth/me").json()["quota_remaining"], before)

        db = self.app.state.session_factory()
        from xuejie.models import QuotaAccount

        account = db.query(QuotaAccount).filter_by(user_id=1).one()
        account.remaining = 0
        db.commit()
        db.close()
        self.client.delete("/api/settings/key")
        self.mode = "paper"
        calls_before = len(self.calls)
        exhausted = self.generate()
        self.assertEqual(exhausted.status_code, 403)
        self.assertIn("额度已用完", exhausted.json()["detail"])
        self.assertEqual(len(self.calls), calls_before)

    def test_user_key_is_preferred_and_not_returned(self):
        self.client.post("/api/store/simulate", json={"plan_id": "starter"})
        before = self.client.get("/api/auth/me").json()["quota_remaining"]
        saved = self.client.put(
            "/api/settings",
            json={"provider": "custom", "base_url": "https://api.example.test/v1", "model": "demo-model", "api_key": USER_KEY},
        )
        self.assertEqual(saved.status_code, 200)
        tested = self.client.post(
            "/api/settings/test",
            json={"provider": "custom", "base_url": "https://api.example.test/v1", "model": "demo-model", "api_key": ""},
        )
        self.assertTrue(tested.json()["ok"])
        self.assertEqual(self.calls[-1]["api_key"], USER_KEY)
        self.assertNotIn(USER_KEY, tested.text)
        created = self.generate()
        self.assertEqual(created.status_code, 200, created.text)
        self.assertEqual(self.calls[-1]["api_key"], USER_KEY)
        self.assertEqual(self.client.get("/api/auth/me").json()["quota_remaining"], before)
        self.assertNotIn(USER_KEY, created.text)
        self.assertNotIn(PLATFORM_KEY, created.text)

    def test_short_answer_falls_back_to_rule(self):
        self.client.post("/api/store/simulate", json={"plan_id": "starter"})
        self.mode = "grade-fail"
        created = self.generate()
        self.assertEqual(created.status_code, 200, created.text)
        submitted = self.client.post(
            f"/api/practice/{created.json()['id']}/submit",
            json={"answers": [{"id": 1, "value": "B"}, {"id": 2, "value": SHORT_ANSWER}]},
        )
        self.assertEqual(submitted.status_code, 200, submitted.text)
        detail = self.client.get(f"/api/records/{created.json()['id']}")
        self.assertIn("本次为规则初判，详评未完成", detail.text)
        self.assertEqual(detail.json()["result"]["score"], 2)
        self.assertEqual(self.client.get("/api/auth/me").json()["quota_remaining"], 9)

    def test_export_keeps_answers_out_of_the_question_file(self):
        self.client.post("/api/store/simulate", json={"plan_id": "starter"})
        created = self.generate()
        self.assertEqual(created.status_code, 200, created.text)
        practice_id = created.json()["id"]
        guest = TestClient(self.app)
        denied = guest.get(f"/api/practice/{practice_id}/export?variant=questions&format=docx")
        self.assertEqual(denied.status_code, 401)
        rejected = self.client.get(f"/api/practice/{practice_id}/export?variant=nope&format=docx")
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("请选择导出的内容", rejected.json()["detail"])
        bad_format = self.client.get(f"/api/practice/{practice_id}/export?variant=questions&format=txt")
        self.assertEqual(bad_format.status_code, 400)
        self.assertIn("请选择 PDF 或 Word", bad_format.json()["detail"])

        def docx_text(response):
            self.assertEqual(response.status_code, 200, response.content[:200])
            self.assertIn("attachment", response.headers["content-disposition"].lower())
            xml = zipfile.ZipFile(io.BytesIO(response.content)).read("word/document.xml").decode("utf-8")
            return xml

        questions = docx_text(self.client.get(f"/api/practice/{practice_id}/export?variant=questions&format=docx"))
        self.assertIn("主要场所", questions)
        self.assertIn("叶绿体", questions)
        self.assertNotIn(EXPLANATION, questions)
        self.assertNotIn(SHORT_ANSWER, questions)
        full = docx_text(self.client.get(f"/api/practice/{practice_id}/export?variant=with_answers&format=docx"))
        self.assertIn(EXPLANATION, full)
        self.assertIn(SHORT_ANSWER, full)
        self.assertIn("主要场所", full)
        answers = docx_text(self.client.get(f"/api/practice/{practice_id}/export?variant=answers&format=docx"))
        self.assertIn(SHORT_ANSWER, answers)
        self.assertIn("B", answers)
        self.assertNotIn("主要场所", answers)
        self.assertNotIn(EXPLANATION, answers)

        pdf = self.client.get(f"/api/practice/{practice_id}/export?variant=questions&format=pdf")
        self.assertEqual(pdf.status_code, 200, pdf.content[:300])
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        from pypdf import PdfReader

        text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf.content)).pages)
        self.assertIn("主要场所", text)
        self.assertNotIn(EXPLANATION, text)
        self.assertNotIn(SHORT_ANSWER, text)
        answered = self.client.get(f"/api/practice/{practice_id}/export?variant=with_answers&format=pdf")
        answered_text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(answered.content)).pages)
        self.assertIn(EXPLANATION, answered_text)
        self.assertIn(SHORT_ANSWER, answered_text)

    def test_word_export_turns_latex_into_equations(self):
        from types import SimpleNamespace

        from xuejie.practice.export_doc import render_export

        practice = SimpleNamespace(stage="高中", grade="", subject="数学", topic="数列", difficulty="中", count=1)
        paper = {
            "questions": [
                {
                    "id": 1,
                    "type": "single_choice",
                    "difficulty": "中",
                    "stem": r"则 \(\frac{a_1+a_3}{a_2+a_4}=\)（ ）",
                    "options": [{"key": "A", "text": r"\(q\neq 1\)"}],
                    "answer": r"\(a_{10}\)",
                    "accepted_answers": [r"\(\sqrt{2}\)"],
                    "explanation": r"因为 \(n\in\mathbf{N}^*\)。",
                    "rubric": "",
                    "knowledge_point": "",
                }
            ]
        }
        data, _, _name = render_export(practice, paper, "with_answers", "docx")
        xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")
        self.assertIn("<m:oMath", xml)
        self.assertIn("<m:f", xml)
        self.assertIn("<m:sSub", xml)
        self.assertIn("<m:rad", xml)
        self.assertNotIn(r"\(", xml)
        self.assertNotIn("frac", xml)
        self.assertIn("因为", xml)


if __name__ == "__main__":
    unittest.main()
