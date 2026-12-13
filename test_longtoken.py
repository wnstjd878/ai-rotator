"""
== 운영 맥락 ==
실행 시점: 손으로 (python test_longtoken.py). 네트워크 안 씀.
목적: 1년 토큰 처리(2026-11-17) 회귀 시험. 코덱스 검수 지적 1(30일 열쇠도 sk-ant-oat01- 접두사) 재발 방지.
마지막 점검: 2026-11-17
"""
import json
import os
import sys
import tempfile
from pathlib import Path

import cred_refresh as cr

FAIL = 0


def check(name, cond):
    global FAIL
    print(("  통과: " if cond else "  실패: ") + name)
    if not cond:
        FAIL += 1


regular = {"claudeAiOauth": {"accessToken": "sk-ant-oat01-xxxx", "refreshToken": "sk-ant-ort01-yyyy", "expiresAt": 1}}
longt = {"claudeAiOauth": {"accessToken": "sk-ant-oat01-xxxx", "refreshToken": "lt-abc", "expiresAt": 9e15}}

check("30일 열쇠(같은 접두사)는 1년 토큰이 아니다", not cr.is_long_lived(regular))
check("1년 토큰 꼴을 알아본다", cr.is_long_lived(longt))
check("안쪽 dict 로 줘도 알아본다", cr.is_long_lived(longt["claudeAiOauth"]))

d = tempfile.mkdtemp()
p = Path(d) / "X.json"
p.write_text(json.dumps(longt), encoding="utf-8")
called = []
orig = cr._post
cr._post = lambda t: called.append(t) or None
try:
    ok = cr.refresh_file(p, min_left=600)
    forced = cr.refresh_file(p)
    why = cr.last_error
finally:
    cr._post = orig
check("1년 토큰 미리 점검은 갱신 요청 없이 성공", ok and not called)
check("1년 토큰 강제 갱신은 실패로 알려 계정을 넘기게 한다", forced is False and not called)
import claude_pool as cp
check("그 실패 사유는 revoked(저장본 죽음)로 읽힌다", cp._refresh_why(why) == "revoked")
import setup_token as stk
check("끝에 붙은 안내 문장만 뗀다", stk._strip_tail("sk-ant-oat01-abcStoreXYZStorethistokensecurely") == "sk-ant-oat01-abcStoreXYZ")
check("토큰 안의 Store 는 자르지 않는다", stk._strip_tail("sk-ant-oat01-abcStoreXYZ") == "sk-ant-oat01-abcStoreXYZ")
check("1년 토큰 파일은 그대로", json.loads(p.read_text(encoding="utf-8")) == longt)

p.write_text(json.dumps(regular), encoding="utf-8")
called.clear()
cr._post = lambda t: called.append(t) or None
try:
    cr.refresh_file(p)
finally:
    cr._post = orig
check("30일 열쇠는 예전처럼 갱신을 시도한다", called == ["sk-ant-ort01-yyyy"])

import install_longtoken as il
q = Path(d) / "Y.json"
q.write_text("{}", encoding="utf-8")
il.write(q, longt)
if os.name == "posix":
    check("저장 뒤 권한 0600", (q.stat().st_mode & 0o777) == 0o600)
check("저장 내용", json.loads(q.read_text(encoding="utf-8")) == longt)

import switch_account as sa
z = Path(d) / "Z.json"
z.write_text(json.dumps(longt), encoding="utf-8")
sa._write_owner_only(z, regular, keep_long=True)
check("자동 되저장은 1년 토큰 저장본을 30일 열쇠로 덮지 않는다", json.loads(z.read_text(encoding="utf-8")) == longt)
sa._write_owner_only(z, regular)
check("일부러 다시 로그인한 것은 바꾼다", json.loads(z.read_text(encoding="utf-8")) == regular)
z.write_text(json.dumps(longt), encoding="utf-8")
sa._write_owner_only(z, longt)
check("1년 토큰끼리는 덮어쓴다", json.loads(z.read_text(encoding="utf-8")) == longt)

# 생존 판정(burn_check_mac)은 1년 토큰을 재발급 실패로 "죽음" 처리하면 안 된다(2026-11-20~12-14 A~D 오탐).
import burn_check_mac as bc
w = Path(d) / "W.json"
w.write_text(json.dumps(longt), encoding="utf-8")
orig_hu = cr.header_usage
try:
    cr.header_usage = lambda t, timeout=30: (200, {})
    check("1년 토큰 호출 200 이면 살아 있음", bc.long_lived_verdict(cr, w).startswith("살아 있음"))
    cr.header_usage = lambda t, timeout=30: (429, {})
    check("1년 토큰 한도(429)도 살아 있음", bc.long_lived_verdict(cr, w).startswith("살아 있음"))
    cr.header_usage = lambda t, timeout=30: (401, None)
    check("1년 토큰 401 이면 죽음", bc.long_lived_verdict(cr, w).startswith("죽음"))
    cr.header_usage = lambda t, timeout=30: (403, None)
    v403 = bc.long_lived_verdict(cr, w)
    check("403 은 재발급 안내 없이 판정 불가(조직 접근 차단일 수 있다)", v403.startswith("판정 불가") and "setup_token" not in v403)
    cr.header_usage = lambda t, timeout=30: (0, None)
    check("연결 실패는 판정 불가", bc.long_lived_verdict(cr, w).startswith("판정 불가"))
finally:
    cr.header_usage = orig_hu
w.write_text(json.dumps(regular), encoding="utf-8")
check("30일 열쇠 저장본은 옛 방식(None)으로 넘긴다", bc.long_lived_verdict(cr, w) is None)

# 순환기가 띄운 claude 의 자식이 다시 claude 를 부르면 출입증을 물려받게 한다(2026-12-13 맥 AI 티 판정 실패).
import claude_pool as cp
import claude_shim as cs
saved_env = {k: os.environ.get(k) for k in ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR")}
o_mode, o_tok = cp.env_token_mode, cp._env_token_for
try:
    for k in saved_env:
        os.environ.pop(k, None)
    cp.env_token_mode = lambda: True
    cp._env_token_for = lambda label: ("tok-test", "ok")
    cs._inherit_env_token()
    check("환경변수 열쇠 방식이면 자식 호출에 출입증을 넣는다", os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") == "tok-test")
    os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = "already"
    cs._inherit_env_token()
    check("이미 출입증이 있으면 건드리지 않는다", os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") == "already")
    os.environ.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    cp.env_token_mode = lambda: False
    cs._inherit_env_token()
    check("환경변수 열쇠 방식이 아니면 넣지 않는다", os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") is None)
finally:
    cp.env_token_mode, cp._env_token_for = o_mode, o_tok
    for k, v in saved_env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("전부 통과" if not FAIL else f"실패 {FAIL}건")
sys.exit(1 if FAIL else 0)
