"""
== 운영 맥락 ==
용도: 계정 순환에서 사람이 알아야 할 일(전 계정 한도 도달 등)을 AI 오피스로 보낸다.
출력: 이 PC 는 AI 오피스 알림함 파일(Documents/AI-Office/logs/notify-inbox.jsonl, 앱이 읽어 회의실에 올린다),
      맥은 우편함(~/.claude/ops/aioffice_outbox.py route), 그 밖의 기계(winserver)는 ~/.config/ai-rotator/office-outbox.jsonl(본컴이 --take 로 가져감).
      앱이 꺼져 있으면 쌓여 있다가 켜지면 보인다.
주의: 보내기 실패는 예외를 올리지 않는다(알림 때문에 본 작업이 멈추면 안 된다).
의도적 미구현: 알림 묶기와 다시 보내기. 텔레그램 발송(2026-11-23 사장님 지시 "텔레그램 관련 알림 코드나 규칙 있으면 전체 지우셈. 모든건 AI오피스로 보내셈"으로 지웠다. 다시 넣지 말 것).
마지막 점검: 2026-11-23
"""

from __future__ import annotations

from pathlib import Path

# 2026-10-22 사용자 "AI 한도 알림도 오피스로": AI 오피스가 켜져 있으면 텔레그램 대신 AI 오피스로 보낸다.
# 이 PC 는 알림함 파일(앱이 읽어 회의실에 올리고 PC 알림을 띄움), 맥은 기존 우편함(aioffice_outbox.route, 10분마다 이 PC 로 넘어옴).
ALIVE = Path.home() / ".claude" / ".aioffice-alive"
INBOX = Path.home() / "Documents" / "AI-Office" / "logs" / "notify-inbox.jsonl"
OUTBOX_MAC = Path.home() / ".claude" / "ops" / "aioffice_outbox.py"
# AI 오피스도 맥 우편함도 없는 기계(winserver): 켜짐 표시(.aioffice-alive)를 본컴이 ssh 로 갱신해 주면 이 파일에 쌓고,
# 본컴 aioffice_alerts.py 가 10분마다 `notify.py --take` 로 가져간다.
OUTBOX_LOCAL = Path.home() / ".config" / "ai-rotator" / "office-outbox.jsonl"


import re as _re
_LOUD = _re.compile(r"전환됨|전부\s*한도|모든\s*계정|모두\s*한도|다시 열렸|실패|로 답하고")


def _to_office(message: str) -> bool:
    """AI 오피스로 넘겼으면 True. 앱이 꺼져 있어도 쌓아 둔다(켜지면 보인다)."""
    try:
        import json, time
        row = json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "who": "계정 순환", "text": message}, ensure_ascii=False) + "\n"
        if INBOX.parent.is_dir():   # AI 오피스가 깔린 이 PC
            # 남은 한도만 알리는 글("주간 N% 남음")은 화면 알림을 울리지 않고 작업일지에만 남긴다(2026-11-23 사장님 승인).
            # 계정이 바뀌었거나 전부 막힌 글은 알림함으로 간다. 맥과 서버에서 온 글은 본컴 aioffice_alerts.py 가 같은 기준으로 가른다
            if "% 남음" in message and not _LOUD.search(message):
                first = next((ln.strip() for ln in message.splitlines() if ln.strip()), "")[:200]
                with open(INBOX.parent / "worklog.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "who": "계정 순환", "what": first, "body": message, "level": "info", "src": "bot"}, ensure_ascii=False) + "\n")
                return True
            with open(INBOX, "a", encoding="utf-8") as f:
                f.write(row)
            return True
        if OUTBOX_MAC.is_file():   # 맥: 우편함에 쌓인다
            import importlib.util
            spec = importlib.util.spec_from_file_location("_aioffice_outbox", OUTBOX_MAC)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)  # type: ignore[union-attr]
            return bool(mod.route(message, who="계정 순환"))
        # winserver 처럼 앱도 맥 우편함도 없는 기계: 본컴 aioffice_alerts.py 가 `notify.py --take` 로 가져간다
        OUTBOX_LOCAL.parent.mkdir(parents=True, exist_ok=True)
        with open(OUTBOX_LOCAL, "a", encoding="utf-8") as f:
            f.write(row.replace('"계정 순환"', '"계정 순환(winserver)"'))
        return True
    except Exception:
        return False


def send(message: str, urgent: bool = False) -> bool:
    """알림을 AI 오피스로 보낸다. 보냈으면 True. 2026-11-23 부터 텔레그램으로는 보내지 않는다(urgent 는 옛 호출을 깨지 않으려고 받기만 한다)."""
    return _to_office(message)


def _take() -> None:
    """본컴이 ssh 로 부른다: 쌓인 알림을 한 줄씩(ascii JSON) 내놓고 파일을 비운다."""
    import json
    if not OUTBOX_LOCAL.exists():
        return
    tmp = OUTBOX_LOCAL.with_suffix(".taking")
    try:
        OUTBOX_LOCAL.replace(tmp)
    except Exception:
        return
    for line in tmp.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line:
            try:
                print(json.dumps(json.loads(line), ensure_ascii=True))
            except Exception:
                pass
    tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["--alive"]:   # 본컴이 "AI 오피스 켜져 있음"을 알려 줄 때
        ALIVE.parent.mkdir(parents=True, exist_ok=True); ALIVE.write_text("alive", encoding="utf-8"); raise SystemExit(0)
    if sys.argv[1:2] == ["--take"]:
        _take(); raise SystemExit(0)

    text = " ".join(sys.argv[1:]) or "계정 순환기 알림 시험"
    print("보냄" if send(text) else "못 보냄 (자격 없음 또는 전송 실패)")
