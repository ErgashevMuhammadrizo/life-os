import asyncio
from datetime import date, datetime, timedelta
from zipfile import ZipFile

import pytest
from sqlalchemy import select

from app import reports, services as svc, storage
from app.db import Database, instance_lock, migrate
from app.jobs import delivery, due_reminders, pending, site_result
from app.models import Notice
from app.monitor import public_ip, validate_url
from app.schema import Invalid, next_day, parse_form


async def add(db, kind, name, fields, now=1, **kw):
    return await db.run(
        lambda s: svc.save(s, kind, name, fields, now, **kw), write=True
    )


async def test_finance_and_payment(db):
    a = await add(db, "account", "Naqd", ["cash", 100_000])
    b = await add(db, "account", "Karta", ["card", 0])
    day = "2026-12-06"
    transfer = ["transfer", 12_000, a.id, b.id, day, None, None, None, None]
    transfers = await asyncio.gather(
        *(add(db, "entry", "Transfer", transfer, key="same") for _ in range(4))
    )
    assert sum(r is not None for r in transfers) == 1
    assert await db.run(svc.balances) == {a.id: 88_000, b.id: 12_000}
    debt = await add(db, "debt", "Qarz", ["payable", 20_000, None, None])
    assert await db.run(svc.balances) == {a.id: 88_000, b.id: 12_000}
    paid = await db.run(
        svc.make_payment, debt.id, debt.rev, [7_000, a.id, day], 3, "pay", write=True
    )
    assert await db.run(svc.payment_total, debt.id) == 7_000
    parent = await db.run(svc.record, debt.id)
    with pytest.raises(Invalid):
        await db.run(
            svc.make_payment,
            debt.id,
            parent.rev,
            [14_000, a.id, day],
            4,
            "over",
            write=True,
        )
    with pytest.raises(Invalid):
        await db.run(svc.erase, debt.id, parent.rev, 5, write=True)
    await db.run(svc.erase, paid.id, paid.rev, 6, write=True)
    assert await db.run(svc.balances) == {a.id: 88_000, b.id: 12_000}
    assert await db.run(svc.payment_total, debt.id) == 0


async def test_project_progress_and_recurrence(db):
    project = await add(db, "project", "P", [None] * 5)
    rows = []
    for i in range(4):
        rows.append(
            await add(
                db,
                "task",
                str(i),
                [
                    None,
                    "2028-01-31",
                    None,
                    project.id,
                    None,
                    "monthly" if i == 0 else None,
                ],
            )
        )
    await db.run(svc.update_status, rows[0].id, rows[0].rev, "done", 10, write=True)
    await db.run(svc.update_status, rows[1].id, rows[1].rev, "canceled", 11, write=True)
    assert await db.run(svc.progress, project.id) == (1, 3)
    for _ in range(2):
        await db.run(svc.spawn_tasks, date(2028, 2, 29), 20, write=True)
    await db.run(svc.spawn_tasks, date(2028, 3, 31), 21, write=True)
    tasks = await db.run(svc.all_of, "task")
    assert len(tasks) == 6 and tasks[-1].fields[1] == "2028-03-31"


async def test_timer_concurrency_and_restart(cfg, db):
    results = await asyncio.gather(
        db.run(svc.timer_action, True, 1000, "a", write=True),
        db.run(svc.timer_action, True, 1000, "b", write=True),
        return_exceptions=True,
    )
    assert sum(isinstance(x, Invalid) for x in results) == 1
    await db.close()
    migrate(cfg.database, cfg.admin)
    restarted = Database(cfg.database)
    try:
        await restarted.run(svc.timer_action, False, 4600, "stop", write=True)
        (timer,) = await restarted.run(svc.all_of, "timer")
        assert timer.fields[:2] == [1000, 4600]
        with pytest.raises(Invalid):
            await add(restarted, "timer", "Overlap", [1001, 1200, None, None], now=5000)
    finally:
        await restarted.close()


async def test_habit_planned_days_and_timezone(cfg, db):
    today = date(2026, 12, 9)
    start = today - timedelta(days=2)
    born = int(datetime(2026, 12, 7, 0, 1, tzinfo=cfg.zone).timestamp())
    h = await add(db, "habit", "Yurish", [[1, 3, 5], "08:00"], now=born)
    h = await db.run(svc.checkin, h.id, h.rev, start, "done", born + 1, write=True)
    assert await db.run(
        svc.habit_metrics, h, start, today + timedelta(days=2), today, cfg.zone
    ) == (1, 2, 1)
    h = await db.run(svc.checkin, h.id, h.rev, today, "skipped", born + 2, write=True)
    assert await db.run(svc.habit_metrics, h, start, today, today, cfg.zone) == (
        1,
        2,
        0,
    )
    h = await db.run(svc.checkin, h.id, h.rev, today, "undo", born + 3, write=True)
    assert await db.run(svc.habit_metrics, h, start, today, today, cfg.zone) == (
        1,
        2,
        1,
    )


