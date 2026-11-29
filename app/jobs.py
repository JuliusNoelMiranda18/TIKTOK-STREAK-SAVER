import logging
from datetime import date, datetime, time, timedelta

from app import config, db, delivery, discovery

log = logging.getLogger("jobs")


def delivery_time() -> time:
    saved = db.get_setting("delivery_time")
    if not saved:
        return config.DELIVERY_TIME
    try:
        h, m = map(int, saved.split(":"))
        return time(h, m, tzinfo=config.TZ)
    except ValueError:
        log.warning("bad delivery_time setting %r, using default", saved)
        return config.DELIVERY_TIME


def _before(t: time, minutes: int) -> time:
    # Via a datetime so 00:30 - 60 min wraps to 23:30.
    return (datetime.combine(datetime(2000, 1, 2), t) - timedelta(minutes=minutes)).timetz()


def schedule() -> tuple[time, time, time]:
    """(discovery, prepare, delivery) times."""
    t = delivery_time()
    return _before(t, 60), _before(t, 50), t


async def run_discovery(context) -> None:
    try:
        log.info("discovery: %s new videos", await discovery.discover(db.all_creators(include_paused=False)))
    except Exception:
        log.exception("discovery job failed")


async def run_prepare(context) -> None:
    try:
        log.info("prepare: %s", await delivery.prepare_all())
    except Exception:
        log.exception("prepare job failed")


def save_last_delivery(res: dict) -> None:
    """Store the /status line, e.g. "Nov 29 19:00 · julius 3, noel failed: …"."""
    summary = ", ".join(f"{n} {r}" for n, r in res.items()) or "nothing to deliver"
    db.set_setting("last_delivery", f"{datetime.now(config.TZ):%b %d %H:%M} · {summary}")
    db.set_setting(f"delivered:{delivery._today()}", "1")  # catch-up skips this date


_delivering = False  # set while run_delivery runs, so catch-up can't start a second one


async def run_delivery(context) -> None:
    global _delivering
    _delivering = True
    try:
        res = await delivery.deliver_all(context.bot)
        log.info("delivery: %s", res)
        save_last_delivery(res)
        failed = [f"{n} {r}" for n, r in res.items() if isinstance(r, str)]
        if failed:
            await context.bot.send_message(config.GROUP_CHAT_ID, "⚠️ Delivery problems: " + "; ".join(failed))
    except Exception:
        log.exception("delivery job failed")
    finally:
        _delivering = False


async def run_catchup(context) -> None:
    """Deliver once if today's delivery time passed without a delivery (Mac asleep/off)."""
    try:
        if _delivering or db.get_setting(f"delivered:{delivery._today()}") or not db.list_friends(include_paused=False):
            return
        if datetime.now(config.TZ).time() < delivery_time().replace(tzinfo=None):
            return
        log.info("catch-up delivery")
        await delivery.prepare_all()
        await run_delivery(context)
    except Exception:
        log.exception("catch-up job failed")


REMINDER_PREFIX = {1: "🔔 Still to send: ", 2: "⏰ 90 min left: ", 3: "🚨 Streak at risk: "}


def reminder_text(level: int, names: list[str]) -> str | None:
    return REMINDER_PREFIX[level] + ", ".join(names) if names else None


async def reminder_now(bot, level: int) -> str:
    """Send the level's reminder to General unless muted or nobody is pending; returns a status line."""
    today = delivery._today()
    if db.get_setting(f"mute:{today}"):
        return "🔕 Reminders are muted tonight."
    text = reminder_text(level, [f["name"] for f in db.pending_friends(today)])
    if not text:
        return "Nobody left to remind 🎉"
    await bot.send_message(config.GROUP_CHAT_ID, text)
    return "Reminder sent."


async def send_reminder(context) -> None:
    try:
        log.info("reminder %s: %s", context.job.data, await reminder_now(context.bot, context.job.data))
    except Exception:
        log.exception("reminder job failed")


def close_day(date: str) -> str | None:
    """Roll over `date`; the General message text, or None if nothing changed."""
    res = db.rollover(date)
    if not res:
        return None
    return "🌙 Day closed: " + " · ".join(f"{f['name']} {'🔥' if f['done'] else ''}{f['streak']}" for f in res)


async def run_rollover(context) -> None:
    try:
        # Runs at 00:00, so it closes the day that just ended.
        yesterday = (date.fromisoformat(delivery._today()) - timedelta(days=1)).isoformat()
        text = close_day(yesterday)
        log.info("rollover %s: %s", yesterday, text)
        if text:
            await context.bot.send_message(config.GROUP_CHAT_ID, text)
    except Exception:
        log.exception("rollover job failed")


def register(app) -> None:
    disc, prep, t = schedule()
    for cb, name, when, data in (
        (run_discovery, "discovery", disc, None),
        (run_prepare, "prepare", prep, None),
        (run_delivery, "delivery", t, None),
        *((send_reminder, f"reminder{i}", rt, i) for i, rt in enumerate(config.REMINDER_TIMES, 1)),
        (run_rollover, "rollover", config.ROLLOVER_TIME, None),
    ):
        for job in app.job_queue.get_jobs_by_name(name):
            job.schedule_removal()
        app.job_queue.run_daily(cb, time=when, name=name, data=data)
    for job in app.job_queue.get_jobs_by_name("catchup"):
        job.schedule_removal()
    app.job_queue.run_repeating(run_catchup, interval=600, first=30, name="catchup")
