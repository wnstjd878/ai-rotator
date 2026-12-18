# style-guard:off
"""
== 운영 맥락 ==
용도: 사람 창을 **모델별 자리(slot)** 로 나눠 창마다 다른 계정을 쓰게 한다(2026-09-12).
      그동안은 이 PC 의 모든 창이 자격 파일 한 벌(~/.claude/.credentials.json)을 같이 읽어
      계정이 PC 단위로 하나였다. Opus 창을 위해 A 로 바꾸면 Fable 창도 A 로 끌려갔고, 두
      모델을 다 만족하는 계정이 없는 날은 창 지키기가 4시간 넘게 아무것도 못 했다.
      사용자 결정: "Opus 로 쓰면 Opus 남은 계정, Fable 로 쓰면 Fable 남은 계정을 찾아라."
방식: claude 는 설정 폴더를 CLAUDE_CONFIG_DIR 로 바꿀 수 있고 자격 파일은 그 폴더 것을 읽는다.
      자리마다 폴더 ~/.claude-pool/<칸>/ 을 두고, 그 안의 .credentials.json 만 진짜 파일이며
      나머지 폴더(projects·sessions·hooks…)는 ~/.claude 로 가는 연결(junction), 설정 파일은
      사본(원본이 새로워지면 다시 복사)이다. cc 가 켜지는 창은 그 모델의 자리 폴더를 물려받는다.
자격: **자리마다 계정별로 따로 로그인한 자격**을 쓴다(creds/slots/<칸>/<라벨>.json).
      같은 자격을 두 곳에 복사하면 한쪽이 갱신할 때 재발급 열쇠가 바뀌어 다른 쪽이 죽는다
      (실측 2026-09-12: claude 가 자격 파일을 임시파일+바꿔치기로 써서 hardlink 도 끊긴다).
      로그인은 `python relogin.py --slot <칸> <라벨>` (전용 크롬으로 자동 승인).
동작: 자리 폴더의 자격이 그 칸에서 97%(창 지키기) 또는 100%(켜기 전) 이면 그 칸이 남은 다른
      계정 자격으로 갈아끼운다. 갈아끼우기 전에 갱신분을 저장본에 되저장한다. 다른 자리·봇은
      건드리지 않는다. Mac 은 이 기능이 없다(enabled() 가 False → 전부 예전 방식).
되돌리기(2026-09-12 사용자 요구): cc 로 켤 때 지금 자리 계정이 멀쩡해도 **주간 초기화가 더 이른
      계정**이 그 칸을 아직 쓸 수 있으면 그쪽으로 옮긴다. 곧 초기화되는 계정의 남은 양은 안 쓰면
      그냥 사라지므로 그것부터 태운다(공용 자격의 _reclaim_if_better 와 같은 원칙). 켤 때만 한다.
      창이 끝난 뒤 확인(--slot-check)·창 지키기(tend)·한도로 끝난 뒤(--slot-next)에서는 안 한다.
자리 창의 모델(2026-09-13): 자리 계정은 **자리 칸 + 그 자리 창들이 지금 쓰는 칸**을 다 채워야 한다
      (slot_buckets). Fable 로 켜서 창 안에서 Opus 로 바꾼 창은 Fable 자리에 남는데, 창 지키기가
      Fable 칸만 보고 "Fable 이 남은 계정이 없다" 며 A 의 5시간 한도에 막힌 Opus 창 둘을 3시간 넘게
      그대로 뒀다(D 는 Opus 가 넉넉했다). 어느 계정에서도 못 쓰는 칸은 조건에서 뺀다(_dead,
      claude_pool._dead_everywhere 와 같은 기준). 종료코드 3 은 **자리 칸이** 바닥나 갈아탔을 때만이다.
의도적 미구현: 창 안에서 /model 로 모델을 바꾼 경우의 자리 이동(자리는 켤 때 정해진다.
      바꾼 모델은 그 자리 계정의 그 칸을 쓰고, 자리 계정 고르기가 그 칸도 따진다).
      자리 폴더 안 history.jsonl 은 사본이라 갈라진다.
창 전용 폴더(2026-11-27): cc 는 --window-prepare 로 창마다 폴더(~/.claude-pool/w/<셸 번호>/)를 받는다.
      자격 파일만 "그 창이 지금 쓰는 모델의 자리 계정" 것으로 맞추므로(sync_window), 창 안에서 /model 로
      바꾸면 그 창만 그 모델 자리의 계정으로 간다. 위 "의도적 미구현"의 자리 이동이 이것으로 풀렸다.
      예전 방식(자리 폴더를 같이 쓰는 창)은 그 창이 닫힐 때까지 그대로 돈다. 끄기: creds/.no-window-dirs.
곧 사라질 한도 먼저(2026-11-27): 예전 방식 창이 섞인 자리에서만 쓰인다(EXPIRING_SOON, _reclaim_expiring).
      되돌리기는 창 지키기에서도 15분마다 돈다(TEND_RECLAIM_GAP).
창은 제 계정을 붙든다(2026-11-30 사고 뒤 근원 수정): 대화 중인 창의 로그인을 다른 계정으로 바꾸면
      (1) 계정마다 조직이 달라 "Claude can't use thinking from another organization" 이 뜨고 대화를 처음부터
      다시 읽어 느려지고 비싸지며 (2) 한도로 기다리던 창의 "자동으로 이어가기" 가 "your login changed" 로
      취소되고 (3) 바꾸는 순간 나가던 요청이 다른 모델 칸이 바닥난 계정으로 가 한도에 걸린다(01:47 창 80568:
      Fable 로 일하던 창이 12초 동안 Opus 로 잡혀 D 로 바뀌었고, 그 사이 Fable 요청이 D(Fable 0%)로 나갔다).
      그래서 창의 로그인은 **그 창의 지금 계정이 지금 모델을 못 쓸 때만** 바꾼다. 창 계정은 .label 에 적고
      (win_label), 모델을 바꾸거나(claim) 자리 계정이 바뀌어도(sync_windows) 기록상 쓸 수 있으면 그대로 둔다
      (window_can_keep). 자리 계정과 다른 계정을 쥔 창은 창 지키기가 그 계정 사용량을 따로 읽어(_check_window_accounts)
      97% 에서 옮긴다. 자리 계정 고르기(되돌리기·곧 사라질 한도 먼저)는 새로 켜는 창부터 따른다.
마지막 점검: 2026-11-30
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

import limit_detect  # noqa: E402
import pool_state as st  # noqa: E402
import switch_account as sa  # noqa: E402

try:
    import usage_check
except Exception:  # pragma: no cover
    usage_check = None

CLAUDE_HOME = Path.home() / ".claude"
POOL_ROOT = Path.home() / ".claude-pool"
STORE_ROOT = BASE / "creds" / "slots"
LOG_FILE = BASE / "rotator.log"
BUCKETS = ("Opus", "Fable", "Sonnet", "Haiku")
# 원본이 새로워지면 자리 폴더로 다시 복사하는 설정 파일들
# CLAUDE.md 는 자리에 복사하지 않는다(2026-10-25): 자리 사본은 다른 경로라 ~/.claude/CLAUDE.md 와
# 두 번 로드됐다(같은 경로면 Claude Code 가 한 번만 읽음). 홈 아래 어느 폴더에서 띄워도 상위 탐색으로
# ~/.claude/CLAUDE.md 가 잡히고, settings.json 의 claudeMdExcludes 가 자리 사본을 막는다.
COPY_FILES = ("settings.json", "settings.local.json", "keybindings.json")
# 처음 한 번만 심는 파일(그 뒤로는 자리마다 따로 자란다)
SEED_ONCE = ("history.jsonl",)
CRED_NAME = ".credentials.json"


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def enabled() -> bool:
    """이 기능이 도는 머신인가. 콘솔 입력·junction 이 있는 Windows 만."""
    return os.name == "nt" and not os.environ.get("AIROTATOR_NO_SLOTS")


# ── 경로 ─────────────────────────────────────────────────────────────────────

def slot_dir(bucket: str) -> Path:
    return POOL_ROOT / str(bucket)


def live_path(bucket: str) -> Path:
    return slot_dir(bucket) / CRED_NAME


def store_path(bucket: str, label: str) -> Path:
    return STORE_ROOT / str(bucket) / f"{label}.json"


def account_path(bucket: str, label: str) -> Path:
    """로그인 때 claude 가 적어둔 계정 정보(oauthAccount)의 사본. 자격은 안 담긴다."""
    return STORE_ROOT / str(bucket) / f"{label}.account.json"


def stored_labels(bucket: str) -> list:
    """그 자리에 쓸 자격이 저장된 계정(순환 대상이면서 저장본이 있는 것)."""
    return [l for l in st.usable_labels() if store_path(bucket, l).exists()]


def slot_of_dir(path) -> str | None:
    """CLAUDE_CONFIG_DIR 값 → 자리(칸) 이름. 자리 폴더가 아니면 None."""
    if not path:
        return None
    try:
        p = Path(path).resolve()
    except Exception:
        return None
    for b in BUCKETS:
        try:
            if p == slot_dir(b).resolve():
                return b
        except Exception:
            continue
    if win_of_dir(p):
        return win_slot(p)   # 창 전용 폴더: 그 창이 지금 앉은 자리(.slot 파일)
    return None


def slot_of_env() -> str | None:
    return slot_of_dir(os.environ.get("CLAUDE_CONFIG_DIR"))


# ── 자리 폴더 ──────────────────────────────────────────────────────────────────

def _junction(dst: Path, src: Path) -> bool:
    if dst.exists():
        return True
    if getattr(subprocess.run, "__module__", "") == "subprocess":   # 시험이 가짜 run 을 꽂았으면 아래 옛 길로
        try:
            import _winapi
            _winapi.CreateJunction(str(src), str(dst))   # cmd 를 띄우지 않아 수십 배 빠르다
            return True
        except Exception:
            pass
    try:
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(src)],
                           capture_output=True, timeout=20,   # 출력은 안 읽는다(콘솔 글자표가 달라 깨진다)
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except Exception:
        return False


def ensure_dir(bucket: str) -> Path:
    """자리 폴더를 만들거나 최신으로 맞춘다. 자격 파일은 여기서 건드리지 않는다.

    - ~/.claude 의 모든 하위 폴더 → 같은 이름의 연결(junction). 기록·메모리·훅·등록 창 파일이
      한 곳에 남아야 --continue 와 이어가기(sessions/<번호>.json)가 자리와 무관하게 돈다.
    - 설정 파일은 원본이 더 새로우면 복사한다(자리에서 바꾼 값은 다음 원본 변경 때 덮인다).
    - ~/.claude.json 은 설정 폴더 안으로 따라오는 파일이라 처음 한 번 심는다.
    """
    d = slot_dir(bucket)
    d.mkdir(parents=True, exist_ok=True)
    for src in CLAUDE_HOME.iterdir():
        if src.is_dir() and not src.name.startswith("."):
            _junction(d / src.name, src)
    for name in COPY_FILES:
        src, dst = CLAUDE_HOME / name, d / name
        if not src.exists():
            continue
        try:
            if not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime + 1:
                shutil.copy2(src, dst)
        except OSError:
            pass
    for name in SEED_ONCE:
        src, dst = CLAUDE_HOME / name, d / name
        if src.exists() and not dst.exists():
            try:
                shutil.copy2(src, dst)
            except OSError:
                pass
    root_cfg, dst = Path.home() / ".claude.json", d / ".claude.json"
    if root_cfg.exists() and not dst.exists():
        try:
            shutil.copy2(root_cfg, dst)
        except OSError:
            pass
    return d


# ── 창 전용 폴더 ───────────────────────────────────────────────────────────────
# 2026-11-27: 자리 폴더 하나를 그 모델로 켠 창들이 같이 쓰면, 창 안에서 /model 로 바꾼 창이 섞여
# 한 계정이 두 모델을 다 채워야 했다(Opus 자리의 Fable 창 때문에 초기화가 이른 계정을 못 씀).
# 창마다 폴더(~/.claude-pool/w/<cc 셸 번호>/)를 따로 주고, 자격 파일만 "그 창이 지금 쓰는 모델의
# 자리 계정" 것으로 맞춘다. 계정 고르기는 자리(모델) 단위 그대로다. 창의 자리 = 지금 모델 칸이라
# 한 자리에 다른 모델 창이 섞이지 않는다. 자격이 1년 토큰일 때만 쓴다(같은 30일 자격을 여러 폴더에
# 두면 갱신 때 서로를 죽인다). 끄기: creds/.no-window-dirs 파일.
WIN_SUB = "w"
WIN_SLOT_FILE = ".slot"
WIN_SEED_FILE = ".seed"
WIN_CFG_BASE = ".claude.json.base"   # 창을 켤 때의 .claude.json 사본(닫을 때 바뀐 것만 합치는 기준)
WIN_COPY = COPY_FILES + ("mcp-needs-auth-cache.json", ".claude.json")
WIN_STALE = 3600   # 표시도 없고 이만큼 안 건드린 창 폴더는 치운다


def windows_enabled() -> bool:
    return enabled() and not (BASE / "creds" / ".no-window-dirs").exists()


WIN_OWNER_FILE = ".owner"
WIN_UNCLAIMED = 600   # 주인 표시 없이 이만큼 지난 창 폴더는 띄우다 만 것으로 본다


def win_owner(d) -> str | None:
    """그 창 폴더를 쓰는 창의 번호(문자열). cc 가 만든 폴더는 이름이 곧 셸 번호다. 앱이 만든 폴더는
    띄운 뒤에야 번호를 알므로 표시(--claim) 때 .owner 에 적는다. 아직 모르면 None."""
    d = Path(d)
    if d.name.isdigit():
        return d.name
    pid = (_load(d / WIN_OWNER_FILE) or {}).get("pid")
    return str(pid) if pid else None


def win_dir(pid) -> Path:
    """그 번호의 창 폴더. 이름이 번호인 폴더가 없으면 .owner 가 그 번호인 폴더를 찾는다."""
    key = str(int(pid))
    d = POOL_ROOT / WIN_SUB / key
    if d.is_dir():
        return d
    try:
        for x in (POOL_ROOT / WIN_SUB).iterdir():
            if x.is_dir() and not x.name.isdigit() and win_owner(x) == key:
                return x
    except OSError:
        pass
    return d


def win_of_dir(path) -> str | None:
    """CLAUDE_CONFIG_DIR 값이 창 전용 폴더면 그 폴더 경로(문자열). 아니면 None."""
    if not path:
        return None
    try:
        p = Path(path).resolve()
        if p.parent == (POOL_ROOT / WIN_SUB).resolve():
            return str(p)
    except Exception:
        pass
    return None


def _win_path(win) -> Path:
    """창 번호 또는 창 폴더 경로 → 폴더 경로."""
    s = str(win)
    return win_dir(s) if s.isdigit() else Path(s)


def bind_window(d, pid) -> None:
    """앱이 만든 창 폴더에 주인(띄운 claude 의 번호)을 적는다. cc 폴더는 이름이 번호라 안 적는다."""
    d = Path(d)
    if d.name.isdigit() or not d.is_dir():
        return
    try:
        key = str(int(pid))
        cur = win_owner(d)
        if cur == key:
            return
        if cur is not None and _win_owner_alive(d):
            # 이미 살아 있는 주인이 있다. 다른 번호로 덮으면 그 터미널의 표시가 끊기고 폴더가 남의 것이 된다
            # (2026-11-27 시험: 다른 창의 표시 번호가 환경변수로 새어 들어와 주인이 바뀌었다)
            log(f"창 폴더 {d.name}: 주인 {cur} 이 살아 있어 {key} 로 바꾸지 않는다")
            return
        _write_atomic(d / WIN_OWNER_FILE, json.dumps({"pid": key, "started": st._pid_started(key)}))
    except (TypeError, ValueError, OSError):
        pass


def win_of_env() -> str | None:
    return win_of_dir(os.environ.get("CLAUDE_CONFIG_DIR"))


def win_slot(d) -> str | None:
    try:
        name = (Path(d) / WIN_SLOT_FILE).read_text(encoding="utf-8").strip()
    except Exception:
        return None
    return name if name in BUCKETS else None


WIN_LABEL_FILE = ".label"   # 그 창이 지금 쥔 계정(자격 파일과 대조해 맞을 때만 믿는다)
WIN_KEPT_FILE = ".kept"
WIN_MOVED_FILE = ".moved"   # 마지막으로 다른 계정으로 옮긴 기록 {from, to, at}     # "자리 계정이 아닌 제 계정을 붙들었다" 기록(같은 줄을 반복해서 안 남기려고)
KEEP_MAX_PCT = 97.0         # 창 계정의 그 모델 칸이 이 % 이상으로 읽혔으면 안 붙든다(창 지키기 PREEMPT 와 같게)
KEEP_SEEN_FRESH = 1800      # 이보다 오래된 읽은 값은 "넘었다" 근거로 안 쓴다(낡은 값으로 창을 밀지 않는다)
WIN_DEAD_HOLD = 900   # 창이 쥔 계정의 로그인이 거절됐을 때 그 계정을 이 기계에서 막아 두는 시간(초)


def _label_by_fingerprint(obj) -> str | None:
    """자격 → 그 자격의 계정 라벨(어느 자리 저장본이든 같은 재발급 열쇠면 같은 계정). 모르면 None."""
    fp = sa._obj_fingerprint(obj) if obj else None
    if not fp:
        return None
    for b in BUCKETS:
        for l in stored_labels(b):
            if sa._obj_fingerprint(_load(store_path(b, l))) == fp:
                return l
    return None


def win_label(d) -> str | None:
    """그 창 폴더가 지금 쥔 계정. .label 이 자격과 맞으면 그것, 아니면 자격으로 찾는다. 모르면 None."""
    d = Path(d)
    mine = _load(d / CRED_NAME)
    if not isinstance(mine, dict):
        return None
    try:
        name = (d / WIN_LABEL_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        name = ""
    fp = sa._obj_fingerprint(mine)
    if name and fp:
        for b in BUCKETS:
            if sa._obj_fingerprint(_load(store_path(b, name))) == fp:
                return name
    return _label_by_fingerprint(mine)


def window_can_keep(state: dict, label: str | None, bucket: str | None, now: float | None = None) -> bool:
    """창이 쥔 계정 `label` 로 모델 칸 `bucket` 을 계속 써도 되나. 기록만 본다(조회 없음, 상태줄 경로라서).

    막힘 기록(계정·그 칸), 초기화 전 100% 기록(seen_full), 최근(KEEP_SEEN_FRESH) 읽은 값이 KEEP_MAX_PCT
    이상이면 안 된다. 기록이 없거나 낡았으면 붙든다. 틀렸으면 창 지키기가 3분 안에 실제 값을 읽어 옮긴다
    (_check_window_accounts). 반대로 낡은 값으로 밀면 멀쩡한 창의 대화가 끊긴다.
    """
    if not label or bucket not in BUCKETS:
        return False
    now = time.time() if now is None else now
    if label not in stored_labels(bucket) and not any(label in stored_labels(b) for b in BUCKETS):
        return False   # 저장본에서 빠진(죽은·은퇴한) 계정
    if st.is_blocked(state, label=label, now=now) or st.is_scoped_blocked(state, label, bucket, now):
        return False
    if label in st.retired_labels():
        return False   # 구독이 끝났거나 손으로 뺀 계정은 창도 붙들지 않는다(2026-12-19)
    if seen_full(state, label, bucket, now):
        return False
    ent = (state.get("usage_seen") or {}).get(label) or {}
    try:
        fresh = now - float(ent.get("at") or 0) <= KEEP_SEEN_FRESH
    except (TypeError, ValueError):
        fresh = False
    if fresh and usage_check is not None:
        u = {"weekly_pct": ent.get("weekly_pct"), "session_pct": ent.get("session_pct"),
             "scoped": ent.get("scoped") or {}}
        # 초기화 시각이 지난 값은 이미 다시 찼다
        for k, r in (("weekly_pct", "weekly_reset"), ("session_pct", "session_reset")):
            try:
                if ent.get(r) and float(ent[r]) <= now:
                    u[k] = None
            except (TypeError, ValueError):
                pass
        row = (u["scoped"] or {}).get(bucket) or {}
        try:
            if row.get("reset") and float(row["reset"]) <= now:
                u["scoped"] = {k: v for k, v in u["scoped"].items() if k != bucket}
        except (TypeError, ValueError):
            pass
        if usage_check.which_limit(u, threshold=KEEP_MAX_PCT, bucket=bucket):
            return False
    return True


def _win_owner_alive(d: Path) -> bool:
    """그 창 폴더를 만든 셸이 아직 살아 있나. 번호가 다른 프로세스에 재사용됐으면 거짓.

    살아 있는 창의 폴더를 치우면 그 창은 자격과 기록 연결을 잃고 바로 죽는다. 표시(claim)가 없거나
    오래 쉬었다는 이유로는 치우지 않고, 셸이 죽었거나 번호의 주인이 바뀐 것만 치운다.
    시작 시각을 못 읽으면 살아 있는 것으로 본다(모르면 안 치운다).
    """
    owner = win_owner(d)
    if owner is None:
        try:   # 앱이 폴더를 받고 아직 띄우는 중이다. 잠깐은 기다린다
            return time.time() - (d / WIN_SLOT_FILE).stat().st_mtime < WIN_UNCLAIMED
        except OSError:
            return False
    if not st._pid_alive(owner):
        return False
    started = (_load(d / (WIN_SEED_FILE if d.name.isdigit() else WIN_OWNER_FILE)) or {}).get("started")
    if started is None:
        return True
    return st._same_process(owner, started) is not False


def seed_store(bucket: str) -> list:
    """저장본이 없는 칸(Sonnet·Haiku)에 다른 칸의 1년 토큰 저장본을 복사해 자리를 만든다. 심은 라벨 목록.

    1년 토큰은 계정마다 한 벌이라 칸이 달라도 같은 값이다(30일 자격은 칸마다 따로 로그인해야 해서
    복사하면 안 된다. 그래서 1년 토큰만 옮긴다). 자리가 없는 칸의 창은 다른 모델 자리에 얹혀
    그 자리 계정이 두 칸을 다 채워야 했다. 그 섞임을 없앤다.
    """
    if bucket not in BUCKETS or not windows_enabled() or stored_labels(bucket):
        return []
    out = []
    for src_bucket in BUCKETS:
        if src_bucket == bucket:
            continue
        for l in stored_labels(src_bucket):
            if l in out:
                continue
            obj = _load(store_path(src_bucket, l))
            if not _long_lived(obj):
                continue
            try:
                sa._write_owner_only(store_path(bucket, l), obj)
                info = account_path(src_bucket, l)
                if info.exists():
                    shutil.copy2(info, account_path(bucket, l))
                out.append(l)
            except OSError:
                pass
    if out:
        log(f"자리 {bucket}: 저장본이 없어 1년 토큰 저장본을 복사해 자리를 만들었다({', '.join(out)})")
    return out


def _is_link(p: Path) -> bool:
    try:
        return p.is_junction() or p.is_symlink()
    except Exception:
        return False


def _long_lived(obj) -> bool:
    try:
        import cred_refresh
        return bool(cred_refresh.is_long_lived(obj))
    except Exception:
        return False


def _write_atomic(dst: Path, text: str) -> None:
    # 임시 파일 이름을 프로세스마다 다르게 둔다. 상태줄·3분 점검·cc 가 같은 창 폴더를 동시에 쓰면 같은 ".swap" 을
    # 서로 덮어 반쯤 쓴 자격이 옮겨질 수 있다(잠금 밖 호출이 새로 생겨도 깨지지 않게)
    tmp = dst.with_name(f"{dst.name}.{os.getpid()}.{threading.get_ident()}.swap")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, dst)
    except OSError:
        # 대상 파일을 다른 프로그램이 쥐고 있으면 바꾸기가 거절된다. 자격 사본이 남지 않게 지운다(다음 회차에 다시 맞춘다)
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _fill_win_dir(d: Path, seed: Path) -> None:
    """창 폴더를 자리 폴더(seed)와 같은 꼴로 채운다. 폴더는 전부 연결, 설정 파일은 사본.

    자리 폴더에만 있는 진짜 폴더(file-history, session-env 등)도 그쪽으로 연결해 창을 닫아도 남게 한다.
    history.jsonl 은 같은 파일로 묶는다(hardlink). claude 가 덧붙여 쓰는 동안은 창들이 기록을 같이 본다.
    """
    d.mkdir(parents=True, exist_ok=True)
    for src in list(seed.iterdir()) + list(CLAUDE_HOME.iterdir()):
        if src.name.startswith(".") or (d / src.name).exists() or not src.is_dir():
            continue
        try:
            _junction(d / src.name, src.resolve())
        except OSError:
            pass
    for name in WIN_COPY:
        src, dst = seed / name, d / name
        try:
            if name == ".claude.json" and dst.exists():
                # 창의 설정은 처음 만들 때만 받는다. 되켤 때(모델이 바뀌어 같은 창 폴더를 다시 채울 때) 자리 쪽이
                # 더 새것이라고 덮으면 창에서 바꾼 설정이 사라지고, 닫을 때 합치는 기준 사본과도 어긋난다
                # (코덱스 검수 2026-12-14). 창이 바꾼 것은 닫을 때 자리 설정에 합쳐진다
                continue
            if src.exists() and (not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime + 1):
                shutil.copy2(src, dst)
        except OSError:
            pass
    try:
        if (d / ".claude.json").exists() and not (d / WIN_CFG_BASE).exists():
            # 닫을 때 "이 창이 바꾼 것"만 골라 자리 설정에 합치려고 켤 때의 사본을 남긴다(close_window)
            shutil.copy2(d / ".claude.json", d / WIN_CFG_BASE)
    except OSError:
        pass
    src, dst = seed / "history.jsonl", d / "history.jsonl"
    if not src.exists() and not dst.exists():
        try:
            # 자리에 입력 기록이 아직 없으면 빈 파일부터 만든다. 없으면 창이 제 파일을 따로 만들고
            # 닫을 때 그 기록이 통째로 사라졌다(코덱스 검수 2026-11-30)
            with open(src, "ab"):
                pass
        except OSError:
            pass
    if src.exists() and not dst.exists():
        try:
            os.link(src, dst)
        except OSError:
            try:
                shutil.copy2(src, dst)
            except OSError:
                pass
    if not (d / WIN_SEED_FILE).exists():
        try:
            size = src.stat().st_size if src.exists() else 0
            (d / WIN_SEED_FILE).write_text(
                json.dumps({"seed": str(seed), "history": size,
                            "started": st._pid_started(d.name) if d.name.isdigit() else None}),
                encoding="utf-8")
        except OSError:
            pass


def sync_window(state: dict, pid, slot: str | None = None, model: str | None = None,
                force: bool = False) -> str | None:
    """창 폴더의 자격을 맞춘다. 바꿨으면 새 계정 라벨, 그대로면 None.

    `slot` 을 주면 그 자리로 옮긴다(창 안에서 /model 을 바꿨을 때). `model` 은 그 창의 지금 모델 칸
    (안 주면 자리 칸). **창이 쥔 계정으로 그 모델을 계속 쓸 수 있으면 자격은 그대로 둔다**
    (window_can_keep, 2026-11-30 근원 수정). 자리 계정이 아직 없거나 자격이 1년 토큰이 아니면 그대로
    둔다(다음 창 지키기가 자리를 앉힌 뒤 다시 맞춘다). `force` 는 창이 쥔 계정이 그 모델 한도로 끝났다는
    것을 이미 안 경우(--slot-next)다. 그때는 붙들지 않고 자리 계정으로 옮긴다.
    """
    try:
        d = _win_path(pid)
    except (TypeError, ValueError):
        return None
    if not d.is_dir():
        return None
    pid = win_owner(d) or d.name
    slot = slot or win_slot(d)
    if slot not in BUCKETS:
        return None
    model = model if model in BUCKETS else slot
    cur = slot_current(state, slot)
    obj = _load(live_path(slot))
    if not cur or not isinstance(obj, dict):
        return None
    if not _long_lived(obj):
        log(f"창 {pid}: {slot} 자리 '{cur}' 자격이 1년 토큰이 아니라 창 폴더에 복사하지 않는다")
        return None
    try:
        if win_slot(d) != slot:
            _write_atomic(d / WIN_SLOT_FILE, slot)
        mine = _load(d / CRED_NAME)
        if mine is not None and sa._obj_fingerprint(mine) == sa._obj_fingerprint(obj):
            _note_label(d, cur)
            _clear_kept(d)
            return None
        held = win_label(d) if mine is not None else None
        if (not force and held and held != cur and _long_lived(mine)
                and window_can_keep(state, held, model)):
            # 창이 쥔 계정으로 지금 모델을 계속 쓸 수 있다. 로그인을 바꾸면 대화가 끊기므로 그대로 둔다
            _note_label(d, held)
            mark = f"{held}>{slot}:{cur}:{model}"
            try:
                before = (d / WIN_KEPT_FILE).read_text(encoding="utf-8").strip()
            except OSError:
                before = ""
            if before != mark:
                _write_atomic(d / WIN_KEPT_FILE, mark)
                log(f"창 {pid}: {slot} 자리 계정은 '{cur}' 지만 이 창이 쥔 '{held}' 로 {model} 을 계속 쓸 수 있어 "
                    f"로그인을 그대로 둔다(대화 끊김 방지)")
            return None
        _write_atomic(d / CRED_NAME, json.dumps(obj))
        _note_label(d, cur)
        _clear_kept(d)
        if held and held != cur:
            # 옮긴 직후 이어가기가 처음 보는 한도 화면은 옮기기 전 계정의 거절이다. 새 계정 몫으로 적지 않게 남긴다
            try:
                _write_atomic(d / WIN_MOVED_FILE, json.dumps({"from": held, "to": cur, "at": time.time()}))
            except OSError:
                pass
            log(f"창 {pid}: 쥔 계정 '{held}' 로 {model} 을 못 써서 {slot} 자리 계정 '{cur}' 로 옮긴다"
                + (" (새로 켜거나 한도로 끝나 붙들지 않음)" if force else ""))
    except OSError as e:
        log(f"창 {pid}: 자격 맞추기 실패({type(e).__name__})")
        return None
    info, cfg_path = _load(account_path(slot, cur)), d / ".claude.json"
    cfg = _load(cfg_path)
    if isinstance(info, dict) and isinstance(cfg, dict):
        cfg["oauthAccount"] = info
        try:
            _write_atomic(cfg_path, json.dumps(cfg))
        except OSError:
            pass
    log(f"창 {pid}: {slot} 자리 계정 '{cur}' 자격으로 맞춤")
    return cur


def _note_label(d: Path, label: str | None) -> None:
    if not label:
        return
    try:
        if (d / WIN_LABEL_FILE).read_text(encoding="utf-8").strip() == label:
            return
    except OSError:
        pass
    try:
        _write_atomic(d / WIN_LABEL_FILE, label)
    except OSError:
        pass


def _clear_kept(d: Path) -> None:
    try:
        (d / WIN_KEPT_FILE).unlink()
    except OSError:
        pass


def sync_windows(state: dict) -> list:
    """창 폴더를 쓰는 모든 창의 자격을 맞춘다(자리 계정이 바뀐 뒤 부른다).

    창이 쥔 계정으로 그 창의 지금 모델을 계속 쓸 수 있으면 그대로 둔다(sync_window). 예전엔 자리 계정이
    바뀌면 그 자리 창을 전부 끌고 가서, 되돌리기가 D → B → D 로 1분 안에 왕복한 날(2026-11-29 16:51,
    17:39) 대화 중인 Opus 창 4개가 두 번씩 조직이 바뀌었다.
    """
    root = POOL_ROOT / WIN_SUB
    if not root.is_dir():
        return []
    claims = st._clean_claims(state.get("session_claims"))
    out = []
    for d in root.iterdir():
        if not d.is_dir():
            continue
        item = claims.get(win_owner(d) or "") or {}
        slot = item.get("slot")
        if sync_window(state, str(d), slot if slot in BUCKETS else None, model=item.get("bucket")):
            out.append(d.name)
    return out


def window_accounts(state: dict) -> list:
    """창 폴더를 쓰는 살아 있는 창마다 (폴더, 쥔 계정, 지금 모델 칸, 자리). 표시가 없는 창은 뺀다."""
    root = POOL_ROOT / WIN_SUB
    if not root.is_dir():
        return []
    claims = st._clean_claims(state.get("session_claims"))
    out = []
    for d in root.iterdir():
        if not d.is_dir():
            continue
        item = claims.get(win_owner(d) or "") or {}
        model, slot = item.get("bucket"), item.get("slot")
        if model not in BUCKETS or slot not in BUCKETS:
            continue
        held = win_label(d)
        if held:
            out.append((d, held, model, slot))
    return out


def window_exhausted(label: str, bucket: str, threshold: float = 100.0, on_unread: bool = False) -> bool:
    """창이 쥔 계정 `label` 의 `bucket` 칸이 지금 바닥인가(실제로 읽는다). 못 읽으면 기록(seen_full·막힘)으로,
    기록에도 없으면 `on_unread`. 이어가기는 True(모르면 안 넣는다, slot: 경로와 같은 규칙)로 부른다."""
    if usage_check is None or not label or not bucket:
        return False
    b = bucket if label in stored_labels(bucket) else next((x for x in BUCKETS if label in stored_labels(x)), None)
    u = _read_usage(b, label) if b else None
    with st.with_lock():
        state = st.load_state()
        if not u:
            return bool(st.is_blocked(state, label=label) or st.is_scoped_blocked(state, label, bucket)
                        or seen_full(state, label, bucket) or on_unread)
        st.note_weekly_reset(state, label, u.get("weekly_reset"))
        st.note_usage(state, label, u)
        kind = usage_check.which_limit(u, threshold=threshold, bucket=bucket)
        if kind:
            _mark_exhausted(state, label, bucket, kind, u)
        st.save_state(state)
    return bool(kind)


def mark_ended(label: str, bucket: str, confirmed: bool = True) -> bool:
    """창이 `label` 계정으로 `bucket` 한도에 끝났다(cc 의 --slot-next). 같은 계정을 쥔 다른 창도 옮겨지게 기록한다.

    실제로 읽어 멀쩡하면 적지 않는다(끝났다는 판단이 틀릴 때가 있다: 2026-11-30 02:49 B 는 실제로 멀쩡했다).
    못 읽으면(바닥난 계정은 조회가 자주 거절된다) 창의 판단을 믿고 적는다. 초기화 시각을 모르면 쉬는 시간
    (limit_detect.DEFAULT_COOLDOWN)만큼만 막고, 그 사이 실제로 열리면 _revive 가 푼다. 적었으면 True.
    """
    if not label or not bucket:
        return False
    # confirmed=False: 끝난 까닭이 그 계정·모델의 한도인지 모른다(확인 요청이 잠깐의 요청 제한이나 로그인 만료로
    # 실패한 경우). 그때는 실제로 읽어 바닥일 때만 적는다. 못 읽었다고 주간 초기화까지 막으면 멀쩡한 계정이 논다
    # (코덱스 검수 2026-11-30)
    if not window_exhausted(label, bucket, on_unread=bool(confirmed)):
        return False
    with st.with_lock():
        state = st.load_state()
        if not (st.is_blocked(state, label=label) or st.is_scoped_blocked(state, label, bucket)):
            # 못 읽었으니 어느 한도(5시간·주간·모델)인지 모른다. 주간 초기화까지 막으면 5시간 한도로 끝난 계정이
            # 며칠 논다(코덱스 검수 2026-12-14). 쉬는 시간만큼만 막고, 주간 초기화가 그보다 이르면 그때까지만.
            # 그 뒤에도 바닥이면 다음 확인이 실제 시각으로 다시 적는다
            until = time.time() + limit_detect.DEFAULT_COOLDOWN
            r = (state.get("weekly_reset") or {}).get(label)
            try:
                if r and time.time() < float(r) < until:
                    until = float(r)
            except (TypeError, ValueError):
                pass
            st.mark_scoped_blocked(state, label, bucket, until)
            log(f"'{label}' 의 {bucket} 칸: 창이 한도로 끝났고 사용량을 못 읽어 막힘으로 적는다(같은 계정 창도 옮긴다)")
        sync_windows(state)
        st.save_state(state)
    return True


def _check_window_accounts(threshold: float) -> list:
    """자리 계정이 아닌 계정을 쥔 창들의 그 계정 사용량을 읽어 기록한다. 읽은 (계정, 칸) 목록.

    자리 계정은 ensure 가 이미 읽는다. 창이 제 계정을 붙든 뒤로는(2026-11-30) 그 계정을 아무도 안 읽으면
    바닥나도 모른다. 계정마다 한 번만 읽고(429 방지), `threshold` 이상인 칸은 막힘으로 적어 다음
    sync_windows 가 그 창만 자리 계정으로 옮기게 한다. 조회는 잠금 밖에서, 기록은 잠금 안에서 한다.
    """
    if usage_check is None:
        return []
    try:
        state = st.load_state()
    except Exception:
        return []
    want = {}
    seated = {slot_current(state, b) for b in BUCKETS}
    for d, held, model, slot in window_accounts(state):
        if held == slot_current(state, slot):
            continue
        want.setdefault(held, set()).add(model)
    if not want:
        return []
    got, dead, got_bucket = {}, {}, {}
    for label, models in want.items():
        b = next((x for x in sorted(models) if label in stored_labels(x)), None) \
            or next((x for x in BUCKETS if label in stored_labels(x)), None)
        if not b:
            continue
        u = _read_usage(b, label)
        if not u:
            why = str(getattr(usage_check, "last_error", None) or "")
            if label not in seated and "갱신도 실패" in why and any(w in why for w in _LOGIN_DEAD):
                # 창이 쥔 계정의 로그인이 거절됐다. 그대로 두면 그 창은 Login expired 로 멈춘 채 아무도 안 옮긴다
                # (자리 계정이 아니라 ensure 도 안 본다). 옮기면 생각 기록 경고 하나로 끝난다(2026-11-30 실창 확인).
                # 다른 칸의 자리 계정이면 그 칸의 ensure 가 본다(창이 스스로 열쇠를 갱신 중이라 저장본만 낡았을 수 있다).
                # 잠깐 실패(다른 곳에서 갱신 중·통신 실패)는 _LOGIN_DEAD 에 없어 여기 안 걸린다(검수 지적)
                dead[label] = (b, why)
            log(f"창 계정 확인: '{label}' 사용량을 못 읽었다(사유={why or None}). 기록으로 판단한다")
            continue
        got[label] = (u, models)
        got_bucket[label] = b
    if not got and not dead and not (state.get("win_login_reject") or {}):
        return []
    done = []
    with st.with_lock():
        state = st.load_state()
        rej = dict(state.get("win_login_reject") or {})
        now = time.time()
        for label, (b, why) in dead.items():
            first = float(rej.get(label) or 0)
            if not first or now - first > WIN_DEAD_HOLD:
                # 한 번 거절은 기록만 한다. 다음 회차(3분 뒤)에도 거절이면 그때 막고 옮긴다(잠깐 난 401 로 창을 안 옮긴다)
                rej[label] = now
                log(f"창 계정 확인: 창이 쥔 '{label}' 의 로그인이 거절됐다. 다음 확인에서도 거절이면 그 창들을 옮긴다")
                continue
            st.mark_blocked_local(state, label, now + WIN_DEAD_HOLD, "창이 쥔 계정 로그인 거절")
            log(f"창 계정 확인: 창이 쥔 '{label}' 의 로그인이 두 번 연속 거절됐다. {int(WIN_DEAD_HOLD // 60)}분 막고 그 창들을 자리 계정으로 옮긴다")
            _login_alert(b, label, why)
        for label in list(rej):
            if label in got:
                rej.pop(label, None)
                _login_alert(got_bucket.get(label), label, None)   # 다시 읽히면 로그인 알림을 지운다(검수 지적)
            elif now - float(rej[label] or 0) > 2 * WIN_DEAD_HOLD:
                rej.pop(label, None)
        if rej:
            state["win_login_reject"] = rej
        else:
            state.pop("win_login_reject", None)
        for label, (u, models) in got.items():
            st.note_weekly_reset(state, label, u.get("weekly_reset"))
            st.note_usage(state, label, u)
            for m in models:
                kind = usage_check.which_limit(u, threshold=threshold, bucket=m)
                if kind:
                    _mark_exhausted(state, label, m, kind, u)
                    log(f"창 계정 확인: 창이 쥔 '{label}' 의 {m} 칸이 바닥나 간다({kind}). 그 창은 자리 계정으로 옮긴다")
                done.append((label, m))
        sync_windows(state)
        st.save_state(state)
    return done


def new_window(bucket: str | None) -> tuple:
    """앱이 터미널을 띄우기 직전에 부른다(--window-new). 띄울 창의 번호를 아직 모르므로 이름을 새로 지은
    창 폴더를 만들어 돌려준다. 주인은 띄운 뒤 표시(--claim) 때 적힌다(bind_window).
    못 만들면 예전처럼 자리 폴더. (종료코드, 폴더 또는 None)"""
    try:
        seed_store(bucket)
    except Exception:
        pass
    # 자리에 계정이 이미 앉아 있으면 사용량 조회 없이 폴더만 만든다(앱은 이 호출을 기다리며 멈춘다. 조회까지
    # 하면 7초가 걸렸다). 그 계정이 바닥인지는 표시 때 배경 확인(--slot-ensure)과 3분 주기 창 지키기가 본다.
    seated = False
    try:
        seat = slot_current(st.load_state(), bucket) if (bucket and enabled() and stored_labels(bucket)) else None
        # 자리 계정의 구독이 끝났으면(또는 손으로 뺀 계정이면) 빠른 길을 쓰지 않는다. 아래 prepare 가 쓸 수 있는 계정으로 바꾼다
        seated = bool(seat and seat not in st.retired_labels() and _load(live_path(bucket)) is not None)
    except Exception:
        seated = False
    rc, path = (0, str(slot_dir(bucket))) if seated else prepare(bucket, reclaim=True)
    if not path or not windows_enabled():
        return rc, path
    try:
        if not _long_lived(_load(live_path(bucket))):
            return rc, path
        d = POOL_ROOT / WIN_SUB / f"a{int(time.time() * 1000):x}{os.getpid():x}"
        _fill_win_dir(d, slot_dir(bucket))
        _write_atomic(d / WIN_SLOT_FILE, str(bucket))
        with st.with_lock():
            sync_window(st.load_state(), str(d), bucket, force=True)   # 새 창은 자리 계정으로 켠다
        if _load(d / CRED_NAME) is None:
            return rc, path
        return rc, str(d)
    except Exception as e:
        log(f"창 폴더 준비 실패({type(e).__name__}: {e}). 자리 폴더로 켠다")
        return rc, path


def prepare_window(pid, bucket: str | None, reclaim: bool = True) -> tuple:
    """cc 가 켜기 직전에 부른다. (종료코드, CLAUDE_CONFIG_DIR 로 쓸 폴더 또는 None).

    자리를 준비한 뒤(prepare) 이 창 전용 폴더를 만들어 돌려준다. 창 폴더를 못 쓰는 경우(꺼 둠,
    1년 토큰 아님, 폴더 만들기 실패)에는 예전처럼 자리 폴더를 돌려준다.
    """
    try:
        seed_store(bucket)
    except Exception as e:
        log(f"자리 {bucket}: 저장본 심기 실패({type(e).__name__})")
    rc, path = prepare(bucket, reclaim=reclaim)
    if not path or not windows_enabled():
        return rc, path
    try:
        if not _long_lived(_load(live_path(bucket))):
            log(f"창 {pid}: {bucket} 자리 자격이 1년 토큰이 아니라 창 폴더 없이 자리 폴더로 켠다(모델을 섞어 쓰면 한 계정에 묶인다)")
            return rc, path
        d = win_dir(pid)
        if d.is_dir() and not _win_owner_alive(d):
            close_window(pid)   # 같은 번호를 쓰던 옛 창의 폴더가 남아 있다
        _fill_win_dir(d, slot_dir(bucket))
        _write_atomic(d / WIN_SLOT_FILE, str(bucket))
        with st.with_lock():
            state = st.load_state()
            sync_window(state, pid, bucket, force=True)   # 새로 켜는 창은 자리 계정 고르기를 따른다
        if _load(d / CRED_NAME) is None:
            return rc, path
        return rc, str(d)
    except Exception as e:
        log(f"창 {pid}: 창 폴더 준비 실패({type(e).__name__}: {e}). 자리 폴더로 켠다")
        return rc, path


def _merge3(base, mine, latest):
    """`base`→`mine` 으로 바뀐 것만 `latest` 에 얹은 새 dict. 사전 값은 안쪽까지 같은 규칙으로 합친다.
    mine 이 안 건드린 키는 latest 것 그대로(다른 창이 그사이 바꾼 것을 지킨다)."""
    out = dict(latest)
    for k in set(base) | set(mine):
        if k in mine and k in base and mine[k] == base[k]:
            continue
        if k not in mine:
            out.pop(k, None)   # 이 창이 지웠다
        elif isinstance(mine[k], dict) and isinstance(out.get(k), dict):
            out[k] = _merge3(base[k] if isinstance(base.get(k), dict) else {}, mine[k], out[k])
        else:
            out[k] = mine[k]
    return out


def _keep_trust(latest: dict, out: dict) -> None:
    """자리 설정에서 신뢰한 폴더는 창이 신뢰를 내려도 그대로 둔다(새로 신뢰한 것은 _merge3 가 합친다).

    claude 는 홈 폴더 신뢰를 그 창 안에서만 쓰고 파일에는 False 로 남긴다. 그 값을 합치면 그 뒤 켜는 창마다
    신뢰 물음이 뜨고 눌러도 안 풀린다(2026-12-15 Opus 자리에서 실제로 일어남).
    """
    lp, op = latest.get("projects"), out.get("projects")
    if not isinstance(lp, dict) or not isinstance(op, dict):
        return
    for k, v in lp.items():
        o = op.get(k)
        if isinstance(v, dict) and v.get("hasTrustDialogAccepted") is True and isinstance(o, dict):
            op[k] = {**o, "hasTrustDialogAccepted": True}


def _load_strict(path: Path) -> dict:
    """설정 파일을 사전으로 읽는다. 못 읽거나(다른 프로그램이 쥠) 깨졌거나 사전이 아니면 OSError."""
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise OSError(f"{path.name} 을 해석하지 못함({type(e).__name__})") from e
    if not isinstance(obj, dict):
        raise OSError(f"{path.name} 이 설정 꼴이 아님")
    return obj


def _merge_cfg_back(src: Path, base_path: Path, dst: Path) -> bool:
    """창의 .claude.json 에서 켠 뒤 바뀐 것만 자리 폴더 설정에 합친다. 썼으면 True.

    여러 창이 거의 동시에 닫혀도 서로 덮지 않게 자리 폴더에 잠금 파일을 두고 그 안에서 읽고 쓴다
    (계정 교체 잠금은 다시 못 잡는다: 창 치우기가 그 잠금 안에서도 불린다). 켤 때 사본이 없는 옛 창은
    창에 있는 값을 전부 바뀐 것으로 본다(그래도 자리에만 있는 키는 남는다). 계정 표시는 자리 것 그대로.
    """
    text = src.read_text(encoding="utf-8")   # 못 읽으면 OSError: 부르는 쪽이 창 폴더를 남기고 다음 정리 때 다시 한다
    try:
        mine = json.loads(text)
    except ValueError:
        return False   # 창의 설정이 깨졌다. 돌려놓을 것이 없다(남겨 봐야 다음에도 못 읽는다)
    if not isinstance(mine, dict):
        return False
    base = _load(base_path)
    base = base if isinstance(base, dict) else {}
    mine, base = dict(mine), dict(base)
    mine.pop("oauthAccount", None)
    base.pop("oauthAccount", None)
    if mine == base:
        return False
    lock, fd = dst.with_name(dst.name + ".merge-lock"), None
    deadline = time.time() + 5
    while fd is None:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except OSError:
            try:
                if time.time() - lock.stat().st_mtime > 30:
                    lock.unlink()   # 죽은 프로세스가 남긴 잠금
                    continue
            except OSError:
                pass
            if time.time() > deadline:
                break   # 못 잡아도 합치기는 한다(통째 덮기보다 낫다)
            time.sleep(0.05)
    try:
        # 자리 설정이 "없다" 와 "지금 못 읽는다" 를 가른다. 못 읽은 것을 빈 설정으로 보고 쓰면 이 창이 바꾼 값만
        # 남고 나머지 설정이 전부 사라진다(코덱스 검수 2026-12-14: PermissionError 로 재현)
        latest = _load_strict(dst) if dst.exists() else {}
        out = _merge3(base, mine, latest)
        _keep_trust(latest, out)
        _write_atomic(dst, json.dumps(out))
        return True
    finally:
        if fd is not None:
            os.close(fd)
            try:
                lock.unlink()
            except OSError:
                pass


def window_synced(pid, slot: str) -> bool:
    """창 폴더의 자격이 지금 `slot` 자리 계정의 자격과 같은가(옮기기가 실제로 적용됐는지 확인용)."""
    try:
        d = _win_path(pid)
        mine, live = _load(d / CRED_NAME), _load(live_path(slot))
        return bool(isinstance(mine, dict) and isinstance(live, dict)
                    and sa._obj_fingerprint(mine) == sa._obj_fingerprint(live))
    except Exception:
        return False


def close_window(pid) -> bool:
    """창이 끝났다: 바뀐 설정과 기록을 자리 폴더로 돌려놓고 창 폴더를 치운다. 치웠으면 True.

    **통째 지우기(rmtree)는 쓰지 않는다.** 안의 폴더는 ~/.claude 로 가는 연결이라 따라 들어가 지우면
    기록 전체가 사라진다. 연결은 연결만 떼고(rmdir), 파일만 지우고, 진짜 폴더는 자리 폴더로 옮긴다.
    """
    try:
        d = _win_path(pid)
    except (TypeError, ValueError):
        return False
    if not d.is_dir() or win_of_dir(d) is None:
        return False
    meta = _load(d / WIN_SEED_FILE) or {}
    keep_why = ""   # 설정·기록을 자리 폴더로 못 돌려놓은 까닭. 있으면 창 폴더를 안 치운다
    seed_file_ok = bool(meta.get("seed"))   # .seed 가 제대로 있을 때만 옮긴 위치를 거기 적는다
    seed = Path(meta["seed"]) if meta.get("seed") else None
    if seed is None or not seed.is_dir():
        b = win_slot(d)
        seed = slot_dir(b) if b else None
    if seed is not None and seed.is_dir():
        for name in WIN_COPY:
            src, dst = d / name, seed / name
            try:
                if name == ".claude.json":
                    # 통째로 덮으면 먼저 닫힌 다른 창이 남긴 변경이 사라진다(두 창이 다른 프로젝트 항목을 고친 뒤
                    # 차례로 닫으면 뒤 창 것만 남았다. 코덱스 검수 2026-11-30). 켤 때 사본과 달라진 것만 합친다
                    if src.exists():
                        _merge_cfg_back(src, d / WIN_CFG_BASE, dst)
                    continue
                if src.exists() and (not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime + 1):
                    shutil.copy2(src, dst)
            except OSError as e:
                # 다른 프로그램이 자리 파일을 쥐고 있으면 바꾸기가 거절된다. 그대로 지우면 창에서 바꾼 설정이
                # 사라지므로 폴더를 남기고 다음 정리 때 다시 한다(코덱스 검수 2026-12-14)
                keep_why = keep_why or f"{name} 을 자리 폴더로 못 돌려놓음({type(e).__name__})"
        src, dst = d / "history.jsonl", seed / "history.jsonl"
        try:
            moved_to = None   # 여기까지는 자리로 옮겼다(창 기록 파일 안의 위치)
            if src.exists() and not dst.exists():
                shutil.copy2(src, dst)   # 자리에 기록 파일이 없던 때 켠 창: 창의 기록이 곧 전부다
                moved_to = src.stat().st_size
            elif src.exists() and not os.path.samefile(src, dst):
                start = int(meta.get("history") or 0)
                with open(src, "rb") as f:   # 묶음이 끊겼다(claude 가 새 파일로 바꿔 씀). 덧붙은 만큼만 옮긴다
                    f.seek(start)
                    tail = f.read()
                if tail:
                    # 묶여 있는 동안 claude 가 덧붙인 줄은 자리 파일에도 이미 있다. 그 뒤 창 쪽 파일이 새 파일로
                    # 바뀌면 같은 줄을 또 넣게 되므로 자리 파일에 없는 줄만 덧붙인다(코덱스 검수 2026-12-14)
                    have = set(dst.read_bytes().splitlines())
                    fresh = [ln for ln in tail.splitlines() if ln.strip() and ln not in have]
                    if fresh:
                        with open(dst, "ab") as f:
                            f.write(b"\n".join(fresh) + b"\n")
                    moved_to = start + len(tail)
            if moved_to is not None and seed_file_ok:
                # 다른 까닭으로 폴더가 남아 다음 정리가 다시 돌 때 같은 줄을 또 덧붙이지 않게 옮긴 위치를 적어 둔다
                # (코덱스 검수 2026-12-14: 설정 복사만 실패한 뒤 재시도하면 기록이 두 번 들어갔다)
                meta["history"] = moved_to
                _write_atomic(d / WIN_SEED_FILE, json.dumps(meta))
        except OSError as e:
            keep_why = keep_why or f"입력 기록을 자리 폴더로 못 옮김({type(e).__name__})"   # 창의 기록 사본을 지우지 않는다
    elif (d / "history.jsonl").exists():
        keep_why = "돌려놓을 자리 폴더를 못 찾음"
    if keep_why:
        # 아무것도 지우지 않고 둔다(.seed 를 지우면 다음 정리가 돌려놓을 곳을 못 찾는다). 다음 정리 때 다시 해 본다
        log(f"창 {pid}: {keep_why}. 창 폴더를 그대로 둔다({d})")
        return False
    left = False
    for p in list(d.iterdir()):
        try:
            if _is_link(p):
                if p.is_dir():
                    os.rmdir(p)
                else:
                    p.unlink()
            elif p.is_dir():
                if seed is not None and not (seed / p.name).exists():
                    shutil.move(str(p), str(seed / p.name))
                else:
                    left = True
            else:
                p.unlink()
        except OSError:
            left = True
    if left:
        log(f"창 {pid}: 창 폴더에 옮기지 못한 것이 남아 폴더를 그대로 둔다({d})")
        return False
    try:
        d.rmdir()
    except OSError:
        return False
    return True


def sweep_windows(state: dict) -> list:
    """주인 없는 창 폴더를 치운다(셸을 X 로 닫으면 cc 의 정리가 안 돈다). 치운 번호 목록."""
    root = POOL_ROOT / WIN_SUB
    if not root.is_dir():
        return []
    claims = st._clean_claims(state.get("session_claims"))
    out, now = [], time.time()
    for d in root.iterdir():
        if not d.is_dir():
            continue
        if _win_owner_alive(d):
            continue   # 셸이 살아 있으면 표시가 없거나 오래 쉬었어도 안 치운다(밤새 둔 창이 죽는다)
        if close_window(str(d)):
            out.append(win_owner(d) or d.name)
    return out


# ── 상태 ─────────────────────────────────────────────────────────────────────

def _slots(state: dict) -> dict:
    box = state.get("slots")
    if not isinstance(box, dict):
        box = {}
        state["slots"] = box
    return box


def slot_current(state: dict, bucket: str) -> str | None:
    cur = (_slots(state).get(bucket) or {}).get("current")
    return str(cur) if cur else None


def slot_claims(state: dict, bucket: str, now: float | None = None) -> list:
    """그 자리에서 떠 있는 창들의 프로세스 번호."""
    now = time.time() if now is None else now
    out = []
    for key, item in st._clean_claims(state.get("session_claims")).items():
        if item.get("slot") != bucket:
            continue
        if now - item["at"] > st.CLAIM_MAX_AGE or not st._pid_alive(key):
            continue
        if st._same_process(key, item.get("started")) is False:
            continue
        out.append(key)
    return _has_window(out)


def _has_window(keys: list, procs: dict | None = None) -> list:
    """표시 번호 중 지금 claude 창이 딸린 것만. 프로세스 목록을 못 읽으면 그대로 돌려준다.

    cc 는 창 표시를 셸 번호로 적는다. 창이 끝날 때 표시 지우기(--unclaim)가 잠금 대기로 실패하면
    셸이 살아 있는 동안 표시가 남고, 정리하는 곳이 그 시각을 계속 새로 찍어 준다(2026-09-13 검수 지적).
    그 유령 표시의 칸이 자리 계정 고르기를 좁히지 않게, 번호가 claude 자체이거나 claude 자식을 둔 셸일 때만 센다.
    """
    if not keys or (procs is None and os.name != "nt"):
        return keys
    if procs is None:
        try:
            import session_nudge as sn
            procs = sn._process_table()
        except Exception:
            return keys
    shells = {pp for pp, exe in procs.values() if exe == "claude.exe"}
    return [k for k in keys
            if int(k) in shells or (procs.get(int(k)) or (0, ""))[1] == "claude.exe"]


def slot_buckets(state: dict, bucket: str, now: float | None = None) -> tuple:
    """그 자리 계정이 채워 줘야 하는 모델 칸: 자리 칸 + 그 자리 창들이 지금 쓰는 칸.

    자리는 켤 때 모델로 정해지고 창 안에서 /model 로 바꿔도 안 옮긴다. 그래서 Fable 자리에 Opus 로
    바꾼 창이 앉아 있을 수 있다. 창의 칸은 상태줄이 /model 변경 때 표시를 갱신해 둔다.
    """
    names = [str(bucket)]
    claims = st._clean_claims(state.get("session_claims"))
    for key in slot_claims(state, bucket, now):
        name = (claims.get(key) or {}).get("bucket")
        if name and name not in names:
            names.append(name)
    return tuple(names)


# ── 자격 ─────────────────────────────────────────────────────────────────────

def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _read_usage(bucket: str, label: str):
    """자리 저장본으로 사용량을 읽는다. 그 저장본이 지금 자리에 꽂힌 자격과 같으면 재발급하지 않는다.

    꽂힌 자격은 창(claude)이 스스로 갱신한다. 여기서 같은 재발급 열쇠로 먼저 갱신하면 창이 든 열쇠가
    폐기돼 창이 Login expired 로 멈춘다(2026-07-31 Mac 봇, 2026-10-14 Opus 자리). 공용 계정은
    get_usage_for(is_current=True) 로 같은 규칙을 지키는데 자리 쪽은 이 구분이 없었다.
    """
    store = store_path(bucket, label)
    lv = _load(live_path(bucket))
    in_use = lv is not None and sa._obj_fingerprint(lv) == sa._obj_fingerprint(_load(store))
    # 잠금 밖 미리 읽기(_prefetch) 중에는 재발급하지 않는다. "꽂혀 있나" 를 본 뒤 조회가 끝나기 전에 그 계정이
    # 새 창에 꽂히면, 401 뒤 재발급이 방금 켜진 창의 열쇠를 폐기한다(코덱스 검수 2026-12-14).
    # 재발급이 필요하면 잠금 안의 조회(ensure 본문)가 꽂혔는지 다시 보고 한다
    pre = getattr(_NO_REFRESH, "on", False)
    u = usage_check.get_usage_for(store, is_current=False, allow_refresh=not in_use and not pre)
    if pre and u is None and usage_check.last_status == 401:
        # 미리 읽기가 받은 만료(401)를 60초 기억에 남기면 잠금 안의 조회가 통신 없이 실패로 끝나 재발급을 안 한다
        # (코덱스 검수 2026-12-14). 기억을 지워 잠금 안에서 한 번 다시 묻고, 꽂혀 있지 않으면 거기서 재발급한다
        usage_check.forget_fail(store)
    return u


_NO_REFRESH = threading.local()   # _prefetch 가 도는 동안만 on=True


def sync_creds(bucket: str, label: str | None) -> str:
    """자리의 살아있는 자격과 저장본을 같은 값(더 새 것)으로 맞춘다. 기록용 한 줄.

    claude 가 자리 안에서 자격을 갱신하면 저장본은 낡는다(되저장). 반대로 순환기가 저장본을
    갱신(401 뒤 재발급)했으면 자리로 밀어 넣는다 — 떠 있는 창은 파일이 바뀌면 다시 읽는다.
    """
    if not label:
        return "자리 계정을 몰라 맞추지 않음"
    live, store = live_path(bucket), store_path(bucket, label)
    lv, sv = _load(live), _load(store)
    if lv is None and sv is None:
        return "둘 다 없음"
    if lv is not None and sa._obj_fingerprint(lv) == sa._obj_fingerprint(sv) \
            and sa._issued_at(lv) == sa._issued_at(sv):
        return f"'{label}' 변화 없음"
    # 저장본이 다른 라벨의 저장본과 같은 자격이면 라벨이 섞인 것이다 — 덮어쓰지 않는다
    if lv is not None:
        for other in stored_labels(bucket):
            if other != label and sa._obj_fingerprint(_load(store_path(bucket, other))) == sa._obj_fingerprint(lv):
                return f"자리 자격이 '{label}' 이 아니라 '{other}' 저장본과 같아 되저장 안 함"
    if sv is not None and lv is not None and sa._keeps_long(store, lv):
        _put_live(bucket, sv)   # 저장본이 1년 토큰이면 그걸 자리로 밀어 넣는다(30일 열쇠로 되저장하지 않음, 코덱스 검수 2026-11-17)
        return f"'{label}' 저장본이 1년 토큰이라 자리에 밀어 넣음"
    if sv is None or (lv is not None and sa._issued_at(lv) >= sa._issued_at(sv)):
        prev = store.parent / "prev"
        prev.mkdir(parents=True, exist_ok=True)
        if store.exists():
            shutil.copy2(store, prev / store.name)
        sa._write_owner_only(store, lv, keep_long=True)
        return f"'{label}' 갱신분을 저장본에 되저장"
    _put_live(bucket, sv)
    return f"'{label}' 저장본이 더 새로워 자리에 밀어 넣음"


def _put_live(bucket: str, obj) -> None:
    """자리의 자격 파일을 한 번에 바꿔 끼운다(떠 있는 창이 반쯤 쓰인 파일을 읽지 않게)."""
    d = slot_dir(bucket)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / (".credentials.swap")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(obj))
    os.replace(tmp, live_path(bucket))


def _patch_account(bucket: str, label: str) -> None:
    """자리 폴더의 .claude.json 에 적힌 계정 정보를 그 라벨 것으로 맞춘다(표시용, 실패해도 무방)."""
    info = _load(account_path(bucket, label))
    cfg_path = slot_dir(bucket) / ".claude.json"
    cfg = _load(cfg_path)
    if not isinstance(info, dict) or not isinstance(cfg, dict):
        return
    cfg["oauthAccount"] = info
    try:
        tmp = cfg_path.with_suffix(".json.swap")
        tmp.write_text(json.dumps(cfg), encoding="utf-8")
        os.replace(tmp, cfg_path)
    except OSError:
        pass


FRESH_BEFORE_SWITCH = 1800   # 접근 열쇠가 이 초보다 덜 남은 저장본은 끼우기 전에 갱신한다


def switch(state: dict, bucket: str, label: str, reason: str = "") -> bool:
    """자리의 계정을 바꾼다(잠금 안에서 부른다). 성공하면 True."""
    src = store_path(bucket, label)
    obj = _load(src)
    if not isinstance(obj, dict) or not (obj.get("claudeAiOauth") or {}).get("refreshToken"):
        log(f"자리 {bucket}: '{label}' 저장본이 없거나 깨져 갈아끼우지 못함")
        return False
    # 접근 열쇠가 곧 끝나는 저장본을 그대로 끼우면 창(claude)과 순환기가 같은 재발급 열쇠로 동시에
    # 갱신한다. 열쇠는 쓸 때마다 바뀌므로 진 쪽은 폐기된 열쇠를 들게 되고, 창이 지면 Login expired 로
    # 멈춘다(2026-10-14 08:24 Opus 자리 B → A). 아직 아무도 안 쓰는 저장본일 때 여기서 먼저 갱신한다.
    exp = int((obj.get("claudeAiOauth") or {}).get("expiresAt") or 0) / 1000
    if exp - time.time() < FRESH_BEFORE_SWITCH:
        import cred_refresh
        if cred_refresh.refresh_file(src):
            obj = _load(src)
            log(f"자리 {bucket}: '{label}' 저장본 열쇠가 낡아 끼우기 전에 갱신")
        elif exp <= time.time():
            why = cred_refresh.last_error
            log(f"자리 {bucket}: '{label}' 저장본 열쇠가 끝났고 갱신도 실패({why}). 끼우지 않음")
            _login_alert(bucket, label, f"자격 만료, 갱신도 실패({why})")
            return False
    leaving = slot_current(state, bucket)
    if leaving and leaving != label:
        log(f"자리 {bucket}: [save-back] {sync_creds(bucket, leaving)}")
    ensure_dir(bucket)
    _put_live(bucket, obj)
    _patch_account(bucket, label)
    _slots(state)[bucket] = {"current": label, "since": time.time()}
    st._push_history(state, label, f"slot:{bucket}", reason or f"{leaving} → {label}")
    log(f"자리 {bucket}: '{leaving or '없음'}' → '{label}' ({reason or '교체'})")
    return True


# ── 고르기·확인 ───────────────────────────────────────────────────────────────

def pick(state: dict, bucket: str, exclude: str | None = None, now: float | None = None,
         need=None, skip=()) -> str | None:
    """그 자리에 앉힐 계정. 저장본이 있고, 계정도 `need` 칸(안 주면 자리 칸)도 안 막힌 것 중 앞순위."""
    now = time.time() if now is None else now
    need = tuple(need or (bucket,))
    cands = [l for l in stored_labels(bucket)
             if l != exclude and l not in skip and not st.is_blocked(state, label=l, now=now)
             and not st.is_scoped_blocked(state, l, need, now)]
    order = st.priority_order(state, cands, now)
    return order[0] if order else None


def _dead(state: dict, bucket: str, names, now: float | None = None) -> set:
    """그 칸들 중 이 자리 저장본 계정 **전부**에서 기록상 막힌 칸. 조회 없이 기록만 본다.

    그 칸은 어느 계정으로 가도 못 쓰니 고르는 조건에서 뺀다. 빼지 않으면 Fable 이 네 계정 모두
    바닥난 날 Fable 자리의 Opus 창까지 살릴 계정을 못 찾는다(2026-09-13). 지금 계정만 그 칸을
    쓸 수 있으면 막힌 게 아니므로 빠지지 않는다. claude_pool._dead_everywhere 와 같은 기준이다.
    """
    now = time.time() if now is None else now
    labels = [l for l in stored_labels(bucket) if not st.is_blocked(state, label=l, now=now)]
    return {n for n in names if all(st.is_scoped_blocked(state, l, n, now) for l in labels)}


def _need(state: dict, bucket: str, wanted) -> tuple:
    """자리 계정이 채워야 하는 칸 중 어딘가에서는 쓸 수 있는 칸(순서 유지)."""
    dead = _dead(state, bucket, wanted)
    return tuple(n for n in wanted if n not in dead)


def _revive(state: dict, bucket: str, below: float, need=None) -> list:
    """저장본이 있는데 기록상 막힌 계정 중 실제로는 `need` 칸(안 주면 자리 칸)이 다 열린 것을 풀어 준다.

    계정마다 사용량은 한 번만 읽는다(조회가 429 로 막히는 날이 잦다).
    """
    if usage_check is None:
        return []
    need = tuple(need or (bucket,))
    freed = []
    now = time.time()
    for l in stored_labels(bucket):
        if not (st.is_blocked(state, label=l, now=now) or st.is_scoped_blocked(state, l, need, now)):
            continue
        u = _read_usage(bucket, l)
        if not u:
            continue
        if any(usage_check.which_limit(u, threshold=below, bucket=n) for n in need):
            continue
        # 공유 칠판까지 지운다. 이 상태만 고치면 다음 병합(prune_blocked)이 막힘을 도로 살려,
        # "실제로 열려 있어 막힘을 풉니다" 를 매번 찍고도 그 계정을 못 고른다(2026-10-21 D).
        for n in need:
            st.clear_scoped_bucket(state, l, n)
        if not st.clear_account_block(state, l, now):
            blocked = dict(state.get("blocked") or {})
            blocked.pop(l, None)
            state["blocked"] = blocked
        freed.append(l)
        log(f"자리 {bucket}: '{l}' 는 실제로 열려 있어 막힘을 풉니다({', '.join(need)})")
    return freed


ENSURE_SWITCHED = 3
# 곧 사라질 한도 먼저(2026-11-27 사용자 결정): 주간 초기화가 이 초 안에 오는 계정에 자리 칸이 남아 있으면,
# 이 자리 창이 /model 로 고른 다른 칸(예: Opus 자리의 Fable 창)이 그 계정에서 바닥이어도 그쪽으로 옮긴다.
# 그 창들은 초기화까지 그 칸을 못 쓴다. 초기화가 더 먼 계정 때문에는 창을 멈추지 않는다.
EXPIRING_SOON = 0   # 2026-11-27 02:40 끔(0): 섞인 Fable 창이 멈추자 사용자가 "있는 계정 찾아 연결해야지" 라고 함. 창 전용 폴더가 이 문제를 풀었다. 켜려면 12 * 3600
TEND_RECLAIM_GAP = 900   # 창 지키기가 "초기화 이른 계정으로 되돌리기" 를 다시 보는 간격(초)


def _held(state: dict, bucket: str, cur: str | None, now: float | None = None) -> bool:
    """자리 계정이 '곧 사라질 한도 먼저' 로 앉힌 계정이고 그 초기화가 아직 안 지났나.

    참인 동안은 자리 칸만 보고 이 계정을 지킨다. 다른 칸까지 보면 창 지키기가 3분 안에 도로 밀어낸다.
    """
    now = time.time() if now is None else now
    box = _slots(state).get(bucket) or {}
    try:
        until = float(box.get("expiring_until") or 0)
    except (TypeError, ValueError):
        until = 0.0
    return bool(cur) and box.get("expiring") == cur and until > now
# 되돌릴 계정의 그 칸 사용량 상한. claude_pool.PREEMPT_PCT(97) 와 같아야 한다. 이보다 높은
# 계정으로 되돌리면 창 지키기가 3분 안에 도로 밀어내 켤 때마다 왕복한다.
RECLAIM_MAX_PCT = 97.0


# 재발급이 거절돼 다시 로그인해야만 풀리는 사유(cred_refresh.last_error 의 종류). "다른 곳에서 갱신 중"과
# 통신 오류는 잠깐이라 뺀다.
_LOGIN_DEAD = ("재발급 열쇠 없음 또는 만료", "갱신 거절(HTTP 4", "다시 로그인해야")


def _login_alert(bucket: str, label: str, why) -> None:
    """자리에 앉은 계정의 자리용 로그인이 죽었으면 바로 알리고, 읽히면 표시를 지운다(why=None).
    2026-10-13: Fable 자리가 D 로 넘어갔는데 D 자리용 로그인이 이틀 전에 죽어 있었다. 기록에는
    "못 읽어 그대로 둔다" 한 줄뿐이고 그 자리 창 4개가 Login expired 로 멈춘 뒤에야 사람이 알았다.
    auto_relogin 은 30일 만료만 보고, cred_watch 는 공용 저장본 이름만 봐서 둘 다 못 잡는다."""
    if os.environ.get("AIROTATOR_NO_ALERT"):
        return
    try:
        ops = str(Path.home() / ".claude" / "ops")
        if ops not in sys.path:
            sys.path.insert(0, ops)
        import stuck_alert
        key = f"ai-rotator-slot-login-{bucket}-{label}"
        if why is None:
            stuck_alert.clear_stuck(key)
            return
        if "갱신도 실패" not in why or not any(w in why for w in _LOGIN_DEAD):
            # 다시 로그인한 직후엔 사용량 조회가 429 로 한동안 막힌다. 접근 열쇠가 아직 살아 있으면 복구로 본다.
            o = (_load(store_path(bucket, label)) or {}).get("claudeAiOauth") or {}
            if int(o.get("expiresAt") or 0) / 1000 > time.time():
                stuck_alert.clear_stuck(key)
            return
        stuck_alert.report_stuck(
            key, f"클로드 {bucket} 창의 '{label}' 계정 로그인",
            f"{bucket} 창들이 쓰는 '{label}' 계정 로그인이 만료됐고 갱신도 거절됩니다",
            hours=0, repeat_hours=6, last_ok="",
            headline=f"{bucket} 로 켠 클로드 창들이 Login expired 로 멈춥니다. '{label}' 계정 로그인이 죽었습니다.",
            howto=("할 일: 본체 PowerShell 에서 아래 두 줄을 실행하고, 계정 창이 뜨면 그 계정을 한 번 누릅니다. "
                   f"3분 안에 창들이 다시 됩니다.\n  cd {BASE}\n"
                   f"  python relogin.py --slot {bucket} {label}"))
    except Exception as e:
        log(f"자리 {bucket}: '{label}' 로그인 알림 중 오류({type(e).__name__})")


def _exhausted_kinds(state: dict, cur: str, bucket: str, threshold: float, names=None) -> tuple:
    """자리 계정의 사용량을 한 번 읽어 칸마다 바닥났는지. ({칸: 종류}, 읽었는지). 바닥난 칸만 담는다."""
    names = tuple(names or (bucket,))
    u = _read_usage(bucket, cur)
    _login_alert(bucket, cur, None if u else str(getattr(usage_check, "last_error", None) or ""))
    if not u:
        # 못 읽었다. 기록상 막혀 있으면 기록으로 갈아탄다(2026-09-12 사고와 같은 갈래).
        if st.is_blocked(state, cur):
            return {n: "blocked" for n in names}, False
        got = {n: "model:" + n for n in names
               if st.is_scoped_blocked(state, cur, n) or seen_full(state, cur, n)}
        if not got:
            log(f"자리 {bucket}: '{cur}' 사용량을 못 읽어 그대로 둔다"
                f"(사유={getattr(usage_check, 'last_error', None)})")
        return got, False
    st.note_weekly_reset(state, cur, u.get("weekly_reset"))
    st.note_usage(state, cur, u)
    out = {}
    for n in names:
        kind = usage_check.which_limit(u, threshold=threshold, bucket=n)
        if kind:
            _mark_exhausted(state, cur, n if kind.startswith("model:") else bucket, kind, u)
            out[n] = kind
    return out, True


def _mark_exhausted(state: dict, label: str, bucket: str, kind, u: dict) -> None:
    """읽은 사용량이 한도라면 그 종류대로 기록에 막아 둔다(이미 막혀 있으면 그대로)."""
    if not kind or (st.is_scoped_blocked(state, label, bucket) if kind.startswith("model:")
                    else st.is_blocked(state, label)):
        return
    if kind.startswith("model:"):
        until = usage_check.scoped_reset(u, bucket)
        st.mark_scoped_blocked(state, label, bucket,
                               until or (time.time() + limit_detect.DEFAULT_COOLDOWN))
    else:
        until = u.get("weekly_reset") if kind == "weekly" else u.get("session_reset")
        st.mark_blocked(state, label, until or (time.time() + limit_detect.DEFAULT_COOLDOWN),
                        f"{'주간' if kind == 'weekly' else '세션(5시간)'} 한도 소진(자리 {bucket})")


def _earlier_than(state: dict, bucket: str, cur: str, now: float | None = None, need=None) -> list:
    """지금 자리 계정보다 주간 초기화가 이른 계정들(이른 순). 기록상 막힌 것은 뺀다.

    순서는 priority_order 한 벌을 그대로 쓴다(초기화가 이른 것부터, 시각을 모르면 뒤로).
    지금 계정이 기록상 막혀 있으면 되돌리기가 아니라 일반 교체가 처리하므로 빈 목록.
    `need` 는 채울 칸(안 주면 자리 칸). 그 칸 중 하나라도 막힌 계정은 뺀다.
    """
    now = time.time() if now is None else now
    need = tuple(need or (bucket,))
    cands = [l for l in stored_labels(bucket)
             if not st.is_blocked(state, label=l, now=now)
             and not st.is_scoped_blocked(state, l, need, now)]
    order = st.priority_order(state, cands, now)
    if cur not in order:
        return []
    return order[:order.index(cur)]


def _reclaim(state: dict, bucket: str, cur: str, need=None) -> str | None:
    """켤 때: 초기화가 이른 계정이 채울 칸을 아직 다 쓸 수 있으면 그쪽으로 옮긴다. 옮긴 라벨 또는 None.

    기록만 믿고 옮기지 않는다. 후보의 사용량을 실제로 읽어 채울 칸(`need`, 안 주면 자리 칸)이 전부
    RECLAIM_MAX_PCT 미만일 때만 옮긴다(막힌 걸 모르고 옮기면 첫 요청부터 거절받고 다시 갈아탄다.
    자리의 다른 창 칸을 빼먹으면 창 지키기가 3분 안에 도로 밀어내 켤 때마다 왕복한다). 읽은 값이
    한도면 기록에 막아 두어 다음 켤 때는 안 읽는다. 못 읽은 후보(429 등)는 건너뛰고 다음 후보를 본다.
    """
    need = tuple(need or (bucket,))
    for cand in _earlier_than(state, bucket, cur, need=need):
        u = _read_usage(bucket, cand)
        if not u:
            log(f"자리 {bucket}: 초기화가 이른 '{cand}' 사용량을 못 읽어 되돌리지 않는다"
                f"(사유={getattr(usage_check, 'last_error', None)})")
            continue
        st.note_weekly_reset(state, cand, u.get("weekly_reset"))
        st.note_usage(state, cand, u)
        bad = [(n, k) for n in need
               for k in [usage_check.which_limit(u, threshold=RECLAIM_MAX_PCT, bucket=n)] if k]
        if bad:
            for n, kind in bad:
                _mark_exhausted(state, cand, n if kind.startswith("model:") else bucket, kind, u)
            continue
        # 방금 읽은 초기화 시각으로 다시 견줘 본다(기록이 낡아 앞섰던 것일 수 있다)
        if st.priority_order(state, [cand, cur])[0] != cand:
            continue
        if switch(state, bucket, cand, "주간 초기화가 이른 계정으로 되돌림"):
            return cand
    return _reclaim_expiring(state, bucket, cur, need)


def _reclaim_expiring(state: dict, bucket: str, cur: str, need) -> str | None:
    """곧 사라질 한도 먼저: 채울 칸을 다 채우는 이른 계정이 없을 때, EXPIRING_SOON 안에 초기화되는
    이른 계정에 자리 칸이 남아 있으면 자리 칸만 보고 옮긴다. 옮긴 라벨 또는 None.

    2026-11-27 실사고: Opus 자리에 Fable 로 바꾼 창 2개가 섞여 있어, 주간 26% 가 남고 7시간 뒤
    초기화되는 C(Fable 100%)가 후보에서 빠지고 Opus 창 3개까지 초기화가 가장 늦은 E 를 깎았다.
    """
    others = [n for n in need if n != bucket]
    if not others or bucket not in need:
        return None
    now = time.time()
    resets = state.get("weekly_reset") or {}
    for cand in _earlier_than(state, bucket, cur, now, need=(bucket,)):
        try:
            r = float(resets.get(cand) or 0)
        except (TypeError, ValueError):
            continue
        if not (now < r <= now + EXPIRING_SOON):
            continue
        u = _read_usage(bucket, cand)
        if not u:
            continue
        st.note_weekly_reset(state, cand, u.get("weekly_reset"))
        st.note_usage(state, cand, u)
        kind = usage_check.which_limit(u, threshold=RECLAIM_MAX_PCT, bucket=bucket)
        if kind:
            _mark_exhausted(state, cand, bucket, kind, u)
            continue
        r = float(u.get("weekly_reset") or 0)   # 방금 읽은 시각으로 다시 본다
        if not (now < r <= now + EXPIRING_SOON) or st.priority_order(state, [cand, cur])[0] != cand:
            continue
        lost = [n for n in others if usage_check.which_limit(u, threshold=RECLAIM_MAX_PCT, bucket=n)]
        if not switch(state, bucket, cand, "곧 초기화되는 계정의 남은 한도 먼저"):
            continue
        box = _slots(state)[bucket]
        box["expiring"], box["expiring_until"], box["expiring_lost"] = cand, r, lost
        log(f"자리 {bucket}: '{cand}' 가 {time.strftime('%m/%d %H:%M', time.localtime(r))} 에 초기화되므로 남은 "
            f"{bucket} 한도를 먼저 씁니다. 이 자리의 {', '.join(lost) or '다른'} 칸 창은 그때까지 그 모델을 못 씁니다")
        return cand
    return None


LAST_RESORT_GAP = 600   # 마지막 수단이 빈손이었으면 이만큼(초) 다시 안 읽는다(429 방지)


def seen_full(state: dict, label: str, bucket: str, now: float | None = None) -> bool:
    """마지막으로 읽은 사용량(usage_seen)에서 그 칸이 100% 였고 그 칸 초기화 시각이 아직 안 지났나.

    usage_seen 은 원래 보여주기 전용이지만 이 판단만은 낡아도 맞다: 사용량은 초기화 전까지 줄지
    않으므로 초기화 전에 읽힌 100% 는 초기화까지 그대로다. 바닥난 계정은 조회가 429 로 막히는 일이
    잦아(2026-09-23 실측: A 가 30분 넘게 429) 이 기록 없이는 마지막 수단이 영영 안 돈다.
    """
    now = time.time() if now is None else now
    ent = ((state.get("usage_seen") or {}).get(label) or {})
    sc = (ent.get("scoped") or {}).get(bucket) or {}
    pct, reset = sc.get("pct"), sc.get("reset")
    if pct is not None and float(pct) >= 100.0 and reset and float(reset) > now:
        return True
    for k, r in (("weekly_pct", "weekly_reset"), ("session_pct", "session_reset")):
        if ent.get(k) is not None and float(ent[k]) >= 100.0 and ent.get(r) and float(ent[r]) > now:
            return True
    return False


def _full_now(bucket: str, label: str, forced: bool = False, state: dict | None = None) -> bool:
    """자리 계정이 그 칸에서 **실제로** 100% 인가(미리 넘기는 97% 가 아니라). 창이 한도로 끝났으면(forced) 참.

    사용량은 2분 캐시가 있어 방금 읽은 값이면 다시 조회하지 않는다. 못 읽으면(429 등) 마지막으로 읽은
    기록(seen_full)으로 본다. 그것도 없으면 거짓(모르면 안 움직인다).
    """
    if forced:
        return True
    u = _read_usage(bucket, label)
    if u:
        return usage_check.which_limit(u, threshold=100.0, bucket=bucket) is not None
    return bool(state) and seen_full(state, label, bucket)


def _hit_full_now(state: dict, bucket: str, label: str, names) -> bool:
    """자리 계정이 `names` 칸 중 하나라도 **실제로** 100% 인가. 읽기는 자리 저장본으로(2분 캐시),
    못 읽으면 마지막으로 읽은 기록(seen_full)으로 본다. 그것도 없으면 거짓(모르면 안 움직인다)."""
    u = _read_usage(bucket, label)
    if u:
        return any(usage_check.which_limit(u, threshold=100.0, bucket=n) for n in names)
    return any(seen_full(state, label, n) for n in names)


LAST_RESORT_HOLD = 99.0  # 마지막 수단으로 앉힌 계정을 옮기는 기준(%). 97 이면 왕복, 100 이면 창이 먼저 멈춘다


def _last_resort(state: dict, bucket: str, cur: str, need=None, sort_by: str | None = None) -> str | None:
    """지금 계정이 그 칸에서 100% 인데 97% 기준으로는 갈 곳이 없을 때: 100% 미만인 계정 중 가장 여유 있는 곳.

    2026-09-23 실사고: Fable 자리 A 가 100%, B·C·D 는 97~98% 라 미리 넘김 기준(97)에 걸려 전부 막힌
    기록이었고, "갈아탈 계정이 없다" 로 창이 A 에 멈춰 있었다. 남은 2~3% 를 버린 셈이다.
    기록은 믿지 않고 실제로 읽는다. 옮겨 간 계정이 97~99% 여도 100% 가 되기 전까지는 다시 안 옮기므로
    (부르는 쪽이 _full_now 로 거른다) 왕복은 없다. 채울 칸(`need`, 어디서도 못 쓰는 칸은 이미 빠짐)이
    전부 100% 미만인 계정만 고른다. 옮긴 라벨 또는 None. 전환은 여기서 한다.
    `sort_by`: 자리 칸이 아니라 이 자리 창들이 쓰는 다른 칸(예: Opus 자리에서 /model 로 고른 Fable)이
    100% 라 부를 때 그 칸. 그 칸이 가장 여유 있는 계정을 고른다.
    """
    hit_name = sort_by or bucket
    box = _slots(state).setdefault(bucket, {})
    if time.time() - float(box.get("last_resort_at") or 0) < LAST_RESORT_GAP:
        return None
    cands = []
    for l in stored_labels(bucket):
        if l == cur:
            continue
        u = _read_usage(bucket, l)
        if not u:
            continue
        st.note_weekly_reset(state, l, u.get("weekly_reset"))
        st.note_usage(state, l, u)
        if usage_check.which_limit(u, threshold=100.0, bucket=bucket):
            continue
        # 이 자리 창들이 쓰는 다른 칸도 100% 미만이어야 한다. 아니면 그 창을 막아 다음 회차가 되밀어 왕복한다
        if any(usage_check.which_limit(u, threshold=100.0, bucket=n) for n in (need or (bucket,))):
            continue
        pct = usage_check.scoped_pct(u, hit_name)
        if pct is None and sort_by:
            continue   # 살리려는 칸의 사용률이 응답에 없으면 남았는지 모른다(코덱스 검수 2026-10-28)
        # 주간·5시간 사용률도 같이 본다. 모델 칸만 보면 주간 99% 인 계정을 "가장 여유 있다" 며 고른다
        # (2026-11-26 실사고: Opus 자리를 주간 99% B 로 옮겨 곧바로 주간 한도로 멈췄고, 주간 40% E 는 뒤로 밀렸다).
        worst = max([pct if pct is not None else 0.0]
                    + [float(v) for v in (u.get("weekly_pct"), u.get("session_pct")) if v is not None])
        cands.append((worst, l))
    if not cands:
        box["last_resort_at"] = time.time()
        return None
    order = st.priority_order(state, [c[1] for c in cands])
    cands.sort(key=lambda c: (c[0], order.index(c[1]) if c[1] in order else 99))
    pct, nxt = cands[0]
    if not switch(state, bucket, nxt, f"{hit_name} 칸 100% 소진, 마지막 수단(남은 {100 - pct:.0f}%)"):
        _slots(state).setdefault(bucket, {})["last_resort_at"] = time.time()
        return None
    # 마지막 수단으로 앉힌 계정이라고 적어 둔다. 이 계정은 97~99% 라서, 표시가 없으면 다음 창 지키기(97%)가
    # 곧바로 밀어내고 그 다음 회차가 마지막 수단으로 도로 데려와 3분마다 왕복한다(2026-11-26 실사고:
    # Opus 자리 B(주간 99%) ↔ C(Fable 100%) 를 30분 넘게 오가며 한 번에 90초씩 잠금을 쥐어
    # cc 화면이 "잠금을 60초 동안 못 얻었습니다" 로 죽었다). 다른 계정으로 바뀌면 switch() 가 표시를 지운다.
    _slots(state)[bucket]["last_resort"] = nxt
    # 옮긴 뒤에 막힌 기록(97% 에서 적힌 것)을 지운다. 안 지우면 다음 회차에 조회가 429 일 때
    # 기록만 보고 멀쩡한 이 계정을 바닥으로 본다. 방금 실제로 100% 미만을 읽었다.
    box2 = dict(state.get("scoped_blocked") or {})
    if nxt in box2 and bucket in (box2.get(nxt) or {}):
        box2[nxt] = {k: v for k, v in box2[nxt].items() if k != bucket}
        state["scoped_blocked"] = box2
    blocked = dict(state.get("blocked") or {})
    blocked.pop(nxt, None)
    state["blocked"] = blocked
    log(f"자리 {bucket}: '{cur}' 의 {hit_name} 칸이 100% 라 97% 기준을 넘은 계정 중 가장 여유 있는 "
        f"'{nxt}'(사용 {pct:.0f}%) 로 갑니다")
    return nxt


def _pick_or_revive(state: dict, bucket: str, exclude: str | None, threshold: float, need=None, skip=()):
    nxt = pick(state, bucket, exclude=exclude, need=need, skip=skip)
    if nxt is not None:
        return nxt
    box = _slots(state).setdefault(bucket, {})
    if time.time() - float(box.get("revive_at") or 0) >= 1800:
        box["revive_at"] = time.time()
        if _revive(state, bucket, threshold, need):
            nxt = pick(state, bucket, exclude=exclude, need=need, skip=skip)
    return nxt


def _prefetch(bucket: str, threshold: float, force_next: bool) -> None:
    """잠금을 잡기 전에 이번 확인에 쓸 사용량을 미리 읽어 둔다(2분 파일 임시 저장에 남는다).

    2026-11-26: ensure 가 잠금 안에서 계정마다 사용량을 조회해(한 번에 최대 10초, 재발급 뒤 한 번 더)
    잠금을 90초 넘게 잡았고, 그동안 cc 와 봇이 60초 기다리다 오류로 끝났다. 미리 읽어 두면 잠금 안의
    조회는 저장된 값(또는 직전 실패·429 쉬는 표시)으로 바로 끝난다. 평소처럼 지금 계정이 멀쩡하면 그
    계정 하나만 읽는다(예전과 조회 수가 같다). 지금 계정이 기준에 걸릴 때만 나머지 계정까지 읽는다.
    잠금 없이 상태를 읽기만 하므로 판단이 조금 낡아도 된다. 실제 판단은 잠금 안에서 다시 한다.
    """
    _NO_REFRESH.on = True
    try:
        state = st.load_state()
        labels = stored_labels(bucket)
        cur = slot_current(state, bucket)
        wanted = slot_buckets(state, bucket)
        if cur in labels and not force_next:
            thr = _hold_threshold(state, bucket, cur, threshold)
            u = _read_usage(bucket, cur)
            seen = (bucket,) if _held(state, bucket, cur) else wanted
            if u and not any(usage_check.which_limit(u, threshold=thr, bucket=n) for n in seen):
                return
        # 잠금 안에서 읽을 계정만 읽는다. 마지막 수단(10분)·되살리기(30분) 간격이 닫혀 있으면 막힌 계정은
        # 안 읽는다(모두 바닥인 날 조회가 늘어 429 를 부른다. 시험 "빈손 직후엔 다른 계정을 다시 안 읽는다")
        box = _slots(state).get(bucket) or {}
        now = time.time()
        wide = (now - float(box.get("last_resort_at") or 0) >= LAST_RESORT_GAP
                or now - float(box.get("revive_at") or 0) >= 1800)
        for l in labels:
            if l == cur:
                continue
            if wide or not (st.is_blocked(state, label=l, now=now)
                            or st.is_scoped_blocked(state, l, wanted, now)):
                _read_usage(bucket, l)
    except Exception as e:   # 미리 읽기는 덤이다. 실패해도 잠금 안에서 예전처럼 읽는다
        log(f"자리 {bucket}: 미리 읽기 중 오류({type(e).__name__})")
    finally:
        _NO_REFRESH.on = False


def _hold_threshold(state: dict, bucket: str, cur: str, threshold: float) -> float:
    """이번 확인에서 자리 계정을 바닥으로 볼 기준. 마지막 수단으로 앉힌 계정은 미리 넘김(97)을 99 로 늦춘다.

    켜기 전·창이 끝난 뒤 확인(100)은 그대로 100 이다. 예전엔 그때도 99 를 써서, 99% 인 계정으로 돌던 창을
    사람이 닫으면 한도로 끝난 것(3)으로 보고 되켰다(코덱스 검수 2026-12-14).
    """
    if (_slots(state).get(bucket) or {}).get("last_resort") == cur:
        return max(float(threshold), LAST_RESORT_HOLD)
    return threshold


def ensure(bucket: str, threshold: float = 100.0, force_next: bool = False,
           reclaim: bool = False, window_bucket: str | None = None) -> tuple:
    """자리의 계정이 바닥났으면 갈아끼운다. (종료코드, 지금 계정). (style-guard:off, 자리=slot 코드 용어)

    종료코드: 0 그대로(다른 창의 칸 때문에만 갈아탄 경우 포함) / 3 자리 칸이 바닥나 갈아탔음 /
    2 자리 칸이 바닥났는데 갈아탈 데 없음 / 1 교체 실패.
    `threshold` 97 은 창 지키기(거절받기 전에 미리), 100 은 켜기 전 확인.
    `force_next` 면 지금 계정을 두고 무조건 다른 계정으로(창이 한도로 끝난 뒤 되켤 때).
    `reclaim` 이면(켤 때만) 지금 계정이 멀쩡해도 주간 초기화가 더 이른 계정이 채울 칸을 다 쓸 수
    있으면 그쪽으로 옮긴다(_reclaim). 이때 종료코드는 0 이다.
    채울 칸 = 자리 칸 + 그 자리 창들이 쓰는 칸(slot_buckets) 중 어딘가에서는 쓸 수 있는 칸(_need).
    3 을 자리 칸이 바닥났을 때만 내는 이유: cc 는 창이 끝난 뒤(--slot-check) 3 을 **그 창의** 한도로
    보고 --continue 로 다시 켠다. 다른 창의 칸 때문에 갈아탄 걸 3 으로 알리면 사람이 닫은 창이 되살아난다.
    다 채울 계정이 없으면 자리 칸이 바닥났을 때만 자리 칸만 보고 고른다. 자리 칸이 멀쩡하면 그대로
    둔다(자리 칸 창을 밀면 다음 회차가 되밀어 왕복한다. 공용 계정의 strict 와 같은 규율).
    갈아탄 계정도 바닥일 수 있으므로 쓸 만한 계정이 나올 때까지 이어서 본다(--ensure 와 같은 규율).
    `window_bucket`(--slot-check): 끝난 창이 마지막으로 쓰던 모델 칸. 주면 3 을 자리 칸 대신 이 칸으로
    정한다. Fable 로 켜서 Opus 로 바꾼 창을 닫았을 때 Fable 만 보고 되켜거나, Opus 한도로 멈춘 창을
    안 되켜던 어긋남을 없앤다(2026-09-13 검수 4번).
    """
    if not enabled() or usage_check is None:
        return 0, None
    if not stored_labels(bucket):
        return 2, None
    judge = window_bucket or bucket   # 3 을 낼지 판단하는 칸
    switched = own_switched = own_dead = False
    entry_hit = None   # 들어올 때 앉아 있던 계정이 judge 칸에서 바닥났나(3 을 낼지는 이것만 본다)
    entry_full = None  # 같은 것이되 "어디서도 못 쓰는 칸" 거르기 전. 마지막 수단은 그 칸을 살리므로 이걸 본다
    _prefetch(bucket, threshold, force_next)
    with st.with_lock():
        state = st.prune_blocked(st.load_state())
        wanted = slot_buckets(state, bucket)
        if judge not in wanted:
            wanted = wanted + (judge,)   # 끝난 창은 claude 가 없어 _has_window 에서 빠졌을 수 있다
        cur = slot_current(state, bucket)
        if cur and cur not in stored_labels(bucket):
            cur = None
        if cur is None:
            nxt = _pick_or_revive(state, bucket, None, threshold, _need(state, bucket, wanted) or (bucket,))
            if not nxt or not switch(state, bucket, nxt, "자리 처음 앉힘"):
                st.save_state(state)
                return (2 if not nxt else 1), None
            cur, switched, own_switched = nxt, True, True
        skip = set()   # 저장본 열쇠가 죽어 끼우지 못한 계정. 이번 회차엔 다시 고르지 않고 다음 계정으로 간다
        for _ in range(2 * len(stored_labels(bucket)) + 1):
            note = sync_creds(bucket, cur)
            if "되저장" in note or "밀어 넣음" in note:
                log(f"자리 {bucket}: {note}")
            forced, bad = force_next, {}
            if force_next:
                force_next = False
            else:
                # 마지막 수단으로 앉힌 계정은 100% 가 돼야 옮긴다(_last_resort 의 표시). 97% 로 재면 왕복한다
                # 단 100 까지 기다리면 그 계정으로 도는 창들이 먼저 한도 화면에 멈춘다(2026-11-26 A 주간 100%). 99 에서 옮긴다
                thr = _hold_threshold(state, bucket, cur, threshold)
                bad, read = _exhausted_kinds(state, cur, bucket, thr, wanted)
                if _held(state, bucket, cur):
                    # 곧 사라질 한도 먼저로 앉힌 계정이다. 다른 칸이 바닥인 건 알고 옮겼으니 자리 칸만 본다
                    bad = {n: k for n, k in bad.items() if n == bucket}
                # 저장본을 재발급했을 수 있다(401 뒤). 다시 읽기가 429 등으로 실패해도 갱신은 됐을 수 있으니
                # 읽었는지와 상관없이 맞춘다(바뀐 게 없으면 아무것도 안 한다)
                sync_creds(bucket, cur)
            need = _need(state, bucket, wanted)   # 방금 막은 기록까지 반영해 다시 계산한다
            own_hit = forced or bucket in bad
            if own_hit and bucket not in need and _pick_or_revive(state, bucket, cur, threshold, (bucket,)):
                # 기록상 어디서도 못 쓰는 자리 칸도 기록이 낡았을 수 있다. 30분에 한 번 실제 사용량을 읽어
                # 풀린 계정이 있으면 다시 계산한다(옛 코드가 하던 복구. 검수 재현: 기록만 보고 A 에 눌러앉음)
                need = _need(state, bucket, wanted)
            own_dead = own_hit and bucket not in need   # 자리 칸이 바닥인데 어느 계정에서도 못 쓴다
            if entry_hit is None:
                # 기록이 낡아 잘못 고른 계정을 다시 옮긴 것은 3 으로 안 센다. 그걸 세면 멀쩡히 닫은 창을
                # cc 가 한도로 보고 되켠다(시험 [58](15) 에서 재현: A 멀쩡 → C(기록 낡음) → B 가 3 으로 나옴).
                entry_hit = (forced or judge in bad) and judge in need
                entry_full = bool(forced or judge in bad)
            hit = [n for n in need if n in bad]
            if not forced and not hit and not own_hit:
                # 기록상 어디서도 못 쓰는 칸(need 에서 빠짐)이라도 이 자리 창이 그 칸을 쓰고 있고 자리 계정에서
                # 실제로 100% 면 97~99% 계정으로 옮긴다. 기록은 창 지키기가 97% 에서 남긴 것이라 남은 몫이 있을 수 있다
                # (2026-10-28: Opus 자리 창에서 Fable 을 고르자 "You've reached your Fable limit" 만 되풀이).
                dead_hit = [n for n in wanted if n != bucket and n in bad and n not in need]
                if dead_hit and _hit_full_now(state, bucket, cur, dead_hit):
                    got = _last_resort(state, bucket, cur, tuple(need) + tuple(dead_hit), sort_by=dead_hit[0])
                    if got:
                        cur, switched = got, True
                        # 끝난 창의 칸(judge)을 살렸으면 그 창은 되켜야 한다(3). 창 지키기(judge=자리 칸)엔 해당 없음
                        if entry_full and judge != bucket and judge in dead_hit:
                            own_switched = True
            if not forced and not hit:
                break
            nxt = _pick_or_revive(state, bucket, cur, threshold, need, skip) if need else None
            if nxt is None and own_hit and bucket in need and len(need) > 1:
                nxt = _pick_or_revive(state, bucket, cur, threshold, (bucket,), skip)
                if nxt:
                    log(f"자리 {bucket}: 창들이 쓰는 칸({', '.join(need)})을 다 채울 계정이 없어 "
                        f"{bucket} 칸만 보고 '{nxt}' 로 갑니다")
            if nxt is None and own_hit and _full_now(bucket, cur, forced, state):
                got = _last_resort(state, bucket, cur, need)
                if got:
                    cur, switched = got, True
                    # 3 은 들어올 때 계정이 끝난 창의 칸(judge)에서 바닥났고 그 칸을 살렸을 때만.
                    # 기록이 낡아 옮겨 간 계정에서 다시 옮긴 것은 0(검수 재현: 닫은 창이 되켜짐)
                    if entry_full and judge == bucket:
                        own_switched = True
                    own_dead = False
                    break   # 옮긴 계정은 97~99% 일 수 있다. 다시 재면 도로 "바닥" 으로 본다
            if nxt is None and not own_hit and hit and _hit_full_now(state, bucket, cur, hit):
                # 자리 칸은 멀쩡한데 이 자리 창이 /model 로 고른 다른 칸(Fable 등)이 실제로 100% 다. 옛 코드는
                # 마지막 수단을 자리 칸에만 써서, Opus 자리 창에서 Fable 을 고르면 100% 계정에 눌러앉아
                # "You've reached your Fable limit" 만 되풀이했다(2026-10-28 사용자 지적). 97~99% 계정이라도 옮긴다.
                full = [n for n in hit if _hit_full_now(state, bucket, cur, (n,))]
                got = _last_resort(state, bucket, cur, need, sort_by=full[0] if full else hit[0])
                if got:
                    cur, switched = got, True
                    if entry_full and judge != bucket and judge in hit:
                        own_switched = True
                    break   # 옮긴 계정은 97~99% 일 수 있다. 다시 재면 도로 "바닥" 으로 본다
            if nxt is None:
                st.save_state(state)
                if own_hit:
                    log(f"자리 {bucket}: '{cur}' 의 {bucket} 칸이 바닥났지만 갈아탈 계정이 없다")
                    # 끝난 창의 칸(judge) 때문에 이미 옮겼으면 그 창은 되켜야 한다(3)
                    return (ENSURE_SWITCHED if own_switched and judge != bucket else 2), cur
                log(f"자리 {bucket}: 이 자리 창들이 쓰는 {', '.join(hit)} 칸이 '{cur}' 에서 바닥났지만 "
                    f"{bucket} 칸까지 채울 계정이 없어 그대로 둔다")
                return (ENSURE_SWITCHED if own_switched else 0), cur
            why = "미리 넘김" if threshold < 100.0 else ("한도로 끝난 뒤" if forced else "켜기 전 확인")
            what = f"{bucket} 칸 소진" if own_hit else f"이 자리 창들이 쓰는 {', '.join(hit)} 칸 소진"
            if not switch(state, bucket, nxt, f"{what}, {why}"):
                skip.add(nxt)   # 열쇠가 죽은 계정을 끼우면 창이 Login expired 로 멈춘다. 다음 계정을 본다
                continue
            cur, switched = nxt, True
            if entry_hit:
                own_switched = True
        if own_dead and _full_now(bucket, cur, state=state):
            got = _last_resort(state, bucket, cur, _need(state, bucket, wanted))
            if got:
                cur, switched, own_dead = got, True, False
                if entry_full and judge == bucket:
                    own_switched = True
        if own_dead:
            st.save_state(state)
            log(f"자리 {bucket}: '{cur}' 의 {bucket} 칸이 바닥났지만 갈아탈 계정이 없다")
            return (ENSURE_SWITCHED if own_switched and judge != bucket else 2), cur
        if reclaim and not switched and cur:
            _slots(state).setdefault(bucket, {})["reclaim_at"] = time.time()
            # 지금 계정이 실제로 채워 주는 칸은 옮긴 뒤에도 채워져야 한다. 기록(97% 에서 적힘)만 보고 "어디서도
            # 못 쓰는 칸" 으로 빼면, 마지막 수단으로 앉힌 98% 계정에서 그 칸이 100% 인 이른 계정으로 도로 끌려간다
            need = tuple(n for n in wanted if n not in bad)
            got = _reclaim(state, bucket, cur, need) if need else None
            if got:
                cur = got
                _slots(state)[bucket]["reclaim_at"] = time.time()   # switch 가 자리 기록을 새로 써서 지워진다
        sync_windows(state)   # 자리 계정이 바뀌었으면 창 폴더의 자격도 따라간다
        st.save_state(state)
    return (ENSURE_SWITCHED if own_switched else 0), cur


def prepare(bucket: str | None, reclaim: bool = True, window_bucket: str | None = None) -> tuple:
    """cc 가 켜기 직전에 부른다. (종료코드, 자리 폴더 경로 또는 None).

    저장본이 하나도 없는 칸이면 None, cc 는 예전 방식(공용 자격)으로 켠다.
    `reclaim=False`(--slot-check) 는 창이 끝난 뒤 "바닥났나" 만 보는 길이다. 거기서 되돌리면
    사람이 창을 닫은 직후에 헛 교체가 생긴다. `window_bucket` 은 끝난 창이 마지막으로 쓰던 모델 칸이다.
    """
    if not enabled() or not bucket or not stored_labels(bucket):
        return 0, None
    rc, cur = ensure(bucket, threshold=100.0, reclaim=reclaim, window_bucket=window_bucket)
    if cur is None:
        return rc, None
    ensure_dir(bucket)
    return rc, str(slot_dir(bucket))


def tend(threshold: float) -> list:
    """창 지키기: 떠 있는 창이 있는 자리마다 확인. 갈아탄 자리 이름 목록."""
    if not enabled():
        return []
    try:
        state = st.load_state()
    except Exception:
        return []
    switched = []
    try:
        for pid in sweep_windows(state):
            log(f"창 {pid}: 닫힌 창의 폴더를 치웠다")
    except Exception as e:
        log(f"창 폴더 치우기 중 오류({type(e).__name__})")
    for b in BUCKETS:
        if not slot_claims(state, b):
            continue
        before = slot_current(state, b)
        # 되돌리기는 예전엔 새 창을 켤 때만 돌았다. 켜 둔 창만 있는 자리는 초기화가 늦은 계정에 눌러앉아
        # 이른 계정의 남은 한도를 버렸다(2026-11-27). 조회가 늘지 않게 간격을 둔다
        due = time.time() - float((_slots(state).get(b) or {}).get("reclaim_at") or 0) >= TEND_RECLAIM_GAP
        rc, cur = ensure(b, threshold=threshold, reclaim=due)
        # 3 은 자리 칸이 바닥났을 때만이라, 다른 창의 칸 때문에 갈아탄 것은 계정이 바뀌었는지로 본다
        if rc == ENSURE_SWITCHED or (cur and cur != before):
            switched.append(b)
    try:
        if (POOL_ROOT / WIN_SUB).is_dir():
            # 자리 계정이 아닌 제 계정을 붙든 창: 그 계정도 실제 사용량을 읽어 바닥이면 그 창만 옮긴다
            _check_window_accounts(threshold)
    except Exception as e:
        log(f"창 계정 확인 중 오류({type(e).__name__})")
    try:
        if (POOL_ROOT / WIN_SUB).is_dir():
            with st.with_lock():
                sync_windows(st.load_state())   # 중간에 빠져나온 확인이 있어도 창 폴더는 맞춰 둔다
    except Exception as e:
        log(f"창 폴더 맞추기 중 오류({type(e).__name__})")
    return switched


def usable_now(bucket: str, threshold: float, model_bucket: str | None = None) -> bool | None:
    """자리 `bucket` 의 지금 계정으로 쓸 수 있나. 자리가 없으면 None(공용 판단으로).

    `model_bucket` 을 주면 그 창이 이 자리에 앉아 있는 걸 창 표시로 확인한 것이다. 그때는 자리 계정의
    그 모델 칸을 본다(Fable 자리의 Opus 창). 안 주면 옛 방식으로 짐작한다: 모델 이름과 같은 자리에
    창이 떠 있으면 그 자리 계정, 없으면 None.
    """
    if not enabled() or usage_check is None or not bucket:
        return None
    try:
        state = st.load_state()
    except Exception:
        return None
    cur = slot_current(state, bucket)
    if not cur:
        return None
    if model_bucket is None and not slot_claims(state, bucket):
        return None
    u = _read_usage(bucket, cur)
    if not u:
        return False
    return usage_check.which_limit(u, threshold=threshold, bucket=model_bucket or bucket) is None


def status_lines(state: dict) -> list:
    out = []
    if not enabled():
        return out
    for b in BUCKETS:
        labels = stored_labels(b)
        if not labels:
            continue
        cur = slot_current(state, b)
        n = len(slot_claims(state, b))
        line = f"  {b} 자리: 계정 {cur or '없음'} (저장본 {', '.join(labels)}, 창 {n}개)"
        if _held(state, b, cur):
            box = _slots(state).get(b) or {}
            when = time.strftime("%H:%M", time.localtime(float(box.get("expiring_until") or 0)))
            lost = ", ".join(box.get("expiring_lost") or [])
            line += f" · {when} 초기화 전에 남은 한도 먼저" + (f", {lost} 창은 그때까지 못 씀" if lost else "")
        out.append(line)
        claims = st._clean_claims(state.get("session_claims"))
        mixed = [k for k in slot_claims(state, b)
                 if (claims.get(k) or {}).get("bucket") not in (None, b) and not _win_path(k).is_dir()]
        if mixed:
            out.append(f"    ! 예전 방식 창 {len(mixed)}개가 이 자리에서 다른 모델을 씁니다. 그 창을 닫고 cc 로 다시 켜면 "
                       f"모델마다 맞는 계정을 따로 받습니다")
        if cur and windows_enabled() and not _long_lived(_load(live_path(b))):
            out.append(f"    ! {b} 자리 '{cur}' 자격이 1년 토큰이 아니라 창별 계정이 꺼져 있습니다(setup_token.py 로 다시 받기)")
    return out
