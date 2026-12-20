"""Make a short silent recording of a local run. Requires pycairo and FFmpeg."""

import argparse
import subprocess
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import cairo

from demo import START
from followup import Ledger

W, H = 1280, 720
ink = "#132937"
muted = "#496274"
blue = "#124cc5"
paper = "#f8fbfa"
stopped = "#566b7c"
green = "#007457"
rule = "#b7c7d0"


def readings(db):
    if not __debug__:
        raise RuntimeError("Use the regular Python interpreter with assertions enabled")
    with Ledger(db) as l:

        def snapshot():
            return list(
                l.db.execute("""
                SELECT q.org, q.quote, q.state, a.status, b.status
                FROM quotes q JOIN reminders a USING(org,quote) JOIN reminders b USING(org,quote)
                WHERE a.step=1 AND b.step=2 ORDER BY q.org, q.quote""")
            )

        for org, num in [("A", 101), ("A", 102), ("A", 103), ("B", 101)]:
            l.record(
                org, f"E{num}", "issued", f"C{num}", f"Q-{num}", at=START, consent=True
            )
        yield (
            "Tue   09:00",
            "Four quotes, eight reminders",
            "Each customer agreed to a follow-up after one day and three days.",
            snapshot(),
            -1,
        )
    with Ledger(db) as l:
        for retry in ["E101", "E200"]:
            l.record(
                "A",
                retry,
                "issued",
                "C101",
                "Q-101",
                at=START + timedelta(minutes=7),
                consent=True,
            )
        assert l.counts("A")["pending"] == 6
        yield (
            "Tue   09:07",
            "Two retries, no duplicates",
            "The same quote arrived twice after a restart. Its original dates stayed in place.",
            snapshot(),
            0,
        )
        for n, kind, headline, note in [
            (
                101,
                "replied",
                "A customer replies",
                "Q-101 in office A stops here. Office B has its own Q-101.",
            ),
            (
                102,
                "booked",
                "A visit is booked",
                "Both reminders for the booked visit are cancelled.",
            ),
            (
                103,
                "opted_out",
                "A customer opts out",
                "New quotes for this customer will stay off the schedule too.",
            ),
        ]:
            l.record(
                "A",
                f"S{n}",
                kind,
                f"C{n}",
                None if n == 103 else f"Q-{n}",
                at=START + timedelta(hours=n - 99),
            )
            if n == 103:
                assert (
                    l.record(
                        "A",
                        "E201",
                        "issued",
                        "C103",
                        "Q-104",
                        at=START + timedelta(hours=5),
                        consent=True,
                    ).status
                    == "opted_out"
                )
            yield f"Tue   {n - 90}:00", headline, note, snapshot(), n - 101
        assert not l.preview_due("A", at=START + timedelta(days=1))
        assert l.preview_due("B", at=START + timedelta(days=1)) == [("Q-101", 1)]
        yield (
            "Wed   09:00",
            "Only one reminder is due",
            "Office B gets a local preview. Nobody receives a text or an email.",
            snapshot(),
            3,
        )
    with Ledger(db) as l:
        assert not l.preview_due("B", at=START + timedelta(days=1))
        l.record(
            "B",
            "Visit",
            "booked",
            "C101",
            "Q-101",
            at=START + timedelta(days=1, minutes=10),
        )
        for org in ["A", "B"]:
            assert not l.preview_due(org, at=START + timedelta(days=3))
        counts = l.counts("B")
        assert (
            counts["previewed"] == 1
            and counts["cancelled"] + l.counts("A")["cancelled"] == 7
        )
        yield (
            "Fri   09:00",
            "No more reminders due",
            "Office B booked after the preview. Seven reminders were cancelled. None were duplicated.",
            snapshot(),
            3,
        )


