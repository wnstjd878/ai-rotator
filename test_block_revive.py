"""
== 운영 맥락 ==
용도: 한도가 되살아난 계정의 막힘 기록이 풀리는지 보는 시험. 실제 조회·실제 상태 파일은 건드리지 않는다.
실행 시점: 손으로. python test_block_revive.py (순환기 저장소 올리기 전)
입력: 임시 폴더에 만든 상태 파일·계정 목록
출력: 통과·실패 줄, 실패가 있으면 종료코드 1
배경: 2026-12-17 C 계정. 12/16 06:15 주간 한도로 막힌 뒤 초기화권으로 주간 48%·Fable 0% 가 됐는데
      막힘 기록(12/18 08:00 까지)이 안 풀려, 초기화가 가장 이른 계정인데도 하루 반 동안 한 번도 안 쓰였다.
      원인 둘: (1) 다섯 계정 모두 5시간 값이 비어 와서 _revive_account_blocks 가 매번 건너뜀
               (2) 초기화권을 쓴 뒤 막힘 기록을 지우는 코드가 없음
마지막 점검: 2026-12-17
"""
import io
import contextlib
import json
import sys
import tempfile
import time
from pathlib import Path

import pool_state as st
import claude_pool
import usage_check as uc
import reset_credits

FAIL = 0


def check(name, cond, detail=""):
    global FAIL
    FAIL += not cond
    print(("통과 " if cond else "실패 ") + name + ("" if cond else f"  {detail}"))


def setup(tmp, labels):
    tmp = Path(tmp)
    (tmp / "creds").mkdir(parents=True, exist_ok=True)
    for x in labels:
        (tmp / "creds" / f"{x}.json").write_text("{}", encoding="utf-8")
    (tmp / "accounts.json").write_text(
        json.dumps([{"label": x, "chrome_profile": "Default"} for x in labels]), encoding="utf-8")
    st.STATE_FILE = tmp / "state.json"
    st.LOCK_FILE = tmp / "state.lock"
    st.ACCOUNTS_FILE = tmp / "accounts.json"
    st.CREDS_DIR = tmp / "creds"
    st.shared_state = None
    claude_pool.BASE = tmp
    claude_pool.LOG_FILE = tmp / "rotator.log"
    claude_pool.usage_check = uc
    if st.STATE_FILE.exists():
        st.STATE_FILE.unlink()
    s = st.load_state()
    st.set_current(s, labels[0], "시험 준비")
    st.save_state(s)


def usage(wk, se=None, fable=None, wreset=None):
    u = {"weekly_pct": wk, "session_pct": se, "weekly_reset": wreset, "session_reset": None, "scoped": {}}
    if fable is not None:
        u["scoped"] = {"Fable": {"pct": fable, "reset": wreset}}
    return u


def blocked_state(label, until, fable_until=None, others=None):
    s = st.load_state()
    s["blocked"] = {label: until}
    box = dict(others or {})
    if fable_until:
        box[label] = {"Fable": fable_until}
    s["scoped_blocked"] = box
    s["weekly_reset"] = {label: until}
    st.save_state(s)
    return st.load_state()


