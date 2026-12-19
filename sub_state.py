"""
== 운영 맥락 ==
용도: Claude 계정마다 "구독이 살아 있는가"를 claude.ai 에서 실제로 읽은 값으로 기록하고,
      구독이 끝난 계정을 순환에서 자동으로 뺀다. 다시 구독하면 다음 읽기에서 자동으로 돌아온다.
왜 있나: 2026-12-14 에 E 해지를 누르고 accounts.json 에 날짜(retire_at)를 손으로 적었는데,
      2026-12-19 에 해지를 되돌리고 플랜만 내리기로 바꾸자 그 날짜가 남아 멀쩡한 계정이 12/26 에
      빠질 뻔했다(사장님 "로직은 구독 끊으면 적용되게 바꾸셈"). 날짜를 손으로 적지 않고 실제 상태를 읽는다.
판정(classify):
      active  유료 플랜이 붙어 있거나 구독 상태가 살아 있음
      ending  해지를 눌러 둠(plan_ending_at 있음). 그 시각까지는 쓰고, 지나면 뺀다
      ended   claude.ai 에 유료 플랜이 없고 + 구독 상세가 끝났다는 뜻이 분명한 상태 이름(ENDED_STATUS)을 줌. 404 는 근거로 쓰지 않는다.
              그 계정 토큰 호출이 되면(200) 끝남으로 보지 않는다. 토큰 거절은 근거로 쓰지 않는다(만료·권한 부족도 같은 응답)
              플랜도 안 보이고 토큰도 거절되는데 계정 화면이 끝났다고 말해 주지 않으면 빼지 않고 하루 한 번 AI 오피스로 알린다
      unknown 그 밖(구독 상세를 못 읽음, 신호가 엇갈림). 빼지 않고, 지난 기록도 덮지 않고, 공유 칠판에도 올리지 않는다
      플랜 내리기(scheduled_downgrade)는 구독이 이어지는 것이라 빼지 않고 등급·날짜만 적는다.
실행 시점: reset_credits.py 가 계정 전용 크롬으로 claude.ai 를 읽을 때마다 같이 적는다(AI 오피스가 한도 탭을 볼 때 1시간에 한 번).
      창 지키기(claude_pool --tend, 3분)와 usage_alert 가 sync() 를 부른다. sync 는 30분에 한 번만 일한다:
      (1) 공유 칠판(Supabase rotator_meta 의 sub:<라벨>)에서 다른 머신이 읽은 값을 받아 오고
      (2) 계정 전용 크롬이 있는 머신(본체)이면 기록이 6시간 넘게 묵었거나 해지 시각이 가까울 때 reset_credits.py 를 배경으로 돌린다.
입력: reset_credits.py 가 넘기는 조직 정보·구독 상세, creds/<라벨>.json(토큰 호출 확인용, 값은 출력하지 않는다)
출력: sub_state.json {labels:{라벨:{state, ends_at, tier, down_to, down_at, next_charge_at, at, host}}, synced_at}
      pool_state.is_retired 와 AI 오피스 src/aiquota.js(subEndedOf)가 이 파일을 같은 기준으로 읽는다.
외부 의존: shared_state(Supabase), cred_refresh.header_usage(출력 1토큰 호출), notify(AI 오피스 알림)
의도적 미구현: 지피티(codex) 계정 구독 판정. 이 파일은 클로드 계정만 다룬다(pool_state 가 NAMESPACE 로 가른다).
      손으로 적는 retired·retire_at 은 그대로 남겨 두었다(읽기가 안 되는 상황에서 사람이 빼는 길).
안전장치: 기록된 계정이 둘 이상인데 전부 끝난 것으로 나오면 claude.ai 응답 꼴이 바뀐 것으로 보고 아무도 빼지 않는다.
마지막 점검: 2026-12-19
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pool_state

BASE = Path(__file__).resolve().parent
FILE = BASE / "sub_state.json"

LIVE_STATUS = ("active", "trialing", "past_due")   # 구독이 살아 있는 상태 이름
ENDED_STATUS = ("canceled", "cancelled", "expired", "ended", "inactive", "unpaid", "incomplete_expired")   # 구독이 끝났다는 뜻이 분명한 상태 이름
SYNC_GAP = 30 * 60          # sync 가 실제로 일하는 간격
REREAD_AGE = 6 * 3600       # 기록이 이보다 묵으면 다시 읽는다
ALIVE_FRESH = 3 * 86400    # '구독 중' 기록이 이보다 묵으면 손으로 적은 retire_at 을 누르지 못한다
NEAR_END = 6 * 3600         # 해지 시각 앞뒤 이 시간 안에는 30분마다 다시 읽는다
SHARED_PREFIX = "sub:"


def _epoch(text) -> float | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError, OverflowError):
        return None


def is_paid(org) -> bool:
    """그 조직에 유료 플랜이 붙어 있는가(capabilities 의 claude_max 등, 또는 등급 이름)."""
    if not isinstance(org, dict):
        return False
    caps = [str(c) for c in (org.get("capabilities") or [])]
    return any(c.startswith("claude_") for c in caps) or bool(re.search(r"max|pro|team|enterprise", str(org.get("rate_limit_tier") or "")))


def classify(org: dict | None, details: dict | None, probe_status: int | None = None,
             now: float | None = None, details_status: int | None = 200) -> dict:
    """claude.ai 조직 정보·구독 상세·토큰 호출 결과로 구독 상태 한 건을 만든다.

    org: /api/organizations 의 구독 조직(없으면 None), details: subscription_details(못 읽었으면 None),
    probe_status: 그 계정 토큰으로 짧게 불러 본 응답 번호(안 불러 봤으면 None).
    details_status: 구독 상세 조회의 응답 번호. 200(읽힘)이나 404(구독 없음)일 때만 '끝남'을 인정한다.
    조회가 잠깐 실패(5xx·429·403)한 것과 토큰 만료가 겹쳤을 때 멀쩡한 계정을 끝난 것으로 적지 않는다(코덱스 검수 2026-12-19).
    """
    org = org if isinstance(org, dict) else {}
    details = details if isinstance(details, dict) else {}
    tier = str(org.get("rate_limit_tier") or "")
    paid = is_paid(org)
    status = str(details.get("status") or "").lower()
    live = status in LIVE_STATUS
    ends_at = _epoch(details.get("plan_ending_at"))
    down = details.get("scheduled_downgrade") if isinstance(details.get("scheduled_downgrade"), dict) else {}
    read = details_status == 200 and bool(details)   # 구독 상세가 실제로 읽혔다
    # 끝났다는 근거는 계정 화면이 주는 것만 쓴다: 구독 상세가 살아 있지 않은 상태 이름을 주거나(예: canceled), 구독이 없다고(404) 답함.
    # 토큰 호출 거절(401·403)은 근거로 쓰지 않는다. 토큰이 만료됐거나 그 모델 권한이 없어도 같은 응답이 온다(코덱스 검수 2026-12-19).
    # 반대로 토큰 호출이 되면(200) 계정이 살아 있는 것이므로 끝남으로 보지 않는다.
    # 상태 이름은 끝났다는 뜻이 분명한 것만 인정한다. 처음 보는 이름은 모름으로 둔다(새 상태값이 생겨도 멀쩡한 계정을 빼지 않게)
    # '구독 없음(404)'은 조회 주소가 없어져도 같은 답이 오므로 토큰 거절(401·403)이 겹칠 때만 끝남으로 친다.
    # 이 판정 단계에서 걸러 두므로 ended_labels 는 확인된 끝남을 그대로 뺀다(전부 끝나도 되살리지 않는다)
    # '구독 없음(404)'은 근거로 쓰지 않는다. 조회 주소가 바뀌어도 같은 답이 오고, 토큰 거절은 만료·권한 부족으로도 온다
    # (코덱스 검수 2026-12-19). 그 경우는 아래 suspect 로 빼지 않고 사람에게 확인을 부탁한다
    said_ended = read and status in ENDED_STATUS
    suspect = False
    if read and (paid or live):
        state = "ending" if ends_at else "active"
    elif org and not paid and not live and said_ended and probe_status != 200:
        state = "ended"
    else:
        # 플랜도 안 보이고 토큰도 거절되는데 계정 화면이 끝났다고 말해 주지 않은 경우. 빼지는 않고 사람에게 알린다
        suspect = bool(org) and not paid and not live and probe_status in (401, 403)
        # 구독 상세를 못 읽었으면 유료 플랜이 보여도 모름으로 둔다. 구독 중으로 적으면 이미 읽어 둔
        # 해지 예약 시각이 지워지고 그 시각 앞뒤의 다시 읽기도 건너뛴다(코덱스 검수 2026-12-19)
        state = "unknown"
    return {
        "state": state, "suspect": suspect, "ends_at": ends_at, "tier": tier,
        "down_to": str(down.get("plan_type") or ""), "down_at": _epoch(down.get("date")),
        "next_charge_at": _epoch(details.get("next_charge_at")),
        "at": round(time.time() if now is None else now),
    }


def wants_probe(org, details, details_status) -> bool:
    """토큰으로 불러 볼 차례인가. 조직은 읽혔고 유료 플랜도 살아 있는 구독도 안 보이는데, 구독 상세가 읽혔거나(200) 구독이 없다고(404) 할 때만."""
    if not isinstance(org, dict) or not org or details_status not in (200, 404):
        return False
    if details_status == 200 and not (isinstance(details, dict) and details):
        return False
    # 끝남 후보(플랜 없음 + 살아 있는 구독 없음)일 때 불러 본다. 호출이 되면(200) 끝남 판정을 물린다
    return not is_paid(org) and str((details or {}).get("status") or "").lower() not in LIVE_STATUS


def probe(label: str) -> int | None:
    """그 계정 저장본의 토큰으로 출력 1토큰 호출을 해 응답 번호만 돌려준다. 못 불렀으면 None."""
    try:
        d = json.loads((BASE / "creds" / f"{label}.json").read_text(encoding="utf-8"))
        tok = ((d.get("claudeAiOauth") or {}).get("accessToken")) or ""
        if not tok:
            return None
        import cred_refresh
        st, _ = cred_refresh.header_usage(tok, timeout=30)
        return st or None
    except Exception:
        return None


_cache = {"mtime": None, "data": None}


def load() -> dict:
    """sub_state.json. 고르는 길에서 자주 불리므로 파일이 안 바뀌었으면 읽은 값을 다시 쓴다."""
    try:
        mt = FILE.stat().st_mtime
    except OSError:
        return {"labels": {}}
    if _cache["mtime"] == mt and _cache["data"] is not None:
        return _cache["data"]
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"labels": {}}
    if not isinstance(data, dict) or not isinstance(data.get("labels"), dict):
        data = {"labels": {}}
    _cache.update(mtime=mt, data=data)
    return data


def _save(data: dict) -> None:
    tmp = FILE.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    # 윈도우는 다른 프로세스가 이 파일을 읽는 순간(계정 고르는 쪽은 잠금 없이 읽는다)이나 백신이 훑는 순간 바꿔치기를 거절한다. 잠깐 기다렸다 다시 한다
    for i in range(40):
        try:
            os.replace(tmp, FILE)
            break
        except PermissionError:
            if i == 39:
                try:
                    tmp.unlink()
                except OSError:
                    pass
                raise
            time.sleep(0.05)
    _cache.update(mtime=None, data=None)


def _log(msg: str) -> None:
    try:
        with open(BASE / "rotator.log", "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S") + " 구독 상태: " + msg + "\n")
    except OSError:
        pass


@contextmanager
def _locked(timeout: float = 20):
    """기록 파일을 고치는 구간을 프로세스끼리 줄 세운다. 창 지키기(3분)·초기화권 조회·AI 오피스가 같이 쓴다.

    잠금 없이 전체를 읽고 바꿔 쓰면 한쪽이 방금 적은 '다시 구독함'이 지워져 그 계정이 계속 빠진다(코덱스 검수 2026-12-19).
    """
    fh = open(FILE.with_suffix(".lock"), "a+b")
    try:
        fh.seek(0)
        if os.name == "nt":
            fh.write(b"0"); fh.flush(); fh.seek(0)
            pool_state._lock_windows(fh, timeout)
        else:
            pool_state._lock_posix(fh, timeout)
        yield
    finally:
        if os.name == "nt":
            pool_state._unlock_windows(fh)
        fh.close()


def _fresh() -> dict:
    """잠금 안에서 쓴다. 읽어 둔 값이 아니라 파일을 다시 읽은 사본."""
    _cache.update(mtime=None, data=None)
    return json.loads(json.dumps(load()))


def _gone(rec: dict, now: float) -> bool:
    if not isinstance(rec, dict):
        return False
    if rec.get("state") == "ended":
        return True
    try:
        return rec.get("state") == "ending" and bool(rec.get("ends_at")) and now >= float(rec["ends_at"])
    except (TypeError, ValueError):
        return False


def _who(label: str) -> str:
    """그 라벨에 지금 배정된 계정의 지문(accounts.json 메일의 해시 앞 12자). 메일이 없으면 빈 값."""
    try:
        import hashlib
        for a in json.loads((FILE.parent / "accounts.json").read_text(encoding="utf-8-sig")):
            if isinstance(a, dict) and str(a.get("label") or "").strip() == str(label):
                mail = str(a.get("email") or "").strip().lower()
                return hashlib.sha256(mail.encode()).hexdigest()[:12] if mail else ""
    except Exception:
        pass
    return ""


def _same_account(label: str, rec: dict) -> bool:
    """이 기록이 지금 그 라벨에 배정된 계정의 것인가. 라벨을 다른 계정에 다시 배정했을 때 옛 계정의 '끝남'으로
    새 계정을 빼지 않는다(코덱스 검수 2026-12-19). 양쪽 지문이 같을 때만 같은 계정이다. 한쪽에만 있으면 다른 계정으로 본다
    (메일을 안 적은 머신이 같은 라벨의 다른 계정 기록을 받아 쓰지 않게). 둘 다 없으면(메일 없이 쓰는 설치) 라벨로 본다."""
    return _who(label) == str((rec or {}).get("who") or "")


def _known() -> list[str]:
    """등록된 클로드 계정 라벨(accounts.json). 못 읽으면 빈 목록."""
    try:
        data = json.loads((FILE.parent / "accounts.json").read_text(encoding="utf-8-sig"))
        return [str(a["label"]).strip() for a in data if isinstance(a, dict) and str(a.get("label") or "").strip()]
    except Exception:
        return []


def ended_labels(now: float | None = None, data: dict | None = None, known: list[str] | None = None) -> list[str]:
    """구독이 끝나 순환에서 뺄 라벨.

    확인된 끝남은 그대로 뺀다. 예전에는 '전부 끝났다고 나오면 아무도 빼지 않는' 안전장치를 여기 두었는데, 마지막 계정이
    끝나는 순간 먼저 끝난 계정까지 되살아났다(코덱스 검수 2026-12-19). 잘못 읽을 위험은 판정(classify)에서 거른다:
    끝났다는 뜻이 분명한 상태 이름, 또는 구독 없음(404)과 토큰 거절이 겹칠 때만 끝남이다. known 은 예전 호출과 맞추려고 남겼다.
    """
    now = time.time() if now is None else now
    labels = (data if data is not None else load()).get("labels") or {}
    return [k for k, v in labels.items() if _gone(v, now) and _same_account(k, v)]


def alive(label: str, now: float | None = None) -> bool:
    """구독이 살아 있다고 확인된 계정인가(기록이 있고 지금 빠질 상태가 아님). 기록이 없으면 False."""
    rec = (load().get("labels") or {}).get(str(label))
    now = time.time() if now is None else now
    if not isinstance(rec, dict) or rec.get("state") not in ("active", "ending") or _gone(rec, now) or not _same_account(label, rec):
        return False
    try:   # 오래된 '구독 중' 기록으로 손으로 적은 날짜를 끝없이 누르지 않는다. 다시 읽기가 며칠째 실패하면 날짜가 다시 듣는다
        return now - float(rec.get("at") or 0) < ALIVE_FRESH
    except (TypeError, ValueError):
        return False


def ended(label: str, now: float | None = None) -> bool:
    return str(label) in ended_labels(now)


def _plan_name(text: str) -> str:
    m = re.search(r"max_?(\d+)x", str(text or ""))
    if m:
        return f"Max {m.group(1)}배"
    return "Pro" if "pro" in str(text or "") else ""


def _notify(label: str, before: dict | None, rec: dict) -> None:
    """상태가 바뀌어 순환에서 빠지거나 돌아올 때만 한 번 알린다."""
    was, now_state = (before or {}).get("state"), rec.get("state")
    if was == now_state or not was:
        return
    if now_state == "ended":
        msg = f"클로드 계정 {label} 의 구독이 끝나 계정 순환에서 뺐습니다. 다시 구독하면 자동으로 돌아옵니다."
    elif was == "ended" and now_state in ("active", "ending"):
        msg = f"클로드 계정 {label} 의 구독이 다시 살아나 계정 순환에 넣었습니다."
    elif now_state == "ending":
        when = time.strftime("%m월 %d일 %H:%M", time.localtime(rec.get("ends_at") or 0))
        msg = f"클로드 계정 {label} 에 해지가 예약돼 있습니다. {when} 까지 쓰고 그 뒤로 계정 순환에서 뺍니다."
    else:
        return
    try:
        import notify
        notify.send(msg)
    except Exception:
        pass


def _tell_suspect(label: str) -> None:
    try:
        import notify
        notify.send(f"클로드 계정 {label} 이 구독이 끝난 것처럼 보이는데 확정하지 못해 계정 순환에 그대로 두었습니다. "
                    f"claude.ai 에서 그 계정의 구독을 확인해 주세요. 끝난 것이 맞으면 AI 오피스에서 \"{label} 계정 순환에서 빼줘\"라고 지시하면 됩니다.")
    except Exception as exc:
        _log(f"{label} 확인 요청 알림을 못 보냄({type(exc).__name__})")


def record(label: str, rec: dict, share: bool = True, who: str | None = None) -> dict:
    """한 계정의 구독 상태를 적는다. unknown 은 지난 기록을 덮지 않는다(못 읽은 것이지 바뀐 것이 아니다).

    who 는 조회를 시작할 때 읽어 둔 그 라벨의 계정 지문이다. 조회하는 사이 라벨에 다른 계정이 배정됐으면 적지 않는다."""
    with _locked():
        if who is not None and who != _who(label):
            _log(f"{label} 조회 중에 그 라벨의 계정이 바뀌어 구독 상태를 적지 않음")
            return rec
        data = _fresh()
        before = (data["labels"].get(label) or None)
        if rec.get("state") == "unknown" and before:
            if rec.get("suspect") and time.time() - float(before.get("suspect_told") or 0) > 86400:
                before = dict(before, suspect_told=round(time.time()))
                data["labels"][label] = before
                _save(data)
                _tell_suspect(label)
            return before
        if before and not _same_account(label, before):
            before = None   # 그 라벨에 다른 계정이 배정됐다. 옛 계정 기록은 버리고 새로 적는다
        if before and before.get("state") != "unknown" and float(before.get("at") or 0) > float(rec.get("at") or 0):
            return before   # 이미 더 새로 읽은 기록이 있다(늦게 끝난 옛 조회가 덮지 않게)
        rec = dict(rec, host=socket.gethostname()[:40], who=_who(label))
        data["labels"][label] = rec
        _save(data)
    _notify(label, before, rec)
    if share and rec.get("state") in ("active", "ending", "ended"):   # 모름은 이 머신에만 둔다(남의 확정 기록을 덮지 않게)
        try:
            import shared_state
            _share(shared_state, label, rec)
        except Exception as exc:
            _log(f"{label} 기록을 공유 칠판에 못 올림({type(exc).__name__})")
    return rec


def _share(shared_state, label: str, rec: dict) -> None:
    """공유 칠판에 올린다. 읽고 비교한 뒤 쓰지 않고, 비교를 데이터베이스가 하게 두 요청으로 나눈다.

    ① 줄이 없을 때만 넣는다(ignore-duplicates) ② 있던 줄은 updated_at(=읽은 시각)이 더 오래된 경우에만 바꾼다.
    두 머신이 동시에 올려도 늦게 읽은 기록이 남는다(코덱스 검수 2026-12-19: 읽기와 쓰기 사이에 옛 '끝남'이 새 '구독 중'을 덮을 수 있었다).
    """
    import urllib.parse
    key, at = SHARED_PREFIX + label, shared_state._to_iso(float(rec.get("at") or time.time()))
    row = {"key": key, "value": json.dumps(rec, ensure_ascii=False), "updated_at": at}
    shared_state._request("POST", shared_state.META_TABLE, body=[row], headers={"Prefer": "resolution=ignore-duplicates"})
    shared_state._request("PATCH", shared_state.META_TABLE, body={"value": row["value"], "updated_at": at},
                          params=f"key=eq.{urllib.parse.quote(key, safe='')}&updated_at=lt.{urllib.parse.quote(at, safe='')}")


def merge_shared(rows: list | None) -> list[str]:
    """공유 칠판 줄에서 더 새로 읽은 기록만 받아 적는다. 바뀐 라벨 목록을 돌려준다."""
    if not rows:
        return []
    with _locked():
        return _merge_locked(rows)


def _merge_locked(rows: list) -> list[str]:
    data = _fresh()
    changed = []
    for r in rows:
        key = str((r or {}).get("key") or "")
        if not key.startswith(SHARED_PREFIX):
            continue
        label = key[len(SHARED_PREFIX):]
        try:
            val = json.loads(r.get("value") or "")
        except (ValueError, TypeError):
            continue
        if not label or ":" in label or not isinstance(val, dict) or val.get("state") not in ("active", "ending", "ended"):
            continue
        if not _same_account(label, val):
            continue   # 다른 계정의 기록(라벨을 다시 배정하기 전 것)
        mine = data["labels"].get(label) or {}
        if not _same_account(label, mine):
            mine = {}
        # 시각은 확정 기록끼리만 비교한다. 내 기록이 모름(못 읽음)이면 그 시각이 더 새것이어도 확정 기록을 받는다
        if mine.get("state") not in ("active", "ending", "ended") or float(val.get("at") or 0) > float(mine.get("at") or 0):
            data["labels"][label] = val
            changed.append(label)
    if changed:
        _save(data)
    return changed


def _has_chrome() -> bool:
    try:
        return any((p / "Default").is_dir() for p in (BASE / "chrome").iterdir())
    except OSError:
        return False


def needs_reread(now: float | None = None, data: dict | None = None, known: list[str] | None = None) -> bool:
    """계정 전용 크롬으로 다시 읽을 때인가. 기록이 없거나 6시간 묵었거나, 해지 시각 앞뒤 6시간 안이면 30분마다."""
    now = time.time() if now is None else now
    labels = (data if data is not None else load()).get("labels") or {}
    for lab in (known or []):
        if lab not in labels or not _same_account(lab, labels[lab]):
            return True   # 기록이 없거나, 그 라벨에 다른 계정이 배정되기 전의 기록이다
    for lab, rec in labels.items():
        if known is not None and lab not in known:
            continue   # 지운 라벨의 옛 기록 때문에 다시 읽지 않는다
        age = now - float(rec.get("at") or 0)
        if age > REREAD_AGE:
            return True
        ends = rec.get("ends_at")
        if rec.get("state") == "ending" and ends and abs(float(ends) - now) < NEAR_END and age > SYNC_GAP:
            return True
    return False


def sync(now: float | None = None) -> dict:
    """주기 작업이 부른다. 30분에 한 번만 일하고 실패해도 예외를 내지 않는다."""
    now = time.time() if now is None else now
    out = {"pulled": [], "reread": False, "skipped": False}
    try:
        if now - float(load().get("synced_at") or 0) < SYNC_GAP:
            out["skipped"] = True
            return out
        with _locked():
            data = _fresh()
            if now - float(data.get("synced_at") or 0) < SYNC_GAP:   # 기다리는 사이 다른 프로세스가 했다
                out["skipped"] = True
                return out
            data["synced_at"] = round(now)
            _save(data)
        try:
            import shared_state
            out["pulled"] = merge_shared(shared_state._request("GET", shared_state.META_TABLE, params="select=key,value&key=like.sub:*"))
        except Exception as exc:
            _log(f"공유 칠판 기록을 못 받음({type(exc).__name__})")
        if _has_chrome():
            known = _known()
            if needs_reread(now, known=known):
                subprocess.Popen([sys.executable, str(BASE / "reset_credits.py")], cwd=str(BASE),
                                 env=dict(os.environ, RESET_CREDITS_NO_CLOSE="1"),   # 예약 조회는 떠 있는 크롬 창을 닫지 않는다
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                out["reread"] = True
    except Exception as exc:
        _log(f"기록 맞추기 실패({type(exc).__name__})")
    return out


def status_lines(now: float | None = None) -> list[str]:
    now = time.time() if now is None else now
    gone = set(ended_labels(now))
    lines = []
    for lab, rec in sorted((load().get("labels") or {}).items()):
        name = {"active": "구독 중", "ending": "해지 예약", "ended": "구독 끝남"}.get(rec.get("state"), "모름")
        bits = [f"{lab}  {name}", _plan_name(rec.get("tier"))]
        if rec.get("ends_at"):
            bits.append(time.strftime("%m/%d %H:%M 까지", time.localtime(rec["ends_at"])))
        if rec.get("down_to") and rec.get("down_at"):
            bits.append(time.strftime("%m/%d %H:%M", time.localtime(rec["down_at"])) + f" 에 {_plan_name(rec['down_to']) or rec['down_to']} 로 내림")
        if lab in gone:
            bits.append("순환에서 뺌")
        bits.append(time.strftime("(%m/%d %H:%M 읽음)", time.localtime(rec.get("at") or 0)))
        lines.append("  ".join(b for b in bits if b))
    return lines


if __name__ == "__main__":
    if sys.argv[1:2] == ["--sync"]:
        print(json.dumps(sync(), ensure_ascii=False))
    else:
        print("\n".join(status_lines()) or "기록 없음. python reset_credits.py 로 읽습니다.")
