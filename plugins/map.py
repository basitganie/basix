#!/usr/bin/env python3

import json
import math
import random
import sys
import time
import heapq
from collections import deque

import pygame
import networkx as nx
import osmnx as ox


# ============================================================
# CONFIG
# ============================================================

OSM_FILE = sys.argv[1] if len(sys.argv) > 1 else "uttersoo_map.osm"

WINDOW_SIZE = (900, 600)
TOP_H = 92
BOTTOM_H = 34

BACKGROUND = (20, 20, 24)
PANEL_COLOR = (30, 30, 36)
TEXT_COLOR = (235, 235, 235)
DIM_TEXT = (150, 150, 160)

ROAD_COLOR = (105, 105, 112)
MINOR_ROAD_COLOR = (75, 75, 82)
MAJOR_ROAD_COLOR = (140, 140, 150)
NODE_COLOR = (170, 170, 175)

START_COLOR = (50, 220, 80)
GOAL_COLOR = (240, 70, 70)
PATH_COLOR = (255, 210, 50)
VISITED_COLOR = (70, 130, 220)
TREE_COLOR = (45, 85, 150)
FRONTIER_COLOR = (255, 150, 60)
CURRENT_COLOR = (255, 255, 255)
BLOCKED_COLOR = (220, 50, 50)
HOVER_COLOR = (200, 200, 255)

HIGHWAY_WIDTH = {
    "motorway": 5, "trunk": 5, "primary": 4, "secondary": 4,
    "tertiary": 3, "residential": 3, "unclassified": 3, "service": 2,
    "track": 2, "footway": 1, "path": 1, "steps": 1, "pedestrian": 2,
}
MAJOR = {"motorway", "trunk", "primary", "secondary"}
MINOR = {"footway", "path", "steps", "track", "service"}

ALGOS = ["A*", "Dijkstra", "Greedy", "BFS", "DFS"]
SPEEDS = [1, 2, 4, 8, 16, 32, 64, 128, 10 ** 9]
DEFAULT_SPEED_INDEX = 3

WALK_MPS = 5 / 3.6     # 5 km/h
DRIVE_MPS = 30 / 3.6   # 30 km/h


# ============================================================
# LOAD OSM -> UNDIRECTED GRAPH (in local metres)
# ============================================================

def load_graph(path):
    print(f"Loading {path} ...")
    G = ox.graph_from_xml(
        path,
        bidirectional=True,   # treat every road as two-way
        simplify=True,
        retain_all=True,      # keep ALL components, not just the biggest
    )
    print(f"  OSM graph : {len(G.nodes)} nodes, {len(G.edges)} edges")

    if len(G.nodes) == 0:
        sys.exit("The OSM file contains no usable roads.")

    lats = [d["y"] for _, d in G.nodes(data=True)]
    lons = [d["x"] for _, d in G.nodes(data=True)]
    lat0 = sum(lats) / len(lats)
    lon0 = sum(lons) / len(lons)
    kx = 111_320.0 * math.cos(math.radians(lat0))   # metres per degree lon
    ky = 110_540.0                                  # metres per degree lat

    def project(lon, lat):
        return ((lon - lon0) * kx, (lat - lat0) * ky)

    g = nx.Graph()
    g.graph.update(lat0=lat0, lon0=lon0, kx=kx, ky=ky)

    # IMPORTANT: copy node attributes too (this was the KeyError: 'x')
    for n, d in G.nodes(data=True):
        wx, wy = project(d["x"], d["y"])
        g.add_node(n, lon=d["x"], lat=d["y"], wx=wx, wy=wy)

    for u, v, d in G.edges(data=True):
        if u == v:
            continue

        length = float(d.get("length", 1.0))
        if g.has_edge(u, v) and g[u][v]["length"] <= length:
            continue

        # Road geometry (curves), oriented u -> v
        geom = d.get("geometry")
        if geom is not None:
            pts = [project(lo, la) for lo, la in geom.coords]
            pu = (g.nodes[u]["wx"], g.nodes[u]["wy"])
            pv = (g.nodes[v]["wx"], g.nodes[v]["wy"])
            if math.dist(pts[0], pu) > math.dist(pts[0], pv):
                pts.reverse()
        else:
            pts = [(g.nodes[u]["wx"], g.nodes[u]["wy"]),
                   (g.nodes[v]["wx"], g.nodes[v]["wy"])]

        hw = d.get("highway", "road")
        if isinstance(hw, list):
            hw = hw[0]
        name = d.get("name", "")
        if isinstance(name, list):
            name = ", ".join(name)

        g.add_edge(u, v, length=length, pts=pts, a=u,
                   highway=str(hw), name=str(name))

    comps = nx.number_connected_components(g)
    print(f"  Graph     : {g.number_of_nodes()} nodes, "
          f"{g.number_of_edges()} edges, {comps} component(s)")
    if comps > 1:
        print("  Note: graph is disconnected; some node pairs have no route.")
    return g


