"""구독 상태로 계정을 빼고 넣는 판정 시험(sub_state.py, pool_state.is_retired). 모델·통신 없이 돈다.

python test_sub_state.py
"""
import json
import sys
import tempfile
import time
from pathlib import Path

import pool_state as st
import sub_state as ss

FAILS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        FAILS.append(name)
    print(("  통과  " if ok else "  실패  ") + name + (f"  [{detail}]" if not ok and detail != "" else ""))


MAX = {"capabilities": ["chat", "claude_max"], "rate_limit_tier": "default_claude_max_20x"}
FREE = {"capabilities": ["chat"], "rate_limit_tier": "default_claude_ai"}
NOW = 1_800_000_000.0


def main():
    # ---- classify ----
    r = ss.classify(MAX, {"status": "active", "plan_ending_at": None, "next_charge_at": "2027-01-13T05:29:21Z"}, now=NOW)
    check("유료 플랜이 붙어 있으면 구독 중", r["state"] == "active" and r["ends_at"] is None and r["next_charge_at"], r)
    r = ss.classify(MAX, {"status": "active", "plan_ending_at": None,
                          "scheduled_downgrade": {"plan_type": "max_5x_monthly", "date": "2026-12-25T14:09:35Z"}}, now=NOW)
    check("플랜 내리기 예약은 구독 중이고 내릴 등급과 날짜를 적는다",
          r["state"] == "active" and r["down_to"] == "max_5x_monthly" and r["down_at"] and r["ends_at"] is None, r)
    r = ss.classify(MAX, {"status": "active", "plan_ending_at": "2026-12-25T14:09:35Z"}, now=NOW)
    check("해지를 눌러 둔 계정은 해지 예약이고 끝나는 시각을 적는다", r["state"] == "ending" and r["ends_at"], r)
    check("유료 플랜 없음 + 구독 상세가 끝난 상태 이름을 주면 끝남(토큰 거절 여부와 무관)",
          ss.classify(FREE, {"status": "canceled"}, 403, now=NOW)["state"] == "ended"
          and ss.classify(FREE, {"status": "canceled"}, None, now=NOW)["state"] == "ended")
    r = ss.classify(FREE, {"status": None, "x": 1}, 403, now=NOW)
    check("플랜이 안 보이고 토큰이 거절돼도 계정 화면이 끝났다고 말하지 않으면 모름 + 확인 요청 표시",
          r["state"] == "unknown" and r["suspect"] is True, r)
    check("처음 보는 상태 이름은 토큰 확인이 안 돼도 끝남으로 보지 않는다",
          ss.classify(FREE, {"status": "paused_for_review"}, None, now=NOW)["state"] == "unknown"
          and ss.classify(FREE, {"status": "paused_for_review"}, 403, now=NOW)["state"] == "unknown")
    check("구독 중인 계정에는 확인 요청 표시가 없다", ss.classify(MAX, {"status": "active"}, 403, now=NOW)["suspect"] is False)
    check("구독 상세가 200 인데 본문이 비었으면 토큰이 거절돼도 끝남으로 보지 않는다", ss.classify(FREE, None, 401, now=NOW)["state"] == "unknown")
    check("구독 상세를 못 읽었으면 유료 플랜이 보여도 모름(해지 예약 시각을 덮지 않게)",
          ss.classify(MAX, None, None, now=NOW, details_status=500)["state"] == "unknown"
          and ss.classify(MAX, None, None, now=NOW, details_status=0)["state"] == "unknown")
    check("토큰으로 불러 볼 때: 플랜 없음 + 구독 상세가 읽혔거나 구독 없음(404)",
          ss.wants_probe(FREE, {"status": "canceled"}, 200) and ss.wants_probe(FREE, None, 404))
    check("토큰으로 안 불러 볼 때: 유료 플랜이 있음, 조회 실패, 본문 깨짐, 조직 못 읽음",
          not ss.wants_probe(MAX, {"status": "active"}, 200) and not ss.wants_probe(FREE, None, 500)
          and not ss.wants_probe(FREE, None, 200) and not ss.wants_probe(None, None, 404))
    check("플랜이 안 보여도 토큰 호출이 되면 끝남으로 보지 않는다", ss.classify(FREE, {"status": "canceled"}, 200, now=NOW)["state"] == "unknown")
    check("토큰 호출을 못 해 봤으면 끝남으로 보지 않는다", ss.classify(FREE, None, None, now=NOW)["state"] == "unknown")
    check("플랜이 안 보여도 구독 상태가 살아 있으면 구독 중", ss.classify(FREE, {"status": "active"}, 403, now=NOW)["state"] == "active")
    check("조직을 못 읽었으면 토큰이 거절돼도 끝남으로 보지 않는다", ss.classify(None, None, 403, now=NOW)["state"] == "unknown")
    check("구독 상세 조회가 실패(500)했으면 토큰이 거절돼도 끝남으로 보지 않는다",
          ss.classify(FREE, None, 403, now=NOW, details_status=500)["state"] == "unknown")
    check("구독 상세 조회가 끊겼으면(0) 토큰이 거절돼도 끝남으로 보지 않는다",
          ss.classify(FREE, None, 401, now=NOW, details_status=0)["state"] == "unknown")
    r404 = ss.classify(FREE, None, 401, now=NOW, details_status=404)
    check("구독이 없다는 응답(404)과 토큰 거절이 겹쳐도 끝남으로 확정하지 않고 확인만 부탁한다",
          r404["state"] == "unknown" and r404["suspect"] is True, r404)

    # 창을 켜는 두 스크립트는 종료 코드 4 를 받으면 claude 를 켜기 전에 멈춘다
    here = Path(__file__).parent
    ps1 = (here / "ccauto.ps1").read_text(encoding="utf-8-sig"); sh = (here / "ccauto.sh").read_text(encoding="utf-8")
    i1 = ps1.find("$LASTEXITCODE -eq 4"); i2 = sh.find('"$?" -eq 4')
    check("ccauto.ps1 은 구독 끝남 코드(4)면 claude 를 켜기 전에 멈춘다",
          0 < i1 < ps1.find("\n    claude @runArgs") and "break" in ps1[i1:i1 + 400], i1)
    check("ccauto.sh 는 구독 끝남 코드(4)면 claude 를 켜기 전에 멈춘다",
          0 < i2 < sh.find('"$CLAUDE_BIN" "${run_args[@]}"') and "break" in sh[i2:i2 + 300], i2)

    # ---- ended_labels ----
    real_who = ss._who
    ss._who = lambda label: ""   # 이 구간은 판정 함수만 본다(실제 계정 목록의 메일과 대조하지 않게). 계정 지문은 아래에서 따로 본다
    data = {"labels": {"A": {"state": "active", "at": NOW}, "E": {"state": "ended", "at": NOW}}}
    check("끝난 계정만 뺀다", ss.ended_labels(NOW, data, known=["A", "E"]) == ["E"])
    data = {"labels": {"A": {"state": "active", "at": NOW}, "E": {"state": "ending", "ends_at": NOW + 100, "at": NOW}}}
    check("해지 예약은 끝나는 시각 전에는 빼지 않는다", ss.ended_labels(NOW, data, known=["A", "E"]) == [])
    check("해지 예약은 끝나는 시각부터 뺀다", ss.ended_labels(NOW + 100, data, known=["A", "E"]) == ["E"])
    data = {"labels": {x: {"state": "ended", "at": NOW} for x in "ABC"}}
    check("확인된 끝남은 등록 계정이 전부여도 그대로 뺀다(마지막 계정이 끝나도 먼저 끝난 계정을 되살리지 않음)",
          ss.ended_labels(NOW, data, known=["A", "B", "C"]) == ["A", "B", "C"])
    check("구독 없음(404)이어도 토큰 호출이 안 되면(조회 실패) 끝남으로 보지 않는다",
          ss.classify(FREE, None, None, now=NOW, details_status=404)["state"] == "unknown"
          and ss.classify(FREE, None, 0, now=NOW, details_status=404)["state"] == "unknown")
    two = {"labels": {x: {"state": "ended", "at": NOW} for x in "AB"}}
    check("기록 없는 계정이 섞여 있으면 끝난 계정은 그대로 뺀다",
          ss.ended_labels(NOW, two, known=["A", "B", "C"]) == ["A", "B"], ss.ended_labels(NOW, two, known=["A", "B", "C"]))
    check("기록이 없으면 아무도 빼지 않는다", ss.ended_labels(NOW, {"labels": {}}, known=["A", "B"]) == [])

    # ---- needs_reread ----
    fresh = {"labels": {"A": {"state": "active", "at": NOW - 60}}}
    check("갓 읽은 기록이면 다시 읽지 않는다", ss.needs_reread(NOW, fresh, known=["A"]) is False)
    check("기록 없는 계정이 있으면 다시 읽는다", ss.needs_reread(NOW, fresh, known=["A", "B"]) is True)
    check("6시간 넘게 묵었으면 다시 읽는다",
          ss.needs_reread(NOW, {"labels": {"A": {"state": "active", "at": NOW - 7 * 3600}}}, known=["A"]) is True)
    near = {"labels": {"A": {"state": "ending", "ends_at": NOW + 3600, "at": NOW - 2400}}}
    check("해지 시각이 가까우면 30분 묵은 기록도 다시 읽는다", ss.needs_reread(NOW, near, known=["A"]) is True)
    far = {"labels": {"A": {"state": "ending", "ends_at": NOW + 5 * 86400, "at": NOW - 2400}}}
    old_only = {"labels": {"A": {"state": "active", "at": NOW - 60}, "Z": {"state": "active", "at": NOW - 9 * 86400}}}
    check("지운 라벨의 옛 기록 때문에 다시 읽지 않는다", ss.needs_reread(NOW, old_only, known=["A"]) is False)
    real_who2 = ss._who
    ss._who = lambda label: "newacct"
    check("라벨에 다른 계정이 배정됐으면 옛 계정 기록은 없는 것으로 보고 다시 읽는다",
          ss.needs_reread(NOW, {"labels": {"A": {"state": "active", "at": NOW - 60, "who": "oldacct"}}}, known=["A"]) is True)
    ss._who = real_who2
    check("해지 시각이 멀면 6시간까지는 기다린다", ss.needs_reread(NOW, far, known=["A"]) is False)
    ss._who = real_who

    # ---- 조직 고르기·초기화권 대기 표시 ----
    import reset_credits as rc0
    check("유료 조직이 뒤에 있어도 그 조직을 고른다", rc0._pick_org([FREE, MAX]) is MAX and rc0._pick_org([FREE]) is FREE)
    check("유료 플랜 판정", ss.is_paid(MAX) and not ss.is_paid(FREE) and not ss.is_paid(None))

    class _Pg2:   # 읽은 결과에는 조직 번호를 싣되 파일로 가는 값에서는 뺀다
        pass
    real_wp = rc0.with_page
    rc0.with_page = lambda label, fn: {"ok": True, "_org": "paid-org", "left": 1}
    check("조직 번호는 파일에 적는 값에서 뺀다", "_org" not in rc0.read_label("A"))
    rc0.with_page = real_wp

    class _Pg:   # 초기화권을 쓸 때도 읽을 때와 같은(유료) 조직을 고른다
        def evaluate(self, *a):
            return [200, [dict(FREE, uuid="free-org"), dict(MAX, uuid="paid-org")]]
    class _PgSub:
        def evaluate(self, *a):
            return [200, {"status": "canceled"}]
    real_probe = ss.probe
    ss.probe = lambda label: (time.sleep(1.2), 403)[1]
    t0 = time.time()
    try:
        rr = rc0._read_sub(_PgSub(), dict(FREE, uuid="o"), "A")
    finally:
        ss.probe = real_probe
    check("토큰 확인이 늦게 끝나도 관측 시각은 구독 상세를 받은 때다", rr and rr["at"] <= round(t0) + 1, (rr or {}).get("at"))
    two = [dict(MAX, uuid="team-org"), dict(MAX, uuid="mine-org")]
    check("초기화권을 쓴 조직이 있으면 다시 읽을 때 그 조직을 고른다(목록 순서가 바뀌어도)",
          rc0._pick_org(two, "mine-org")["uuid"] == "mine-org" and rc0._pick_org(list(reversed(two)), "mine-org")["uuid"] == "mine-org")
    src = (Path(__file__).parent / "reset_credits.py").read_text(encoding="utf-8")
    check("계정·조직 조회에는 시한이 붙어 있다(멈춘 응답이 조회 잠금을 쥐고 있지 않게)",
          "fetch('/api/account')" not in src and "fetch('/api/organizations')" not in src and src.count("fetch('/api/organizations',{signal:c.signal})") == 2)
    check("로그인 계정 확인을 못 했으면 계정 불일치로 치지 않는다(지난 기록 유지)",
          rc0._is_mismatch("로그인된 계정을 확인하지 못했습니다(응답 0)") is False
          and rc0._is_mismatch("이 계정 전용 크롬에 다른 계정(x)이 로그인돼 있습니다") is True)
    check("초기화권 쓰기도 유료 조직으로 보낸다", rc0._org(_Pg()) == "paid-org", rc0._org(_Pg()))
    real_lock = rc0.LOCK
    with tempfile.TemporaryDirectory() as t1:
        rc0.LOCK = Path(t1) / "reset_credits.lock"
        import subprocess as _sp
        # 여덟 프로세스가 동시에 잡으려 해도 한 번에 하나만 들어간다(들어가 있는 동안 표시 파일을 만들고, 이미 있으면 겹친 것)
        code = ("import sys,time,os\nfrom pathlib import Path\nimport reset_credits as rc\nrc.LOCK=Path(sys.argv[1])\n"
                "mark=Path(sys.argv[1]+'.in')\nend=time.time()+3\ngot=0\n"
                "while time.time()<end:\n"
                "    if rc._take_lock():\n"
                "        try:\n"
                "            fd=os.open(str(mark),os.O_CREAT|os.O_EXCL|os.O_WRONLY); os.close(fd)\n"
                "        except FileExistsError:\n"
                "            print('OVERLAP'); sys.exit(3)\n"
                "        time.sleep(0.02); os.unlink(str(mark)); got+=1; rc._release_lock()\n"
                "    time.sleep(0.005)\n"
                "print(got)\n")
        ps = [_sp.Popen([sys.executable, "-c", code, str(rc0.LOCK)], cwd=str(Path(__file__).parent), stdout=_sp.PIPE, text=True) for _ in range(8)]
        outs = [p_.communicate(timeout=120)[0].strip() for p_ in ps]
        codes = [p_.returncode for p_ in ps]
        check("여덟 프로세스가 동시에 잡아도 조회 구간에 둘이 같이 들어가지 않는다",
              codes == [0] * 8 and "OVERLAP" not in outs and sum(int(o or 0) for o in outs) >= 8, (codes, outs))
        first, second = rc0._take_lock(), rc0._take_lock()
        check("대기 파일은 한 실행만 잡는다", first is True and second is False, (first, second))
        rc0._release_lock()
        check("풀면 대기 파일이 지워지고 다시 잡힌다", not rc0.LOCK.exists() and rc0._take_lock() is True)
        rc0._release_lock()
        rc0.LOCK.write_text("999999", encoding="utf-8")
        check("남이 남긴 15분 안쪽 대기 파일이 있으면 읽지 않고 그 파일도 그대로 둔다",
              rc0._take_lock() is False and rc0.LOCK.read_text(encoding="utf-8") == "999999")
        import os as _os
        _os.utime(rc0.LOCK, (time.time() - 1000, time.time() - 1000))
        check("15분 넘게 묵은 대기 파일은 덮어쓰고 잡는다", rc0._take_lock() is True)
        rc0._release_lock()
    import contextlib as _cl, io as _io
    with tempfile.TemporaryDirectory() as t2:
        keep = (rc0.LOCK, rc0.CLAIM_WAIT, rc0.with_page, rc0.labels, rc0.CLAIM_LOCK_WAIT, rc0.CLAIM_LOCK_STEP)
        rc0.LOCK = Path(t2) / "reset_credits.lock"; rc0.CLAIM_WAIT = Path(t2) / "cw"
        rc0.labels = lambda: ["A"]; rc0.CLAIM_LOCK_WAIT = 0.3; rc0.CLAIM_LOCK_STEP = 0.1
        opened = []
        rc0.with_page = lambda label, fn: opened.append(label) or {"ok": True}
        rc0.LOCK.write_text("999999", encoding="utf-8")   # 다른 조회가 도는 중
        try:
            with _cl.redirect_stdout(_io.StringIO()) as buf:
                rcode = rc0.main(["--claim", "A", "g1"])
        finally:
            (rc0.LOCK, rc0.CLAIM_WAIT, rc0.with_page, rc0.labels, rc0.CLAIM_LOCK_WAIT, rc0.CLAIM_LOCK_STEP) = keep
        check("초기화권은 조회 잠금을 못 잡으면 크롬을 열지 않고 쓰지 않는다",
              rcode == 0 and opened == [] and '"busy": true' in buf.getvalue(), (rcode, opened, buf.getvalue()[:120]))
    rc0.LOCK = real_lock
    real_wait = rc0.CLAIM_WAIT
    with tempfile.TemporaryDirectory() as t0:
        rc0.CLAIM_WAIT = Path(t0) / "w"
        none = rc0._claim_waiting()
        rc0.CLAIM_WAIT.write_text("1", encoding="utf-8")
        check("초기화권을 쓴 실행이 기다리는 표시가 있으면 읽기가 자리를 비킨다", none is False and rc0._claim_waiting() is True)
    rc0.CLAIM_WAIT = real_wait

    # ---- 예약 조회는 떠 있는 크롬 창을 닫지 않는다 ----
    import os
    import reset_credits as rc
    real_rc = (rc._lock_holders, rc._proc_age_sec, rc.subprocess.run)
    killed = []
    try:
        rc._lock_holders = lambda prof: [4321]
        rc._proc_age_sec = lambda pid: 99999.0
        rc.subprocess.run = lambda *a, **k: killed.append(a[0])
        os.environ[rc.NO_CLOSE_ENV] = "1"
        why = rc._free_profile(Path("x"))
        check("예약 조회는 프로필을 쥔 창을 닫지 않고 그 계정을 건너뛴다", bool(why) and killed == [], (why, killed))
        os.environ.pop(rc.NO_CLOSE_ENV)
        rc._lock_holders = lambda prof: [] if killed else [4321]
        check("사람이 시킨 조회는 예전처럼 남은 창을 닫는다", rc._free_profile(Path("x")) == "" and len(killed) == 1, killed)
    finally:
        os.environ.pop(rc.NO_CLOSE_ENV, None)
        rc._lock_holders, rc._proc_age_sec, rc.subprocess.run = real_rc

    # ---- 파일·순환기 연결 ----
    real = (ss.FILE, ss._notify, st.ACCOUNTS_FILE, st.CREDS_DIR, st.NAMESPACE)
    sent = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        try:
            ss.FILE = tmp / "sub_state.json"
            ss._cache.update(mtime=None, data=None)
            real_notify = ss._notify
            import notify
            real_send = notify.send
            notify.send = lambda msg, urgent=False: sent.append(msg) or True
            st.ACCOUNTS_FILE = tmp / "accounts.json"
            st.CREDS_DIR = tmp / "creds"
            st.CREDS_DIR.mkdir()
            for x in ("A", "B", "E"):
                (st.CREDS_DIR / f"{x}.json").write_text("{}", encoding="utf-8")
            st.ACCOUNTS_FILE.write_text(json.dumps([{"label": x} for x in ("A", "B", "E")]), encoding="utf-8")

            ss.record("A", ss.classify(MAX, {"status": "active"}), share=False)
            ss.record("E", ss.classify(MAX, {"status": "active"}), share=False)
            check("구독 중이면 순환 후보에 남는다", st.usable_labels() == ["A", "B", "E"], st.usable_labels())
            check("처음 적을 때는 알리지 않는다", sent == [], sent)

            ss.record("E", ss.classify(FREE, {"status": "canceled"}, 403), share=False)
            check("구독이 끝나면 순환 후보에서 빠진다",
                  st.usable_labels() == ["A", "B"] and st.retired_labels() == ["E"], st.usable_labels())
            check("빠질 때 한 번 알린다", len(sent) == 1 and "E" in sent[0] and "뺐습니다" in sent[0], sent)

            ss.record("E", ss.classify(FREE, None, None), share=False)
            check("못 읽은 결과는 지난 기록을 덮지 않는다", st.retired_labels() == ["E"] and len(sent) == 1)
            ss.record("A", ss.classify(FREE, {"status": None, "x": 1}, 403), share=False)
            ss.record("A", ss.classify(FREE, {"status": None, "x": 1}, 403), share=False)
            check("끝난 것처럼 보이는데 확정 못 하면 빼지 않고 하루 한 번만 확인을 부탁한다",
                  "A" in st.usable_labels() and len(sent) == 2 and "확인" in sent[1], sent)
            sent.pop()

            ss.record("E", ss.classify(MAX, {"status": "active"}), share=False)
            check("다시 구독하면 손대지 않아도 후보로 돌아온다",
                  st.usable_labels() == ["A", "B", "E"] and st.retired_labels() == [], st.usable_labels())
            check("돌아올 때 한 번 알린다", len(sent) == 2 and "넣었습니다" in sent[1], sent)

            soon = time.time() + 3600
            ss.record("E", dict(ss.classify(MAX, {"status": "active"}), state="ending", ends_at=soon), share=False)
            check("해지 예약은 끝나는 시각 전까지 후보에 남는다", "E" in st.usable_labels())
            check("해지 예약은 끝나는 시각부터 후보에서 빠진다",
                  st.is_retired({"label": "E"}, now=soon + 1) is True and st.is_retired({"label": "E"}, now=soon - 1) is False)

            kept = ss.record("E", ss.classify(MAX, None, None, details_status=500), share=False)
            check("구독 상세 조회가 실패하면 읽어 둔 해지 예약 시각이 그대로 남는다",
                  kept.get("state") == "ending" and kept.get("ends_at") == soon, kept)

            # 공유 칠판: 모름은 올리지 않고, 더 새 기록은 데이터베이스 조건으로 지킨다
            import shared_state
            real_req = shared_state._request
            board = {"sub:B": {"value": json.dumps({"state": "ended"}), "updated_at": shared_state._to_iso(time.time() + 500)}}
            calls = []
            def fake(method, path, *, params="", body=None, headers=None):
                calls.append(method)
                if method == "POST":   # 줄이 없을 때만 넣는다
                    assert (headers or {}).get("Prefer") == "resolution=ignore-duplicates", headers
                    board.setdefault(body[0]["key"], {"value": body[0]["value"], "updated_at": body[0]["updated_at"]})
                elif method == "PATCH":   # 더 오래된 줄만 바꾼다
                    import urllib.parse as up
                    q = dict(x.split("=", 1) for x in params.split("&"))
                    key, cut = up.unquote(q["key"])[3:], up.unquote(q["updated_at"])[3:]
                    if key in board and board[key]["updated_at"] < cut:
                        board[key] = {"value": body["value"], "updated_at": body["updated_at"]}
                return []
            shared_state._request = fake
            try:
                ss.record("Z", ss.classify(FREE, None, None), share=True)
                check("모름은 공유 칠판에 올리지 않는다", calls == [] and "sub:Z" not in board, calls)
                ss.record("B", ss.classify(MAX, {"status": "active"}), share=True)
                check("공유 칠판에 더 새 기록이 있으면 덮지 않는다", json.loads(board["sub:B"]["value"])["state"] == "ended", board["sub:B"])
                ss.record("A", ss.classify(MAX, {"status": "active"}), share=True)
                check("없던 기록은 공유 칠판에 올린다", json.loads(board["sub:A"]["value"])["state"] == "active")
                ss.record("A", dict(ss.classify(MAX, {"status": "active"}), state="ending", ends_at=soon, at=time.time() + 5), share=True)
                check("더 새로 읽은 기록은 공유 칠판의 옛 기록을 바꾼다", json.loads(board["sub:A"]["value"])["state"] == "ending")
                check("읽고 비교하는 요청 없이 넣기·조건부 바꾸기만 쓴다", set(calls) == {"POST", "PATCH"}, calls)
            finally:
                shared_state._request = real_req
            old = ss.record("A", dict(ss.classify(MAX, {"status": "active"}), at=5), share=False)
            check("더 오래된 관측은 이 머신 기록도 덮지 않는다", old.get("state") == "ending", old)
            got = ss.merge_shared([{"key": "sub:Z", "value": json.dumps({"state": "ended", "at": 100})}])
            check("내 기록이 모름이면 더 오래된 확정 기록도 받는다", got == ["Z"] and ss.load()["labels"]["Z"]["state"] == "ended", got)
            with ss._locked():
                data = ss._fresh(); data["labels"].pop("Z", None); data["labels"].pop("B", None)
                data["labels"]["A"] = ss.classify(MAX, {"status": "active"}); ss._save(data)

            # 지금 쓰는 계정의 구독이 끝났으면 부르기 전에 갈아탄다
            import claude_pool
            real_cp = (claude_pool._pick_account, claude_pool._switch, st.STATE_FILE, st.LOCK_FILE)
            try:
                st.STATE_FILE, st.LOCK_FILE = tmp / "state.json", tmp / "state.lock"
                claude_pool._pick_account = lambda s_, exclude=None, bucket=None, strict=False: "A"
                claude_pool._switch = lambda nxt, leaving=None: True
                ss.record("E", ss.classify(FREE, {"status": "canceled"}, 403, details_status=200), share=False)
                state = st.load_state(); state["current"] = "E"; st.save_state(state)
                import contextlib, io
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    moved = claude_pool._switch_if_blocked(st.load_state())
                check("구독이 끝난 계정에 앉아 있으면 부르기 전에 다른 계정으로 옮긴다",
                      moved == "A" and st.load_state().get("current") == "A", (moved, st.load_state().get("current")))
                # 앞순위로 되돌리기를 방금 시도한 것으로 두어도(대기 중) 구독이 끝난 계정은 옮긴다
                state = st.load_state(); state["current"] = "E"; st.note_reclaim(state); st.save_state(state)
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    moved2 = claude_pool._switch_if_blocked(st.load_state())
                check("앞순위 되돌리기 대기 중이어도 구독이 끝난 계정은 옮긴다", moved2 == "A", moved2)
                real_better = st.better_candidate
                st.better_candidate = lambda *a, **k: None   # 순서상 앞선 계정으로 되돌리기는 이 시험의 대상이 아니다
                try:
                    state = st.load_state(); state["current"] = "B"; st.save_state(state)
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        kept2 = claude_pool._switch_if_blocked(st.load_state())
                    check("구독 중인 계정이면 그대로 둔다", kept2 == "B", kept2)
                finally:
                    st.better_candidate = real_better
                # 켜기 직전 확인: 사용량을 못 읽어도 구독이 끝난 계정에서는 떠난다
                state = st.load_state(); state["current"] = "E"
                with st.with_lock(), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    left = claude_pool._leave_retired(state, None)
                check("켜기 직전 확인은 사용량 조회 전에 구독이 끝난 계정을 떠난다",
                      left == "A" and st.load_state().get("current") == "A", (left, st.load_state().get("current")))
                state = st.load_state(); state["current"] = "B"
                check("구독 중인 계정에서는 아무것도 안 한다", claude_pool._leave_retired(state, None) is None)
                state = st.load_state(); state["current"] = "E"
                claude_pool._pick_account = lambda s_, exclude=None, bucket=None, strict=False: None
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    check("갈아탈 계정이 없으면 없다고 돌려준다(그 계정으로 그대로 켜지 않게)",
                          claude_pool._leave_retired(state, None) is claude_pool.RETIRED_NO_NEXT)
                st.save_state(state)
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    rc_end = claude_pool.ensure_usable(None)
                check("켜기 직전 확인은 끝난 계정뿐이면 전용 종료 코드(4)를 돌려준다", rc_end == claude_pool.ENSURE_ENDED == 4, rc_end)
                # 요청 직전: 끝난 계정에서 못 떠났으면 claude 를 부르지 않는다
                state = st.load_state(); state["current"] = "E"; st.save_state(state)
                called = []
                real_popen = claude_pool.subprocess.run
                claude_pool.subprocess.run = lambda *a, **k: called.append(a) or (_ for _ in ()).throw(RuntimeError("불렀음"))
                try:
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        try:
                            claude_pool.run(["-p", "x"], env={k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"})
                            raised = "안 멈춤"
                        except claude_pool.AllAccountsExhausted:
                            raised = "멈춤"
                        except Exception as exc:
                            raised = type(exc).__name__
                finally:
                    claude_pool.subprocess.run = real_popen
                check("요청 직전: 구독이 끝난 계정뿐이면 claude 를 부르지 않고 멈춘다", raised == "멈춤" and called == [], (raised, len(called)))
                claude_pool.subprocess.run = lambda *a, **k: called.append(a) or (_ for _ in ()).throw(RuntimeError("불렀음"))
                try:
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        try:
                            claude_pool.run(["-p", "x"], env=dict(os.environ, CLAUDE_CONFIG_DIR=str(Path(tmp) / "own")))
                        except claude_pool.AllAccountsExhausted:
                            called.append("멈춤")
                        except Exception:
                            pass
                finally:
                    claude_pool.subprocess.run = real_popen
                check("자기 로그인(CLAUDE_CONFIG_DIR)으로 도는 작업은 공용 계정이 끝났어도 멈추지 않는다", "멈춤" not in called, called)
                # 새 창(AI 오피스 터미널): 자리 계정의 구독이 끝났으면 조회 없는 빠른 길을 쓰지 않고 자리를 다시 준비한다
                import slot_pool as sp
                keep = (sp.seed_store, sp.enabled, sp.stored_labels, sp.slot_current, sp._load, sp.prepare, sp.windows_enabled)
                went = []
                sp.seed_store = lambda b: None; sp.enabled = lambda: True; sp.stored_labels = lambda b: ["A", "E"]
                sp._load = lambda p: {"x": 1}; sp.windows_enabled = lambda: False
                sp.prepare = lambda b, reclaim=True: went.append(b) or (0, "prepared")
                try:
                    sp.slot_current = lambda s_, b: "E"
                    r1 = sp.new_window("fable")
                    sp.slot_current = lambda s_, b: "A"
                    r2 = sp.new_window("fable")
                finally:
                    (sp.seed_store, sp.enabled, sp.stored_labels, sp.slot_current, sp._load, sp.prepare, sp.windows_enabled) = keep
                check("새 창은 자리 계정의 구독이 끝났으면 자리를 다시 준비한다(끝난 계정 자격을 복사하지 않음)",
                      r1 == (0, "prepared") and went == ["fable"] and r2[1] != "prepared", (r1, r2, went))
                seen = {}
                claude_pool._pick_account = lambda s_, exclude=None, bucket=None, strict=False: seen.update(strict=strict) or "A"
                claude_pool._switch = lambda nxt, leaving=None: False
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    check("자격 전환이 실패하면 실패로 돌려준다",
                          claude_pool._leave_retired(state, None, strict=True) is claude_pool.RETIRED_SWITCH_FAIL)
                check("창 지키기에서는 창의 칸을 다 만족하는 계정만 고르게 넘긴다", seen.get("strict") is True, seen)
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    check("전환이 실패해도 끝난 계정으로 켜지 않게 같은 종료 코드(4)를 준다", claude_pool.ensure_usable(None) == 4)
                import slot_pool
                check("구독이 끝난 계정은 창도 붙들지 않는다", slot_pool.window_can_keep(st.load_state(), "E", slot_pool.BUCKETS[0]) is False)
            finally:
                claude_pool._pick_account, claude_pool._switch, st.STATE_FILE, st.LOCK_FILE = real_cp

            ss.record("E", ss.classify(FREE, {"status": "canceled"}, 403, details_status=200), share=False)
            st.NAMESPACE = "codex"
            check("지피티 계정은 라벨이 같아도 이 기록으로 빼지 않는다", st.is_retired({"label": "E"}) is False)
            st.NAMESPACE = "claude"
            check("손으로 적은 retired 는 그대로 듣는다", st.is_retired({"label": "A", "retired": True}) is True)
            check("구독이 살아 있다고 읽힌 계정은 옛 날짜(retire_at)가 지났어도 빼지 않는다",
                  st.is_retired({"label": "A", "retire_at": "2000-01-01"}) is False)
            old_rec = dict(ss.classify(MAX, {"status": "active"}), at=time.time() - 4 * 86400)
            with ss._locked():
                data = ss._fresh(); data["labels"]["A"] = old_rec; ss._save(data)
            check("나흘 묵은 '구독 중' 기록은 retire_at 을 누르지 못한다", st.is_retired({"label": "A", "retire_at": "2000-01-01"}) is True)
            ss.record("A", ss.classify(MAX, {"status": "active"}), share=False)
            check("구독 기록이 없는 계정은 retire_at 을 그대로 듣는다",
                  st.is_retired({"label": "B", "retire_at": "2000-01-01"}) is True)
            check("구독이 끝난 계정은 retire_at 이 앞날이어도 뺀다",
                  st.is_retired({"label": "E", "retire_at": "2999-01-01"}) is True)

            # 여러 프로세스가 동시에 적어도 서로의 기록을 지우지 않는다
            import subprocess
            code = ("import sys,time,sub_state as ss\nfrom pathlib import Path\nss.FILE=Path(sys.argv[1])\n"
                    "for i in range(15):\n    ss.record(sys.argv[2]+str(i), {'state':'active','at':time.time()}, share=False)\n")
            procs = [subprocess.Popen([sys.executable, "-c", code, str(ss.FILE), w], cwd=str(Path(__file__).parent)) for w in ("P", "Q", "R", "S")]
            codes = [p.wait(120) for p in procs]
            ss._cache.update(mtime=None, data=None)
            got = [k for k in ss.load()["labels"] if k[0] in "PQRS"]
            check("네 프로세스가 동시에 60건을 적어도 하나도 안 사라진다", codes == [0, 0, 0, 0] and len(got) == 60, (codes, len(got)))
            with ss._locked():
                data = ss._fresh()
                for k in got:
                    data["labels"].pop(k)
                ss._save(data)

            # 다른 머신이 읽은 기록 받기
            newer = {"state": "active", "at": time.time() + 50, "tier": "default_claude_max_5x"}
            older = {"state": "ended", "at": 5}
            got = ss.merge_shared([{"key": "sub:E", "value": json.dumps(newer)}, {"key": "sub:A", "value": json.dumps(older)},
                                   {"key": "sub:codex:A", "value": json.dumps(newer)}, {"key": "usage:E", "value": "{}"},
                                   {"key": "sub:B", "value": "깨진 값"}])
            check("공유 기록은 더 새로 읽은 것만 받는다", got == ["E"] and st.retired_labels() == [], (got, st.retired_labels()))
            check("등급 이름을 사람 말로 적는다", any("Max 5배" in l for l in ss.status_lines()), ss.status_lines())

            # 라벨을 다른 계정에 다시 배정하면 옛 계정의 기록은 듣지 않는다
            st.ACCOUNTS_FILE.write_text(json.dumps([{"label": "A", "email": "a@x.com"}, {"label": "B", "email": "b@x.com"}, {"label": "E", "email": "old@x.com"}]), encoding="utf-8")
            later = time.time() + 100   # 앞의 공유 기록 시험이 E 에 앞날 시각을 넣어 두었다. 그보다 새 관측으로 적는다
            ss.record("E", ss.classify(FREE, {"status": "canceled"}, 403, details_status=200, now=later), share=False)
            check("메일이 적힌 계정도 구독이 끝나면 뺀다", st.retired_labels() == ["E"], st.retired_labels())
            st.ACCOUNTS_FILE.write_text(json.dumps([{"label": "A", "email": "a@x.com"}, {"label": "B", "email": "b@x.com"}, {"label": "E", "email": "new@x.com"}]), encoding="utf-8")
            check("라벨을 다른 계정에 배정하면 옛 계정의 끝남 기록으로 빼지 않는다", st.retired_labels() == [], st.retired_labels())
            oldrow = {"key": "sub:E", "value": json.dumps(dict(ss.load()["labels"]["E"], at=time.time() + 999))}
            check("다른 머신이 올린 옛 계정 기록도 받지 않는다", ss.merge_shared([oldrow]) == [] and st.retired_labels() == [])
            ss.record("E", ss.classify(MAX, {"status": "active"}), share=False)   # 옛 계정 기록보다 이른 시각이어도 받는다
            check("새 계정으로 읽은 기록이 옛 기록을 대신한다", ss.load()["labels"]["E"]["state"] == "active" and ss.alive("E"))
            before_e = dict(ss.load()["labels"]["E"])
            ss.record("E", ss.classify(FREE, {"status": "canceled"}, 403, details_status=200, now=time.time() + 5000), share=False, who="someone-else")
            check("조회하는 사이 라벨의 계정이 바뀌었으면 그 결과를 적지 않는다", ss.load()["labels"]["E"] == before_e)
            nowho = {"key": "sub:A", "value": json.dumps({"state": "ended", "at": time.time() + 999})}
            check("계정 지문이 없는 공유 기록은 메일이 적힌 계정에 쓰지 않는다", ss.merge_shared([nowho]) == [] and "A" not in st.retired_labels())
            st.ACCOUNTS_FILE.write_text(json.dumps([{"label": x} for x in ("A", "B", "E")]), encoding="utf-8")

            ss.FILE.write_text("{깨진 파일", encoding="utf-8")
            ss._cache.update(mtime=None, data=None)
            check("기록 파일이 깨져도 아무도 빼지 않는다", st.retired_labels() == [])
            notify.send = real_send
        finally:
            ss.FILE, ss._notify, st.ACCOUNTS_FILE, st.CREDS_DIR, st.NAMESPACE = real
            ss._cache.update(mtime=None, data=None)

    print(f"\n{COUNT[0] - len(FAILS)}/{COUNT[0]} 통과")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
