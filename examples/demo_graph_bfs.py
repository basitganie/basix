# Graph traversal:   :anim demo_graph_bfs.py
s = A.Scene(text=' ', name='g.txt', size=(1280, 720), fps=30, font_size=28, tail=1.0)
s.title('BFS then DFS', 1.2)
g = s.graph(list('ABCDEFG'), [('A', 'B'), ('A', 'C'), ('B', 'D'), ('B', 'E'), ('C', 'F'), ('C', 'G'), ('E', 'F')],
            center=(640, 380), radius=220)
g.appear()
s.caption('breadth-first from A', hold=0.8, wait=False)
g.bfs('A')
s.wait(0.6)
g.unmark()
s.caption('depth-first from A', hold=0.8, wait=False)
g.dfs('A')
s.wait(0.5)