async def test_outbox_catchup_retry_and_restart(cfg, db):
    jan = int(datetime(2024, 1, 31, 9, tzinfo=cfg.zone).timestamp())
    mar = int(datetime(2024, 3, 30, 9, tzinfo=cfg.zone).timestamp())
    r = await add(db, "reminder", "Takror", [jan, "monthly"])
    await add(db, "reminder", "Bir marta", [jan, None])
    for _ in range(2):
        await db.run(due_reminders, date(2024, 3, 30), mar, cfg.zone, write=True)
    queue = await db.run(pending, mar)
    assert len(queue) == 2
    r = await db.run(svc.record, r.id)
    assert datetime.fromtimestamp(r.extra["due"], cfg.zone).day == 31
    await db.run(delivery, queue[0].key, "pending", 30, mar, write=True)
    await db.close()
    restart = Database(cfg.database)
    try:
        assert len(await restart.run(pending, mar)) == 1
        assert len(await restart.run(pending, mar + 30)) == 2
    finally:
        await restart.close()


async def test_monitor_incident_and_recovery(db):
    site = await add(db, "site", "Test", ["https://example.com/", 5, 2])
    for now, ok in [(1000, False), (1300, False), (1600, False), (1900, True)]:
        await db.run(
            site_result,
            site.id,
            site.rev,
            (ok, 200 if ok else None, 25),
            now,
            write=True,
        )
    site = await db.run(svc.record, site.id)
    assert site.extra["down"] is False
    notices = await db.run(lambda s: s.scalars(select(Notice)).all())
    assert len(notices) == 2


@pytest.mark.parametrize(
    "value",
    [
        "http://localhost",
        "http://127.0.0.1",
        "http://2130706433",
        "http://127.1",
        "http://[::ffff:127.0.0.1]",
        "http://169.254.169.254",
        "http://224.0.0.1",
        "http://user@example.com",
        "http://example.com:443",
        "file:///etc/passwd",
    ],
)
def test_url_rejections(value):
    with pytest.raises(ValueError):
        validate_url(value)


def test_public_and_dates(cfg):
    assert public_ip("1.1.1.1")
    assert validate_url("https://example.com/") == "https://example.com/"
    assert next_day(date(2024, 1, 31), "monthly", 31) == date(2024, 2, 29)
    assert next_day(date(2023, 1, 31), "monthly", 31) == date(2023, 2, 28)
    with pytest.raises(Invalid, match="Maqsad"):
        parse_form("goal", ["N", "0", "kun"], cfg.zone)
    with pytest.raises(Invalid, match="Summa"):
        parse_form("debt", ["N", "payable", "10.5"], cfg.zone)


async def test_backup_restore_and_zip_path(cfg, db, tmp_path):
    key, digest = storage.write_blob(cfg.files, b"life os")
    await add(
        db,
        "file",
        "book.pdf",
        ["biznes", None],
        extra={"key": key, "size": 7, "sha256": digest, "file_id": "mock"},
    )
    path = cfg.backups / storage.make_backup(cfg)
    storage.recover(cfg, path)
    await add(db, "note", "Later", [None, None, None])
    await db.close()
    with instance_lock(cfg.database):
        with pytest.raises(ValueError):
            with instance_lock(cfg.database):
                raise AssertionError
        storage.recover(cfg, path, replace=True)
    new_db = Database(cfg.database)
    try:
        assert len(await new_db.run(svc.all_of, "note")) == 0
        assert storage.blob(cfg.files, key).read_bytes() == b"life os"
    finally:
        await new_db.close()
    zipped = tmp_path / "invalid.zip"
    with ZipFile(zipped, "w") as archive:
        archive.writestr("../outside", "unsafe")
    with pytest.raises(Invalid):
        storage.recover(cfg, zipped)
    with pytest.raises(Invalid):
        storage.blob(cfg.files, "../outside")


def test_migrate_wrong_owner(cfg):
    migrate(cfg.database, cfg.admin)
    migrate(cfg.database, cfg.admin)
    with pytest.raises(ValueError, match="egasi boshqa"):
        migrate(cfg.database, cfg.admin + 1)
    migrate(cfg.database, cfg.admin)


async def test_report_export_and_empty_graph(cfg, db):
    day = date(2026, 12, 6)
    now = int(datetime(2026, 12, 6, 23, 50, tzinfo=cfg.zone).timestamp())
    data = await db.run(reports.summary, day, day, now, cfg.zone)
    assert data["income"] == data["expense"] == 0
    assert reports.graph(data, day, day).startswith(b"\x89PNG")
    assert reports.safe_cell("  =1+1") == "'  =1+1"
    assert reports.csv_bytes(data).startswith(b"\xef\xbb\xbf")


@pytest.mark.parametrize(
    "url", ["http://１２７.０.０.１/", "http://127.0.0.1./", "http://[2001:db8::1]/"]
)
def test_normalized_dns_and_literals(url):
    with pytest.raises(ValueError):
        validate_url(url)


async def test_resolver_pins_public_addresses(monkeypatch):
    import socket

    from app.monitor import PublicResolver

    loop = asyncio.get_running_loop()

    async def results(host, port, **kwargs):
        assert host == "example.com"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", port))]

    monkeypatch.setattr(loop, "getaddrinfo", results)
    values = await PublicResolver().resolve("example.com", 443)
    assert values[0]["host"] == "1.1.1.1" and values[0]["hostname"] == "example.com"

    async def mixed(host, port, **kwargs):
        entries = await results(host, port, **kwargs)
        return [
            *entries,
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.2", port)),
        ]

    monkeypatch.setattr(loop, "getaddrinfo", mixed)
    with pytest.raises(OSError, match="Public IP"):
        await PublicResolver().resolve("example.com", 443)
