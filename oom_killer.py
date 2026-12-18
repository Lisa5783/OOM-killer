# OOM-killer в Linux: анимация по плану из презентации
# черновик одной сцены:  manim -pql oom_killer.py Normal
# все сцены в 1080p:     manim -qh --fps 30 -a oom_killer.py
#
# сцены: Normal -> Leak -> Overflow -> Decide -> Kill

from manim import *
import math
import random

config.background_color = BLACK

FONT = "Times New Roman"
MONO = "DejaVu Sans Mono"

# палитра как в референсном ролике
CYAN = "#65CCE4"
TEAL = "#0E2A30"       # тёмная заливка бирюзовых блоков
GREEN = "#83B46B"
YELLOW_ = "#E4F520"
ORANGE = "#E0913A"
RED_ = "#C84D42"
SOFT = "#B8C4C6"       # светло-серые рамки

colors = {
    "kernel": "#3a3a3a",
    "sshd": GREEN,
    "postgres": CYAN,
    "firefox": "#D4DC3A",
    "train.exe": RED_,
    "cache": "#5f5f5f",
    "free": "#141414",
}
names = ["sshd", "postgres", "firefox", "train.exe"]

ROWS, COLS = 6, 10
RAM_SIZE = ROWS * COLS
SWAP_SIZE = 10
TOTAL = RAM_SIZE + SWAP_SIZE

# пороги свободной памяти, в страницах
HIGH, LOW, MIN = 12, 8, 4

# где что стоит на экране
COL_X = -5.55          # столбик адресного пространства train.exe
HEAP_Y = -1.45         # отсюда растёт heap
K = 0.07               # высота одной страницы heap
RAM_POS = [-0.9, 0.9, 0]
GAUGE_X = 2.75
BOARD_X = 3.75
BAR_X = 5.05

# с чего всё начинается
start = {"kernel": 4, "sshd": 2, "postgres": 10, "firefox": 8, "train.exe": 4, "cache": 14}


def text(s, size=24, color=WHITE, font=FONT, **kwargs):
    return Text(s, font=font, font_size=size, color=color, **kwargs)


def code(s, size=20, color=WHITE, **kwargs):
    return Text(s, font=MONO, font_size=size, color=color, **kwargs)


def make_grid(rows, cols):
    cells = VGroup()
    for _ in range(rows * cols):
        sq = Square(0.34, stroke_width=1.5, stroke_color="#2f2f2f")
        sq.set_fill(colors["free"], 1)
        cells.add(sq)
    cells.arrange_in_grid(rows, cols, buff=0.06)
    return cells


def start_ram():
    owners = []
    for name, n in start.items():
        owners += [name] * n
    owners += ["free"] * (RAM_SIZE - len(owners))
    places = random.Random(7).sample(range(RAM_SIZE), RAM_SIZE)
    return {i: owner for i, owner in zip(places, owners)}


def gauge_color(free):
    if free > HIGH:
        return GREEN
    if free > LOW:
        return YELLOW_
    if free > MIN:
        return ORANGE
    return RED_