def draw(reading):
    clock, headline, note, rows, focus = reading
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    ctx = cairo.Context(surface)

    def color(c):
        ctx.set_source_rgb(*(int(c[i : i + 2], 16) / 255 for i in (1, 3, 5)))

    def box(x, y, w, h, c):
        color(c)
        ctx.rectangle(x, y, w, h)
        ctx.fill()

    def text(x, y, line, size, fg=ink, bold=False, w=1180):
        ctx.select_font_face(
            "Open Sans",
            cairo.FONT_SLANT_NORMAL,
            cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL,
        )
        ctx.set_font_size(size)
        if ctx.text_extents(line).width > w:
            raise ValueError("Text overflow: " + line)
        color(fg)
        ctx.move_to(x, y)
        ctx.show_text(line)

    box(0, 0, W, H, paper)
    box(0, 0, W, 69, ink)
    text(55, 46, "Quote follow-ups", 31, "#ffffff", True)
    text(1025, 45, "Local simulation", 24, "#d4e1ea")
    text(52, 145, headline, 52, ink, True, 925)
    text(1050, 143, clock, 26, blue, True, 197)
    text(55, 196, note, 25, muted, False, 1170)
    for x, s in [
        (55, "Office"),
        (210, "Quote"),
        (405, "Latest activity"),
        (746, "After 24 h"),
        (997, "After 72 h"),
    ]:
        text(x, 268, s, 23, muted, True)
    box(51, 283, 1178, 2, ink)
    labels = {
        "open": "Quote issued",
        "replied": "Replied",
        "booked": "Booked",
        "opted_out": "Opted out",
    }
    for index, (org, q, state, first, second) in enumerate(rows):
        top = 285 + 78 * index
        if focus == index:
            box(51, top, 1178, 77, "#dfebfa")
            box(35, top, 6, 77, blue)
        for x, s in [(55, "Office " + org), (210, q), (405, labels[state])]:
            text(x, top + 49, s, 28, ink, x == 405 and focus == index)
        for x, status in [(746, first), (997, second)]:
            fg = {"cancelled": stopped, "pending": muted, "previewed": green}[status]
            y = top + 39
            color(fg)
            ctx.new_path()
            ctx.set_line_width(3)
            if status == "cancelled":
                ctx.move_to(x, y - 8)
                ctx.line_to(x + 16, y + 8)
                ctx.move_to(x, y + 8)
                ctx.line_to(x + 16, y - 8)
            elif status == "pending":
                ctx.arc(x + 8, y, 10, 0, 6.284)
                ctx.move_to(x + 8, y - 6)
                ctx.line_to(x + 8, y)
                ctx.line_to(x + 13, y + 3)
            else:
                ctx.move_to(x - 2, y)
                ctx.line_to(x + 5, y + 7)
                ctx.line_to(x + 19, y - 8)
            ctx.stroke()
            text(
                x + 32, y + 10, status.capitalize(), 26, fg, status == "previewed", 198
            )
        box(51, top + 77, 1178, 1, rule)
    text(55, 669, "Nazaezd Lab", 24, ink, True)
    text(291, 669, "SQLite replay with synthetic orders", 23, muted)
    text(997, 669, "No messages sent", 23, muted)
    surface.flush()
    return surface


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--still", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        slides = list(readings(Path(directory) / "local.db"))
    if args.still:
        Path("build").mkdir(exist_ok=True)
        for i, s in enumerate(slides):
            draw(s).write_to_png("build/scene" + str(i) + ".png")
        return
    command = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr0",
        "-s",
        "1280x720",
        "-r",
        "1",
        "-i",
        "pipe:0",
        "-r",
        "12",
        "-c:v",
        "libx264",
        "-threads",
        "2",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "followups.mp4",
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as film:
        for slide, seconds in zip(slides, [4, 5, 3, 3, 4, 4, 5], strict=True):
            surface = draw(slide)
            for _ in range(seconds):
                film.stdin.write(surface.get_data())
    if film.returncode:
        raise SystemExit(film.returncode)


if __name__ == "__main__":
    main()
