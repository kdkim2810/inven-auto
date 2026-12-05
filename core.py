"""Pure parsing/accounting helpers. No network or credentials."""
import re
from dataclasses import dataclass


class StopRun(RuntimeError):
    def __init__(self, message, code="PROCESS_STOPPED"):
        super().__init__(message)
        self.code = code


@dataclass
class Reward:
    xp: int = 0
    ini: int = 0
    beni: int = 0

    def minus(self, other):
        return Reward(self.xp - other.xp, self.ini - other.ini, self.beni - other.beni)

    def as_dict(self):
        return {"experience": self.xp, "ini": self.ini, "beni": self.beni}


def parse_reward(text):
    values = {}
    for field, label in [("xp", "경험치"), ("ini", "이니"), ("beni", "베니")]:
        found = re.findall(r"([\d,]+)\s*" + label, text)
        values[field] = sum(int(v.replace(",", "")) for v in found)
    if not re.search(r"경험치|이니|베니", text):
        raise StopRun("보상 수치를 읽지 못했습니다. 화면 구조 확인이 필요합니다.")
    return Reward(**values)


def parse_counts(text):
    m = re.search(r"무료\s*:\s*(\d+)\s*개\s*,\s*유료\s*:\s*(\d+)\s*개", text)
    if not m:
        raise StopRun("주사위 잔여 횟수를 읽지 못했습니다.")
    free, paid = map(int, m.groups())
    if not 0 <= free <= 6 or not 0 <= paid <= 2:
        raise StopRun("주사위 잔여 횟수가 예상 범위를 벗어났습니다.")
    return free, paid


def purchase_price(message):
    # Only the exact, inspected purchase prompt is accepted. No generic OK-all.
    m = re.fullmatch(r"\s*주사위\s*1개를\s*['\"]?([\d,]+)이니['\"]?로\s*구매하실 수 있습니다\.\s*구매하시겠습니까\?\s*", message)
    return int(m[1].replace(",", "")) if m else None


@dataclass
class Budget:
    reserved: int = 0
    confirmed: int = 0
    limit: int = 200

    def reserve(self, price):
        if price is None or price != 100 or self.reserved + price > self.limit:
            raise StopRun("승인된 추가 주사위 가격/일일 지출 한도를 벗어났습니다.", "PURCHASE_LIMIT")
        self.reserved += price


def parse_log_rows(rows):
    """Use dated server-rendered log rows, never infer rewards from dice faces."""
    if len(rows) > len(set(rows)):
        raise StopRun("동일한 보상 기록이 중복되어 정확한 집계가 불가능합니다.")
    return set(rows)


def delta_logs(before, after):
    if not before.issubset(after):
        raise StopRun("기존 보상 기록이 사라졌습니다. 월 변경/로그 잘림 여부를 확인하세요.")
    new = sorted(after - before)
    total = Reward()
    purchases = 0
    for row in new:
        if any(label not in ('경험치', '이니', '베니')
               for label in re.findall(r'[\d,]+\s*([가-힣]+)\s*획득', row)):
            raise StopRun("새 보상 종류를 해석하지 못했습니다.", "HISTORY_MISMATCH")
        if "주사위 구매" in row:
            purchases += 1
        if re.search(r"[\d,]+\s*(?:경험치|이니|베니)\s*획득", row):
            r = parse_reward(row)
            total.xp += r.xp
            total.ini += r.ini
            total.beni += r.beni
        elif re.search(r"\[주사위 사용:\s*[1-6]\]\s*0\s+획득\s*$", row):
            # The site's empty square is rendered as "0 획득", without a unit.
            pass
        elif "획득" in row:
            raise StopRun("새 보상 종류를 해석하지 못했습니다.", "HISTORY_MISMATCH")
    return total, purchases, new
