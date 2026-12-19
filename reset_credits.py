"""
== 운영 맥락 ==
용도: Claude 계정마다 claude.ai 웹에 보이는 "한도 초기화권"(남은 개수·쓸 수 있는 기한)을 읽어
      reset_credits.json 에 적는다. AI 오피스 AI 한도 탭이 이 파일을 읽어 카드에 띄운다(2026-11-19 사장님
      "AI 한도에 초기화권도 같이 띄워주셈").
왜 브라우저인가: 초기화권은 /api/oauth/usage?at_wall=1 의 cedar_ember·juniper_tide 칸에 오는데, 이 칸은
      프로필 권한(user:profile)이 있는 로그인만 받는다. 2026-11-17 부터 모든 계정이 1년 토큰(user:inference 만)이라
      그 주소로는 못 읽는다. 그래서 계정별 전용 크롬(chrome/<라벨>, relogin.py 가 쓰는 것)에 남은 claude.ai 로그인으로
      claude.ai/api/organizations/<조직>/usage?at_wall=1 을 읽는다. 창 없는(headless) 크롬은 claude.ai 보안 확인
      ("잠시만 기다리십시오")에 막혀서, 화면 밖 위치에 최소화한 창으로 띄운다.
실행 시점: AI 오피스가 AI 한도 탭을 볼 때 이 파일이 1시간 넘게 묵었으면 배경에서 한 번 부른다(src/gptquota.js, 12분 넘으면 끔).
      손으로: python reset_credits.py [라벨 ...]
입력: accounts.json 라벨, chrome/<라벨> 프로필
출력: reset_credits.json {at, accounts:{라벨:{ok, at, why, weekly, grants:[...], juniper:{...}}}}
      메일 주소·조직 번호·열쇠는 적지 않는다.
초기화권 쓰기(2026-11-19 사장님 "초기화권 누르면 초기화되는 기능도 붙여봐"): python reset_credits.py --claim <라벨> <초기화권 번호>
      claude.ai/api/organizations/<조직>/reset_rate_limits 에 {program:"cedar_ember", grant_id, request_id} (Claude Code 의
      /rate-limit-options 와 같은 요청). AI 오피스 카드의 "쓰기" 버튼이 확인 창을 거친 뒤에만 부른다. 결과 JSON 한 줄을 찍고 그 계정을 다시 읽는다.
      claude.ai 는 초기화권을 정해진 차례로만 받는다(next_grant_id, 아니면 not_next_grant).
      로그인이 풀린 프로필에 로그인 시도 안 함(그 계정은 why 에 적고 넘어간다).
겹침: 그 라벨 전용 크롬이 이미 떠 있으면(relogin 중이거나 지난 실행이 못 끈 창) 새로 띄우지 않고 그 창에 붙는다.
      어느 창인지는 번호가 아니라 그 프로필 폴더의 DevToolsActivePort 로 찾는다.
계정 확인(2026-11-21 사고): 예전엔 모든 계정이 9349 하나를 같이 썼고, 지난 실행이 못 끈 A 크롬이 9349 에 남자
      B·C 를 부를 때 그 A 창에 붙어 B·C 버튼이 A 초기화권을 썼다. 그래서 (1) 새로 띄울 땐 빈 번호를 고르고
      (2) 끌 땐 자식까지 끄고 (3) 읽기·쓰기 전에 claude.ai 에 로그인된 메일이 accounts.json 의 그 라벨 메일과 같은지
      확인해 다르면 멈춘다. 이 확인을 빼지 말 것.
쓰기 막기(2026-11-21 사장님 "이런 오류 절대 안나게"): claim_blocker 가 쓰기 직전에 본다. 그 한도를 90% 안 썼거나
      12시간 안에 저절로 풀리거나, 사용량·풀리는 시각을 못 읽으면 쓰지 않는다. 앱에서 넘기는 길은 일부러 만들지 않았다.
남은 창 닫기(2026-11-22): 원격 조작 번호 없이 떠 있는 그 계정 전용 크롬(토큰 발급·다시 로그인 뒤 남은 창)이 프로필을 쥐면
      새 크롬이 바로 꺼져 그 계정을 영영 못 읽는다. _free_profile 이 그 프로필 lockfile 을 쥔 프로세스만 찾아(명령줄 조회 없음)
      30분 넘게 떠 있었으면 닫는다. 갓 뜬 창은 다시 로그인 중일 수 있어 닫지 않는다.
마지막 점검: 2026-11-22
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from relogin import ACCOUNTS, CHROME_DIR, chrome_bin, labels  # noqa: E402

OUT = BASE / "reset_credits.json"
LOCK = BASE / "reset_credits.lock"
PROBE_PORTS = range(9349, 9380)   # 수집 전용(재로그인 창 9250대와 안 겹침). 띄울 때마다 빈 번호를 고른다
CHALLENGE = ("기다리십시오", "moment", "Just a moment")


def _alive(port: int) -> bool:
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1.5)
        return True
    except Exception:
        return False


def _free_port() -> int | None:
    import socket
    for p in PROBE_PORTS:
        if _alive(p):
            continue
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", p))
            return p
        except OSError:
            continue
        finally:
            s.close()
    return None


def _running_port(prof: Path) -> int | None:
    """그 프로필 크롬이 이미 떠 있으면 그 원격 조작 번호(프로필 폴더의 DevToolsActivePort)."""
    try:
        p = int((prof / "DevToolsActivePort").read_text(encoding="utf-8").split()[0])
    except Exception:
        return None
    return p if _alive(p) else None


def _lock_holders(prof: Path) -> list[int]:
    """그 프로필 폴더의 lockfile 을 쥐고 있는 프로세스 번호(Windows 재시작 관리자 RmGetList).
    명령줄을 조회하지 않고 "이 파일을 잡은 프로세스" 만 묻는다(CLAUDE.md 9.1). 다른 크롬은 안 걸린다."""
    lock = prof / "lockfile"
    if os.name != "nt" or not lock.exists():
        return []
    import ctypes
    from ctypes import wintypes

    class _UPI(ctypes.Structure):
        _fields_ = [("dwProcessId", wintypes.DWORD), ("ProcessStartTime", wintypes.FILETIME)]

    class _RPI(ctypes.Structure):
        _fields_ = [("Process", _UPI), ("strAppName", wintypes.WCHAR * 256), ("strServiceShortName", wintypes.WCHAR * 64),
                    ("ApplicationType", wintypes.DWORD), ("AppStatus", wintypes.ULONG), ("TSSessionId", wintypes.DWORD), ("bRestartable", wintypes.BOOL)]

    rm = ctypes.WinDLL("rstrtmgr")
    sess, key = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
    if rm.RmStartSession(ctypes.byref(sess), 0, key):
        return []
    try:
        files = (wintypes.LPCWSTR * 1)(str(lock))
        if rm.RmRegisterResources(sess, 1, files, 0, None, 0, None):
            return []
        need, n, reason = wintypes.UINT(0), wintypes.UINT(0), wintypes.DWORD()
        rm.RmGetList(sess, ctypes.byref(need), ctypes.byref(n), None, ctypes.byref(reason))
        if not need.value:
            return []
        arr = (_RPI * need.value)()
        n = wintypes.UINT(need.value)
        if rm.RmGetList(sess, ctypes.byref(need), ctypes.byref(n), arr, ctypes.byref(reason)):
            return []
        return [arr[i].Process.dwProcessId for i in range(n.value)]
    finally:
        rm.RmEndSession(sess)


def _proc_age_sec(pid: int) -> float | None:
    """프로세스가 뜬 지 몇 초 됐는지(시작 시각만 묻는다)."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32")
    h = k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        c, e, kt, ut = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
            return None
        start = ((c.dwHighDateTime << 32) | c.dwLowDateTime) / 1e7 - 11644473600
        return time.time() - start
    finally:
        k.CloseHandle(h)