GRAPH = load_graph(OSM_FILE)
INFO = GRAPH.graph


def ekey(u, v):
    return frozenset((u, v))


def edge_points(u, v):
    """Polyline of edge u->v in world metres, oriented from u to v."""
    d = GRAPH[u][v]
    return d["pts"] if d["a"] == u else d["pts"][::-1]


def world_to_lonlat(x, y):
    return (INFO["lon0"] + x / INFO["kx"], INFO["lat0"] + y / INFO["ky"])


def fmt_dist(m):
    return f"{m / 1000:.2f} km" if m >= 1000 else f"{m:.1f} m"


def fmt_time(seconds):
    return f"{seconds / 60:.1f} min" if seconds >= 60 else f"{seconds:.0f} s"


# ============================================================
# HEURISTIC (straight-line metres, kept slightly admissible)
# ============================================================

def heuristic(a, b):
    na, nb = GRAPH.nodes[a], GRAPH.nodes[b]
    return 0.999 * math.hypot(na["wx"] - nb["wx"], na["wy"] - nb["wy"])


def reconstruct(previous, start, goal):
    if goal != start and goal not in previous:
        return []
    path = [goal]
    cur = goal
    while cur != start:
        cur = previous.get(cur)
        if cur is None:
            return []
        path.append(cur)
    path.reverse()
    return path


def path_distance(path):
    return sum(GRAPH[path[i]][path[i + 1]]["length"]
               for i in range(len(path) - 1))


# ============================================================
# SEARCH (step-able so it can be animated)
# ============================================================

