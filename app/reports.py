import csv
import io
from collections import Counter
from datetime import date, datetime, timedelta

from sqlalchemy import select

from app.models import History
from app.schema import local_timestamp
from app.services import all_of, habit_metrics, progress


def money(value):
    return f"{value:,}".replace(",", " ") + " so‘m"


def summary(s, start, end, now, zone):
    today = datetime.fromtimestamp(now, zone).date()
    begin = local_timestamp(start, "00:00", zone)
    finish = min(now + 1, local_timestamp(end + timedelta(days=1), "00:00", zone))
    income, expense = 0, 0
    categories, projects, minutes = Counter(), Counter(), Counter()
    entries = []
    project_names = {r.id: r.title for r in all_of(s, "project")}
    for r in all_of(s, "entry"):
        typ, amount, source, target, day, category, pid, client, note = r.fields
        if not start.isoformat() <= day <= end.isoformat():
            continue
        entries.append(
            [
                day,
                typ,
                amount,
                source,
                target,
                category,
                project_names.get(pid),
                client,
                note,
            ]
        )
        if typ == "income":
            income += amount
            projects[project_names.get(pid, "Loyihasiz")] += amount
        elif typ == "expense":
            expense += amount
            categories[category or "Boshqa"] += amount
            projects[project_names.get(pid, "Loyihasiz")] -= amount
    for r in all_of(s, "timer"):
        left, right, pid, _ = r.fields
        seconds = max(0, min(finish, right or now) - max(begin, left))
        if seconds:
            minutes[project_names.get(pid, "Loyihasiz")] += seconds
    project_rows = [(r.title, *progress(s, r.id)) for r in all_of(s, "project")]
    due = [r for r in all_of(s, "task") if r.fields[1] and r.status != "canceled"]
    period_tasks = [
        r for r in due if start.isoformat() <= r.fields[1] <= end.isoformat()
    ]
    habits = [habit_metrics(s, r, start, end, today, zone) for r in all_of(s, "habit")]
    completed = s.execute(
        select(History.record, History.value).where(
            History.stamp >= begin, History.stamp < finish
        )
    ).all()
    task_ids = {r.id for r in all_of(s, "task")}
    sample = s.scalars(
        select(History).where(
            History.key.startswith("check:"),
            History.stamp >= begin,
            History.stamp < finish,
        )
    ).all()
    healthy = sum(item.value["ok"] for item in sample)
    targets = all_of(s, "site")
    checks_down = sum(bool(r.extra.get("down")) for r in targets)
    observed = Counter(item.record for item in sample)
    gaps = sum(
        max(
            0,
            max(0, finish - max(begin, r.created)) // (r.fields[1] * 60)
            - observed[r.id],
        )
        for r in targets
    )
    upcoming = sum(
        today.isoformat() <= r.fields[1] <= (today + timedelta(days=7)).isoformat()
        and r.status != "done"
        for r in due
    )
    return {
        "income": income,
        "expense": expense,
        "categories": categories,
        "projects": projects,
        "time": minutes,
        "task_progress": (
            sum(r.status == "done" for r in period_tasks),
            len(period_tasks),
        ),
        "completed": len(
            {rid for rid, value in completed if rid in task_ids and value == "done"}
        ),
        "late": sum(
            r.fields[1] < today.isoformat() and r.status != "done" for r in due
        ),
        "upcoming": upcoming,
        "project_rows": project_rows,
        "habit": (sum(a for a, _, _ in habits), sum(b for _, b, _ in habits)),
        "monitor": (healthy, len(sample), checks_down, gaps),
        "entries": entries,
    }


def report_text(data):
    done, total = data["task_progress"]
    habit_done, habit_total = data["habit"]
    good, checks, down, gaps = data["monitor"]
    observed = f"{good}/{checks} muvaffaqiyatli" if checks else "Tekshiruv yo‘q"
    lines = [
        f"Kirim {money(data['income'])} · Chiqim {money(data['expense'])}",
        f"Qoldiq oqimi {money(data['income'] - data['expense'])}",
        f"Vazifalar {done}/{total} · Davrda tugatilgan {data['completed']}",
        f"Kechikkan {data['late']} · Keyingi 7 kun {data['upcoming']}",
        f"Odatlar {habit_done}/{habit_total}",
        f"Monitoring {observed} · Faol uzilish {down}",
        f"Joriy interval bo‘yicha taxminiy tekshiruv bo‘shlig‘i: {gaps}",
        f"Jami vaqt {sum(data['time'].values()) // 60} daqiqa",
    ]
    if data["project_rows"]:
        lines.append("Loyihalar")
        lines.extend(
            f"• {name[:80]} [{done}/{total}]"
            for name, done, total in data["project_rows"][:10]
        )
    if data["categories"]:
        lines.append("Chiqim toifalari")
        lines.extend(
            f"• {name[:55]} · {money(value)}"
            for name, value in data["categories"].most_common(6)
        )
    if data["projects"]:
        lines.append("Loyiha bo‘yicha sof oqim")
        lines.extend(
            f"• {name[:55]} · {money(value)}"
            for name, value in list(data["projects"].items())[:6]
        )
    return "\n".join(lines)


def safe_cell(value):
    if isinstance(value, str) and (
        value.startswith(("\t", "\r", "\n"))
        or value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))
    ):
        return "'" + value
    return value


def csv_bytes(data):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        [
            "Sana",
            "Turi",
            "Summa UZS",
            "Hisob ID",
            "Qabul qiluvchi ID",
            "Kategoriya",
            "Loyiha",
            "Mijoz ID",
            "Izoh",
        ]
    )
    for row in data["entries"]:
        writer.writerow([safe_cell(value) for value in row])
        if stream.tell() > 4_000_000:
            raise ValueError("Eksport hajmi katta. Qisqaroq davr tanlang.")
    result = stream.getvalue().encode("utf-8-sig")
    if len(result) > 8_000_000:
        raise ValueError("Eksport hajmi katta. Qisqaroq davr tanlang.")
    return result


def graph(data, start: date, end: date):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(9, 4.5), layout="constrained")
    FigureCanvasAgg(fig)
    cash, timer = fig.subplots(1, 2)
    fig.suptitle(f"{start:%d.%m.%Y} – {end:%d.%m.%Y}")
    cash.set_title("Chiqim toifalari (UZS)")
    expenses = data["categories"].most_common()
    if expenses:
        largest = expenses[:5]
        if len(expenses) > 5:
            largest.append(("Qolgan", sum(value for _, value in expenses[5:])))
        cash.pie(
            [v for _, v in largest],
            labels=[k[:15] for k, _ in largest],
            autopct="%1.0f%%",
        )
    else:
        cash.text(0.5, 0.5, "Ma’lumot yo‘q", ha="center")
        cash.set_axis_off()
    timer.set_title("Loyihaga sarflangan vaqt (daq.)")
    spent = data["time"].most_common(8)
    if spent:
        timer.barh(
            [f"{i}. {k[:15]}" for i, (k, _) in enumerate(spent, 1)],
            [v / 60 for _, v in spent],
            color="#346A83",
        )
    else:
        timer.text(0.5, 0.5, "Ma’lumot yo‘q", ha="center")
        timer.set_axis_off()
    output = io.BytesIO()
    fig.savefig(output, format="png", dpi=120)
    return output.getvalue()