HOLDER_MIN_AGE = 30 * 60   # 이보다 갓 뜬 창은 다시 로그인·토큰 발급 중일 수 있어 닫지 않는다


NO_CLOSE_ENV = "RESET_CREDITS_NO_CLOSE"   # 값이 있으면 프로필을 쥔 창을 닫지 않고 그 계정을 건너뛴다


def _free_profile(prof: Path) -> str:
    """원격 조작 번호 없이 떠 있는 그 계정 전용 크롬(토큰 발급·다시 로그인 뒤 남은 창)을 닫는다.
    2026-11-22: 11/21 19:43 에 뜬 A 창이 남아 A 를 32시간 넘게 못 읽었다(새로 띄운 크롬이 그 창에 넘기고 바로 꺼짐).
    돌려주는 값: "" 이면 비었음, 아니면 화면에 띄울 이유."""
    pids = _lock_holders(prof)
    if not pids:
        return ""
    ages = [_proc_age_sec(p) for p in pids]
    if any(a is None or a < HOLDER_MIN_AGE for a in ages):
        return "이 계정 전용 크롬 창이 방금 열려 있어(다시 로그인 중일 수 있음) 다음에 다시 확인합니다"
    if os.environ.get(NO_CLOSE_ENV):
        # 사람이 시키지 않은 예약 조회(sub_state.sync)는 떠 있는 창을 닫지 않는다. 사장님이 그 창에서 일하는 중일 수 있다(코덱스 검수 2026-12-19)
        return "이 계정 전용 크롬 창이 열려 있어 이번 예약 조회는 건너뜁니다"
    for p in pids:   # 먼저 창 닫기 요청, 안 꺼지면 강제로
        subprocess.run(["taskkill", "/PID", str(p), "/T"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(20):
        if not _lock_holders(prof):
            return ""
        time.sleep(0.5)
    for p in pids:
        subprocess.run(["taskkill", "/PID", str(p), "/T", "/F"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(20):
        if not _lock_holders(prof):
            return ""
        time.sleep(0.5)
    return "이 계정 전용 크롬 창이 닫히지 않아 확인하지 못했습니다"


def _expected_email(label: str) -> str:
    try:
        for x in json.loads(ACCOUNTS.read_text(encoding="utf-8")):
            if x.get("label") == label:
                return str(x.get("email") or "").strip().lower()
    except Exception:
        pass
    return ""


WHO_JS = "async()=>{const c=new AbortController();const t=setTimeout(()=>c.abort(),20000);try{const r=await fetch('/api/account',{signal:c.signal});if(r.status!==200)return [r.status,''];const j=await r.json();return [200,String(j.email_address||j.email||'')]}catch(e){return [0,'']}finally{clearTimeout(t)}}"


def _wrong_account(pg, label: str) -> str:
    """로그인된 claude.ai 계정이 그 라벨 계정이 아니면 이유 문장, 맞으면 빈 문자열."""
    want = _expected_email(label)
    if not want:
        return "accounts.json 에 이 계정 메일이 없어 맞는 계정인지 확인할 수 없습니다"
    st, got = pg.evaluate(WHO_JS)
    if st != 200 or not got:
        return f"로그인된 계정을 확인하지 못했습니다(응답 {st})"
    if got.strip().lower() != want:
        return f"이 계정 전용 크롬에 다른 계정({got})이 로그인돼 있습니다"
    return ""


def _is_mismatch(why: str) -> bool:
    """다른 계정이 로그인돼 있다고 확인된 경우만 True. 확인 자체를 못 한 경우(시한 초과 등)는 False 라서
    지난 정상 기록이 남는다(코덱스 검수 2026-12-19). 어느 쪽이든 ok 가 False 라 초기화권은 쓰지 않는다."""
    return "다른 계정" in (why or "")


def _kill_tree(proc) -> None:
    try:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        pass
    try:
        proc.wait(10)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _grant(g: dict) -> dict:
    lab = str(g.get("label") or "")
    clears = list(g.get("clears") or [])
    # 주간 전체를 돌려주는지는 clears 가 아니라 gives_back_weekly 가 정한다(2026-11-25 D 실측: Fable 권 clears 에는 Fable 칸만 있지만 쓰니 주간 전체도 8%로 돌아옴)
    back = bool(g.get("gives_back_weekly"))
    if "fable" in lab.lower():
        kind = "주간 전체 + Fable 초기화" if back else "Fable 한도 초기화"
    elif "seven_day" in clears:
        kind = "주간 한도 초기화"
    else:
        kind = "한도 초기화"
    return {
        "id": str(g.get("id") or ""), "kind": kind, "label": lab,
        "left": int(g.get("resets_left") or 0), "total": int(g.get("resets_total") or 0),
        "endsAt": g.get("ends_at") or "", "startsAt": g.get("starts_at") or "",
        "usableNow": bool(g.get("usable_now")), "paused": bool(g.get("paused")),
        "why": g.get("unavailable_reason") or "", "clears": clears, "givesBackWeekly": back,
    }


def _limits(u: dict) -> dict:
    """주간 전체·Fable 사용률과 풀리는 시각. limits 칸(weekly_all·weekly_scoped Fable)을 쓰고 없으면 seven_day."""
    out = {}
    for l in u.get("limits") or []:
        if not isinstance(l, dict):
            continue
        name = (((l.get("scope") or {}).get("model") or {}).get("display_name") or "")
        if l.get("kind") == "weekly_all":
            out["weekly"] = {"pct": l.get("percent"), "resetsAt": l.get("resets_at") or ""}
        elif l.get("kind") == "weekly_scoped" and "fable" in str(name).lower():
            out["fable"] = {"pct": l.get("percent"), "resetsAt": l.get("resets_at") or ""}
    sd = u.get("seven_day") or {}
    if "weekly" not in out and sd:
        out["weekly"] = {"pct": sd.get("utilization"), "resetsAt": sd.get("resets_at") or ""}
    return out


CLAIMED_ORG: dict = {}   # 이번 실행에서 초기화권을 쓴 조직(라벨 → 조직 번호). 다시 읽을 때 같은 조직을 고른다


def _pick_org(chat: list, prefer: str | None = None) -> dict:
    """구독 조직 고르기. prefer(초기화권을 쓴 조직)가 목록에 있으면 그것, 다음은 유료 플랜이 붙은 조직, 없으면 첫 번째.
    무료 개인 조직이 유료 조직보다 앞에 오는 계정에서 '플랜 없음'으로 잘못 읽지 않게 한다(코덱스 검수 2026-12-19)."""
    for o in chat:
        if prefer and str(o.get("uuid") or "") == prefer:
            return o
    try:
        import sub_state
        for o in chat:
            if sub_state.is_paid(o):
                return o
    except Exception:
        pass
    return chat[0]


def _read_sub(pg, org: dict, label: str) -> dict | None:
    """그 계정의 구독 상세를 읽어 구독 상태 한 건으로 만든다(메일 확인을 통과한 뒤에만 불린다). 못 만들면 None.

    유료 플랜도 없고 구독 상태도 살아 있지 않을 때만 그 계정 토큰으로 짧게 불러 본다. 그 호출까지 거절돼야 '끝남'이다.
    """
    try:
        import sub_state
        # 15초 안에 안 오면 끊는다. 이 조회가 늘어지면 뒤의 사용량 조회·초기화권 뒤 막힘 풀기까지 멈춘다(코덱스 검수 2026-12-19)
        r = pg.evaluate("async u=>{const c=new AbortController();const t=setTimeout(()=>c.abort(),15000);try{const r=await fetch(u,{signal:c.signal});let j=null;try{j=await r.json()}catch(e){};return [r.status,j]}catch(e){return [0,null]}finally{clearTimeout(t)}}",
                        f"/api/organizations/{org['uuid']}/subscription_details")
        details = r[1] if r[0] == 200 and isinstance(r[1], dict) else None
        code = 0 if (r[0] == 200 and details is None) else r[0]   # 200 인데 본문이 객체가 아니면 읽힌 것으로 치지 않는다
        seen_at = time.time()   # 관측 시각은 구독 상세를 받은 때로 고정한다. 토큰 확인이 늦게 끝나도 더 새 관측으로 치지 않는다
        rec = sub_state.classify(org, details, now=seen_at, details_status=code)
        if sub_state.wants_probe(org, details, code):   # 플랜도 구독도 안 보일 때만 토큰으로 불러 본다
            rec = sub_state.classify(org, details, sub_state.probe(label), now=seen_at, details_status=code)
        return rec
    except Exception as exc:
        print(f"[reset_credits] {label}: 구독 상태를 못 읽음({type(exc).__name__})")
        return None


def _read_one(pg, label: str) -> dict:
    try:   # 메일 확인보다 먼저 이 라벨에 배정된 계정을 잡아 둔다. 저장할 때 달라져 있으면 적지 않는다(코덱스 검수 2026-12-19)
        import sub_state as _ss
        who0 = _ss._who(label)
    except Exception:
        who0 = None
    pg.goto("https://claude.ai/new", timeout=60000)
    for _ in range(25):
        t = pg.title() or ""
        if not any(c in t for c in CHALLENGE):
            break
        time.sleep(1.5)
    if "/login" in pg.url:
        return {"ok": False, "why": "이 계정 전용 크롬의 claude.ai 로그인이 풀렸습니다"}
    bad = _wrong_account(pg, label)
    if bad:
        return {"ok": False, "why": bad, "wrongAccount": _is_mismatch(bad)}
    orgs = pg.evaluate("async()=>{const c=new AbortController();const t=setTimeout(()=>c.abort(),20000);try{const r=await fetch('/api/organizations',{signal:c.signal});return [r.status, r.status===200? await r.json(): null]}catch(e){return [0,null]}finally{clearTimeout(t)}}")
    if orgs[0] != 200 or not isinstance(orgs[1], list):
        return {"ok": False, "why": f"claude.ai 조직 조회 실패(응답 {orgs[0]})"}
    chat = [o for o in orgs[1] if "chat" in (o.get("capabilities") or [])]
    if not chat:
        return {"ok": False, "why": "구독 조직을 못 찾았습니다"}
    want = CLAIMED_ORG.get(label)
    if want and not any(str(o.get("uuid") or "") == want for o in chat):
        return {"ok": False, "why": "초기화권을 쓴 조직을 다시 찾지 못해 막힘을 그대로 둡니다"}
    org = _pick_org(chat, want)
    sub = _read_sub(pg, org, label)   # 구독이 살아 있는지(순환에서 빼고 넣는 근거, sub_state.py)
    if isinstance(sub, dict):   # 읽자마자 적는다. 뒤의 사용량 조회가 실패하거나 멈춰도 구독 상태는 남는다(코덱스 검수 2026-12-19)
        try:
            import sub_state
            sub = sub_state.record(label, sub, who=who0)
        except Exception as exc:
            print(f"[reset_credits] {label}: 구독 상태를 못 적음({type(exc).__name__})")
    r = pg.evaluate("async u=>{const c=new AbortController();const t=setTimeout(()=>c.abort(),30000);try{const r=await fetch(u,{signal:c.signal});return [r.status, r.status===200? await r.json(): null]}catch(e){return [0,null]}finally{clearTimeout(t)}}",
                    f"/api/organizations/{org['uuid']}/usage?at_wall=1")
    if r[0] != 200 or not isinstance(r[1], dict):
        return {"ok": False, "why": f"사용량 조회 실패(응답 {r[0]})", "sub": sub}
    u = r[1]
    ce = u.get("cedar_ember") or {}
    jt = u.get("juniper_tide") or {}
    sd = u.get("seven_day") or {}
    grants = [_grant(g) for g in (ce.get("grants") or []) if isinstance(g, dict)]
    out = {
        "_org": str(org.get("uuid") or ""),   # 쓰기(_claim_one)에만 넘긴다. 파일에는 적지 않는다(read_label 이 뺀다)
        "ok": True, "tier": str(org.get("rate_limit_tier") or ""), "sub": sub,
        "weekly": sd.get("utilization"), "weeklyReset": sd.get("resets_at") or "",
        "grants": grants, "limits": _limits(u), "left": sum(g["left"] for g in grants), "nextGrantId": ce.get("next_grant_id") or "",
        "atLimit": bool(ce.get("at_limit")),
        "cooldownUntil": ce.get("cooldown_until") or "",
        "juniper": {"available": bool(jt.get("available")), "eligible": bool(jt.get("eligible")),
                    "nextAvailableAt": jt.get("next_available_at") or "", "perWeek": jt.get("resets_per_week")},
    }
    for g in grants:   # 화면이 "쓰기"를 회색으로 두고 이유를 미리 띄우게(2026-11-21). 쓰기 직전에 claim_blocker 를 다시 돌린다
        g["block"] = claim_blocker(out, g["id"])
        # "저절로 풀림" 막힘은 그 시각이 지나면 의미가 없다. 화면이 시각을 보고 잠금을 풀게 시각을 따로 적는다(2026-11-22 A: 11/21 20:59 막힘이 하루 넘게 남음)
        lim = (out.get("limits") or {}).get("weekly" if g["block"].startswith("주간") else "fable" if "fable" in str(g.get("label") or "").lower() else "weekly") or {}
        g["blockUntil"] = (lim.get("resetsAt") or "") if g["block"].endswith("저절로 풀림") else ""
        g["blockKind"] = "used" if "남았을 때부터" in g["block"] else ("soon" if g["blockUntil"] else ("other" if g["block"] else ""))   # 화면이 문구가 아니라 이 값으로 가른다
    return out


CLAIM_JS = """async([org,body])=>{const r=await fetch('/api/organizations/'+org+'/reset_rate_limits',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});let j=null;try{j=await r.json()}catch(e){};return [r.status,j]}"""


def _org(pg):
    orgs = pg.evaluate("async()=>{const c=new AbortController();const t=setTimeout(()=>c.abort(),20000);try{const r=await fetch('/api/organizations',{signal:c.signal});return [r.status, r.status===200? await r.json(): null]}catch(e){return [0,null]}finally{clearTimeout(t)}}")
    if orgs[0] != 200 or not isinstance(orgs[1], list):
        return None
    chat = [o for o in orgs[1] if "chat" in (o.get("capabilities") or [])]
    return _pick_org(chat)["uuid"] if chat else None   # 읽을 때(_read_one)와 같은 조직에 쓴다


def _claim_one(pg, label: str, grant_id: str) -> dict:
    import re
    import uuid
    if not re.fullmatch(r"[a-z0-9_-]{1,40}", grant_id or ""):
        return {"ok": False, "why": "초기화권 번호가 올바르지 않습니다"}
    pre = _read_one(pg, label)   # 로그인·보안 확인 통과 + 맞는 계정인지 확인
    if not pre.get("ok"):
        return {"ok": False, "why": pre.get("why") or "읽기 실패", "wrongAccount": bool(pre.get("wrongAccount"))}
    bad = _wrong_account(pg, label)   # 쓰기 직전 한 번 더
    if bad:
        return {"ok": False, "why": bad, "wrongAccount": _is_mismatch(bad)}
    stop = claim_blocker(pre, grant_id)
    if stop:
        return {"ok": False, "why": "쓰지 않았습니다. " + stop, "blocked": True}
    org = pre.get("_org") or _org(pg)   # 방금 초기화권을 확인한 그 조직에 쓴다(목록을 다시 받아 고르면 순서가 바뀔 수 있다)
    if not org:
        return {"ok": False, "why": "claude.ai 조직을 못 찾았습니다"}
    CLAIMED_ORG[label] = org   # 쓴 뒤 다시 읽을 때도 이 조직의 사용량으로 막힘을 푼다
    st, j = pg.evaluate(CLAIM_JS, [org, {"program": "cedar_ember", "grant_id": grant_id, "request_id": uuid.uuid4().hex}])
    j = j if isinstance(j, dict) else {}
    res = str(j.get("result") or "")
    return {"ok": st == 200 and res == "reset", "status": st, "result": res, "reason": j.get("reason") or "",
            "resetsLeft": j.get("resets_left"), "cleared": j.get("cleared") or [], "weeklyResetsAt": j.get("weekly_resets_at") or ""}


MIN_USED_PCT = 90      # 이만큼 안 썼으면 쓰지 않는다(덜 쓴 계정에 초기화권을 버리는 것 막기)
MIN_HOURS_LEFT = 12    # 한도가 이 시간 안에 저절로 풀리면 쓰지 않는다(2026-11-21 사장님 "A는 오늘 21시에 초기화인데")


def claim_blocker(pre: dict, grant_id: str, now: float | None = None) -> str:
    """초기화권을 쓰면 안 되는 이유(카드에 그대로 뜨는 짧은 꼴). 쓸 수 있으면 빈 문자열. 확인할 값이 없으면 쓰지 않는다(모르면 멈춤)."""
    from datetime import datetime, timezone
    g = next((x for x in pre.get("grants") or [] if x.get("id") == grant_id), None)
    if not g:
        return "이 계정에 없는 초기화권"
    if g.get("left", 0) <= 0:
        return "이미 씀"
    if not g.get("usableNow"):
        return "기한이 먼저 끝나는 초기화권부터" if pre.get("nextGrantId") and pre.get("nextGrantId") != grant_id else "claude.ai 가 아직 못 쓴다고 함"
    fable = "fable" in str(g.get("label") or "").lower()
    lims = pre.get("limits") or {}
    checks = [("fable", "Fable 한도")] if fable else [("weekly", "주간 한도")]
    if fable and g.get("givesBackWeekly"):   # 주간 전체도 돌려주는 Fable 권: 둘 중 하나라도 거의 찼으면 쓴다(2026-11-25 사장님 "그렇게해")
        checks.append(("weekly", "주간 한도"))
    reasons = [_limit_reason(lims.get(k), name, now) for k, name in checks]
    if any(r == "" for r in reasons):
        return ""
    known = [r for r in reasons if not r.endswith("확인 안 됨")]
    return known[0] if known else reasons[0]


def _limit_reason(lim, name: str, now: float | None) -> str:
    """한도 하나를 보고 초기화권을 쓰면 안 되는 이유. 써도 되면 빈 문자열."""
    from datetime import datetime
    if not lim or lim.get("pct") is None or not lim.get("resetsAt"):
        return name + " 사용량 확인 안 됨"
    pct = float(lim["pct"])
    try:
        at = datetime.fromisoformat(str(lim["resetsAt"]).replace("Z", "+00:00"))
    except Exception:
        return name + " 풀리는 시각 확인 안 됨"
    hours = (at.timestamp() - (now if now is not None else time.time())) / 3600
    when = at.astimezone().strftime("%m/%d %H:%M")
    if hours < MIN_HOURS_LEFT:
        return f"{name}가 {when}에 저절로 풀림"
    if pct < MIN_USED_PCT:
        return f"{name} {100 - pct:.0f}% 남음 · {100 - MIN_USED_PCT}% 남았을 때부터 씀"   # 카드 막대와 같은 기준(남은 양)으로(2026-11-23 사장님 "90% 미만부터 씀 이어야되는거아님?")
    return ""


def with_page(label: str, fn):
    from playwright.sync_api import sync_playwright

    own = None
    prof = CHROME_DIR / label
    port = _running_port(prof)   # 이 프로필이 이미 떠 있으면 그 창(번호가 아니라 프로필로 찾는다)
    if port is None:
        if not (prof / "Default").is_dir():
            return {"ok": False, "why": "이 계정 전용 크롬 프로필이 없습니다"}
        busy = _free_profile(prof)   # 원격 조작 번호 없이 남은 창이 프로필을 쥐고 있으면 새 크롬이 바로 꺼진다
        if busy:
            return {"ok": False, "why": busy}
        port = _free_port()
        if port is None:
            return {"ok": False, "why": "수집용 크롬 번호가 다 차 있습니다"}
        own = subprocess.Popen(
            [chrome_bin(), f"--remote-debugging-port={port}", f"--user-data-dir={prof}",
             "--no-first-run", "--no-default-browser-check", "--disable-blink-features=AutomationControlled",
             "--start-minimized", "--window-position=-32000,-32000", "--window-size=800,600", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(40):
            if _alive(port):
                break
            time.sleep(0.5)
        if not _alive(port):
            _kill_tree(own)
            return {"ok": False, "why": "이 계정 전용 크롬이 뜨지 않았습니다"}
    try:
        with sync_playwright() as pw:
            b = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
            ctx = b.contexts[0] if b.contexts else b.new_context()
            pg = ctx.new_page()
            try:
                return fn(pg)
            finally:
                try:
                    pg.close()
                except Exception:
                    pass
    except Exception as e:
        return {"ok": False, "why": f"크롬 연결 실패({type(e).__name__})"}
    finally:
        if own:
            _kill_tree(own)


def read_label(label: str) -> dict:
    r = with_page(label, lambda pg: _read_one(pg, label))
    if isinstance(r, dict):
        r.pop("_org", None)   # 조직 번호는 파일에 적지 않는다
    return r


def _iso_epoch(text) -> float | None:
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


CLAIM_LOCK_WAIT = 120   # 초기화권을 쓴 뒤 다른 읽기 실행이 끝나기를 기다리는 상한(초)
CLAIM_LOCK_STEP = 3
CLAIM_WAIT = BASE / "reset_credits.claimwait"   # 초기화권을 쓴 실행이 다른 읽기가 끝나기를 기다리는 동안 두는 표시


def unblock_after_claim(label: str, limits: dict | None) -> dict:
    """초기화권을 쓴 계정의 순환기 막힘 기록 중 **방금 다시 읽은 사용량으로 열린 것만** 지운다.

    돌려주는 값: {"account": 계정 막힘을 풀었나, "buckets": [푼 모델 칸], "still": 병합 뒤에도 남은 막힘 설명}.
    2026-12-17 실사고: C 에 초기화권을 써서 주간 48%·Fable 0% 가 됐는데 순환기에는 '12/18 08:00 까지 막힘' 이
    남아, 초기화가 가장 이른 계정인데도 하루 반 동안 안 쓰였다. 막힘 해제 시각은 막던 순간의 초기화 시각이라
    초기화권으로 한도가 돌아와도 저절로 안 바뀐다.
    통째로 지우지 않는다(코덱스 검수 2026-12-17): Fable 만 돌려주는 초기화권이 다른 칸 막힘이나
    조직 차단(403) 막힘까지 지우면 못 쓰는 계정으로 요청이 간다. 판단은 주기 작업과 같은 함수
    (claude_pool._revive_account_blocks, _open_scoped_seen)에 맡긴다. `limits` 는 read_label 의 limits.
    사용량을 못 읽었으면 아무것도 안 지운다. 그때는 주기 작업 sweep_stale_blocks 가 30분 안에 다시 본다.
    다른 기기와 같이 보는 기록을 못 지웠으면 병합 때 막힘이 되살아난다. 그래서 저장 뒤에 다시 병합해 보고
    남은 것을 still 에 적는다(지웠다고만 하지 않는다).
    """
    out = {"account": False, "buckets": [], "still": ""}
    wk = ((limits or {}).get("weekly") or {})
    fb0 = ((limits or {}).get("fable") or {})
    if wk.get("pct") is None and fb0.get("pct") is None:
        out["still"] = "사용량을 못 읽어 막힘 기록을 그대로 둠"
        return out
    try:
        import pool_state as st
        import claude_pool
        import usage_check
        # 주간 값을 못 읽었으면 None 으로 둔다. 그러면 계정 막힘은 그대로 두고 읽힌 칸(Fable)만 푼다
        usage = {"weekly_pct": None if wk.get("pct") is None else float(wk["pct"]), "session_pct": None,
                 "weekly_reset": _iso_epoch(wk.get("resetsAt")), "session_reset": None, "scoped": {}}
        fb = ((limits or {}).get("fable") or {})
        if fb.get("pct") is not None:
            usage["scoped"]["Fable"] = {"pct": float(fb["pct"]), "reset": _iso_epoch(fb.get("resetsAt"))}
        real = claude_pool.usage_check
        claude_pool.usage_check = real or usage_check
        try:
            with st.with_lock():
                s = st.prune_blocked(st.load_state())
                was = dict(s.get("weekly_reset") or {})   # 초기화권이 주간 초기화 시각을 옮겼을 때를 위해
                names = set(st.scoped_blocked_buckets(s, label))   # 계정 막힘을 풀 때 칸도 같이 풀리므로 먼저 적어 둔다
                freed = claude_pool._revive_account_blocks(s, {label: usage}, probe=False, weekly_was=was)
                out["account"] = label in freed
                claude_pool._open_scoped_seen(s, label, usage)
                out["buckets"] = sorted(names - set(st.scoped_blocked_buckets(s, label)))
                if out["account"] or out["buckets"]:
                    st._push_history(s, label, "unblocked", "초기화권 사용, 다시 읽은 사용량으로 열린 막힘을 지움")
                st.save_state(s)
        finally:
            claude_pool.usage_check = real
        s2 = st.prune_blocked(st.load_state())   # 같이 보는 기록과 다시 병합해 본다
        left = []
        if out["account"] and st.is_blocked(s2, label):
            left.append("계정 막힘")
            out["account"] = False
        back = [n for n in out["buckets"] if st.is_scoped_blocked(s2, label, n)]
        if back:
            left.append("칸 막힘 " + ", ".join(back))
            out["buckets"] = [n for n in out["buckets"] if n not in back]
        if left:
            out["still"] = "다른 기기와 같이 보는 기록을 못 지워 되살아남: " + ", ".join(left)
    except Exception as e:
        out["still"] = f"막힘 기록을 못 지움({type(e).__name__})"
    if out["still"]:
        print(f"[reset_credits] {label}: {out['still']}")
    return out


_OS_LOCK = {"fh": None}


def _take_lock() -> bool:
    """조회를 한 실행만 하게 잡는다. 잡았으면 True.

    운영체제 잠금(대기 파일 옆 .oslock)을 조회가 끝날 때까지 쥔다. 프로세스가 죽으면 저절로 풀리므로
    '오래된 대기 파일 치우기'를 두 실행이 동시에 하다 서로의 것을 지우는 일이 없다(코덱스 검수 2026-12-19).
    대기 파일(LOCK)은 초기화권을 쓴 실행이 '누가 읽는 중인지' 보는 표시로 계속 쓴다. 운영체제 잠금을 쥔 뒤에만 쓰고 지운다.
    15분 안에 찍힌 대기 파일이 남아 있으면(옛 판 실행 등) 이번에는 읽지 않는다.
    """
    import pool_state
    try:
        fh = open(LOCK.with_suffix(".oslock"), "a+b")
    except OSError:
        return False
    try:
        fh.seek(0)
        if os.name == "nt":
            fh.write(b"0"); fh.flush(); fh.seek(0)
            pool_state._lock_windows(fh, 0)
        else:
            pool_state._lock_posix(fh, 0)
    except Exception:   # 다른 실행이 쥐고 있다
        fh.close()
        return False
    _OS_LOCK["fh"] = fh
    try:
        if LOCK.exists() and time.time() - LOCK.stat().st_mtime < 900:
            _release_lock(keep_marker=True)
            return False
        LOCK.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        _release_lock(keep_marker=True)
        return False
    return True


def _release_lock(keep_marker: bool = False) -> None:
    """잡은 실행만 부른다. 대기 파일을 지우고 운영체제 잠금을 푼다."""
    import pool_state
    fh, _OS_LOCK["fh"] = _OS_LOCK["fh"], None
    if fh is None:
        return
    if not keep_marker:
        try:
            LOCK.unlink()
        except OSError:
            pass
    try:
        if os.name == "nt":
            pool_state._unlock_windows(fh)
    finally:
        fh.close()


def _drop_claim_wait() -> None:
    try:
        CLAIM_WAIT.unlink()
    except OSError:
        pass


def _claim_waiting() -> bool:
    """초기화권을 쓴 실행이 지금 기다리는 중인가(표시가 5분 안에 찍힌 것만 믿는다)."""
    try:
        return time.time() - CLAIM_WAIT.stat().st_mtime < 300
    except OSError:
        return False


def main(argv: list[str]) -> int:
    claimed = None   # 이번에 초기화권을 실제로 쓴 계정. 다시 읽은 사용량으로 순환기 막힘을 푼다
    held = False
    if argv[:1] == ["--claim"]:
        if len(argv) != 3 or argv[1] not in labels():
            print(json.dumps({"ok": False, "why": "사용: --claim <라벨> <초기화권 번호>"}, ensure_ascii=False)); return 2
        # 크롬을 열기 전에 조회 잠금부터 잡는다. 예약 조회가 같은 크롬을 쓰다 닫으면 쓰는 도중에 끊긴다(코덱스 검수 2026-12-19).
        # 기다리는 동안 표시를 남겨 도는 읽기가 남은 계정을 미루게 한다. 끝내 못 잡으면 초기화권을 쓰지 않는다
        waited = 0
        while not _take_lock():
            if waited >= CLAIM_LOCK_WAIT:
                _drop_claim_wait()
                print("CLAIM " + json.dumps({"ok": False, "busy": True, "why": "다른 조회가 도는 중이라 초기화권을 쓰지 않았습니다. 잠시 뒤 다시 눌러 주세요"}, ensure_ascii=False), flush=True)
                return 0
            if not waited:
                try:
                    CLAIM_WAIT.write_text(str(os.getpid()), encoding="utf-8")
                except OSError:
                    pass
            time.sleep(CLAIM_LOCK_STEP); waited += CLAIM_LOCK_STEP
        _drop_claim_wait()
        held = True
        try:
            r = with_page(argv[1], lambda pg: _claim_one(pg, argv[1], argv[2]))
        except Exception:
            _release_lock()
            raise
        print("CLAIM " + json.dumps(r, ensure_ascii=False), flush=True)
        claimed = argv[1] if isinstance(r, dict) and r.get("ok") else None
        argv = [argv[1]]   # 그 계정만 다시 읽어 파일에 반영
    if not held and not _take_lock():   # 못 잡았으면 읽지 않는다(잡은 실행만 아래 finally 에서 지운다)
        print("[reset_credits] 이미 도는 중"); return 0
    try:
        try:
            data = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            data = {"accounts": {}}
        targets = argv or labels()
        for lab in targets:
            if lab not in labels():
                continue
            if not claimed and _claim_waiting():
                print("[reset_credits] 초기화권을 쓴 실행이 기다리고 있어 남은 계정은 다음에 읽습니다"); break
            r = read_label(lab)
            r["at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            if lab == claimed:
                ub = unblock_after_claim(lab, r.get("limits") if r.get("ok") else None)
                print("UNBLOCK " + json.dumps(ub, ensure_ascii=False), flush=True)
            prev = data["accounts"].get(lab) or {}
            if not r.get("ok") and prev.get("ok") and not r.get("wrongAccount"):   # 실패면 지난 값은 남기고 이유만 붙인다
                prev = dict(prev, why=r.get("why", ""), failAt=r["at"])
                r = prev
            data["accounts"][lab] = r
            print(f"[reset_credits] {lab}: " + (f"초기화권 {r.get('left')}개" if r.get("ok") and not r.get("why") else r.get("why", "")))
        data["at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        tmp = OUT.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, OUT)
        return 0
    finally:
        _release_lock()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