class Search:
    def __init__(self, algo, start, goal, blocked):
        self.algo = algo
        self.start = start
        self.goal = goal
        self.blocked = blocked

        self.previous = {}
        self.dist = {start: 0.0}
        self.visited = []          # ordered
        self.visited_set = set()
        self.seen = {start}

        self.done = False
        self.found = False
        self.path = []
        self.distance = float("inf")
        self.elapsed = 0.0         # pure algorithm time (seconds)

        self.gen = self._run()

    # ---- helpers ------------------------------------------
    def _nbrs(self, u):
        return [v for v in GRAPH.neighbors(u)
                if ekey(u, v) not in self.blocked]

    def _visit(self, node):
        self.visited.append(node)
        self.visited_set.add(node)

    @property
    def frontier(self):
        return self.seen - self.visited_set

    @property
    def current(self):
        return self.visited[-1] if self.visited else None

    # ---- algorithms ---------------------------------------
    def _run(self):
        if self.algo == "A*":
            yield from self._best_first(1.0, 1.0)
        elif self.algo == "Dijkstra":
            yield from self._best_first(1.0, 0.0)
        elif self.algo == "Greedy":
            yield from self._best_first(0.0, 1.0)
        elif self.algo == "BFS":
            yield from self._bfs()
        else:
            yield from self._dfs()

    def _best_first(self, wg, wh):
        goal = self.goal
        heap = [(wh * heuristic(self.start, goal), 0.0, self.start)]
        while heap:
            _, _, cur = heapq.heappop(heap)
            if cur in self.visited_set:
                continue
            self._visit(cur)
            if cur == goal:
                return
            yield
            for nb in self._nbrs(cur):
                if nb in self.visited_set:
                    continue
                nd = self.dist[cur] + GRAPH[cur][nb]["length"]
                if nb not in self.dist or nd < self.dist[nb]:
                    self.dist[nb] = nd
                    self.previous[nb] = cur
                    self.seen.add(nb)
                    f = wg * nd + wh * heuristic(nb, goal)
                    heapq.heappush(heap, (f, nd, nb))

    def _bfs(self):
        queue = deque([self.start])
        queued = {self.start}
        while queue:
            cur = queue.popleft()
            self._visit(cur)
            if cur == self.goal:
                return
            yield
            for nb in self._nbrs(cur):
                if nb not in queued:
                    queued.add(nb)
                    self.previous[nb] = cur
                    self.seen.add(nb)
                    queue.append(nb)

    def _dfs(self):
        stack = [(self.start, None)]
        while stack:
            cur, parent = stack.pop()
            if cur in self.visited_set:
                continue
            if parent is not None:
                self.previous[cur] = parent
            self._visit(cur)
            if cur == self.goal:
                return
            yield
            for nb in self._nbrs(cur):
                if nb not in self.visited_set:
                    self.seen.add(nb)
                    stack.append((nb, cur))

    # ---- driving ------------------------------------------
    def step(self, n=1):
        for _ in range(n):
            if self.done:
                return
            t = time.perf_counter()
            try:
                next(self.gen)
            except StopIteration:
                self.done = True
                self._finish()
            self.elapsed += time.perf_counter() - t

    def run_to_end(self):
        while not self.done:
            self.step(5000)

    def _finish(self):
        if self.goal in self.visited_set:
            self.path = reconstruct(self.previous, self.start, self.goal)
        self.found = bool(self.path)
        if self.found:
            self.distance = path_distance(self.path)

    @property
    def status(self):
        if not self.done:
            return "searching"
        return "path found" if self.found else "no path"


# ============================================================
# CAMERA
# ============================================================

class Camera:
    def __init__(self):
        self.rect = pygame.Rect(0, 0, 100, 100)
        self.cx = self.cy = 0.0
        self.scale = 1.0
        self.fit_scale = 1.0

    def fit(self, pad=60):
        xs = [d["wx"] for _, d in GRAPH.nodes(data=True)]
        ys = [d["wy"] for _, d in GRAPH.nodes(data=True)]
        w = max(max(xs) - min(xs), 1.0)
        h = max(max(ys) - min(ys), 1.0)
        self.scale = min((self.rect.w - 2 * pad) / w,
                         (self.rect.h - 2 * pad) / h)
        self.fit_scale = self.scale
        self.cx = (max(xs) + min(xs)) / 2
        self.cy = (max(ys) + min(ys)) / 2

    def to_screen(self, x, y):
        return (self.rect.centerx + (x - self.cx) * self.scale,
                self.rect.centery - (y - self.cy) * self.scale)

    def to_world(self, sx, sy):
        return ((sx - self.rect.centerx) / self.scale + self.cx,
                (self.rect.centery - sy) / self.scale + self.cy)

    def zoom(self, factor, sx, sy):
        wx, wy = self.to_world(sx, sy)
        self.scale = max(self.fit_scale * 0.3,
                         min(self.scale * factor, self.fit_scale * 400))
        self.cx = wx - (sx - self.rect.centerx) / self.scale
        self.cy = wy + (sy - self.rect.centery) / self.scale

    def pan(self, dx, dy):
        self.cx -= dx / self.scale
        self.cy += dy / self.scale