class World:
    """Состояние памяти + его отрисовка.

    Пока scene = None, методы только меняют состояние. Так каждая сцена
    может быстро "прокрутить" предыдущие и начать с того же места.
    """

    def __init__(self):
        self.ram = start_ram()
        # порядок, в котором ядро отдаёт свободные страницы
        self.order = random.Random(11).sample(range(RAM_SIZE), RAM_SIZE)
        self.swap = [None] * SWAP_SIZE
        self.taken = []
        self.scene = None
        self.caption = None
        self.pill_obj = None

    # ---- подсчёты ----

    def count(self, owner):
        return sum(1 for o in self.ram.values() if o == owner)

    def pages(self, name):
        # RSS + swap, как в oom_badness()
        return self.count(name) + sum(1 for o in self.swap if o == name)

    def score(self, name):
        return round(self.pages(name) / TOTAL * 1000)

    # ---- отрисовка ----

    def show(self, scene):
        self.scene = scene
        self.free_t = ValueTracker(self.count("free"))
        self.rss_t = ValueTracker(self.count("train.exe"))
        self.reserve_t = ValueTracker(0)
        self.pages_t = {n: ValueTracker(self.pages(n)) for n in names}

        self.cells = make_grid(ROWS, COLS).move_to(RAM_POS)
        for i, owner in self.ram.items():
            self.cells[i].set_fill(colors[owner], 1)
        ram_box = RoundedRectangle(corner_radius=0.12, width=self.cells.width + 0.3, height=self.cells.height + 0.3,
                                   stroke_color=CYAN, stroke_width=2, fill_color=TEAL, fill_opacity=1).move_to(self.cells)
        ram_label = text("RAM", 22, CYAN, weight=BOLD).next_to(ram_box, UP, buff=0.1)

        self.slots = make_grid(1, SWAP_SIZE).next_to(self.cells, DOWN, buff=0.75)
        for k, owner in enumerate(self.swap):
            if owner:
                self.slots[k].set_fill(colors[owner], 1)
        swap_box = RoundedRectangle(corner_radius=0.12, width=self.slots.width + 0.3, height=self.slots.height + 0.3,
                                    stroke_color=SOFT, stroke_width=2, fill_color="#1a1a1a", fill_opacity=1).move_to(self.slots)
        swap_label = text("swap", 20, SOFT, weight=BOLD).next_to(swap_box, UP, buff=0.08)

        legend = self.make_legend().next_to(self.slots, DOWN, buff=0.35)
        self.column = self.make_column()
        self.gauge = self.make_gauge()
        self.board = self.make_board()
        return VGroup(ram_box, ram_label, self.cells, swap_box, swap_label, self.slots, legend,
                      self.column, self.gauge, self.board)

    def make_legend(self):
        items = VGroup()
        for label, key in [("ядро", "kernel"), ("sshd", "sshd"), ("postgres", "postgres"),
                           ("firefox", "firefox"), ("train.exe", "train.exe"),
                           ("page cache", "cache"), ("свободно", "free")]:
            sq = Square(0.2, stroke_width=1, stroke_color=GREY_D, fill_color=colors[key], fill_opacity=1)
            items.add(VGroup(sq, text(label, 15, GREY_B).next_to(sq, RIGHT, buff=0.08)))
        items.arrange_in_grid(rows=2, buff=(0.3, 0.12), cell_alignment=LEFT)
        return items

    def make_column(self):
        x = COL_X
        frame = RoundedRectangle(corner_radius=0.1, width=1.3, height=4.8, stroke_color=SOFT, stroke_width=2).move_to([x, 0.2, 0])

        def segment(y0, h, label):
            r = Rectangle(width=1.1, height=h, stroke_width=1.5, stroke_color=SOFT, fill_color="#1E2B2D", fill_opacity=1)
            r.move_to([x, y0 + h / 2, 0])
            return VGroup(r, text(label, 16, GREY_B).move_to(r))

        segments = VGroup(segment(-2.2, 0.45, "code"), segment(-1.75, 0.3, "data"),
                          segment(2.15, 0.45, "stack"))

        def heap():
            h = max(self.rss_t.get_value() * K, 0.001)
            r = Rectangle(width=1.1, height=h, stroke_width=0, fill_color=colors["train.exe"], fill_opacity=0.9)
            return r.move_to([x, HEAP_Y + h / 2, 0])

        def reserve():
            h = self.reserve_t.get_value() * K
            if h < 0.01:
                return VMobject()
            top = HEAP_Y + self.rss_t.get_value() * K
            r = Rectangle(width=1.1, height=h, stroke_color=YELLOW_, stroke_width=2)
            return DashedVMobject(r.move_to([x, top + h / 2, 0]), num_dashes=20)

        heap_label = text("heap", 16, WHITE).move_to([x, HEAP_Y + 0.14, 0])
        self.col_title = text("train.exe", 26, colors["train.exe"]).next_to(frame, UP, buff=0.15)
        sub = text("виртуальная память", 16, GREY_B).next_to(frame, DOWN, buff=0.1)
        self.col_frame = frame
        self.col_fade = VGroup(segments, sub, heap_label)
        return VGroup(frame, segments, always_redraw(heap), always_redraw(reserve),
                      heap_label, self.col_title, sub)

    def make_gauge(self):
        x, bottom = GAUGE_X, -1.6
        frame = Rectangle(width=0.5, height=4, stroke_color=SOFT, stroke_width=2).move_to([x, bottom + 2, 0])

        def fill():
            f = self.free_t.get_value()
            h = max(min(f, 20) * 0.2, 0.001)
            r = Rectangle(width=0.5, height=h, stroke_width=0, fill_color=gauge_color(f), fill_opacity=0.85)
            return r.move_to([x, bottom + h / 2, 0])

        marks = VGroup()
        for value, label in [(HIGH, "high"), (LOW, "low"), (MIN, "min")]:
            y = bottom + value * 0.2
            line = Line([x - 0.35, y, 0], [x + 0.35, y, 0], color=GREY_A, stroke_width=2)
            marks.add(line, text(label, 16, GREY_A).next_to(line, RIGHT, buff=0.08))

        title = text("свободно", 18, CYAN, weight=BOLD).next_to(frame, UP, buff=0.15)
        num = always_redraw(lambda: text(f"{round(self.free_t.get_value())} стр.", 18)
                            .next_to(frame, DOWN, buff=0.12))
        return VGroup(always_redraw(fill), frame, marks, title, num)

    def make_board(self):
        board = VGroup(text("oom_score", 20, CYAN, weight=BOLD).move_to([BOARD_X + 1.3, 2.85, 0]))
        self.board_labels = VGroup()
        for k, n in enumerate(names):
            y = 2.3 - 0.6 * k
            label = text(n, 20, colors[n]).move_to([BOARD_X, y, 0], aligned_edge=LEFT)
            self.board_labels.add(label)

            def bar(n=n, y=y):
                w = max(self.pages_t[n].get_value() / TOTAL * 1.6, 0.02)
                r = Rectangle(width=w, height=0.3, stroke_width=0, fill_color=colors[n], fill_opacity=0.85)
                return r.move_to([BAR_X, y, 0], aligned_edge=LEFT)

            def num(n=n, y=y):
                v = self.pages_t[n].get_value()
                x = BAR_X + max(v / TOTAL * 1.6, 0.02) + 0.12
                return text(str(round(v / TOTAL * 1000)), 18).move_to([x, y, 0], aligned_edge=LEFT)

            board.add(label, always_redraw(bar), always_redraw(num))
        return board

    # ---- подписи ----

    def say(self, s, color=WHITE):
        if not self.scene:
            return
        new = text(s, 24, color).to_edge(DOWN, buff=0.35)
        if self.caption is None:
            self.scene.play(FadeIn(new, shift=UP * 0.1), run_time=0.5)
        else:
            self.scene.play(FadeOut(self.caption, shift=UP * 0.1), FadeIn(new, shift=UP * 0.1), run_time=0.5)
        self.caption = new

    def pill(self, s, color):
        if not self.scene:
            return
        t = text(s, 18, color)
        box = SurroundingRectangle(t, color=color, buff=0.1, corner_radius=0.1)
        new = VGroup(box, t).move_to([GAUGE_X, -2.3, 0])
        anims = [FadeIn(new, scale=1.2)]
        if self.pill_obj:
            anims.append(FadeOut(self.pill_obj))
        self.scene.play(*anims, run_time=0.5)
        self.pill_obj = new

    # ---- изменения памяти ----

    def sync(self):
        anims = [self.free_t.animate.set_value(self.count("free")),
                 self.rss_t.animate.set_value(self.count("train.exe"))]
        for n in names:
            anims.append(self.pages_t[n].animate.set_value(self.pages(n)))
        return anims

    def heap_top(self):
        return HEAP_Y + self.rss_t.get_value() * K

    def step_cells(self, idx, color, run_time, reserve_delta=0):
        """Клетки RAM меняются по одной. Вместе с каждой клеткой в том же кадре
        меняются heap (и пунктир виртуальной памяти), шкала свободной памяти и oom_score."""
        n = len(idx)
        old = [self.cells[i].get_fill_color() for i in idx]
        trackers = [self.free_t, self.rss_t, self.reserve_t] + [self.pages_t[p] for p in names]
        starts = [t.get_value() for t in trackers]
        ends = [self.count("free"), self.count("train.exe"), starts[2] + reserve_delta] + \
               [self.pages(p) for p in names]

        def update(_, alpha):
            k = min(n, math.ceil(alpha * n - 1e-9))
            for j, i in enumerate(idx):
                self.cells[i].set_fill(color if j < k else old[j], 1)
            for t, a, b in zip(trackers, starts, ends):
                t.set_value(a + (b - a) * k / n)

        self.scene.play(UpdateFromAlphaFunc(VMobject(), update), run_time=run_time, rate_func=linear)

    def outlined_arrow(self, start, end):
        """Жёлтая стрелка с белой обводкой: белая линия под стволом и белый контур у наконечника."""
        arrow = Arrow(start, end, buff=0.05, stroke_width=4, color=YELLOW_, tip_length=0.22,
                      max_tip_length_to_length_ratio=0.5)
        arrow.tip.set_stroke(WHITE, width=2.5)
        halo = Line(arrow.get_start(), arrow.tip.get_base(), stroke_width=9, color=WHITE)
        return VGroup(halo, arrow)

    def note(self, s, color):
        """Подпись malloc()/free() у верхнего края heap, рядом с началом стрелки."""
        t = code(s, 16, color)
        t.move_to([COL_X + 0.72, self.heap_top() - 0.12, 0], aligned_edge=UL)
        return VGroup(BackgroundRectangle(t, color=BLACK, fill_opacity=0.9, buff=0.06), t)

    def next_free(self, n):
        return [i for i in self.order if self.ram[i] == "free"][:n]

    def fault(self, run_time=0.8):
        """Одна страница при первой записи: стрелка из heap в свободную клетку RAM."""
        i = self.next_free(1)[0]
        self.ram[i] = "train.exe"
        self.taken.append(i)
        if not self.scene:
            return
        arrow = self.outlined_arrow([COL_X + 0.65, self.heap_top(), 0], self.cells[i].get_center())
        self.scene.play(Create(arrow[0]), GrowArrow(arrow[1]), run_time=run_time * 0.5)
        self.scene.play(FadeOut(arrow), run_time=run_time * 0.2)
        self.step_cells([i], colors["train.exe"], run_time * 0.3, reserve_delta=-1)

    def take(self, n, run_time=1.0, from_reserve=False):
        idx = self.next_free(n)
        for i in idx:
            self.ram[i] = "train.exe"
        self.taken += idx
        if self.scene:
            self.step_cells(idx, colors["train.exe"], run_time, reserve_delta=-n if from_reserve else 0)

    def release(self, n, run_time=0.8):
        idx = self.taken[-n:]
        self.taken = self.taken[:-n]
        for i in idx:
            self.ram[i] = "free"
        if self.scene:
            self.step_cells(idx, colors["free"], run_time)

    def drop(self, owner, n, run_time=1.0):
        idx = [i for i in self.order if self.ram[i] == owner][:n]
        for i in idx:
            self.ram[i] = "free"
        if self.scene:
            self.step_cells(idx, colors["free"], run_time)

    def swap_out(self, owner, n, run_time=1.5):
        idx = [i for i in self.order if self.ram[i] == owner][:n]
        slots = [k for k in range(SWAP_SIZE) if self.swap[k] is None][:n]
        for i, k in zip(idx, slots):
            self.ram[i] = "free"
            self.swap[k] = owner
        if not self.scene:
            return
        # по одной странице: клетка уходит в swap, и шкала сразу растёт на одну страницу
        for i, k in zip(idx, slots):
            ghost = self.cells[i].copy()
            self.cells[i].set_fill(colors["free"], 1)
            self.scene.play(ghost.animate.move_to(self.slots[k]),
                            self.free_t.animate.increment_value(1), run_time=run_time / len(idx))
            self.slots[k].set_fill(colors[owner], 1)
            self.scene.remove(ghost)

    # ---- сюжет ----

    def normal(self):
        uptime = text("работает 1 ч", 18, GREY_B).move_to([COL_X, -2.95, 0])
        if self.scene:
            self.scene.play(FadeIn(uptime))
        for hours in [3, 5]:
            if self.scene:
                ev = self.note("malloc(8 КБ)", CYAN)
                self.scene.play(FadeIn(ev), self.reserve_t.animate.set_value(2), run_time=0.6)
            self.fault(0.9)
            self.fault(0.9)
            if self.scene:
                self.scene.wait(0.6)
                ev2 = self.note("free()", GREY_A)
                self.scene.play(FadeOut(ev), FadeIn(ev2), run_time=0.3)
            self.release(2)
            if self.scene:
                new_uptime = text(f"работает {hours} ч", 18, GREY_B).move_to(uptime)
                self.scene.play(FadeOut(ev2), Transform(uptime, new_uptime), run_time=0.5)
                self.scene.wait(0.4)

    def leak(self):
        if self.scene:
            snippet = code("while (1) { p = malloc(4096); memset(p, 1, 4096); }   // free() нет",
                           16, GREY_A, t2c={"// free() нет": RED_}).move_to([-0.9, -2.85, 0])
            self.say("в цикле появляется malloc() без free()")
            self.scene.play(FadeIn(snippet), run_time=0.8)
            self.scene.wait(0.8)
            ev = self.note("malloc() → OK", CYAN)
            self.scene.play(FadeIn(ev), self.reserve_t.animate.set_value(9), run_time=1.0)
            self.say("malloc() сразу отвечает OK, но это только виртуальные адреса")
            self.scene.wait(1.2)
            self.scene.play(FadeOut(ev), run_time=0.3)
            self.say("физическая страница появляется только при первой записи в память")
        for _ in range(3):
            self.fault(1.0)
        self.take(6, 2.0, from_reserve=True)
        self.say("RSS растёт, а с ним и oom_score у train.exe")
        if self.scene:
            self.scene.wait(1.5)
        self.say("свободной памяти уже меньше порога high", YELLOW_)
        if self.scene:
            self.scene.wait(1.5)

    def overflow(self):
        self.take(2, 0.8)
        self.pill("kswapd", YELLOW_)
        self.say("ниже low: просыпается kswapd и в фоне вытесняет page cache")
        self.drop("cache", 7, 1.2)
        self.take(7, 1.2)
        self.drop("cache", 7, 1.2)
        self.take(11, 1.5)
        self.pill("direct reclaim", RED_)
        self.say("ниже min: direct reclaim, train.exe ждёт, чужие страницы уходят в swap")
        self.swap_out("postgres", 6, 2.0)
        self.swap_out("firefox", 4, 1.5)
        self.take(13, 1.8)
        if not self.scene:
            return

        self.say("RAM и swap заполнены, освобождать больше нечего", RED_)
        self.scene.play(Wiggle(VGroup(self.cells, self.slots)), run_time=1.0)
        counter = text("reclaim: попытка 1 из 16", 20, GREY_A).move_to([GAUGE_X, -2.8, 0])
        self.scene.play(FadeIn(counter), run_time=0.3)
        for k in range(2, 17):
            self.scene.play(Transform(counter, text(f"reclaim: попытка {k} из 16", 20, GREY_A).move_to(counter)),
                            run_time=0.1)
        self.say("прогресса нет: ядро вызывает out_of_memory()", RED_)

        request = Arrow([COL_X + 0.65, self.heap_top(), 0], self.cells.get_left(), buff=0.1,
                        stroke_width=4, color=RED_, max_tip_length_to_length_ratio=0.06)
        self.scene.play(GrowArrow(request), run_time=0.6)
        self.scene.play(Flash(request.get_end(), color=RED_, flash_radius=0.4), run_time=0.6)
        oom = code("out_of_memory()", 40, RED_).move_to(self.cells)
        bg = BackgroundRectangle(oom, color=BLACK, fill_opacity=0.85, buff=0.25)
        self.scene.play(FadeIn(bg), Write(oom), run_time=1.0)
        self.scene.wait(1.5)

    def kill(self):
        s = self.scene
        sig = text("SIGKILL", 30, RED_).next_to(self.col_title, RIGHT, buff=0.6)
        s.play(FadeIn(sig, shift=LEFT * 0.4), Flash(self.col_title, color=RED_, line_length=0.25), run_time=0.8)
        s.play(Create(Cross(self.col_title, stroke_color=RED_, stroke_width=5)), run_time=0.6)
        self.say("train.exe получает SIGKILL: его нельзя перехватить или проигнорировать")
        s.wait(1.0)

        self.say("oom_reaper сразу освобождает анонимную память train.exe")
        idx = [i for i in self.order if self.ram[i] == "train.exe"]
        for i in idx:
            self.ram[i] = "free"
        if self.pill_obj:
            s.play(FadeOut(self.pill_obj), run_time=0.3)
            self.pill_obj = None
        self.step_cells(idx, colors["free"], 2.5)
        s.play(self.col_fade.animate.set_opacity(0.2), self.col_frame.animate.set_stroke(opacity=0.3),
               FadeOut(sig), run_time=0.8)
        self.say("свободной памяти снова больше порога high", GREEN)
        s.wait(1.0)

        term_bg = RoundedRectangle(corner_radius=0.1, width=10.2, height=0.75, fill_color="#0d0f12",
                                   fill_opacity=1, stroke_color=GREY_D).move_to([0.75, -2.75, 0])
        log = code(f"$ dmesg | tail -1\nOut of memory: Killed process 4242 (train.exe) "
                   f"anon-rss:{len(idx) * 4}kB oom_score_adj:0",
                   15, GREY_A, line_spacing=0.8).move_to(term_bg)
        s.play(FadeIn(term_bg), run_time=0.4)
        s.play(AddTextLetterByLetter(log, time_per_char=0.025))
        self.say("остальные процессы продолжают работать")
        s.play(*[Indicate(l, scale_factor=1.1) for l in self.board_labels[:3]], run_time=1.0)
        s.wait(1.5)