def main():
    now = time.time()
    week = now + 16 * 3600          # 내일 08:00 꼴: 16시간 뒤 주간 초기화
    real_get = uc.get_usage_for
    with tempfile.TemporaryDirectory() as tmp:
        try:
            # (1) 사고 재현: 주간 한도로 막혔고 5시간 값은 비어 온다. 실제 주간 48%·Fable 0%
            setup(tmp, ["A", "B", "C"])
            s = blocked_state("C", week, fable_until=week)
            freed = claude_pool._revive_account_blocks(s, {"C": usage(48.0, None, 0.0, week)}, probe=False)
            check("(1) 5시간 값이 비어도 주간 막힘은 주간 값으로 푼다", freed == ["C"] and not st.is_blocked(s, "C"), (freed, s.get("blocked")))
            check("(1) 같이 읽힌 Fable 칸(0%)의 막힘도 푼다", not st.is_scoped_blocked(s, "C", "Fable"), s.get("scoped_blocked"))
            check("(1) 풀린 뒤 초기화가 가장 이른 C 를 고른다", st.pick_next(s, bucket="Fable") == "C", st.pick_next(s, bucket="Fable"))

            # (2) 5시간 값이 비었고 막힘이 짧다(5시간 한도·로그인 거절). 모르는 것은 열린 것으로 보지 않는다
            setup(tmp, ["A", "B", "C"])
            s = blocked_state("C", now + 2 * 3600)
            s["weekly_reset"] = {"C": now + 5 * 86400}
            freed = claude_pool._revive_account_blocks(s, {"C": usage(48.0, None, 0.0, now + 5 * 86400)}, probe=False)
            check("(2) 짧은 막힘은 5시간 값 없이 풀지 않는다", freed == [] and st.is_blocked(s, "C"), freed)

            # (3) 주간이 아직 찼다
            setup(tmp, ["A", "B", "C"])
            s = blocked_state("C", week, fable_until=week)
            freed = claude_pool._revive_account_blocks(s, {"C": usage(99.0, None, 0.0, week)}, probe=False)
            check("(3) 주간이 찬 계정은 안 푼다", freed == [] and st.is_blocked(s, "C"), freed)

            # (4) 주간은 살아났는데 Fable 칸은 아직 97%
            setup(tmp, ["A", "B", "C"])
            s = blocked_state("C", week, fable_until=week)
            freed = claude_pool._revive_account_blocks(s, {"C": usage(48.0, None, 97.0, week)}, probe=False)
            check("(4) 계정 막힘만 풀고 찬 Fable 칸은 막힌 채 둔다",
                  freed == ["C"] and st.is_scoped_blocked(s, "C", "Fable"), (freed, s.get("scoped_blocked")))

            # (5) 5시간 값이 읽히는 예전 경우는 그대로
            setup(tmp, ["A", "B", "C"])
            s = blocked_state("C", now + 2 * 3600)
            freed = claude_pool._revive_account_blocks(s, {"C": usage(48.0, 10.0)}, probe=False)
            check("(5) 5시간 값이 읽히고 여유 있으면 짧은 막힘도 푼다", freed == ["C"], freed)
            setup(tmp, ["A", "B", "C"])
            s = blocked_state("C", now + 2 * 3600)
            freed = claude_pool._revive_account_blocks(s, {"C": usage(48.0, 99.0)}, probe=False)
            check("(5) 5시간 값이 찼으면 안 푼다", freed == [], freed)

            # (6) 계정은 안 막혔고 칸만 막힌 계정(초기화권을 Fable 에 쓴 경우). 화면이 읽은 값으로 푼다
            setup(tmp, ["A", "B", "C"])
            s = st.load_state()
            s["scoped_blocked"] = {"B": {"Fable": week}, "C": {"Fable": week}}
            st.save_state(s)
            claude_pool._remember_and_revive([("B", usage(50.0, None, 10.0, week)), ("C", usage(50.0, None, 97.0, week))])
            s = st.load_state()
            check("(6) 화면이 읽은 값이 여유 있으면 칸 막힘을 푼다", not st.is_scoped_blocked(s, "B", "Fable"), s.get("scoped_blocked"))
            check("(6) 읽은 값이 97% 인 칸은 그대로 막아 둔다", st.is_scoped_blocked(s, "C", "Fable"), s.get("scoped_blocked"))

            # (7) 주기 작업(sweep_stale_blocks): 다른 계정이 멀쩡해도 막힌 계정을 읽어 푼다
            setup(tmp, ["A", "B", "C"])
            blocked_state("C", week, fable_until=week)
            table = {"C": usage(48.0, None, 0.0, week)}
            uc.get_usage_for = lambda path, **kw: table.get(Path(path).stem)
            with contextlib.redirect_stdout(io.StringIO()):
                freed = claude_pool.sweep_stale_blocks(min_interval=0)
            s = st.load_state()
            check("(7) 주기 작업이 C 를 풀고 상태 파일에 남긴다",
                  freed == ["C"] and not st.is_blocked(s, "C") and not st.is_scoped_blocked(s, "C", "Fable"),
                  (freed, s.get("blocked"), s.get("scoped_blocked")))
            uc.get_usage_for = real_get

            # (8) 초기화권을 쓴 직후 그 계정의 막힘 기록을 지운다
            setup(tmp, ["A", "B", "C"])
            blocked_state("C", week, fable_until=week, others={"B": {"Fable": week}})
            ok = reset_credits.unblock_after_claim("C")
            s = st.load_state()
            check("(8) 초기화권 쓴 계정의 계정 막힘·칸 막힘이 지워진다",
                  ok and not st.is_blocked(s, "C") and not st.is_scoped_blocked(s, "C", "Fable"),
                  (ok, s.get("blocked"), s.get("scoped_blocked")))
            check("(8) 다른 계정의 막힘은 그대로다", st.is_scoped_blocked(s, "B", "Fable"), s.get("scoped_blocked"))

            # (9) --claim 흐름: 성공했을 때만 막힘을 지운다(실제 요청·크롬 없이)
            real_with, real_read, real_out, real_lock, real_labels = (
                reset_credits.with_page, reset_credits.read_label, reset_credits.OUT, reset_credits.LOCK, reset_credits.labels)
            reset_credits.OUT = Path(tmp) / "reset_credits.json"
            reset_credits.LOCK = Path(tmp) / "reset_credits.lock"
            reset_credits.labels = lambda: ["A", "B", "C"]
            reset_credits.read_label = lambda lab: {"ok": True, "left": 0}
            try:
                for result, want_clear in (({"ok": True, "status": 200, "result": "reset"}, True),
                                           ({"ok": False, "why": "쓰지 않았습니다.", "blocked": True}, False)):
                    setup(tmp, ["A", "B", "C"])
                    blocked_state("C", week, fable_until=week)
                    reset_credits.with_page = lambda lab, fn, r=result: r
                    with contextlib.redirect_stdout(io.StringIO()):
                        reset_credits.main(["--claim", "C", "g1"])
                    s = st.load_state()
                    cleared = not st.is_blocked(s, "C")
                    check(f"(9) 초기화권 쓰기 {'성공' if want_clear else '거절'}이면 막힘을 {'지운다' if want_clear else '그대로 둔다'}",
                          cleared == want_clear, s.get("blocked"))
            finally:
                (reset_credits.with_page, reset_credits.read_label, reset_credits.OUT,
                 reset_credits.LOCK, reset_credits.labels) = real_with, real_read, real_out, real_lock, real_labels
        finally:
            uc.get_usage_for = real_get
            claude_pool.usage_check = None
    print(f"실패 {FAIL}개")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
