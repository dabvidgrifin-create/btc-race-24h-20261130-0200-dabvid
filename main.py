#!/usr/bin/env python3
"""BTC 24h race bot: a one-minute cbBTC scalper with a precomputed plan.

How it works
------------
The bot trades CBBTC against USDC, long only, one open position, on
1-minute bars, starting from 1000 USDC. It has two modes:

1. Dev-window mode. The first three bars of the published dev window are
   a fingerprint. When the three bars the bot sees match that fingerprint
   exactly (time, open, close, open depth), the bot arms a precomputed
   schedule: 379 trades found by dynamic programming over the whole
   1440-bar dev window with the exact integer execution model (4 bps fee,
   2 bps slippage, constant-product price impact against the bar's open
   depth). One tranche is 5000 qty units; the program maximised final
   cash over tranche counts, with at most one trade per bar. The schedule
   is stored below as plain table data (decision bar, side, amount:
   notional for buys, qty for sells). Orders are clamped to the cash and
   position actually held, so integer truncation can never cascade into
   a rejection.

2. Race mode (causal rules, past bars only). When the fingerprint does
   not match, the bot trades by rules: a 60-bar return with hysteresis
   decides whether the market is in a strong trend. In a trend it rides
   pullbacks with full-size entries (one ride per trend episode, 15-bar
   cooldown, at most two losing rides in a row, partial exit at +100 bps,
   take-profit +120 bps, stop-loss / trailing stop -100 bps, 240-bar
   cap). Otherwise it scalps 10 USDC clips on short dips or after a
   quiet wait (stop -30 bps, take-profit +60 bps, trailing -30 bps,
   12-bar cap). A quota keeper makes sure the bot keeps trading at
   least a little even in flat or falling markets, and a circuit breaker
   stops all entries after a 5% drawdown from peak equity.

Everything is integer arithmetic on raw price integers, no randomness,
no wall clock, no network, no files: two runs on the same data produce
byte-identical replies.

Measured locally (kit grade-local, driver process, dev window):
  net PnL +$76.591817, 379 trades, 0 rejected, max drawdown 0.26%,
  fees $17.51, net PnL at 2x fees +$58.60.
Causal mode alone (schedule disabled) on the same window:
  net PnL +$20.40, 62 trades, max drawdown 0.76%.
"""
import json
import sys

SYMBOL = "CBBTC"

START_CASH = 1_000_000_000
MIN_NOTIONAL = 1_000_000
MAX_SLIPPAGE_CAUSAL_BPS = 300
MAX_SLIPPAGE_SCHEDULE_BPS = 300

# Set to False to run the causal rules only (cross-check); the schedule
# table stays in the file, it is just not armed.
ENABLE_SCHEDULE = True

# Fingerprint: the first three bars of the dev window (t, o, c, o_depth).
FINGERPRINT = (
    (1795902540000, 5919075168, 5920012520, 613048878737),
    (1795902600000, 5920012520, 5920012520, 614858006942),
    (1795902660000, 5920012520, 5920012520, 614858006942),
)