class Normal(Scene):
    def construct(self):
        w = World()
        title = text("1. Обычная работа", 32, CYAN).to_edge(UP, buff=0.3)
        world = w.show(self)
        self.play(FadeIn(title), FadeIn(world), run_time=1.5)
        w.say("train.exe работает часами, расход памяти почти не меняется")
        w.normal()
        w.say("памяти с запасом: OOM-killer не вызывается, train.exe ниже postgres и firefox по oom_score", GREEN)
        self.wait(2.0)


class Leak(Scene):
    def construct(self):
        w = World()
        title = text("2. Начало утечки", 32, CYAN).to_edge(UP, buff=0.3)
        self.add(title, w.show(self))
        w.leak()


class Overflow(Scene):
    def construct(self):
        w = World()
        w.leak()
        title = text("3. Переполнение памяти", 32, CYAN).to_edge(UP, buff=0.3)
        self.add(title, w.show(self))
        w.say("утечка продолжается")
        w.overflow()


class Decide(Scene):
    def construct(self):
        w = World()
        w.leak()
        w.overflow()

        title = text("4. Выбор процесса", 32, CYAN).to_edge(UP, buff=0.3)
        formula = text("score = (RSS + swap + page tables) / все страницы × 1000 + oom_score_adj",
                       22, YELLOW_).next_to(title, DOWN, buff=0.3)
        self.play(FadeIn(title), run_time=0.5)
        self.play(Write(formula), run_time=1.5)

        rows = [("init (PID 1)", GREY_B), ("kthreadd", GREY_B), ("sshd", colors["sshd"]),
                ("postgres", colors["postgres"]), ("firefox", colors["firefox"]), ("train.exe", colors["train.exe"])]
        labels, bars, nums = {}, {}, {}
        scale = 6.5 / 1000
        for k, (name, color) in enumerate(rows):
            y = 1.6 - 0.75 * k
            labels[name] = text(name, 26, color).move_to([-6.3, y, 0], aligned_edge=LEFT)
            if name in names:
                sc = w.score(name)
                bars[name] = Rectangle(width=max(sc * scale, 0.03), height=0.42, stroke_width=0,
                                       fill_color=color, fill_opacity=0.85).move_to([-3.4, y, 0], aligned_edge=LEFT)
                nums[name] = text(str(sc), 24).next_to(bars[name], RIGHT, buff=0.15)

        self.play(LaggedStart(*[FadeIn(l, shift=RIGHT * 0.2) for l in labels.values()], lag_ratio=0.1), run_time=1.2)
        self.play(LaggedStart(*[GrowFromEdge(bars[n], LEFT) for n in names], lag_ratio=0.15),
                  LaggedStart(*[FadeIn(nums[n]) for n in names], lag_ratio=0.15), run_time=1.5)
        caption = text("oom_badness() считает каждый процесс", 24).to_edge(DOWN, buff=0.35)
        self.play(FadeIn(caption), run_time=0.5)
        self.wait(0.8)

        # кто не участвует
        skip = VGroup(*[text("не участвует", 24, GREY).move_to([-3.4, labels[n].get_y(), 0], aligned_edge=LEFT)
                        for n in ["init (PID 1)", "kthreadd"]])
        new_caption = text("init и потоки ядра не рассматриваются", 24).to_edge(DOWN, buff=0.35)
        self.play(FadeIn(skip), FadeOut(caption), FadeIn(new_caption), run_time=0.8)
        caption = new_caption
        self.wait(1.2)

        tag = text("oom_score_adj = −1000", 22, GREEN).move_to([3.6, labels["sshd"].get_y(), 0])
        new_caption = text("sshd защищён: с −1000 процесс никогда не выбирается", 24).to_edge(DOWN, buff=0.35)
        self.play(FadeIn(tag, shift=LEFT * 0.2), FadeOut(caption), FadeIn(new_caption), run_time=0.8)
        caption = new_caption
        short = bars["sshd"].copy().stretch_to_fit_width(0.03).align_to(bars["sshd"], LEFT)
        self.play(Transform(bars["sshd"], short),
                  Transform(nums["sshd"], text("не участвует", 24, GREY).move_to(nums["sshd"], aligned_edge=LEFT)),
                  labels["sshd"].animate.set_color(GREY_B), run_time=1.0)
        self.wait(1.0)

        new_caption = text("из оставшихся выбирается процесс с максимальной оценкой", 24).to_edge(DOWN, buff=0.35)
        self.play(FadeOut(caption), FadeIn(new_caption), run_time=0.5)
        caption = new_caption
        victim = VGroup(labels["train.exe"], bars["train.exe"], nums["train.exe"])
        frame = SurroundingRectangle(victim, color=RED_, buff=0.15, corner_radius=0.1)
        self.play(Create(frame), run_time=0.8)
        rss = w.count("train.exe")
        new_caption = text(f"train.exe: {rss} страниц в RAM, его завершение освободит больше всего памяти",
                           24, RED_).to_edge(DOWN, buff=0.35)
        self.play(FadeOut(caption), FadeIn(new_caption), run_time=0.5)
        self.wait(2.5)


class Kill(Scene):
    def construct(self):
        w = World()
        w.leak()
        w.overflow()
        title = text("5. Выгрузка процесса", 32, CYAN).to_edge(UP, buff=0.3)
        self.add(title, w.show(self))
        self.wait(0.5)
        w.kill()