def point_segment_distance(p, a, b):
    px, py = p
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) /
                      (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


# ============================================================
# APPLICATION
# ============================================================

class App:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode(WINDOW_SIZE, pygame.RESIZABLE)
        pygame.display.set_caption("Village OSM Pathfinding Simulator")

        names = "dejavusans,arial,helvetica"
        self.font = pygame.font.SysFont(names, 18)
        self.small = pygame.font.SysFont(names, 14)
        self.clock = pygame.time.Clock()

        self.cam = Camera()
        self.update_layout()
        self.cam.fit()

        self.algo = "A*"
        self.start = None
        self.goal = None
        self.search = None
        self.paused = False
        self.speed_i = DEFAULT_SPEED_INDEX
        self.blocked = set()

        self.show_nodes = True
        self.show_explored = True
        self.show_compare = False
        self.compare_rows = []

        self.dragging = False
        self.hover = None
        self.sp = {}                 # node -> screen position
        self.toast_text = ""
        self.toast_until = 0.0

    # ---- layout / helpers ---------------------------------
    def update_layout(self):
        w, h = self.screen.get_size()
        self.cam.rect = pygame.Rect(0, TOP_H, w, h - TOP_H - BOTTOM_H)

    def toast(self, text, seconds=2.5):
        self.toast_text = text
        self.toast_until = time.time() + seconds
        print(text)

    def nearest_node(self, pos):
        best, best_d = None, float("inf")
        for n, (x, y) in self.sp.items():
            d = (x - pos[0]) ** 2 + (y - pos[1]) ** 2
            if d < best_d:
                best, best_d = n, d
        return best

    def nearest_edge(self, pos, max_px=14):
        best, best_d = None, max_px
        for u, v in GRAPH.edges:
            pts = [self.cam.to_screen(*p) for p in edge_points(u, v)]
            for i in range(len(pts) - 1):
                d = point_segment_distance(pos, pts[i], pts[i + 1])
                if d < best_d:
                    best, best_d = (u, v), d
        return best

    # ---- search control -----------------------------------
    def start_search(self):
        if self.start is None or self.goal is None:
            self.search = None
            return
        self.search = Search(self.algo, self.start, self.goal, self.blocked)
        self.paused = False

    def clear_search(self):
        self.start = self.goal = None
        self.search = None
        self.compare_rows = []
        self.show_compare = False

    def set_algo(self, name):
        self.algo = name
        self.start_search()

    def compare_all(self):
        if self.start is None or self.goal is None:
            self.toast("Pick a start and a goal first.")
            return
        rows = []
        for name in ALGOS:
            s = Search(name, self.start, self.goal, self.blocked)
            s.run_to_end()
            rows.append((name, len(s.visited), s.distance,
                         s.elapsed * 1000, len(s.path), s.found))
        self.compare_rows = rows
        self.show_compare = True

    def random_pair(self):
        nodes = list(GRAPH.nodes)
        if len(nodes) < 2:
            return
        for _ in range(50):
            a = random.choice(nodes)
            comp = nx.node_connected_component(GRAPH, a) - {a}
            if comp:
                self.start, self.goal = a, random.choice(list(comp))
                self.start_search()
                return

    def export_route(self):
        s = self.search
        if not s or not s.found:
            self.toast("No route to export.")
            return
        coords = []
        for i in range(len(s.path) - 1):
            pts = edge_points(s.path[i], s.path[i + 1])
            for p in (pts if i == 0 else pts[1:]):
                coords.append(list(world_to_lonlat(*p)))
        data = {
            "type": "Feature",
            "properties": {"algorithm": s.algo,
                           "distance_m": round(s.distance, 2)},
            "geometry": {"type": "LineString", "coordinates": coords},
        }
        with open("route.geojson", "w") as f:
            json.dump(data, f, indent=2)
        self.toast("Saved route.geojson")

    def save_screenshot(self):
        name = f"screenshot_{int(time.time())}.png"
        pygame.image.save(self.screen, name)
        self.toast(f"Saved {name}")

    # ---- events -------------------------------------------
    def handle_event(self, e):
        if e.type == pygame.QUIT:
            return False

        if e.type == pygame.VIDEORESIZE:
            self.update_layout()

        elif e.type == pygame.MOUSEBUTTONDOWN:
            if e.button in (2, 3):
                self.dragging = True
            elif e.button == 1 and self.cam.rect.collidepoint(e.pos):
                if pygame.key.get_mods() & pygame.KMOD_SHIFT:
                    edge = self.nearest_edge(e.pos)
                    if edge:
                        k = ekey(*edge)
                        if k in self.blocked:
                            self.blocked.discard(k)
                        else:
                            self.blocked.add(k)
                        self.start_search()
                else:
                    node = self.nearest_node(e.pos)
                    if node is None:
                        return True
                    if self.start is None:
                        self.start = node
                    elif self.goal is None:
                        self.goal = node
                        self.start_search()
                    else:
                        self.start, self.goal = node, None
                        self.search = None
                        self.compare_rows = []
                        self.show_compare = False

        elif e.type == pygame.MOUSEBUTTONUP:
            if e.button in (2, 3):
                self.dragging = False

        elif e.type == pygame.MOUSEMOTION:
            if self.dragging:
                self.cam.pan(*e.rel)

        elif e.type == pygame.MOUSEWHEEL:
            mx, my = pygame.mouse.get_pos()
            self.cam.zoom(1.15 ** e.y, mx, my)

        elif e.type == pygame.KEYDOWN:
            k = e.key
            if k in (pygame.K_1, pygame.K_2, pygame.K_3,
                     pygame.K_4, pygame.K_5):
                self.set_algo(ALGOS[k - pygame.K_1])
            elif k == pygame.K_SPACE:
                self.paused = not self.paused
            elif k in (pygame.K_r, pygame.K_RETURN):
                self.start_search()
            elif k == pygame.K_c:
                self.clear_search()
            elif k == pygame.K_x:
                self.clear_search()
                self.blocked.clear()
            elif k in (pygame.K_EQUALS, pygame.K_PLUS,
                       pygame.K_KP_PLUS, pygame.K_UP):
                self.speed_i = min(self.speed_i + 1, len(SPEEDS) - 1)
            elif k in (pygame.K_MINUS, pygame.K_KP_MINUS, pygame.K_DOWN):
                self.speed_i = max(self.speed_i - 1, 0)
            elif k == pygame.K_f:
                self.cam.fit()
            elif k == pygame.K_n:
                self.show_nodes = not self.show_nodes
            elif k == pygame.K_e:
                self.show_explored = not self.show_explored
            elif k == pygame.K_k:
                if self.show_compare:
                    self.show_compare = False
                else:
                    self.compare_all()
            elif k == pygame.K_g:
                self.random_pair()
            elif k == pygame.K_p:
                self.export_route()
            elif k == pygame.K_s:
                self.save_screenshot()
            elif k == pygame.K_ESCAPE:
                self.show_compare = False
        return True

    # ---- drawing ------------------------------------------
    def text(self, s, x, y, font=None, color=TEXT_COLOR, right=False):
        surf = (font or self.font).render(s, True, color)
        rect = surf.get_rect()
        if right:
            rect.topright = (x, y)
        else:
            rect.topleft = (x, y)
        self.screen.blit(surf, rect)

    def draw_map(self):
        cam = self.cam
        sc = self.screen
        sp = self.sp
        sc.set_clip(cam.rect)

        zoom = math.sqrt(cam.scale / cam.fit_scale)
        zoom = max(0.8, min(zoom, 2.5))

        # Roads
        for u, v, d in GRAPH.edges(data=True):
            hw = d["highway"]
            base = HIGHWAY_WIDTH.get(hw, 3)
            color = (MAJOR_ROAD_COLOR if hw in MAJOR else
                     MINOR_ROAD_COLOR if hw in MINOR else ROAD_COLOR)
            pts = [cam.to_screen(*p) for p in d["pts"]]
            if len(pts) >= 2:
                pygame.draw.lines(sc, color, False, pts,
                                  max(1, int(base * zoom)))

        # Blocked roads
        for k in self.blocked:
            u, v = tuple(k)
            pts = [cam.to_screen(*p) for p in edge_points(u, v)]
            pygame.draw.lines(sc, BLOCKED_COLOR, False, pts, 4)
            mx = (pts[0][0] + pts[-1][0]) / 2
            my = (pts[0][1] + pts[-1][1]) / 2
            pygame.draw.line(sc, BLOCKED_COLOR, (mx - 6, my - 6),
                             (mx + 6, my + 6), 3)
            pygame.draw.line(sc, BLOCKED_COLOR, (mx - 6, my + 6),
                             (mx + 6, my - 6), 3)

        # Search visualisation
        s = self.search
        if s and self.show_explored:
            for n, p in s.previous.items():
                pygame.draw.line(sc, TREE_COLOR, sp[p], sp[n], 2)
            for n in s.frontier:
                pygame.draw.circle(sc, FRONTIER_COLOR, sp[n], 5)
            for n in s.visited:
                pygame.draw.circle(sc, VISITED_COLOR, sp[n], 4)
            if s.current is not None and not s.done:
                pygame.draw.circle(sc, CURRENT_COLOR, sp[s.current], 7, 2)

        # Nodes
        if self.show_nodes:
            for n in GRAPH.nodes:
                pygame.draw.circle(sc, NODE_COLOR, sp[n], 2)

        # Final path (follows real road curves)
        if s and s.found and len(s.path) >= 2:
            pts = []
            for i in range(len(s.path) - 1):
                seg = [cam.to_screen(*p)
                       for p in edge_points(s.path[i], s.path[i + 1])]
                pts.extend(seg if i == 0 else seg[1:])
            pygame.draw.lines(sc, PATH_COLOR, False, pts, 7)

        # Hover
        if self.hover is not None:
            pygame.draw.circle(sc, HOVER_COLOR, sp[self.hover], 10, 2)

        # Start / goal
        if self.start is not None:
            pygame.draw.circle(sc, START_COLOR, sp[self.start], 10)
            pygame.draw.circle(sc, (255, 255, 255), sp[self.start], 10, 2)
        if self.goal is not None:
            pygame.draw.circle(sc, GOAL_COLOR, sp[self.goal], 10)
            pygame.draw.circle(sc, (255, 255, 255), sp[self.goal], 10, 2)

        sc.set_clip(None)

    def draw_panels(self):
        w, h = self.screen.get_size()
        s = self.search

        # Top panel
        pygame.draw.rect(self.screen, PANEL_COLOR, (0, 0, w, TOP_H))
        status = s.status if s else "idle"
        if s and not s.done and self.paused:
            status = "paused"
        self.text(f"Algorithm: {self.algo}   [{status}]", 20, 8)
        self.text("1 A*   2 Dijkstra   3 Greedy   4 BFS   5 DFS   |   "
                  "Space pause   +/- speed   R rerun   K compare all",
                  20, 34, self.small, DIM_TEXT)
        self.text("Click start, then goal   |   Shift+click a road = "
                  "block/unblock   |   Right-drag pan   Wheel zoom   F fit",
                  20, 53, self.small, DIM_TEXT)
        self.text("N nodes   E explored   G random pair   P export route   "
                  "S screenshot   C clear   X reset all",
                  20, 72, self.small, DIM_TEXT)

        speed = SPEEDS[self.speed_i]
        speed_txt = "instant" if speed >= 10 ** 9 else f"{speed} steps/frame"
        explored = len(s.visited) if s else 0
        self.text(f"Nodes: {len(GRAPH.nodes)}   Edges: {len(GRAPH.edges)}",
                  w - 20, 8, self.small, TEXT_COLOR, right=True)
        self.text(f"Explored: {explored}   Blocked: {len(self.blocked)}",
                  w - 20, 28, self.small, TEXT_COLOR, right=True)
        self.text(f"Speed: {speed_txt}", w - 20, 48, self.small,
                  TEXT_COLOR, right=True)

        # Bottom bar
        y = h - BOTTOM_H
        pygame.draw.rect(self.screen, PANEL_COLOR, (0, y, w, BOTTOM_H))
        if s and s.done and s.found:
            walk = fmt_time(s.distance / WALK_MPS)
            drive = fmt_time(s.distance / DRIVE_MPS)
            self.text(f"Path: {len(s.path)} nodes   "
                      f"Distance: {fmt_dist(s.distance)}   "
                      f"Walk ~{walk}   Drive ~{drive}   "
                      f"Compute: {s.elapsed * 1000:.3f} ms",
                      20, y + 7)
        elif s and s.done:
            self.text("No path found (roads blocked or disconnected).",
                      20, y + 7, self.font, BLOCKED_COLOR)
        elif s:
            self.text(f"Searching... distance so far to frontier: "
                      f"{len(s.frontier)} open nodes", 20, y + 7)
        else:
            self.text("Pick a start node, then a goal node.", 20, y + 7,
                      self.font, DIM_TEXT)

        if self.hover is not None:
            n = GRAPH.nodes[self.hover]
            names = {GRAPH[self.hover][nb]["name"]
                     for nb in GRAPH.neighbors(self.hover)
                     if GRAPH[self.hover][nb]["name"]}
            label = f"Node {self.hover}  ({n['lat']:.5f}, {n['lon']:.5f})"
            if names:
                label += "  " + " / ".join(sorted(names))
            self.text(label, w - 20, y + 9, self.small, DIM_TEXT, right=True)

        # Toast
        if time.time() < self.toast_until:
            surf = self.font.render(self.toast_text, True, TEXT_COLOR)
            r = surf.get_rect(midbottom=(w // 2, y - 12))
            pygame.draw.rect(self.screen, PANEL_COLOR, r.inflate(24, 12),
                             border_radius=6)
            self.screen.blit(surf, r)

    def draw_compare(self):
        if not (self.show_compare and self.compare_rows):
            return
        w, h = self.screen.get_size()
        cols = ["Algorithm", "Explored", "Distance", "Time (ms)", "Nodes"]
        col_x = [20, 150, 260, 390, 500]
        box = pygame.Rect(0, 0, 600, 60 + 30 * len(self.compare_rows) + 40)
        box.center = (w // 2, h // 2)

        pygame.draw.rect(self.screen, PANEL_COLOR, box, border_radius=8)
        pygame.draw.rect(self.screen, DIM_TEXT, box, 1, border_radius=8)

        for c, x in zip(cols, col_x):
            self.text(c, box.x + x, box.y + 14, self.small, DIM_TEXT)

        best = min((r[2] for r in self.compare_rows if r[5]),
                   default=None)
        for i, (name, exp, dist, ms, nodes, found) in enumerate(
                self.compare_rows):
            y = box.y + 44 + i * 30
            optimal = found and best is not None and dist <= best + 1e-6
            color = START_COLOR if optimal else TEXT_COLOR
            cells = [name, str(exp),
                     fmt_dist(dist) if found else "no path",
                     f"{ms:.3f}", str(nodes)]
            for c, x in zip(cells, col_x):
                self.text(c, box.x + x, y, self.font, color)

        self.text("Green = shortest distance   |   K or Esc to close",
                  box.x + 20, box.bottom - 28, self.small, DIM_TEXT)

    # ---- main loop ----------------------------------------
    def run(self):
        running = True
        while running:
            for e in pygame.event.get():
                if not self.handle_event(e):
                    running = False

            self.update_layout()
            self.sp = {n: self.cam.to_screen(d["wx"], d["wy"])
                       for n, d in GRAPH.nodes(data=True)}

            mouse = pygame.mouse.get_pos()
            self.hover = (self.nearest_node(mouse)
                          if self.cam.rect.collidepoint(mouse) else None)

            if self.search and not self.search.done and not self.paused:
                self.search.step(SPEEDS[self.speed_i])

            self.screen.fill(BACKGROUND)
            self.draw_map()
            self.draw_panels()
            self.draw_compare()

            pygame.display.flip()
            self.clock.tick(60)

        pygame.quit()


if __name__ == "__main__":
    App().run()