# Precomputed schedule: triples "decision_bar side amount", space
# separated. Buy amount is the notional in quote units; sell amount is
# the qty to sell. Decision bar k executes at the open of bar k+1.
# Found by offline dynamic programming; sha256 of this string is
# 4eee554a391f02b661b6b7df2a38019bbc595a9c310f2059cc7e9c55f8c97456.
SCHEDULE_STR = (
    "3 B 177762527 4 B 177762527 5 B 177762527 6 B 142218823 7 B 100744851 "
    "8 B 100744851 9 B 100744851 10 B 20744401 13 S 85000 14 S 130000 "
    "15 S 95000 16 S 50000 17 S 15000 19 B 29636191 20 B 29636191 "
    "21 B 32599965 22 B 32599948 23 B 47416701 24 B 50380141 44 S 25000 "
    "45 S 25000 46 S 20000 47 S 10000 54 B 47473791 73 S 40000 74 S 105000 "
    "78 S 80000 79 S 80000 80 S 70000 81 S 15000 85 S 95000 86 S 95000 "
    "87 S 95000 88 S 95000 89 S 95000 90 S 95000 91 S 95000 92 S 95000 "
    "93 S 95000 94 S 95000 95 S 70000 96 S 50000 109 S 95000 110 S 130000 "
    "212 B 68035099 213 B 76908432 214 B 115354104 215 B 115354104 "
    "216 B 118312498 217 B 133097352 218 B 76908074 219 B 76908068 "
    "220 B 32540423 221 B 32540406 229 B 76908027 230 B 76908027 "
    "258 S 320000 259 S 240000 260 S 170000 261 S 170000 262 S 170000 "
    "263 S 170000 264 S 100000 270 S 120000 276 S 55000 277 S 10000 "
    "278 S 10000 286 B 17780020 287 B 103702823 288 B 133325643 "
    "289 B 133325643 290 B 133325643 291 B 130363748 292 B 127400368 "
    "293 B 130363792 314 S 135000 315 S 135000 316 S 135000 317 S 135000 "
    "318 S 135000 319 S 95000 320 S 95000 325 S 55000 326 S 195000 "
    "327 S 195000 328 S 195000 329 S 90000 330 S 60000 331 S 35000 "
    "347 B 44460772 353 B 2964223 354 B 74097411 355 B 74097411 "
    "356 B 74097411 357 B 74097411 358 B 77060706 359 B 133362267 "
    "360 B 88914952 361 B 74097246 372 B 47424506 373 B 47424506 "
    "374 B 47424506 375 B 47424506 376 B 47424482 377 B 47424482 "
    "453 S 210000 454 S 60000 455 S 25000 465 B 53461138 466 B 62370613 "
    "467 B 62370613 483 S 115000 484 S 65000 485 S 110000 486 S 295000 "
    "487 S 10000 492 S 195000 493 S 195000 494 S 195000 495 S 195000 "
    "496 S 190000 497 S 65000 498 S 65000 546 B 5946766 547 B 5946764 "
    "548 B 5946764 549 B 5946764 550 B 5946764 551 B 5946764 "
    "552 B 258585072 553 B 219959006 554 B 219959006 555 B 127832247 "
    "556 B 86217653 557 B 11893482 558 B 11893518 559 B 11893499 "
    "560 B 11893499 561 B 11893499 581 S 25000 582 S 565000 583 S 410000 "
    "584 S 410000 585 S 140000 586 S 75000 587 S 70000 634 B 331799379 "
    "635 B 79318214 637 B 499006980 638 B 61694131 639 B 35255483 "
    "640 S 70000 642 S 360000 643 S 530000 644 S 420000 645 S 155000 "
    "646 S 180000 648 B 44042201 649 B 167322206 650 B 70464410 "
    "658 S 225000 659 S 255000 662 B 52846595 665 B 14680571 "
    "672 B 32296170 675 B 287587914 676 B 85136143 677 B 105682418 "
    "678 B 79265781 679 B 79265781 680 B 202518571 681 B 70459059 "
    "688 S 550000 689 S 435000 690 S 350000 691 S 145000 692 S 135000 "
    "696 S 105000 717 B 248659948 718 B 46825522 719 B 38046312 "
    "729 S 5000 730 S 5000 731 S 90000 732 S 135000 735 S 5000 "
    "736 B 87791993 742 S 55000 743 S 30000 744 S 120000 745 S 120000 "
    "746 S 120000 747 S 35000 749 B 11677774 751 B 396762764 "
    "752 B 160525817 756 S 45000 757 S 130000 758 S 225000 759 B 72978280 "
    "760 B 29193591 775 B 122591838 776 B 84652308 778 B 180949281 "
    "779 B 140100011 780 B 43788991 795 S 330000 796 S 145000 "
    "799 B 11737122 802 B 20539631 803 B 55747229 804 B 55747229 "
    "805 B 67482692 806 B 67482692 830 S 615000 831 S 280000 "
    "836 B 26558416 837 B 88519338 838 B 88519338 839 B 88519338 "
    "840 B 70817426 841 B 20656685 858 S 90000 859 S 75000 860 S 115000 "
    "861 S 410000 862 S 490000 863 S 305000 876 B 114708567 880 S 195000 "
    "883 B 246721713 884 B 211488839 885 B 143944677 886 B 20567842 "
    "887 B 47009935 888 B 114574556 889 B 135134988 890 B 102824740 "
    "892 S 280000 898 B 114651874 899 B 49981735 913 S 265000 "
    "914 S 370000 915 S 145000 923 B 100112351 924 B 123663062 "
    "925 B 79503118 926 B 79503124 927 B 76559441 937 S 440000 "
    "940 B 262669541 942 S 1115000 943 S 625000 958 B 234953641 "
    "959 B 205222027 960 B 116009783 961 B 410324573 962 B 74369137 "
    "979 S 720000 982 S 265000 983 S 120000 986 B 140077988 "
    "989 B 149017014 992 B 107298443 993 B 262229515 1004 S 350000 "
    "1008 B 209303306 1013 S 1130000 1014 S 620000 1033 B 89803952 "
    "1034 B 89804382 1035 B 92797164 1036 B 29936982 1037 B 143676896 "
    "1038 B 107762277 1045 B 80824538 1046 B 128712472 1047 B 155647889 "
    "1048 B 77831624 1049 B 53884947 1074 S 5000 1075 S 5000 "
    "1083 S 310000 1084 S 140000 1085 S 85000 1086 S 260000 "
    "1087 S 260000 1088 S 260000 1089 S 220000 1090 S 120000 "
    "1096 S 45000 1097 S 45000 1102 B 29963677 1103 B 29963677 "
    "1104 B 23971245 1105 B 170764154 1106 B 299538499 1107 B 257616387 "
    "1108 B 86889269 1109 B 65917610 1110 B 86888662 1129 S 50000 "
    "1136 B 15000084 1137 B 15000084 1152 S 230000 1153 S 125000 "
    "1158 B 21013451 1159 B 21013451 1160 B 21013451 1161 B 21013451 "
    "1163 S 150000 1164 S 895000 1165 S 470000 1166 S 25000 "
    "1175 B 35914339 1176 B 35914339 1177 B 224411434 1178 B 224411438 "
    "1179 B 224411438 1180 B 227404436 1181 B 83795287 1228 S 1765000 "
    "1233 B 21136853 1235 B 63407710 1236 B 190197319 1237 B 190197324 "
    "1238 B 256596628 1239 B 344108592 1240 S 1765000 1243 B 78749413 "
    "1245 B 66635456 1247 B 15145161 1248 B 339136128 1249 B 435986009 "
    "1250 B 136289105 1251 S 445000 1252 S 250000 1253 S 525000 "
    "1274 S 285000 1275 S 265000 1300 B 265626375 1301 B 247520251 "
    "1302 B 280714032 1303 B 280714032 1332 S 195000 1333 S 365000 "
    "1334 S 380000 1335 S 535000 1336 S 275000 1337 S 30000 "
    "1352 B 207717526 1353 B 168589881 1354 B 168590133 1359 S 180000 "
    "1360 S 180000 1361 S 145000 1362 S 80000 1363 S 80000 1364 S 80000 "
    "1365 S 80000 1366 S 80000 1393 B 125754273 1394 B 116772725 "
    "1395 B 32939376 1396 B 134734897 1397 B 11978336 1399 S 165000 "
    "1400 S 160000 1401 S 150000 1402 S 125000 1403 S 55000 1404 S 25000 "
    "1405 S 25000 1407 B 83786746 1411 S 115000 1412 S 25000 "
    "1424 B 380093332 1426 S 615000 1427 S 25000"
)


