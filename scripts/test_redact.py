"""redact.py 셀프 체크. 실행: python3 -m unittest discover -s scripts

모든 토큰/키는 런타임에 조립한 **가짜 값**입니다(시크릿 스캐너 오탐 방지 겸).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from redact import BLOCKED_BODY, REDACTED, known_secrets_from_env, redact  # noqa: E402
from post_review import parse_review  # noqa: E402

FAKE_GHS = "ghs_" + "A1b2C3d4" * 5
FAKE_PAT = "github_pat_" + "Z9y8X7w6" * 4
FAKE_LLM = "LLM_" + "fakefake" * 4
FAKE_SK = "sk-" + "placeholder" * 3
FAKE_JWT = "eyJ" + "hbGciOiJIUzI1" + "." + "eyJ" + "zdWIiOiJmYWtl" + "." + "c2lnbmF0dXJl"
FAKE_KEY = "not-a-real-key-" + "0" * 20
FAKE_ANT = "sk-ant-api03-" + "fakeFAKE" * 4


class RedactTest(unittest.TestCase):
    def assertClean(self, text, *needles):
        r = redact(text, secrets=[])
        for n in needles:
            self.assertNotIn(n, r.text)
        self.assertTrue(r.triggered)
        return r

    def test_github_tokens(self):
        r = self.assertClean(f"토큰은{FAKE_GHS} 그리고 {FAKE_PAT}", FAKE_GHS, FAKE_PAT)
        self.assertIn("github-token", r.findings)
        self.assertIn("github-pat", r.findings)
        for prefix in ("ghp_", "gho_", "ghu_", "ghr_"):
            self.assertClean(prefix + "q" * 36, prefix + "q" * 36)

    def test_llm_sk_jwt(self):
        self.assertClean(f"key {FAKE_LLM}", FAKE_LLM)
        self.assertClean(f"key {FAKE_SK}", FAKE_SK)
        self.assertClean(f"auth: Bearer {FAKE_JWT}", FAKE_JWT)

    def test_pem(self):
        pem = "-----BEGIN RSA PRIVATE KEY-----\nAAAA\nBBBB\n-----END RSA PRIVATE KEY-----"
        self.assertClean(f"x\n{pem}\ny", "AAAA")

    def test_secret_assignment(self):
        r = self.assertClean("설정에 SOME_SECRET=hunter2hunter2 가 있음", "hunter2hunter2")
        self.assertIn("SOME_SECRET=" + REDACTED, r.text)
        self.assertClean("export db_password='abcdefgh123'", "abcdefgh123")

    def test_known_secret_values(self):
        env = {"META_API_KEY": FAKE_KEY, "GH_TOKEN": "short", "OTHER": "x" * 30,
               "REVIEW_SECRET_ENV": "OTHER"}
        secrets = known_secrets_from_env(env)
        self.assertIn(FAKE_KEY, secrets)
        self.assertIn("x" * 30, secrets)
        self.assertNotIn("short", secrets)  # 너무 짧은 값은 무시
        r = redact(f"값은 {FAKE_KEY} 입니다", secrets)
        self.assertNotIn(FAKE_KEY, r.text)
        self.assertIn("known-secret", r.findings)

    def test_anthropic_key(self):
        self.assertClean(f"키는 {FAKE_ANT} 입니다", FAKE_ANT)
        secrets = known_secrets_from_env({"ANTHROPIC_API_KEY": FAKE_KEY})
        self.assertIn(FAKE_KEY, secrets)

    def test_env_dump_mid_sentence_is_blocked(self):
        # 실제 사고 형태: 정상 문장 중간에 env 출력이 통째로 끼어든 경우.
        dump = "\n".join(f"FAKE_VAR_{i}=value{i}" for i in range(12))
        r = redact(f"🟠 job 레벨 {dump}의 GH_TOKEN 이 상속됩니다.", secrets=[])
        self.assertTrue(r.blocked)
        self.assertEqual(r.text, BLOCKED_BODY)
        self.assertNotIn("FAKE_VAR_0", r.text)

    def test_normal_review_untouched(self):
        texts = [
            "🟠 **권장 수정:** job 레벨 `env`의 `GH_TOKEN`이 상속됩니다.",
            "`GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}` 는 step env 로 옮기세요.",
            "`API_KEY=$API_KEY` 처럼 참조만 하면 됩니다. `LLM_MODEL` 상수는 OK.",
            "```bash\nFOO=1 BAR=2 make test\n```",
            "![review](https://img.shields.io/badge/review-LGTM-brightgreen) 🟢 **특이사항 없음.**",
        ]
        for t in texts:
            r = redact(t, secrets=[FAKE_KEY])
            self.assertEqual(r.text, t, t)
            self.assertFalse(r.triggered, t)


class ParseReviewTest(unittest.TestCase):
    def test_json(self):
        s, c = parse_review('{"summary": "총평", "comments": [{"path": "a.py", "line": 3, "body": "x"},'
                            ' {"path": "b.py", "line": "bad", "body": "y"}]}')
        self.assertEqual(s, "총평")
        self.assertEqual(c, [{"path": "a.py", "line": 3, "body": "x"}])

    def test_json_with_noise(self):
        s, _ = parse_review('다음은 결과입니다\n{"summary": "총평", "comments": []}\n')
        self.assertEqual(s, "총평")

    def test_claude_result_wrapper(self):
        raw = ('{"type": "result", "subtype": "success", "is_error": false, "result": "...",'
               ' "structured_output": {"summary": "총평", "comments":'
               ' [{"path": "a.py", "line": 3, "body": "x"}]}}')
        s, c = parse_review(raw)
        self.assertEqual(s, "총평")
        self.assertEqual(c, [{"path": "a.py", "line": 3, "body": "x"}])

    def test_claude_result_wrapper_without_output(self):
        # 턴 초과/에러로 structured_output 이 없으면 래퍼 메타데이터를 게시하지 않는다.
        raw = '{"type": "result", "subtype": "error_max_turns", "is_error": true, "session_id": "s"}'
        self.assertEqual(parse_review(raw), ("", []))

    def test_plain_text_fallback(self):
        s, c = parse_review("그냥 텍스트")
        self.assertEqual((s, c), ("그냥 텍스트", []))


if __name__ == "__main__":
    unittest.main()