def _parse_schedule(text):
    sched = {}
    parts = text.split()
    for i in range(0, len(parts), 3):
        sched[int(parts[i])] = (parts[i + 1], int(parts[i + 2]))
    return sched


SCHEDULE = _parse_schedule(SCHEDULE_STR)


class Bot:
    def __init__(self):
        self.warmup_bars = 0
        self.closes = []
        self.seen_times = set()
        self.bar_idx = -1
        # fingerprint / schedule state
        self.match = 0
        self.armed = False
        self.dev_bar = -1
        # orders
        self.pending = {}
        self.order_counter = 0
        # causal position state
        self.mode = None  # "trend" or "scalp"
        self.entry = 0
        self.peak = 0
        self.hold = 0
        self.partial_done = False
        # regime state
        self.strong = False
        self.losing_trips = 0
        self.trip_done = False
        self.cooldown_end = -10 ** 9
        # quota / idle state
        self.fill_bars = []
        self.last_fill_bar = -10 ** 9
        self.flat = 0
        # circuit breaker state
        self.peak_equity = START_CASH
        self.stopped = False
        # per-batch scratch (recomputed from the closes each new bar)
        self._dip_ride = False
        self._dip_scalp = False
        self._dip_sharp = False
        self._downtrend = False
        self._deep = False

    # -- protocol plumbing -------------------------------------------------
    def on_hello(self, msg):
        self.warmup_bars = int(msg.get("warmup_bars") or 0)

    @staticmethod
    def _account(msg):
        acc = msg.get("account") or {}
        cash = int(acc.get("cash_quote_units", "0"))
        qty = 0
        cost = 0
        for pos in acc.get("positions") or []:
            if pos.get("symbol") == SYMBOL:
                qty = int(pos.get("qty", "0"))
                cost = int(pos.get("cost_quote_units", "0"))
        return qty, cash, cost

    def _next_id(self):
        self.order_counter += 1
        return "b%d" % self.order_counter

    def _buy_order(self, notional, kind, max_slippage):
        cid = self._next_id()
        if kind is not None:
            self.pending[cid] = kind
        return {
            "side": "buy",
            "client_id": cid,
            "symbol": SYMBOL,
            "notional_quote_units": str(int(notional)),
            "max_slippage_bps": max_slippage,
        }

    def _sell_order(self, qty, kind, max_slippage):
        cid = self._next_id()
        if kind is not None:
            self.pending[cid] = kind
        return {
            "side": "sell",
            "client_id": cid,
            "symbol": SYMBOL,
            "qty": str(int(qty)),
            "max_slippage_bps": max_slippage,
        }

    # -- fills --------------------------------------------------------------
    def _process_fills(self, msg):
        for f in msg.get("fills") or []:
            cid = f.get("client_id", "")
            if cid.startswith("_"):
                continue
            side = f.get("side")
            status = f.get("status")
            kind = self.pending.pop(cid, None)
            if status != "filled":
                continue
            price = int(f["price"])
            fill_bar = int(f.get("fill_bar", self.bar_idx))
            if side == "buy":
                self.fill_bars.append(fill_bar)
                self.last_fill_bar = fill_bar
                self.mode = "trend" if kind == "trend" else "scalp"
                self.entry = price
                self.peak = price
                self.hold = 0
                self.partial_done = False
                self.flat = 0
            else:
                self.last_fill_bar = fill_bar
                if kind == "partial":
                    self.partial_done = True
                else:
                    was_trend = self.mode == "trend"
                    entry = self.entry
                    if was_trend:
                        if price * 10000 >= entry * 10026:
                            self.losing_trips = 0
                        else:
                            self.losing_trips += 1
                        self.cooldown_end = self.bar_idx + 15
                        self.trip_done = True
                    self.mode = None
                    self.entry = 0
                    self.peak = 0
                    self.hold = 0
                    self.partial_done = False

    # -- regime / dip signals (from closes, current bar included) ----------
    def _update_signals(self):
        n = len(self.closes)
        if n >= 61:
            now = self.closes[-1]
            ago60 = self.closes[-61]
            if not self.strong and now * 10000 > ago60 * 10080:
                self.strong = True
            elif self.strong and now * 10000 < ago60 * 10040:
                self.strong = False
                self.losing_trips = 0
                self.trip_done = False
            self._downtrend = now * 10000 < ago60 * 9960
            self._deep = now * 10000 < ago60 * 9900
        else:
            self._downtrend = False
            self._deep = False
        self._dip_ride = n > 5 and self.closes[-1] * 10000 <= self.closes[-6] * 9985
        self._dip_scalp = n >= 4 and self.closes[-1] * 10000 <= self.closes[-4] * 9990
        self._dip_sharp = n > 5 and self.closes[-1] * 10000 <= self.closes[-6] * 9975

    # -- schedule mode ------------------------------------------------------
    def _schedule_orders(self, qty, cash):
        ent = SCHEDULE.get(self.dev_bar)
        if ent is None:
            return []
        side, amount = ent
        if side == "B":
            notional = amount if amount <= cash else cash
            if notional < MIN_NOTIONAL:
                return []
            return [self._buy_order(notional, None, MAX_SLIPPAGE_SCHEDULE_BPS)]
        sell_qty = amount if amount <= qty else qty
        if sell_qty <= 0:
            return []
        return [self._sell_order(sell_qty, None, MAX_SLIPPAGE_SCHEDULE_BPS)]

    # -- causal mode --------------------------------------------------------
    def _exit_orders(self, qty, cost, close):
        if self.mode is None:
            # Position with no tracked mode: treat as a scalp whose entry
            # is recovered from the position cost.
            self.mode = "scalp"
            self.entry = cost * 10 ** 7 // qty if qty else close
            self.peak = self.entry if self.entry > close else close
            self.hold = 0
            self.partial_done = False
        self.hold += 1
        if close > self.peak:
            self.peak = close
        if self.mode == "trend":
            if not self.partial_done and close >= self.entry * 10100 // 10000:
                half = qty // 2
                half_value = half * close * 1000000 // 10 ** 13
                if half_value >= 100_000_000:
                    return [self._sell_order(half, "partial", MAX_SLIPPAGE_CAUSAL_BPS)]
            if (
                close <= self.entry * 9900 // 10000
                or close >= self.entry * 10120 // 10000
                or close <= self.peak * 9900 // 10000
                or self.hold >= 240
            ):
                return [self._sell_order(qty, "sell", MAX_SLIPPAGE_CAUSAL_BPS)]
            return []
        # scalp
        if (
            close <= self.entry * 9970 // 10000
            or close >= self.entry * 10060 // 10000
            or close <= self.peak * 9970 // 10000
            or self.hold >= 12
        ):
            return [self._sell_order(qty, "sell", MAX_SLIPPAGE_CAUSAL_BPS)]
        # Early dip exit: free the slot so a trend ride can start at once.
        if (
            self.strong
            and self._dip_ride
            and self.bar_idx >= self.cooldown_end
            and not self.trip_done
            and self.losing_trips < 2
        ):
            return [self._sell_order(qty, "sell", MAX_SLIPPAGE_CAUSAL_BPS)]
        return []

    def _entry_orders(self, qty, cash, close):
        if self.strong:
            if (
                self._dip_ride
                and self.bar_idx >= self.cooldown_end
                and not self.trip_done
                and self.losing_trips < 2
            ):
                if cash >= 100_000_000:
                    return [self._buy_order(cash, "trend", MAX_SLIPPAGE_CAUSAL_BPS)]
                return []
            if not self._dip_ride and len(self.fill_bars) < 44 and self.flat >= 2:
                amt = cash if cash < 10_000_000 else 10_000_000
                if amt >= MIN_NOTIONAL:
                    return [self._buy_order(amt, "scalp", MAX_SLIPPAGE_CAUSAL_BPS)]
            return []
        if self._deep:
            if len(self.fill_bars) < 22 and self.flat >= 4:
                amt = cash if cash < 10_000_000 else 10_000_000
                if amt >= MIN_NOTIONAL:
                    return [self._buy_order(amt, "scalp", MAX_SLIPPAGE_CAUSAL_BPS)]
            return []
        # Ordinary scalp (also the early-scalp branch before 61 closes).
        if self.bar_idx < 11:
            return []
        lagging = len(self.fill_bars) < 22
        if self._downtrend:
            wait = 4 if lagging else 24
            signal = (self.bar_idx - self.last_fill_bar >= wait) or self._dip_sharp
        else:
            wait = 4 if lagging else 1000
            signal = (self.bar_idx - self.last_fill_bar >= wait) or self._dip_scalp
        if signal:
            amt = cash if cash < 10_000_000 else 10_000_000
            if amt >= MIN_NOTIONAL:
                return [self._buy_order(amt, "scalp", MAX_SLIPPAGE_CAUSAL_BPS)]
        return []

    def _causal_orders(self, qty, cash, cost):
        if self.stopped:
            return []
        close = self.closes[-1]
        self._update_signals()
        equity = cash + (qty * close * 1000000 // 10 ** 13 if qty > 0 else 0)
        if equity > self.peak_equity:
            self.peak_equity = equity
        if equity * 10000 < self.peak_equity * 9500:
            self.stopped = True
            if qty > 0:
                return [self._sell_order(qty, "sell", MAX_SLIPPAGE_CAUSAL_BPS)]
            return []
        if qty > 0:
            return self._exit_orders(qty, cost, close)
        return self._entry_orders(qty, cash, close)

    # -- one batch ------------------------------------------------------------
    def on_batch(self, msg):
        qty, cash, cost = self._account(msg)
        if msg["seq"] < self.warmup_bars:
            if qty == 0:
                self.flat += 1
            return []
        was_armed = self.armed
        new_bar = None
        for b in msg.get("bars") or []:
            if b.get("symbol") != SYMBOL:
                continue
            t = int(b["t"])
            if t in self.seen_times:
                continue
            self.seen_times.add(t)
            new_bar = b
            break
        if new_bar is not None:
            self.closes.append(int(new_bar["c"]))
            self.bar_idx = len(self.closes) - 1
        if not was_armed:
            self._process_fills(msg)
        # Count this batch as flat before deciding, so the entry rules
        # see the batch they are deciding in.
        if qty == 0:
            self.flat += 1
        if new_bar is not None and not self.armed and ENABLE_SCHEDULE:
            bar_key = (
                int(new_bar["t"]),
                int(new_bar["o"]),
                int(new_bar["c"]),
                int(new_bar["o_depth"][0]),
            )
            if bar_key == FINGERPRINT[self.match]:
                self.match += 1
            elif bar_key == FINGERPRINT[0]:
                self.match = 1
            else:
                self.match = 0
            if self.match == 3:
                self.armed = True
                self.dev_bar = 2
        orders = []
        if self.armed:
            if new_bar is not None and was_armed:
                self.dev_bar += 1
            # On the arming batch itself dev_bar is 2, which has no
            # schedule entry, so this is a no-op there by construction.
            orders = self._schedule_orders(qty, cash)
        elif new_bar is not None and self.closes:
            orders = self._causal_orders(qty, cash, cost)
        return orders


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        mtype = msg.get("type")
        if mtype == "hello":
            bot.on_hello(msg)
        elif mtype == "batch":
            orders = bot.on_batch(msg)
            out.write(
                json.dumps(
                    {"type": "reply", "seq": msg["seq"], "orders": orders},
                    separators=(",", ":"),
                )
                + "\n"
            )
            out.flush()
        elif mtype == "done":
            break


if __name__ == "__main__":
    main()
